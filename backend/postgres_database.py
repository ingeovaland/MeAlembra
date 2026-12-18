"""PostgreSQL persistence for Supabase; every user-owned query is tenant-scoped."""

from contextlib import contextmanager
from datetime import datetime, timedelta
import json
import os
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row

APP_TIMEZONE = ZoneInfo(os.getenv("MEALEMBRA_TIMEZONE", "Europe/Lisbon"))


def _dsn():
    value = os.getenv("DATABASE_URL")
    if not value:
        raise RuntimeError("DATABASE_URL is required when using Supabase PostgreSQL")
    return value


@contextmanager
def connect():
    with psycopg.connect(_dsn(), row_factory=dict_row, prepare_threshold=None) as connection:
        yield connection


def init_db():
    # Apply supabase/migrations/002_user_accounts.sql in the Supabase SQL editor.
    with connect() as connection:
        connection.execute("SELECT 1")


def _rows(cursor):
    return [dict(row) for row in cursor.fetchall()]


def get_all_notes(user_id):
    with connect() as c:
        return _rows(c.execute("SELECT id, title, content FROM notes WHERE user_id=%s ORDER BY id DESC", (user_id,)))


def create_note(user_id, title, content):
    with connect() as c:
        return dict(c.execute(
            "INSERT INTO notes (user_id, title, content) VALUES (%s, %s, %s) RETURNING id, title, content",
            (user_id, title, content),
        ).fetchone())


def update_note(user_id, note_id, title, content):
    with connect() as c:
        return c.execute("UPDATE notes SET title=%s, content=%s WHERE id=%s AND user_id=%s", (title, content, note_id, user_id)).rowcount


def delete_note(user_id, note_id):
    with connect() as c:
        return c.execute("DELETE FROM notes WHERE id=%s AND user_id=%s", (note_id, user_id)).rowcount


