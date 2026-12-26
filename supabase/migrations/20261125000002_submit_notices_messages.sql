-- =============================================================================
-- 1. The client submits documents. The firm sees a document only after that.
-- =============================================================================
alter table verdikt.documents add column submitted_at timestamptz;
-- Documents uploaded before this change were already visible to the firm.
update verdikt.documents set submitted_at = uploaded_at;

drop policy documents_staff on verdikt.documents;
create policy documents_staff on verdikt.documents for all to authenticated
  using (firm_id in (select verdikt.my_firm_ids()) and submitted_at is not null)
  with check (firm_id in (select verdikt.my_firm_ids()));

-- The client may submit (set the date once) and remove a document they have not submitted yet.
create policy documents_client_submit on verdikt.documents for update to authenticated
  using (person_id in (select verdikt.my_person_ids()) and submitted_at is null)
  with check (person_id in (select verdikt.my_person_ids()));
create policy documents_client_remove on verdikt.documents for delete to authenticated
  using (person_id in (select verdikt.my_person_ids()) and submitted_at is null);
grant update (submitted_at) on verdikt.documents to authenticated;
grant delete on verdikt.documents to authenticated;

-- =============================================================================
-- 2. Notices: what happened, for whom, and whether it was emailed and read.
--    They drive the emails and the notices on the dashboards.
-- =============================================================================
create table verdikt.notifications (
  id          uuid primary key default gen_random_uuid(),
  case_id     uuid not null,
  firm_id     uuid not null,
  person_id   uuid not null,                 -- the client it is about
  audience    text not null check (audience in ('client', 'firm')),
  kind        text not null check (kind in ('list_sent', 'documents_submitted', 'all_accepted', 'new_message')),
  created_at  timestamptz not null default now(),
  emailed_at  timestamptz,                   -- null: no email (not needed, or it failed)
  read_at     timestamptz,
  foreign key (case_id, firm_id) references verdikt.cases(id, firm_id) on delete cascade,
  foreign key (person_id, case_id) references verdikt.case_people(id, case_id) on delete cascade
);
create index on verdikt.notifications (person_id, audience, read_at);
create index on verdikt.notifications (case_id);
alter table verdikt.notifications enable row level security;
create policy notices_staff on verdikt.notifications for select to authenticated
  using (firm_id in (select verdikt.my_firm_ids()) and audience = 'firm');
create policy notices_staff_read on verdikt.notifications for update to authenticated
  using (firm_id in (select verdikt.my_firm_ids()) and audience = 'firm');
create policy notices_client on verdikt.notifications for select to authenticated
  using (person_id in (select verdikt.my_person_ids()) and audience = 'client');
create policy notices_client_read on verdikt.notifications for update to authenticated
  using (person_id in (select verdikt.my_person_ids()) and audience = 'client');
grant select on verdikt.notifications to authenticated;
grant update (read_at) on verdikt.notifications to authenticated;   -- written by the backend service

-- =============================================================================
-- 3. Messages: one conversation per client with the firm. Never edited or deleted.
-- =============================================================================
create table verdikt.messages (
  id              uuid primary key default gen_random_uuid(),
  case_id         uuid not null,
  firm_id         uuid not null,
  person_id       uuid not null,             -- the client this conversation is with
  sender          text not null check (sender in ('client', 'firm')),
  sender_user_id  uuid not null references auth.users(id),
  body            text not null check (length(btrim(body)) between 1 and 4000),
  created_at      timestamptz not null default now(),
  read_at         timestamptz,               -- when the other side opened it
  foreign key (case_id, firm_id) references verdikt.cases(id, firm_id) on delete cascade,
  foreign key (person_id, case_id) references verdikt.case_people(id, case_id) on delete cascade
);
create index on verdikt.messages (person_id, created_at);
alter table verdikt.messages enable row level security;
create policy messages_staff on verdikt.messages for select to authenticated
  using (firm_id in (select verdikt.my_firm_ids()));
create policy messages_staff_send on verdikt.messages for insert to authenticated
  with check (firm_id in (select verdikt.my_firm_ids()) and sender = 'firm' and sender_user_id = auth.uid());
create policy messages_staff_read on verdikt.messages for update to authenticated
  using (firm_id in (select verdikt.my_firm_ids()) and sender = 'client');
create policy messages_client on verdikt.messages for select to authenticated
  using (person_id in (select verdikt.my_person_ids()));
create policy messages_client_send on verdikt.messages for insert to authenticated
  with check (person_id in (select verdikt.my_person_ids()) and sender = 'client' and sender_user_id = auth.uid());
create policy messages_client_read on verdikt.messages for update to authenticated
  using (person_id in (select verdikt.my_person_ids()) and sender = 'firm');
grant select, insert on verdikt.messages to authenticated;
grant update (read_at) on verdikt.messages to authenticated;

create trigger audit after insert or update or delete on verdikt.messages for each row execute function verdikt.write_audit();

-- New messages reach the other side at once (Supabase Realtime, which applies the rules above).
alter publication supabase_realtime add table verdikt.messages;
