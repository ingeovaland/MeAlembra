"""SQLite persistence for MeAlembra."""

from datetime import datetime, timedelta
from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3

DATABASE_PATH = Path(os.getenv("MEALEMBRA_DB_PATH", Path(__file__).resolve().parent / "assistant.db"))


@contextmanager
def connect():
    connection = sqlite3.connect(DATABASE_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init_db():
    with connect() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                reminder_datetime TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                recurrence_type TEXT NOT NULL DEFAULT 'none',
                recurrence_interval INTEGER NOT NULL DEFAULT 1,
                recurrence_end TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reminder_id INTEGER NOT NULL,
                notification_type TEXT NOT NULL DEFAULT 'interval',
                interval_minutes INTEGER NOT NULL DEFAULT 15,
                scheduled_time TEXT,
                next_send_at TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                FOREIGN KEY (reminder_id) REFERENCES reminders(id) ON DELETE CASCADE
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS notification_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                notification_id INTEGER NOT NULL,
                reminder_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (notification_id) REFERENCES notifications(id) ON DELETE CASCADE,
                FOREIGN KEY (reminder_id) REFERENCES reminders(id) ON DELETE CASCADE
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS push_subscriptions (
                endpoint TEXT PRIMARY KEY,
                subscription_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Upgrade databases created by earlier project versions without losing data.
        columns = {row[1] for row in connection.execute("PRAGMA table_info(notifications)")}
        additions = {
            "notification_type": "TEXT NOT NULL DEFAULT 'interval'",
            "interval_minutes": "INTEGER NOT NULL DEFAULT 15",
            "scheduled_time": "TEXT",
            "next_send_at": "TEXT",
            "is_active": "INTEGER NOT NULL DEFAULT 1",
        }
        for name, declaration in additions.items():
            if name not in columns:
                connection.execute(f"ALTER TABLE notifications ADD COLUMN {name} {declaration}")
        if "minutes_before" in columns:
            connection.execute("UPDATE notifications SET interval_minutes = CASE WHEN minutes_before > 0 THEN minutes_before ELSE 15 END")
        connection.execute("""
            UPDATE notifications
            SET next_send_at = COALESCE(
                next_send_at,
                (SELECT reminder_datetime FROM reminders WHERE reminders.id = notifications.reminder_id),
                CURRENT_TIMESTAMP
            )
        """)


def _dicts(rows):
    return [dict(row) for row in rows]


def get_all_notes(user_id):
    with connect() as connection:
        return _dicts(connection.execute("SELECT * FROM notes ORDER BY id DESC").fetchall())


def create_note(user_id, title, content):
    with connect() as connection:
        cursor = connection.execute("INSERT INTO notes (title, content) VALUES (?, ?)", (title, content))
        return {"id": cursor.lastrowid, "title": title, "content": content}


def update_note(user_id, note_id, title, content):
    with connect() as connection:
        return connection.execute("UPDATE notes SET title = ?, content = ? WHERE id = ?", (title, content, note_id)).rowcount


def delete_note(user_id, note_id):
    with connect() as connection:
        return connection.execute("DELETE FROM notes WHERE id = ?", (note_id,)).rowcount


def create_reminder(user_id, title, description, reminder_datetime, recurrence_type="none", recurrence_interval=1, recurrence_end=None):
    with connect() as connection:
        cursor = connection.execute("""
            INSERT INTO reminders (title, description, reminder_datetime, recurrence_type, recurrence_interval, recurrence_end)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (title, description, reminder_datetime, recurrence_type, recurrence_interval, recurrence_end))
        return cursor.lastrowid


def get_all_reminders(user_id):
    with connect() as connection:
        return _dicts(connection.execute("SELECT * FROM reminders ORDER BY reminder_datetime ASC").fetchall())


def get_reminder_by_id(user_id, reminder_id):
    with connect() as connection:
        row = connection.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        return dict(row) if row else None


def update_reminder(user_id, reminder_id, title, description, reminder_datetime, recurrence_type, recurrence_interval, recurrence_end):
    with connect() as connection:
        rows_updated = connection.execute("""
            UPDATE reminders SET title = ?, description = ?, reminder_datetime = ?,
                recurrence_type = ?, recurrence_interval = ?, recurrence_end = ?
            WHERE id = ?
        """, (title, description, reminder_datetime, recurrence_type, recurrence_interval, recurrence_end, reminder_id)).rowcount
        if rows_updated:
            notifications = connection.execute("SELECT id, notification_type, scheduled_time FROM notifications WHERE reminder_id = ? AND is_active = 1", (reminder_id,)).fetchall()
            for notification in notifications:
                next_send = calculate_first_send_at(reminder_datetime, notification["notification_type"], notification["scheduled_time"])
                connection.execute("UPDATE notifications SET next_send_at = ? WHERE id = ?", (next_send, notification["id"]))
        return rows_updated


def reschedule_reminder(user_id, reminder_id, new_datetime):
    with connect() as connection:
        cursor = connection.execute("UPDATE reminders SET reminder_datetime = ?, status = 'pending' WHERE id = ?", (new_datetime, reminder_id))
        if cursor.rowcount:
            connection.execute("UPDATE notifications SET is_active = 1, next_send_at = ? WHERE reminder_id = ?", (new_datetime, reminder_id))
        return cursor.rowcount


def complete_reminder(user_id, reminder_id):
    with connect() as connection:
        reminder = connection.execute("SELECT * FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
        if reminder is None:
            return 0

        next_date = datetime.fromisoformat(reminder["reminder_datetime"])
        if reminder["recurrence_type"] == "daily":
            next_date += timedelta(days=reminder["recurrence_interval"])
        elif reminder["recurrence_type"] == "weekly":
            next_date += timedelta(weeks=reminder["recurrence_interval"])
        else:
            next_date = None

        end = datetime.fromisoformat(reminder["recurrence_end"]) if reminder["recurrence_end"] else None
        if next_date is not None and (end is None or next_date <= end):
            next_iso = next_date.isoformat()
            connection.execute("UPDATE reminders SET reminder_datetime = ?, status = 'pending' WHERE id = ?", (next_iso, reminder_id))
            notifications = connection.execute("SELECT id, notification_type, scheduled_time FROM notifications WHERE reminder_id = ?", (reminder_id,)).fetchall()
            for notification in notifications:
                first_send = calculate_first_send_at(next_iso, notification["notification_type"], notification["scheduled_time"])
                connection.execute("UPDATE notifications SET is_active = 1, next_send_at = ? WHERE id = ?", (first_send, notification["id"]))
        else:
            connection.execute("UPDATE reminders SET status = 'completed' WHERE id = ?", (reminder_id,))
            connection.execute("UPDATE notifications SET is_active = 0 WHERE reminder_id = ?", (reminder_id,))
        return 1


def delete_reminder(user_id, reminder_id):
    with connect() as connection:
        return connection.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,)).rowcount


def calculate_first_send_at(reminder_datetime, notification_type, scheduled_time=None):
    reminder_date = datetime.fromisoformat(reminder_datetime)
    if notification_type == "specific_time":
        notification_time = datetime.strptime(scheduled_time, "%H:%M").time()
        first = datetime.combine(reminder_date.date(), notification_time)
        if first < reminder_date:
            first += timedelta(days=1)
        return first.isoformat()
    return reminder_date.isoformat()


def create_notification(user_id, reminder_id, notification_type="interval", interval_minutes=15, scheduled_time=None, next_send_at=None):
    reminder = get_reminder_by_id(user_id, reminder_id)
    if reminder is None:
        raise ValueError("Reminder not found")
    next_send_at = next_send_at or calculate_first_send_at(reminder["reminder_datetime"], notification_type, scheduled_time)
    with connect() as connection:
        cursor = connection.execute("""
            INSERT INTO notifications (reminder_id, notification_type, interval_minutes, scheduled_time, next_send_at)
            VALUES (?, ?, ?, ?, ?)
        """, (reminder_id, notification_type, interval_minutes or 15, scheduled_time, next_send_at))
        return cursor.lastrowid


def get_notifications_by_reminder(user_id, reminder_id):
    with connect() as connection:
        if not connection.execute("SELECT 1 FROM reminders WHERE id = ?", (reminder_id,)).fetchone():
            return None
        return _dicts(connection.execute("SELECT * FROM notifications WHERE reminder_id = ? ORDER BY id", (reminder_id,)).fetchall())


def toggle_notification(user_id, notification_id, is_active):
    with connect() as connection:
        return connection.execute("UPDATE notifications SET is_active = ? WHERE id = ?", (is_active, notification_id)).rowcount


def delete_notification(user_id, notification_id):
    with connect() as connection:
        return connection.execute("DELETE FROM notifications WHERE id = ?", (notification_id,)).rowcount


def get_due_notifications():
    now = datetime.now().isoformat(timespec="seconds")
    with connect() as connection:
        return _dicts(connection.execute("""
            SELECT n.id AS notification_id, n.reminder_id, n.interval_minutes, n.next_send_at,
                   r.title, r.description
            FROM notifications n JOIN reminders r ON r.id = n.reminder_id
            WHERE n.is_active = 1 AND r.status = 'pending' AND n.next_send_at <= ?
            ORDER BY n.next_send_at
        """, (now,)).fetchall())


def dispatch_due_notifications():
    """Queue due reminders once and advance their next delivery time."""
    due = get_due_notifications()
    for item in due:
        with connect() as connection:
            still_due = connection.execute("""
                SELECT n.notification_type, n.interval_minutes, n.scheduled_time
                FROM notifications n JOIN reminders r ON r.id = n.reminder_id
                WHERE n.id = ? AND n.is_active = 1 AND r.status = 'pending' AND n.next_send_at <= ?
            """, (item["notification_id"], datetime.now().isoformat(timespec="seconds"))).fetchone()
            if still_due is None:
                continue
            connection.execute("""
                INSERT INTO notification_events (notification_id, reminder_id, title, description)
                VALUES (?, ?, ?, ?)
            """, (item["notification_id"], item["reminder_id"], item["title"], item["description"]))
            if still_due["notification_type"] == "specific_time":
                next_send = datetime.combine(datetime.now().date() + timedelta(days=1), datetime.strptime(still_due["scheduled_time"], "%H:%M").time())
            else:
                next_send = datetime.now() + timedelta(minutes=max(still_due["interval_minutes"], 1))
            connection.execute("UPDATE notifications SET next_send_at = ? WHERE id = ?", (next_send.isoformat(timespec="seconds"), item["notification_id"]))


def consume_notification_events(user_id):
    with connect() as connection:
        events = _dicts(connection.execute("SELECT * FROM notification_events ORDER BY id").fetchall())
        if events:
            connection.executemany("DELETE FROM notification_events WHERE id = ?", [(event["id"],) for event in events])
        return events


def schedule_next_notification(notification_id):
    with connect() as connection:
        row = connection.execute("SELECT interval_minutes FROM notifications WHERE id = ? AND is_active = 1", (notification_id,)).fetchone()
        if row is None:
            return False
        next_send = datetime.now() + timedelta(minutes=max(row["interval_minutes"], 1))
        connection.execute("UPDATE notifications SET next_send_at = ? WHERE id = ?", (next_send.isoformat(timespec="seconds"), notification_id))
        return True


def save_push_subscription(user_id, subscription):
    import json
    with connect() as connection:
        connection.execute("""INSERT INTO push_subscriptions (endpoint, subscription_json) VALUES (?, ?)
            ON CONFLICT(endpoint) DO UPDATE SET subscription_json=excluded.subscription_json""",
            (subscription["endpoint"], json.dumps(subscription)))


def delete_push_subscription(user_id, endpoint):
    with connect() as connection:
        return connection.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,)).rowcount
