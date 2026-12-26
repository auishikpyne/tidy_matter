-- Access-rule tests for the verdikt case record.
-- Run with:  supabase test db
--
-- Cast: two firms (A and B), A's attorney and paralegal, B's attorney,
-- a client on one of A's cases, and a stranger with an account but no access.
begin;
create extension if not exists pgtap with schema extensions;
select plan(52);

-- ---------------------------------------------------------------------------
-- Setup (as the database owner, which skips access rules)
-- ---------------------------------------------------------------------------
insert into auth.users (id, email) values
  ('a0000000-0000-0000-0000-00000000000a', 'attorney.a@test.local'),
  ('a0000000-0000-0000-0000-00000000000b', 'paralegal.a@test.local'),
  ('b0000000-0000-0000-0000-00000000000a', 'attorney.b@test.local'),
  ('c0000000-0000-0000-0000-00000000000c', 'client@test.local'),
  ('d0000000-0000-0000-0000-00000000000d', 'stranger@test.local');

insert into verdikt.firms (id, name) values
  ('f000000a-0000-0000-0000-000000000000', 'Firm A'),
  ('f000000b-0000-0000-0000-000000000000', 'Firm B');

insert into verdikt.firm_members (firm_id, user_id, role, full_name) values
  ('f000000a-0000-0000-0000-000000000000', 'a0000000-0000-0000-0000-00000000000a', 'attorney',  'Attorney A'),
  ('f000000a-0000-0000-0000-000000000000', 'a0000000-0000-0000-0000-00000000000b', 'paralegal', 'Paralegal A'),
  ('f000000b-0000-0000-0000-000000000000', 'b0000000-0000-0000-0000-00000000000a', 'attorney',  'Attorney B');

insert into verdikt.cases (id, firm_id, title) values
  ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'Case A1'),
  ('ca00000b-0000-0000-0000-000000000000', 'f000000b-0000-0000-0000-000000000000', 'Case B1');

insert into verdikt.case_people (id, case_id, firm_id, role, full_name, portal_user_id) values
  ('9e00000a-0000-0000-0000-0000000000be', 'ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'beneficiary', 'Test Beneficiary', 'c0000000-0000-0000-0000-00000000000c'),
  ('9e00000a-0000-0000-0000-0000000000e7', 'ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'petitioner',  'Test Petitioner',  null),
  ('9e00000b-0000-0000-0000-0000000000be', 'ca00000b-0000-0000-0000-000000000000', 'f000000b-0000-0000-0000-000000000000', 'beneficiary', 'Other Beneficiary', null);

insert into verdikt.checklist_items (case_id, firm_id, person_id, name) values
  ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', '9e00000a-0000-0000-0000-0000000000be', 'Passport'),
  ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', '9e00000a-0000-0000-0000-0000000000e7', 'Green card');

insert into verdikt.documents (id, case_id, firm_id, person_id, storage_path, original_filename, mime_type, size_bytes, sha256) values
  ('d000000a-0000-0000-0000-000000000000', 'ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000',
   '9e00000a-0000-0000-0000-0000000000be', 'f000000a/ca00000a/d000000a/passport.pdf', 'passport.pdf', 'application/pdf', 1000, repeat('a', 64));

insert into verdikt.facts (id, case_id, firm_id, person_id, field, value, source_type, source_quote, created_by_user, created_at) values
  ('fac0000a-0000-0000-0000-000000000001', 'ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000',
   '9e00000a-0000-0000-0000-0000000000be', 'beneficiary.city_of_residence', '"Chittagong"', 'client_answer', 'I live in Chittagong',
   'a0000000-0000-0000-0000-00000000000a', now() - interval '1 day'),
  ('fac0000a-0000-0000-0000-000000000002', 'ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000',
   '9e00000a-0000-0000-0000-0000000000be', 'beneficiary.city_of_residence', '"Dhaka"', 'client_answer', 'We moved to Dhaka last month',
   'a0000000-0000-0000-0000-00000000000a', now());

insert into verdikt.strategies (id, case_id, firm_id, path, facts_hash, snapshot) values
  ('5a00000a-0000-0000-0000-000000000000', 'ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000',
   'f2a_consular', repeat('e', 64), '{}');

-- ---------------------------------------------------------------------------
-- 1. Database rules themselves
-- ---------------------------------------------------------------------------
select throws_ok(
  $$ insert into verdikt.facts (case_id, firm_id, field, value, source_type, created_by_user)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'beneficiary.dob', '"1996-03-09"', 'document', 'a0000000-0000-0000-0000-00000000000a') $$,
  '23514', null, 'a fact from a document must name the document');

select throws_ok(
  $$ insert into verdikt.facts (case_id, firm_id, field, value, source_type, created_by_user)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'beneficiary.dob', '"1996-03-09"', 'client_answer', 'a0000000-0000-0000-0000-00000000000a') $$,
  '23514', null, 'a client answer must keep the client''s exact words');

