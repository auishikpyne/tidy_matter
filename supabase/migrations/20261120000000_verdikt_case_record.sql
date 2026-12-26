-- =============================================================================
-- Verdikt case record (pilot track step 3)
--
-- Design rules (ROADMAP section 4):
--   * One case record is the single source of truth.
--   * Every fact keeps its value, its source, and who verified it.
--   * Each firm sees only its own data; clients see only their own items.
--   * Nothing is overwritten silently: facts are corrected by adding a new
--     fact, gate decisions and the audit log are append-only.
--
-- Everything lives in the "verdikt" schema. It is NOT exposed through the
-- Supabase REST API, so the browser cannot query it with the public key.
-- Only the backend connects, and it runs user requests as that user so the
-- row-level security rules below still apply.
--
-- The older public.* tables are left untouched.
-- =============================================================================

create schema if not exists verdikt;
revoke all on schema verdikt from public, anon;
grant usage on schema verdikt to authenticated, service_role;

-- -----------------------------------------------------------------------------
-- Types
-- -----------------------------------------------------------------------------
create type verdikt.member_role      as enum ('admin', 'attorney', 'paralegal');
create type verdikt.invite_kind      as enum ('staff', 'client');
create type verdikt.case_step        as enum (
  'intake', 'strategy_review', 'document_list_review', 'document_collection',
  'document_review', 'form_prep', 'red_team', 'final_review', 'filed', 'closed'
);
create type verdikt.person_role      as enum ('petitioner', 'beneficiary');
create type verdikt.checklist_status as enum ('requested', 'uploaded', 'accepted', 'rejected', 'waived');
create type verdikt.review_status    as enum ('pending', 'verified', 'flagged', 'needs_review', 'rejected');
create type verdikt.fact_source      as enum ('client_answer', 'document', 'attorney', 'system');
create type verdikt.fact_status      as enum ('proposed', 'verified', 'rejected', 'superseded');
create type verdikt.gate             as enum ('strategy', 'document_list', 'final_filing');
create type verdikt.gate_decision    as enum ('approved', 'returned');
create type verdikt.run_status       as enum ('queued', 'running', 'succeeded', 'failed');

-- -----------------------------------------------------------------------------
-- Firms and staff
-- -----------------------------------------------------------------------------
create table verdikt.firms (
  id                uuid primary key default gen_random_uuid(),
  name              text not null check (length(trim(name)) > 0),
  -- Firm setting: invite one client (beneficiary only) or both spouses per case
  clients_per_case  smallint not null default 2 check (clients_per_case in (1, 2)),
  created_at        timestamptz not null default now()
);

create table verdikt.firm_members (
  firm_id     uuid not null references verdikt.firms(id) on delete cascade,
  user_id     uuid not null references auth.users(id) on delete cascade,
  role        verdikt.member_role not null,
  full_name   text not null,
  active      boolean not null default true,
  created_at  timestamptz not null default now(),
  primary key (firm_id, user_id)
);
create index on verdikt.firm_members (user_id);

-- -----------------------------------------------------------------------------
-- Cases and the people on them
-- -----------------------------------------------------------------------------
create table verdikt.cases (
  id            uuid primary key default gen_random_uuid(),
  firm_id       uuid not null references verdikt.firms(id) on delete cascade,
  case_type     text not null default 'F2A_CONSULAR' check (case_type in ('F2A_CONSULAR')),
  title         text not null,
  current_step  verdikt.case_step not null default 'intake',
  attorney_id   uuid references auth.users(id) on delete set null,
  paralegal_id  uuid references auth.users(id) on delete set null,
  created_by    uuid references auth.users(id) on delete set null,
  created_at    timestamptz not null default now(),
  -- Lets child tables prove they belong to the same firm as their case
  unique (id, firm_id)
);
create index on verdikt.cases (firm_id);

create table verdikt.case_people (
  id              uuid primary key default gen_random_uuid(),
  case_id         uuid not null,
  firm_id         uuid not null,
  role            verdikt.person_role not null,
  full_name       text not null,
  email           text,
  -- Set when the person accepts their portal invite
  portal_user_id  uuid references auth.users(id) on delete set null,
  created_at      timestamptz not null default now(),
  foreign key (case_id, firm_id) references verdikt.cases(id, firm_id) on delete cascade,
  unique (case_id, role),
  unique (id, case_id)
);
create index on verdikt.case_people (portal_user_id);

