-- Supabase Auth ownership for all user data. Existing rows without an owner stay
-- inaccessible to signed-in users until explicitly assigned or removed.
alter table public.notes
  add column if not exists user_id uuid references auth.users(id) on delete cascade;
alter table public.reminders
  add column if not exists user_id uuid references auth.users(id) on delete cascade;
alter table public.notifications
  add column if not exists user_id uuid references auth.users(id) on delete cascade;
alter table public.notification_events
  add column if not exists user_id uuid references auth.users(id) on delete cascade;
alter table public.push_subscriptions
  add column if not exists user_id uuid references auth.users(id) on delete cascade;

create unique index if not exists reminders_id_user_id_uidx on public.reminders (id, user_id);
create unique index if not exists notifications_id_user_id_uidx on public.notifications (id, user_id);

alter table public.notifications
  drop constraint if exists notifications_reminder_user_id_fkey;
alter table public.notifications
  add constraint notifications_reminder_user_id_fkey
  foreign key (reminder_id, user_id)
  references public.reminders (id, user_id) on delete cascade;

alter table public.notification_events
  drop constraint if exists notification_events_notification_user_id_fkey;
alter table public.notification_events
  add constraint notification_events_notification_user_id_fkey
  foreign key (notification_id, user_id)
  references public.notifications (id, user_id) on delete cascade;
alter table public.notification_events
  drop constraint if exists notification_events_reminder_user_id_fkey;
alter table public.notification_events
  add constraint notification_events_reminder_user_id_fkey
  foreign key (reminder_id, user_id)
  references public.reminders (id, user_id) on delete cascade;

create index if not exists notes_user_id_idx on public.notes (user_id);
create index if not exists reminders_user_id_idx on public.reminders (user_id);
create index if not exists notifications_user_id_idx on public.notifications (user_id);
create index if not exists notification_events_user_id_idx on public.notification_events (user_id);
create index if not exists push_subscriptions_user_id_idx on public.push_subscriptions (user_id);

alter table public.notes enable row level security;
alter table public.reminders enable row level security;
alter table public.notifications enable row level security;
alter table public.notification_events enable row level security;
alter table public.push_subscriptions enable row level security;

revoke all on public.notes, public.reminders, public.notifications,
  public.notification_events, public.push_subscriptions from anon;
revoke all on public.notes, public.reminders, public.notifications,
  public.notification_events, public.push_subscriptions from authenticated;
grant select, insert, update, delete on public.notes, public.reminders,
  public.notifications, public.notification_events, public.push_subscriptions to authenticated;
grant usage, select on all sequences in schema public to authenticated;

drop policy if exists notes_owner_access on public.notes;
create policy notes_owner_access on public.notes for all to authenticated
  using (user_id = (select auth.uid()))
  with check (user_id = (select auth.uid()));
drop policy if exists reminders_owner_access on public.reminders;
create policy reminders_owner_access on public.reminders for all to authenticated
  using (user_id = (select auth.uid()))
  with check (user_id = (select auth.uid()));
drop policy if exists notifications_owner_access on public.notifications;
create policy notifications_owner_access on public.notifications for all to authenticated
  using (user_id = (select auth.uid()))
  with check (user_id = (select auth.uid()));
drop policy if exists notification_events_owner_access on public.notification_events;
create policy notification_events_owner_access on public.notification_events for all to authenticated
  using (user_id = (select auth.uid()))
  with check (user_id = (select auth.uid()));
drop policy if exists push_subscriptions_owner_access on public.push_subscriptions;
create policy push_subscriptions_owner_access on public.push_subscriptions for all to authenticated
  using (user_id = (select auth.uid()))
  with check (user_id = (select auth.uid()));

drop function if exists public.claim_due_notifications();
create function public.claim_due_notifications()
returns table (notification_id bigint, reminder_id bigint, user_id uuid, title text, description text)
language sql
security definer
set search_path = public
as $$
  with due as (
    select n.id, n.reminder_id, n.user_id, n.notification_type, n.interval_minutes, n.scheduled_time
    from public.notifications n
    join public.reminders r on r.id = n.reminder_id and r.user_id = n.user_id
    where n.is_active and r.status = 'pending' and n.next_send_at <= now()
    order by n.next_send_at
    for update of n skip locked
  ), advanced as (
    update public.notifications n
    set next_send_at = case
      when due.notification_type = 'specific_time' then
        ((now() at time zone 'Europe/Lisbon')::date + 1 + due.scheduled_time) at time zone 'Europe/Lisbon'
      else now() + make_interval(mins => greatest(due.interval_minutes, 1))
    end
    from due
    where n.id = due.id and n.user_id = due.user_id
    returning n.id, n.reminder_id, n.user_id
  )
  select a.id, a.reminder_id, a.user_id, r.title, r.description
  from advanced a
  join public.reminders r on r.id = a.reminder_id and r.user_id = a.user_id;
$$;

revoke all on function public.claim_due_notifications() from public, anon, authenticated;
grant execute on function public.claim_due_notifications() to service_role;
