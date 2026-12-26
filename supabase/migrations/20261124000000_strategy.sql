-- =============================================================================
-- Agent 2 strategy (pilot track step: strategy, gate 1)
--
-- rule_reviews: a person in the firm (admin or attorney) reviewed a rule from
--   the rulebook at an exact fingerprint (its wording, quotes, source text and
--   code). A changed rule has a new fingerprint and needs a new review.
-- strategies: each strategy run, frozen: facts used, rule results, passages
--   used, AI summary and what was not checked. Written only by the backend.
-- gate_decisions.strategy_id: which strategy run the lawyer confirmed.
--
-- Rules:
--   * Both tables are append-only: nothing is edited or deleted.
--   * Clients never see either table.
-- =============================================================================

create table verdikt.rule_reviews (
  id           uuid primary key default gen_random_uuid(),
  firm_id      uuid not null references verdikt.firms(id) on delete cascade,
  rule_id      text not null check (length(rule_id) between 1 and 100),
  fingerprint  text not null check (fingerprint ~ '^[0-9a-f]{64}$'),
  decision     text not null check (decision in ('approved', 'needs_change')),
  note         text check (length(note) <= 2000),
  reviewed_by  uuid not null references auth.users(id) on delete restrict,
  reviewed_at  timestamptz not null default clock_timestamp(),
  check (decision <> 'needs_change' or note is not null)   -- say what is wrong
);
create index on verdikt.rule_reviews (firm_id, rule_id, reviewed_at desc);

create table verdikt.strategies (
  id            uuid primary key default gen_random_uuid(),
  case_id       uuid not null,
  firm_id       uuid not null,
  agent_run_id  uuid references verdikt.agent_runs(id) on delete set null,
  path          text not null check (path in ('f2a_consular', 'not_eligible', 'need_more_info')),
  facts_hash    text not null check (facts_hash ~ '^[0-9a-f]{64}$'),
  snapshot      jsonb not null,
  requested_by  uuid references auth.users(id) on delete set null,
  created_at    timestamptz not null default clock_timestamp(),
  foreign key (case_id, firm_id) references verdikt.cases(id, firm_id) on delete cascade,
  unique (id, case_id)
);
create index on verdikt.strategies (case_id, created_at desc);

alter table verdikt.gate_decisions add column strategy_id uuid;
alter table verdikt.gate_decisions add foreign key (strategy_id, case_id)
  references verdikt.strategies(id, case_id);   -- a confirmed strategy cannot be deleted
alter table verdikt.gate_decisions add constraint strategy_gate_names_run
  check (gate <> 'strategy' or decision <> 'approved' or strategy_id is not null);

alter table verdikt.rule_reviews enable row level security;
alter table verdikt.strategies   enable row level security;

create policy rule_reviews_staff_read on verdikt.rule_reviews for select to authenticated
  using (firm_id in (select verdikt.my_firm_ids()));
create policy rule_reviews_lawyer_add on verdikt.rule_reviews for insert to authenticated
  with check (reviewed_by = auth.uid() and verdikt.my_role(firm_id) in ('admin', 'attorney'));

create policy strategies_staff_read on verdikt.strategies for select to authenticated
  using (firm_id in (select verdikt.my_firm_ids()));

grant select, insert on verdikt.rule_reviews to authenticated;
grant select on verdikt.strategies to authenticated;
grant all on verdikt.rule_reviews, verdikt.strategies to service_role;

create trigger append_only before update or delete on verdikt.rule_reviews
  for each row execute function verdikt.forbid_change();
create trigger append_only before update or delete on verdikt.strategies
  for each row execute function verdikt.forbid_change();
create trigger audit after insert on verdikt.rule_reviews
  for each row execute function verdikt.write_audit();