select throws_ok(
  $$ insert into verdikt.checklist_items (case_id, firm_id, person_id, name)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', '9e00000b-0000-0000-0000-0000000000be', 'Mixed up') $$,
  '23503', null, 'a checklist item cannot point at a person from another case');

select throws_ok(
  $$ insert into verdikt.case_people (case_id, firm_id, role, full_name)
     values ('ca00000b-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'petitioner', 'Wrong firm') $$,
  '23503', null, 'a person cannot claim a different firm than their case');

select is(
  (select value #>> '{}' from verdikt.current_facts where field = 'beneficiary.city_of_residence'),
  'Dhaka', 'current_facts shows the newest value');

-- ---------------------------------------------------------------------------
-- 2. Attorney at firm A
-- ---------------------------------------------------------------------------
select set_config('request.jwt.claims', '{"sub":"a0000000-0000-0000-0000-00000000000a","role":"authenticated"}', true);
set local role authenticated;

select is((select count(*) from verdikt.cases)::int, 1, 'attorney A sees only firm A''s case');
select is((select title from verdikt.cases), 'Case A1', 'and it is Case A1');
select is((select count(*) from verdikt.facts)::int, 2, 'attorney A sees firm A''s facts');

select throws_ok(
  $$ insert into verdikt.cases (firm_id, title) values ('f000000b-0000-0000-0000-000000000000', 'Sneaky') $$,
  '42501', null, 'attorney A cannot create a case in firm B');

select throws_ok(
  $$ update verdikt.facts set value = '"Sylhet"' where id = 'fac0000a-0000-0000-0000-000000000002' $$,
  '42501', null, 'a fact''s value cannot be edited (no permission on that column)');

select lives_ok(
  $$ update verdikt.facts set status = 'verified', verified_by = 'a0000000-0000-0000-0000-00000000000a', verified_at = now()
     where id = 'fac0000a-0000-0000-0000-000000000002' $$,
  'attorney A can verify a fact as themselves');

select throws_ok(
  $$ update verdikt.facts set status = 'verified', verified_by = 'a0000000-0000-0000-0000-00000000000b', verified_at = now()
     where id = 'fac0000a-0000-0000-0000-000000000001' $$,
  '42501', null, 'attorney A cannot verify a fact in the paralegal''s name');

select throws_ok(
  $$ update verdikt.facts set status = 'superseded', verified_by = null, verified_at = null
     where id = 'fac0000a-0000-0000-0000-000000000002' $$,
  'P0001', null, 'replacing an answer cannot erase who confirmed it');

-- A colleague may replace an answer someone else confirmed, and the record still names who confirmed it.
reset role;
update verdikt.facts set verified_by = 'a0000000-0000-0000-0000-00000000000b' where id = 'fac0000a-0000-0000-0000-000000000002';
set local role authenticated;
select lives_ok(
  $$ update verdikt.facts set status = 'superseded' where id = 'fac0000a-0000-0000-0000-000000000002' $$,
  'attorney A can replace an answer a colleague confirmed');
select is((select verified_by::text from verdikt.facts where id = 'fac0000a-0000-0000-0000-000000000002'),
  'a0000000-0000-0000-0000-00000000000b', 'the replaced answer still says who confirmed it');

select throws_ok(
  $$ insert into verdikt.gate_decisions (case_id, firm_id, gate, decision, decided_by)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'strategy', 'approved', 'a0000000-0000-0000-0000-00000000000a') $$,
  '23514', null, 'confirming the strategy must name the strategy run');

select lives_ok(
  $$ insert into verdikt.gate_decisions (case_id, firm_id, gate, decision, decided_by, strategy_id)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'strategy', 'approved',
             'a0000000-0000-0000-0000-00000000000a', '5a00000a-0000-0000-0000-000000000000') $$,
  'attorney A can confirm the strategy gate');

select lives_ok(
  $$ insert into verdikt.rule_reviews (firm_id, rule_id, fingerprint, decision, reviewed_by)
     values ('f000000a-0000-0000-0000-000000000000', 'file_i130', repeat('1', 64), 'approved', 'a0000000-0000-0000-0000-00000000000a') $$,
  'attorney A can review a rule as themselves');

select throws_ok(
  $$ insert into verdikt.strategies (case_id, firm_id, path, facts_hash, snapshot)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'f2a_consular', repeat('f', 64), '{}') $$,
  '42501', null, 'staff cannot write a strategy (only the backend does)');

