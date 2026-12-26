-- Access-rule tests for the intake conversation (verdikt.intake_messages).
-- Run with:  supabase test db
begin;
create extension if not exists pgtap with schema extensions;
select plan(8);

insert into auth.users (id, email) values
  ('a0000000-0000-0000-0000-00000000000a', 'attorney.a@test.local'),
  ('b0000000-0000-0000-0000-00000000000a', 'attorney.b@test.local'),
  ('c0000000-0000-0000-0000-00000000000c', 'petitioner@test.local'),
  ('c0000000-0000-0000-0000-0000000000cb', 'beneficiary@test.local');

insert into verdikt.firms (id, name) values
  ('f000000a-0000-0000-0000-000000000000', 'Firm A'),
  ('f000000b-0000-0000-0000-000000000000', 'Firm B');
insert into verdikt.firm_members (firm_id, user_id, role, full_name) values
  ('f000000a-0000-0000-0000-000000000000', 'a0000000-0000-0000-0000-00000000000a', 'attorney', 'Attorney A'),
  ('f000000b-0000-0000-0000-000000000000', 'b0000000-0000-0000-0000-00000000000a', 'attorney', 'Attorney B');
insert into verdikt.cases (id, firm_id, title) values
  ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'Case A1');
insert into verdikt.case_people (id, case_id, firm_id, role, full_name, portal_user_id) values
  ('9e00000a-0000-0000-0000-0000000000e7', 'ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'petitioner',  'Test Petitioner',  'c0000000-0000-0000-0000-00000000000c'),
  ('9e00000a-0000-0000-0000-0000000000be', 'ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000', 'beneficiary', 'Test Beneficiary', 'c0000000-0000-0000-0000-0000000000cb');

-- As the backend (owner): one message in each spouse's conversation
insert into verdikt.intake_messages (id, case_id, firm_id, person_id, sender, question_id, body, outcome) values
  ('1e000000-0000-0000-0000-000000000001', 'ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000',
   '9e00000a-0000-0000-0000-0000000000e7', 'client', 'criminal_history', 'I was arrested once in 2012', 'recorded'),
  ('1e000000-0000-0000-0000-000000000002', 'ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000',
   '9e00000a-0000-0000-0000-0000000000be', 'client', 'petitioner_status', 'He has a green card', 'recorded');

select throws_ok(
  $$ update verdikt.intake_messages set body = 'changed' where id = '1e000000-0000-0000-0000-000000000001' $$,
  'P0001', null, 'a message can never be changed, even by the backend');

-- Petitioner
select set_config('request.jwt.claims', '{"sub":"c0000000-0000-0000-0000-00000000000c","role":"authenticated"}', true);
set local role authenticated;
select is((select count(*) from verdikt.intake_messages)::int, 1, 'a client sees only their own conversation');
select is((select body from verdikt.intake_messages), 'I was arrested once in 2012', 'and it is their own message');
select throws_ok(
  $$ insert into verdikt.intake_messages (case_id, firm_id, person_id, sender, question_id, body)
     values ('ca00000a-0000-0000-0000-000000000000', 'f000000a-0000-0000-0000-000000000000',
             '9e00000a-0000-0000-0000-0000000000e7', 'assistant', 'done', 'All done') $$,
  '42501', null, 'a client cannot write messages directly (only the backend can)');

-- Beneficiary: cannot see what the spouse told the firm
reset role;
select set_config('request.jwt.claims', '{"sub":"c0000000-0000-0000-0000-0000000000cb","role":"authenticated"}', true);
set local role authenticated;
select is((select count(*) from verdikt.intake_messages where person_id = '9e00000a-0000-0000-0000-0000000000e7')::int, 0,
  'one spouse cannot read the other spouse''s answers');

-- Staff of the firm
reset role;
select set_config('request.jwt.claims', '{"sub":"a0000000-0000-0000-0000-00000000000a","role":"authenticated"}', true);
set local role authenticated;
select is((select count(*) from verdikt.intake_messages)::int, 2, 'firm staff see every conversation on their cases');
select throws_ok(
  $$ delete from verdikt.intake_messages $$, '42501', null, 'staff cannot delete the conversation');

-- Another firm
reset role;
select set_config('request.jwt.claims', '{"sub":"b0000000-0000-0000-0000-00000000000a","role":"authenticated"}', true);
set local role authenticated;
select is((select count(*) from verdikt.intake_messages)::int, 0, 'another firm sees nothing');

select * from finish();
rollback;