-- -----------------------------------------------------------------------------
-- Invitations (staff and clients). Only a hash of the token is stored.
-- -----------------------------------------------------------------------------
create table verdikt.invitations (
  id              uuid primary key default gen_random_uuid(),
  firm_id         uuid not null references verdikt.firms(id) on delete cascade,
  kind            verdikt.invite_kind not null,
  email           text not null check (position('@' in email) > 1),
  staff_role      verdikt.member_role,
  case_person_id  uuid references verdikt.case_people(id) on delete cascade,
  token_hash      text not null unique,
  expires_at      timestamptz not null,
  accepted_at     timestamptz,
  accepted_by     uuid references auth.users(id) on delete set null,
  created_by      uuid references auth.users(id) on delete set null,
  created_at      timestamptz not null default now(),
  check (
    (kind = 'staff'  and staff_role is not null and case_person_id is null) or
    (kind = 'client' and staff_role is null     and case_person_id is not null)
  ),
  check (expires_at > created_at)
);

-- -----------------------------------------------------------------------------
-- Document checklist and uploaded documents
-- -----------------------------------------------------------------------------
create table verdikt.checklist_items (
  id           uuid primary key default gen_random_uuid(),
  case_id      uuid not null,
  firm_id      uuid not null,
  person_id    uuid not null,
  name         text not null,
  instructions text,
  required     boolean not null default true,
  status       verdikt.checklist_status not null default 'requested',
  created_at   timestamptz not null default now(),
  foreign key (case_id, firm_id) references verdikt.cases(id, firm_id) on delete cascade,
  foreign key (person_id, case_id) references verdikt.case_people(id, case_id) on delete cascade
);
create index on verdikt.checklist_items (case_id);

create table verdikt.documents (
  id                 uuid primary key default gen_random_uuid(),
  case_id            uuid not null,
  firm_id            uuid not null,
  person_id          uuid not null,
  checklist_item_id  uuid references verdikt.checklist_items(id) on delete set null,
  storage_path       text not null unique,      -- private bucket "case-documents"
  original_filename  text not null,
  mime_type          text not null,
  size_bytes         bigint not null check (size_bytes > 0),
  sha256             text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  review_status      verdikt.review_status not null default 'pending',
  review_note        text,
  reviewed_by        uuid references auth.users(id) on delete set null,
  reviewed_at        timestamptz,
  uploaded_by        uuid references auth.users(id) on delete set null,
  uploaded_at        timestamptz not null default now(),
  foreign key (case_id, firm_id) references verdikt.cases(id, firm_id) on delete cascade,
  foreign key (person_id, case_id) references verdikt.case_people(id, case_id) on delete cascade,
  -- A person verified or rejected it: we must know who and when
  check (review_status not in ('verified', 'rejected') or (reviewed_by is not null and reviewed_at is not null))
);
create index on verdikt.documents (case_id);

-- -----------------------------------------------------------------------------
-- Agent runs: every AI step, its model, its output or its failure
-- -----------------------------------------------------------------------------
create table verdikt.agent_runs (
  id           uuid primary key default gen_random_uuid(),
  case_id      uuid not null,
  firm_id      uuid not null,
  agent        text not null,                 -- e.g. 'intake', 'doc_quality'
  model        text,                          -- provider/model actually used
  status       verdikt.run_status not null default 'queued',
  input        jsonb not null default '{}'::jsonb,
  output       jsonb,
  error        text,
  created_at   timestamptz not null default now(),
  started_at   timestamptz,
  finished_at  timestamptz,
  foreign key (case_id, firm_id) references verdikt.cases(id, firm_id) on delete cascade,
  check (status <> 'failed' or error is not null)
);
create index on verdikt.agent_runs (case_id, created_at desc);