select throws_ok(
  $$ insert into verdikt.gate_decisions (case_id, firm_id, gate, decision, decided_by)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'final_filing', 'approved', 'a0000000-0000-0000-0000-00000000000b') $$,
  '42501', null, 'attorney A cannot record a gate decision in someone else''s name');

select throws_ok(
  $$ insert into verdikt.gate_decisions (case_id, firm_id, gate, decision, decided_by)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'strategy', 'returned', 'a0000000-0000-0000-0000-00000000000a') $$,
  '23514', null, 'sending a gate back requires a note');

select throws_ok(
  $$ update verdikt.gate_decisions set decision = 'returned' $$,
  '42501', null, 'gate decisions cannot be changed');

select throws_ok(
  $$ insert into verdikt.gate_decisions (case_id, firm_id, gate, decision, decided_by)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'final_filing', 'approved', 'a0000000-0000-0000-0000-00000000000a') $$,
  '23514', null, 'approving for filing must save the package and its fingerprint');

select lives_ok(
  $$ insert into verdikt.gate_decisions (case_id, firm_id, gate, decision, decided_by, package, package_hash)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'final_filing', 'approved',
             'a0000000-0000-0000-0000-00000000000a', '{"forms": {}}', repeat('7', 64)) $$,
  'attorney A can approve a case for filing with its package');

select lives_ok(
  $$ insert into verdikt.crossmatch_reviews (case_id, firm_id, check_id, values_hash, note, reviewed_by)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'beneficiary_name',
             repeat('8', 64), 'Same person, other spelling.', 'a0000000-0000-0000-0000-00000000000a') $$,
  'attorney A can note a detail as looked at, as themselves');

select throws_ok(
  $$ insert into verdikt.crossmatch_reviews (case_id, firm_id, check_id, values_hash, note, reviewed_by)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'beneficiary_name',
             repeat('8', 64), 'In someone else''s name.', 'a0000000-0000-0000-0000-00000000000b') $$,
  '42501', null, 'attorney A cannot note a detail in someone else''s name');

select throws_ok(
  $$ update verdikt.crossmatch_reviews set note = 'changed' $$,
  '42501', null, 'notes on details cannot be changed');

select throws_ok(
  $$ insert into verdikt.firm_members (firm_id, user_id, role, full_name)
     values ('f000000a-0000-0000-0000-000000000000', 'd0000000-0000-0000-0000-00000000000d', 'attorney', 'Stranger') $$,
  '42501', null, 'only a firm admin can add staff');

-- ---------------------------------------------------------------------------
-- 3. Paralegal at firm A
-- ---------------------------------------------------------------------------
reset role;
select set_config('request.jwt.claims', '{"sub":"a0000000-0000-0000-0000-00000000000b","role":"authenticated"}', true);
set local role authenticated;

select throws_ok(
  $$ insert into verdikt.gate_decisions (case_id, firm_id, gate, decision, decided_by)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'strategy', 'approved', 'a0000000-0000-0000-0000-00000000000b') $$,
  '42501', null, 'a paralegal cannot approve the strategy');

select throws_ok(
  $$ insert into verdikt.rule_reviews (firm_id, rule_id, fingerprint, decision, reviewed_by)
     values ('f000000a-0000-0000-0000-000000000000', 'file_i130', repeat('1', 64), 'approved', 'a0000000-0000-0000-0000-00000000000b') $$,
  '42501', null, 'a paralegal cannot review a rule');

select lives_ok(
  $$ insert into verdikt.gate_decisions (case_id, firm_id, gate, decision, decided_by)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'document_list', 'approved', 'a0000000-0000-0000-0000-00000000000b') $$,
  'a paralegal can approve the document list');

select throws_ok(
  $$ insert into verdikt.gate_decisions (case_id, firm_id, gate, decision, decided_by, package, package_hash)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'final_filing', 'approved',
             'a0000000-0000-0000-0000-00000000000b', '{}', repeat('7', 64)) $$,
  '42501', null, 'a paralegal cannot approve a case for filing');

select throws_ok(
  $$ insert into verdikt.crossmatch_reviews (case_id, firm_id, check_id, values_hash, note, reviewed_by)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'beneficiary_name',
             repeat('8', 64), 'Looks fine.', 'a0000000-0000-0000-0000-00000000000b') $$,
  '42501', null, 'a paralegal cannot note a detail as looked at (the lawyer decides)');

select throws_ok(
  $$ insert into verdikt.invitations (firm_id, kind, email, staff_role, token_hash, expires_at)
     values ('f000000a-0000-0000-0000-000000000000', 'staff', 'new@test.local', 'attorney', 'hash-1', now() + interval '7 days') $$,
  '42501', null, 'a paralegal cannot invite staff');

