-- =============================================================================
-- Agent 1 intake interview: the conversation (pilot track step 5)
--
-- Each message the assistant sends and each reply the client types.
-- The answers themselves become rows in verdikt.facts (with the client's exact
-- words); this table keeps the full conversation so the firm can read it.
--
-- Rules:
--   * Only the backend writes here, after it has checked who the client is.
--     Clients and staff can read, never add, change or delete.
--   * A client sees only their own conversation. Staff see their firm's.
--   * Nothing is edited or deleted: the conversation is a record.
-- =============================================================================

create table verdikt.intake_messages (
  id            uuid primary key default gen_random_uuid(),
  case_id       uuid not null,
  firm_id       uuid not null,
  person_id     uuid not null,                       -- the client in this conversation
  sender        text not null check (sender in ('assistant', 'client')),
  question_id   text not null,                       -- verdikt/intake/questions.py, or 'welcome' / 'done'
  body          text not null check (length(body) between 1 and 4000),
  -- assistant: what this message is; client: what the reader made of the reply
  outcome       text check (outcome in ('asked', 'recorded', 'followup', 'explain', 'redirect',
                                        'failed', 'unclear', 'complete')),
  agent_run_id  uuid references verdikt.agent_runs(id) on delete set null,
  created_at    timestamptz not null default clock_timestamp(),
  foreign key (case_id, firm_id) references verdikt.cases(id, firm_id) on delete cascade,
  foreign key (person_id, case_id) references verdikt.case_people(id, case_id) on delete cascade
);
create index on verdikt.intake_messages (case_id, created_at);

alter table verdikt.intake_messages enable row level security;

create policy intake_staff_read on verdikt.intake_messages for select to authenticated
  using (firm_id in (select verdikt.my_firm_ids()));
create policy intake_client_read on verdikt.intake_messages for select to authenticated
  using (person_id in (select verdikt.my_person_ids()));

grant select on verdikt.intake_messages to authenticated;
grant all on verdikt.intake_messages to service_role;

create trigger append_only before update or delete on verdikt.intake_messages
  for each row execute function verdikt.forbid_change();