def create_reminder(user_id, title, description, reminder_datetime, recurrence_type="none", recurrence_interval=1, recurrence_end=None):
    with connect() as c:
        row = c.execute("""INSERT INTO reminders (user_id, title, description, reminder_datetime, recurrence_type, recurrence_interval, recurrence_end)
            VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (user_id, title, description, reminder_datetime, recurrence_type, recurrence_interval, recurrence_end)).fetchone()
        return row["id"]


def get_all_reminders(user_id):
    with connect() as c:
        return _rows(c.execute("SELECT * FROM reminders WHERE user_id=%s ORDER BY reminder_datetime ASC", (user_id,)))


def get_reminder_by_id(user_id, reminder_id):
    with connect() as c:
        row = c.execute("SELECT * FROM reminders WHERE id=%s AND user_id=%s", (reminder_id, user_id)).fetchone()
        return dict(row) if row else None


def calculate_first_send_at(reminder_datetime, notification_type, scheduled_time=None):
    reminder_date = datetime.fromisoformat(reminder_datetime)
    if reminder_date.tzinfo is None:
        reminder_date = reminder_date.replace(tzinfo=ZoneInfo("UTC"))
    reminder_date = reminder_date.astimezone(APP_TIMEZONE)
    if notification_type == "specific_time":
        first = datetime.combine(reminder_date.date(), datetime.strptime(scheduled_time, "%H:%M").time(), tzinfo=APP_TIMEZONE)
        if first < reminder_date:
            first += timedelta(days=1)
        return first.isoformat()
    return reminder_date.isoformat()


def update_reminder(user_id, reminder_id, title, description, reminder_datetime, recurrence_type, recurrence_interval, recurrence_end):
    with connect() as c:
        cursor = c.execute("""UPDATE reminders SET title=%s, description=%s, reminder_datetime=%s,
            recurrence_type=%s, recurrence_interval=%s, recurrence_end=%s WHERE id=%s AND user_id=%s""",
            (title, description, reminder_datetime, recurrence_type, recurrence_interval, recurrence_end, reminder_id, user_id))
        if cursor.rowcount:
            rows = c.execute("SELECT id, notification_type, scheduled_time FROM notifications WHERE reminder_id=%s AND user_id=%s AND is_active", (reminder_id, user_id)).fetchall()
            for n in rows:
                scheduled = n["scheduled_time"].strftime("%H:%M") if n["scheduled_time"] else None
                c.execute("UPDATE notifications SET next_send_at=%s WHERE id=%s AND user_id=%s", (calculate_first_send_at(reminder_datetime, n["notification_type"], scheduled), n["id"], user_id))
        return cursor.rowcount


def reschedule_reminder(user_id, reminder_id, new_datetime):
    with connect() as c:
        cur = c.execute("UPDATE reminders SET reminder_datetime=%s, status='pending' WHERE id=%s AND user_id=%s", (new_datetime, reminder_id, user_id))
        if cur.rowcount:
            c.execute("UPDATE notifications SET is_active=true, next_send_at=%s WHERE reminder_id=%s AND user_id=%s", (new_datetime, reminder_id, user_id))
        return cur.rowcount


def complete_reminder(user_id, reminder_id):
    with connect() as c:
        reminder = c.execute("SELECT * FROM reminders WHERE id=%s AND user_id=%s FOR UPDATE", (reminder_id, user_id)).fetchone()
        if not reminder:
            return 0
        next_date = datetime.fromisoformat(str(reminder["reminder_datetime"])).astimezone(APP_TIMEZONE)
        if reminder["recurrence_type"] == "daily":
            next_date += timedelta(days=reminder["recurrence_interval"])
        elif reminder["recurrence_type"] == "weekly":
            next_date += timedelta(weeks=reminder["recurrence_interval"])
        else:
            next_date = None
        end = datetime.fromisoformat(str(reminder["recurrence_end"])).astimezone(APP_TIMEZONE) if reminder["recurrence_end"] else None
        if next_date is not None and (end is None or next_date <= end):
            next_iso = next_date.isoformat()
            c.execute("UPDATE reminders SET reminder_datetime=%s, status='pending' WHERE id=%s AND user_id=%s", (next_iso, reminder_id, user_id))
            notifications = c.execute("SELECT id, notification_type, scheduled_time FROM notifications WHERE reminder_id=%s AND user_id=%s", (reminder_id, user_id)).fetchall()
            for n in notifications:
                scheduled = n["scheduled_time"].strftime("%H:%M") if n["scheduled_time"] else None
                c.execute("UPDATE notifications SET is_active=true, next_send_at=%s WHERE id=%s AND user_id=%s", (calculate_first_send_at(next_iso, n["notification_type"], scheduled), n["id"], user_id))
        else:
            c.execute("UPDATE reminders SET status='completed' WHERE id=%s AND user_id=%s", (reminder_id, user_id))
            c.execute("UPDATE notifications SET is_active=false WHERE reminder_id=%s AND user_id=%s", (reminder_id, user_id))
        return 1


def delete_reminder(user_id, reminder_id):
    with connect() as c:
        return c.execute("DELETE FROM reminders WHERE id=%s AND user_id=%s", (reminder_id, user_id)).rowcount


def create_notification(user_id, reminder_id, notification_type="interval", interval_minutes=15, scheduled_time=None, next_send_at=None):
    with connect() as c:
        reminder = c.execute("SELECT reminder_datetime FROM reminders WHERE id=%s AND user_id=%s", (reminder_id, user_id)).fetchone()
        if not reminder:
            raise ValueError("Reminder not found")
        next_send_at = next_send_at or calculate_first_send_at(str(reminder["reminder_datetime"]), notification_type, scheduled_time)
        row = c.execute("""INSERT INTO notifications (user_id, reminder_id, notification_type, interval_minutes, scheduled_time, next_send_at)
            VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""", (user_id, reminder_id, notification_type, interval_minutes or 15, scheduled_time, next_send_at)).fetchone()
        return row["id"]


def get_notifications_by_reminder(user_id, reminder_id):
    with connect() as c:
        if not c.execute("SELECT 1 FROM reminders WHERE id=%s AND user_id=%s", (reminder_id, user_id)).fetchone():
            return None
        return _rows(c.execute("SELECT * FROM notifications WHERE reminder_id=%s AND user_id=%s ORDER BY id", (reminder_id, user_id)))


def toggle_notification(user_id, notification_id, is_active):
    with connect() as c:
        return c.execute("UPDATE notifications SET is_active=%s WHERE id=%s AND user_id=%s", (bool(is_active), notification_id, user_id)).rowcount


def delete_notification(user_id, notification_id):
    with connect() as c:
        return c.execute("DELETE FROM notifications WHERE id=%s AND user_id=%s", (notification_id, user_id)).rowcount


def dispatch_due_notifications():
    # Supabase Edge Function + Cron handles production delivery.
    return None


def consume_notification_events(user_id):
    with connect() as c:
        return _rows(c.execute("DELETE FROM notification_events WHERE user_id=%s RETURNING *", (user_id,)))


def schedule_next_notification(notification_id):
    with connect() as c:
        row = c.execute("SELECT interval_minutes FROM notifications WHERE id=%s AND is_active", (notification_id,)).fetchone()
        if not row:
            return False
        c.execute("UPDATE notifications SET next_send_at=%s WHERE id=%s", (datetime.now() + timedelta(minutes=max(row["interval_minutes"], 1)), notification_id))
        return True


def save_push_subscription(user_id, subscription):
    with connect() as c:
        row = c.execute("""INSERT INTO push_subscriptions (user_id, endpoint, subscription_json) VALUES (%s, %s, %s::jsonb)
            ON CONFLICT(endpoint) DO UPDATE SET subscription_json=EXCLUDED.subscription_json
            WHERE push_subscriptions.user_id=EXCLUDED.user_id RETURNING endpoint""",
            (user_id, subscription["endpoint"], json.dumps(subscription))).fetchone()
        if not row:
            raise ValueError("Push endpoint belongs to another account; remove the previous subscription first")


def delete_push_subscription(user_id, endpoint):
    with connect() as c:
        return c.execute("DELETE FROM push_subscriptions WHERE endpoint=%s AND user_id=%s", (endpoint, user_id)).rowcount