-- ---------------------------------------------------------------------------
-- 4. Attorney at firm B
-- ---------------------------------------------------------------------------
reset role;
select set_config('request.jwt.claims', '{"sub":"b0000000-0000-0000-0000-00000000000a","role":"authenticated"}', true);
set local role authenticated;

select is((select count(*) from verdikt.facts)::int, 0, 'attorney B cannot see firm A''s facts');
select is((select count(*) from verdikt.documents)::int, 0, 'attorney B cannot see firm A''s documents');
select is((select title from verdikt.cases), 'Case B1', 'attorney B sees only Case B1');
select is((select count(*) from verdikt.strategies)::int, 0, 'attorney B cannot see firm A''s strategies');
select is((select count(*) from verdikt.crossmatch_reviews)::int, 0, 'attorney B cannot see firm A''s notes on details');

-- ---------------------------------------------------------------------------
-- 5. Client (beneficiary on Case A1)
-- ---------------------------------------------------------------------------
reset role;
select set_config('request.jwt.claims', '{"sub":"c0000000-0000-0000-0000-00000000000c","role":"authenticated"}', true);
set local role authenticated;

select is((select count(*) from verdikt.cases)::int, 1, 'the client sees their own case');
select is((select array_agg(name order by name) from verdikt.checklist_items), array['Green card', 'Passport'],
  'the client sees their own list and that of a family member with no sign-in of their own');
select is((select count(*) from verdikt.facts)::int, 0, 'the client cannot see facts');
select is((select count(*) from verdikt.agent_runs)::int, 0, 'the client cannot see AI runs');
select is((select count(*) from verdikt.audit_log)::int, 0, 'the client cannot see the audit log');
select is((select count(*) from verdikt.strategies)::int, 0, 'the client cannot see the strategy');

select lives_ok(
  $$ insert into verdikt.documents (case_id, firm_id, person_id, storage_path, original_filename, mime_type, size_bytes, sha256, uploaded_by)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', '9e00000a-0000-0000-0000-0000000000be',
             'f000000a/ca00000a/new/photo.jpg', 'photo.jpg', 'image/jpeg', 500, repeat('b', 64), 'c0000000-0000-0000-0000-00000000000c') $$,
  'the client can upload a document for themselves');

select lives_ok(
  $$ insert into verdikt.documents (case_id, firm_id, person_id, storage_path, original_filename, mime_type, size_bytes, sha256, uploaded_by)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', '9e00000a-0000-0000-0000-0000000000e7',
             'f000000a/ca00000a/x/gc.jpg', 'gc.jpg', 'image/jpeg', 500, repeat('c', 64), 'c0000000-0000-0000-0000-00000000000c') $$,
  'the client can upload for a family member on their case who has no sign-in');

select throws_ok(
  $$ insert into verdikt.documents (case_id, firm_id, person_id, storage_path, original_filename, mime_type, size_bytes, sha256, uploaded_by)
     values ('ca00000b-0000-0000-0000-000000000000', 'f000000b-0000-0000-0000-000000000000', '9e00000b-0000-0000-0000-0000000000be',
             'f000000b/ca00000b/x/p.jpg', 'p.jpg', 'image/jpeg', 500, repeat('c', 64), 'c0000000-0000-0000-0000-00000000000c') $$,
  '42501', null, 'the client cannot upload for anyone on another case');

select is((select count(*) from verdikt.crossmatch_reviews)::int, 0, 'the client cannot see the lawyer''s notes on details');

select throws_ok(
  $$ insert into verdikt.documents (case_id, firm_id, person_id, storage_path, original_filename, mime_type, size_bytes, sha256, review_status, reviewed_by, reviewed_at)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', '9e00000a-0000-0000-0000-0000000000be',
             'f000000a/ca00000a/y/p.jpg', 'p.jpg', 'image/jpeg', 500, repeat('d', 64), 'verified', 'c0000000-0000-0000-0000-00000000000c', now()) $$,
  '42501', null, 'the client cannot mark their own upload as verified');

-- ---------------------------------------------------------------------------
-- 6. Stranger (has an account, belongs to nothing)
-- ---------------------------------------------------------------------------
reset role;
select set_config('request.jwt.claims', '{"sub":"d0000000-0000-0000-0000-00000000000d","role":"authenticated"}', true);
set local role authenticated;

select is((select count(*) from verdikt.cases)::int, 0, 'a stranger sees no cases');

-- ---------------------------------------------------------------------------
-- 7. Audit trail
-- ---------------------------------------------------------------------------
reset role;
select ok(
  exists (select 1 from verdikt.audit_log
          where table_name = 'facts' and action = 'UPDATE' and actor = 'a0000000-0000-0000-0000-00000000000a'),
  'verifying a fact was logged with who did it');

select * from finish();
rollback;