-- -----------------------------------------------------------------------------
-- Facts: the heart of the case record. Every value has a source.
-- -----------------------------------------------------------------------------
create table verdikt.facts (
  id                   uuid primary key default gen_random_uuid(),
  case_id              uuid not null,
  firm_id              uuid not null,
  person_id            uuid,                  -- null = about the case, not one person
  field                text not null check (field ~ '^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$'),
  value                jsonb not null,
  source_type          verdikt.fact_source not null,
  source_document_id   uuid references verdikt.documents(id) on delete restrict,
  source_page          integer check (source_page > 0),
  source_quote         text,                  -- the client's exact words or the document text
  confidence           numeric(4,3) check (confidence between 0 and 1),
  status               verdikt.fact_status not null default 'proposed',
  supersedes           uuid references verdikt.facts(id) on delete restrict,
  created_by_user      uuid references auth.users(id) on delete set null,
  created_by_run       uuid references verdikt.agent_runs(id) on delete set null,
  verified_by          uuid references auth.users(id) on delete set null,
  verified_at          timestamptz,
  created_at           timestamptz not null default now(),
  foreign key (case_id, firm_id) references verdikt.cases(id, firm_id) on delete cascade,
  -- A fact from a document must say which document
  check (source_type <> 'document' or source_document_id is not null),
  -- A client's answer must keep their exact words
  check (source_type <> 'client_answer' or source_quote is not null),
  -- Someone or something created it
  check (created_by_user is not null or created_by_run is not null or source_type = 'system'),
  -- Verified means a person verified it
  check (status <> 'verified' or (verified_by is not null and verified_at is not null))
);
create index on verdikt.facts (case_id, field);

-- The current value of each field: newest fact that is not rejected or superseded.
-- security_invoker makes the view obey the caller's access rules.
create view verdikt.current_facts with (security_invoker = true) as
select distinct on (case_id, coalesce(person_id, '00000000-0000-0000-0000-000000000000'::uuid), field) *
from verdikt.facts
where status in ('proposed', 'verified')
order by case_id, coalesce(person_id, '00000000-0000-0000-0000-000000000000'::uuid), field, created_at desc;

-- -----------------------------------------------------------------------------
-- Gate decisions: proof a person approved each step. Append-only.
-- -----------------------------------------------------------------------------
create table verdikt.gate_decisions (
  id          uuid primary key default gen_random_uuid(),
  case_id     uuid not null,
  firm_id     uuid not null,
  gate        verdikt.gate not null,
  decision    verdikt.gate_decision not null,
  note        text,
  decided_by  uuid not null references auth.users(id) on delete restrict,
  decided_at  timestamptz not null default now(),
  foreign key (case_id, firm_id) references verdikt.cases(id, firm_id) on delete cascade,
  check (decision <> 'returned' or note is not null)   -- say why it was sent back
);
create index on verdikt.gate_decisions (case_id, gate, decided_at desc);

-- -----------------------------------------------------------------------------
-- Audit log: written by triggers, so no change can skip it. Append-only.
-- -----------------------------------------------------------------------------
create table verdikt.audit_log (
  id          bigint generated always as identity primary key,
  firm_id     uuid not null,
  case_id     uuid,
  actor       uuid,                            -- null = backend service / agent
  action      text not null,                   -- INSERT, UPDATE, DELETE
  table_name  text not null,
  row_id      text not null,
  before      jsonb,
  after       jsonb,
  at          timestamptz not null default now()
);
create index on verdikt.audit_log (firm_id, case_id, at desc);

-- =============================================================================
-- Helper functions for access rules.
-- security definer lets them read membership without triggering the rules
-- they are used in (this avoids the "infinite recursion" bug of the old schema).
-- =============================================================================
create function verdikt.my_firm_ids() returns setof uuid
language sql stable security definer set search_path = '' as $$
  select firm_id from verdikt.firm_members where user_id = auth.uid() and active
$$;

create function verdikt.my_role(f uuid) returns verdikt.member_role
language sql stable security definer set search_path = '' as $$
  select role from verdikt.firm_members where firm_id = f and user_id = auth.uid() and active
$$;

create function verdikt.my_person_ids() returns setof uuid
language sql stable security definer set search_path = '' as $$
  select id from verdikt.case_people where portal_user_id = auth.uid()
$$;

revoke all on function verdikt.my_firm_ids(), verdikt.my_role(uuid), verdikt.my_person_ids() from public, anon;
grant execute on function verdikt.my_firm_ids(), verdikt.my_role(uuid), verdikt.my_person_ids() to authenticated;

-- =============================================================================
-- Row-level security
-- Staff: everything in their own firm. Clients: only their own items.
-- No rule = not allowed.
-- =============================================================================
alter table verdikt.firms            enable row level security;
alter table verdikt.firm_members     enable row level security;
alter table verdikt.cases            enable row level security;
alter table verdikt.case_people      enable row level security;
alter table verdikt.invitations      enable row level security;
alter table verdikt.checklist_items  enable row level security;
alter table verdikt.documents        enable row level security;
alter table verdikt.agent_runs       enable row level security;
alter table verdikt.facts            enable row level security;
alter table verdikt.gate_decisions   enable row level security;
alter table verdikt.audit_log        enable row level security;

