-- Clients can see the name of the law firm handling their case.
create policy firm_client_read on verdikt.firms for select to authenticated
  using (id in (select firm_id from verdikt.case_people where id in (select verdikt.my_person_ids())));

-- Is this case's document list approved (gate 2)? Answers only yes/no, and only
-- to staff of the firm or a client on the case. Clients cannot read the gate
-- decisions themselves, because those may hold internal notes.
create function verdikt.document_list_approved(c uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select coalesce((
    select g.decision = 'approved'
    from verdikt.gate_decisions g
    where g.case_id = c and g.gate = 'document_list'
      and (
        g.firm_id in (select verdikt.my_firm_ids())
        or c in (select case_id from verdikt.case_people where id in (select verdikt.my_person_ids()))
      )
    order by g.decided_at desc
    limit 1
  ), false)
$$;
revoke all on function verdikt.document_list_approved(uuid) from public, anon;
grant execute on function verdikt.document_list_approved(uuid) to authenticated;

-- When a client uploads a document, their own request is marked "uploaded".
-- Clients can set only that status, only on their own requests.
grant update (status) on verdikt.checklist_items to authenticated;
create policy checklist_client_mark_uploaded on verdikt.checklist_items for update to authenticated
  using (person_id in (select verdikt.my_person_ids()) and status in ('requested', 'rejected', 'uploaded'))
  with check (person_id in (select verdikt.my_person_ids()) and status = 'uploaded');
