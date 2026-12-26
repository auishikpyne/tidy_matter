-- =============================================================================
-- Gate 3: final review and approval for filing (docs/gate-3-final-filing.md)
--
-- crossmatch_reviews: a lawyer looked at one detail of the cross-match (a
--   difference, an extra name part, or a reading the checker was not sure of)
--   for the exact values shown then (values_hash). New values need a new look.
-- gate_decisions.package / package_hash: the frozen package a lawyer approved
--   for filing, and its fingerprint. The approval counts only while the case's
--   package has the same fingerprint (checked by the backend).
--
-- Rules:
--   * Both are append-only: nothing is edited or deleted.
--   * Only an attorney or admin writes them. Clients never see them.
-- =============================================================================

create table verdikt.crossmatch_reviews (
  id           uuid primary key default gen_random_uuid(),
  case_id      uuid not null,
  firm_id      uuid not null,
  check_id     text not null check (check_id ~ '^[a-z0-9_]{1,100}$'),
  values_hash  text not null check (values_hash ~ '^[0-9a-f]{64}$'),
  note         text not null check (length(btrim(note)) between 1 and 2000),
  reviewed_by  uuid not null references auth.users(id) on delete restrict,
  reviewed_at  timestamptz not null default clock_timestamp(),
  foreign key (case_id, firm_id) references verdikt.cases(id, firm_id) on delete cascade
);
create index on verdikt.crossmatch_reviews (case_id, check_id, reviewed_at desc);

alter table verdikt.crossmatch_reviews enable row level security;

create policy crossmatch_reviews_staff_read on verdikt.crossmatch_reviews for select to authenticated
  using (firm_id in (select verdikt.my_firm_ids()));
create policy crossmatch_reviews_lawyer_add on verdikt.crossmatch_reviews for insert to authenticated
  with check (reviewed_by = auth.uid() and verdikt.my_role(firm_id) in ('admin', 'attorney'));

grant select, insert on verdikt.crossmatch_reviews to authenticated;
grant all on verdikt.crossmatch_reviews to service_role;

create trigger append_only before update or delete on verdikt.crossmatch_reviews
  for each row execute function verdikt.forbid_change();
create trigger audit after insert on verdikt.crossmatch_reviews
  for each row execute function verdikt.write_audit();

alter table verdikt.gate_decisions add column package jsonb;
alter table verdikt.gate_decisions add column package_hash text check (package_hash ~ '^[0-9a-f]{64}$');
alter table verdikt.gate_decisions add constraint final_filing_names_package
  check (gate <> 'final_filing' or decision <> 'approved' or (package is not null and package_hash is not null));