-- Firms
create policy firm_read on verdikt.firms for select to authenticated
  using (id in (select verdikt.my_firm_ids()));
create policy firm_update_admin on verdikt.firms for update to authenticated
  using (verdikt.my_role(id) = 'admin') with check (verdikt.my_role(id) = 'admin');

-- Staff list: colleagues can see each other; only admins change membership
create policy members_read on verdikt.firm_members for select to authenticated
  using (firm_id in (select verdikt.my_firm_ids()));
create policy members_admin_write on verdikt.firm_members for all to authenticated
  using (verdikt.my_role(firm_id) = 'admin') with check (verdikt.my_role(firm_id) = 'admin');

-- Cases
create policy cases_staff on verdikt.cases for all to authenticated
  using (firm_id in (select verdikt.my_firm_ids()))
  with check (firm_id in (select verdikt.my_firm_ids()));
create policy cases_client_read on verdikt.cases for select to authenticated
  using (id in (select case_id from verdikt.case_people where id in (select verdikt.my_person_ids())));

-- People on a case
create policy people_staff on verdikt.case_people for all to authenticated
  using (firm_id in (select verdikt.my_firm_ids()))
  with check (firm_id in (select verdikt.my_firm_ids()));
create policy people_client_self on verdikt.case_people for select to authenticated
  using (id in (select verdikt.my_person_ids()));

-- Invitations: staff invite clients; only attorneys and admins invite staff
create policy invites_staff_read on verdikt.invitations for select to authenticated
  using (firm_id in (select verdikt.my_firm_ids()));
create policy invites_create on verdikt.invitations for insert to authenticated
  with check (
    firm_id in (select verdikt.my_firm_ids())
    and (kind = 'client' or verdikt.my_role(firm_id) in ('admin', 'attorney'))
  );

-- Checklist
create policy checklist_staff on verdikt.checklist_items for all to authenticated
  using (firm_id in (select verdikt.my_firm_ids()))
  with check (firm_id in (select verdikt.my_firm_ids()));
create policy checklist_client_read on verdikt.checklist_items for select to authenticated
  using (person_id in (select verdikt.my_person_ids()));

-- Documents: clients see and add their own; staff review
create policy documents_staff on verdikt.documents for all to authenticated
  using (firm_id in (select verdikt.my_firm_ids()))
  with check (firm_id in (select verdikt.my_firm_ids()));
create policy documents_client_read on verdikt.documents for select to authenticated
  using (person_id in (select verdikt.my_person_ids()));
create policy documents_client_upload on verdikt.documents for insert to authenticated
  with check (person_id in (select verdikt.my_person_ids()) and review_status = 'pending');
-- Restrictive: whoever records a review can only record it as themselves
create policy documents_review_as_self on verdikt.documents as restrictive for update to authenticated
  with check (reviewed_by is null or reviewed_by = auth.uid());

-- Agent runs: staff read only; written by the backend service
create policy runs_staff_read on verdikt.agent_runs for select to authenticated
  using (firm_id in (select verdikt.my_firm_ids()));

-- Facts: staff read and add; clients never see raw facts or AI output
create policy facts_staff_read on verdikt.facts for select to authenticated
  using (firm_id in (select verdikt.my_firm_ids()));
create policy facts_staff_add on verdikt.facts for insert to authenticated
  with check (firm_id in (select verdikt.my_firm_ids()) and created_by_user = auth.uid());
create policy facts_staff_review on verdikt.facts for update to authenticated
  using (firm_id in (select verdikt.my_firm_ids()))
  with check (firm_id in (select verdikt.my_firm_ids()) and (verified_by is null or verified_by = auth.uid()));

-- Gates: attorneys decide strategy and final filing; paralegals may decide the document list
create policy gates_staff_read on verdikt.gate_decisions for select to authenticated
  using (firm_id in (select verdikt.my_firm_ids()));
create policy gates_decide on verdikt.gate_decisions for insert to authenticated
  with check (
    decided_by = auth.uid()
    and (
      verdikt.my_role(firm_id) in ('admin', 'attorney')
      or (gate = 'document_list' and verdikt.my_role(firm_id) = 'paralegal')
    )
  );

-- Audit log: staff read; only the triggers write
create policy audit_staff_read on verdikt.audit_log for select to authenticated
  using (firm_id in (select verdikt.my_firm_ids()));

-- =============================================================================
-- Table privileges (what each role may even attempt; RLS then filters rows)
-- =============================================================================
grant select on all tables in schema verdikt to authenticated;
grant update (name, clients_per_case) on verdikt.firms to authenticated;
grant insert, update, delete on verdikt.firm_members to authenticated;
grant insert, update on verdikt.cases to authenticated;
grant insert, update on verdikt.case_people to authenticated;
grant insert on verdikt.invitations to authenticated;
grant insert, update on verdikt.checklist_items to authenticated;
grant insert on verdikt.documents to authenticated;
grant update (review_status, review_note, reviewed_by, reviewed_at, checklist_item_id) on verdikt.documents to authenticated;
grant insert on verdikt.facts to authenticated;
-- Facts are never edited: a person may only change the review status
grant update (status, verified_by, verified_at) on verdikt.facts to authenticated;
grant insert on verdikt.gate_decisions to authenticated;
-- gate_decisions and audit_log: no update or delete for anyone but the owner role

grant all on all tables in schema verdikt to service_role;
grant usage on all sequences in schema verdikt to service_role;

-- =============================================================================
-- Audit trigger: every change to case data is logged with who made it
-- =============================================================================
create function verdikt.write_audit() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  rec jsonb := to_jsonb(coalesce(new, old));
begin
  insert into verdikt.audit_log (firm_id, case_id, actor, action, table_name, row_id, before, after)
  values (
    coalesce((rec ->> 'firm_id')::uuid, (rec ->> 'id')::uuid),
    case when tg_table_name = 'cases' then (rec ->> 'id')::uuid else (rec ->> 'case_id')::uuid end,
    auth.uid(),
    tg_op,
    tg_table_name,
    coalesce(rec ->> 'id', rec ->> 'user_id'),
    case when tg_op in ('UPDATE', 'DELETE') then to_jsonb(old) end,
    case when tg_op in ('INSERT', 'UPDATE') then to_jsonb(new) end
  );
  return coalesce(new, old);
end $$;

create trigger audit after insert or update or delete on verdikt.firm_members    for each row execute function verdikt.write_audit();
create trigger audit after insert or update or delete on verdikt.cases           for each row execute function verdikt.write_audit();
create trigger audit after insert or update or delete on verdikt.case_people     for each row execute function verdikt.write_audit();
create trigger audit after insert or update or delete on verdikt.checklist_items for each row execute function verdikt.write_audit();
create trigger audit after insert or update or delete on verdikt.documents       for each row execute function verdikt.write_audit();
create trigger audit after insert or update or delete on verdikt.facts           for each row execute function verdikt.write_audit();
create trigger audit after insert or update or delete on verdikt.gate_decisions  for each row execute function verdikt.write_audit();

-- Gate decisions and the audit log can never be changed, even by mistake in backend code
create function verdikt.forbid_change() returns trigger
language plpgsql as $$
begin
  raise exception '% rows cannot be changed or deleted', tg_table_name;
end $$;

create trigger append_only before update or delete on verdikt.gate_decisions for each row execute function verdikt.forbid_change();
create trigger append_only before update or delete on verdikt.audit_log      for each row execute function verdikt.forbid_change();

-- Facts: the value and source are fixed once written; only the review status may change
create function verdikt.facts_review_only() returns trigger
language plpgsql as $$
begin
  if (new.case_id, new.firm_id, new.person_id, new.field, new.value, new.source_type,
      new.source_document_id, new.source_page, new.source_quote, new.confidence,
      new.supersedes, new.created_by_user, new.created_by_run, new.created_at)
     is distinct from
     (old.case_id, old.firm_id, old.person_id, old.field, old.value, old.source_type,
      old.source_document_id, old.source_page, old.source_quote, old.confidence,
      old.supersedes, old.created_by_user, old.created_by_run, old.created_at) then
    raise exception 'A fact cannot be edited. Add a new fact that supersedes it.';
  end if;
  return new;
end $$;

create trigger review_only before update on verdikt.facts for each row execute function verdikt.facts_review_only();

-- =============================================================================
-- File storage: one private bucket. No browser access; the backend issues
-- short-lived signed links. Path: <firm_id>/<case_id>/<document_id>/<file>
-- =============================================================================
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'case-documents', 'case-documents', false, 26214400,
  array['application/pdf', 'image/png', 'image/jpeg', 'image/tiff', 'image/webp']
)
on conflict (id) do nothing;
