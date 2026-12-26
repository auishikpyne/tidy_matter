-- One client per case uploads for everyone on the case who has no sign-in of their own.
-- Example: in an F2A case the petitioner (the client) uploads the spouse's passport and birth
-- certificate, because the spouse is abroad and has no portal access.
--
-- This widens only documents and document requests. Messages, notices, answers and facts
-- stay limited to the client's own person (verdikt.my_person_ids()).

create function verdikt.my_document_person_ids() returns setof uuid
language sql stable security definer set search_path = '' as $$
  select id from verdikt.case_people where portal_user_id = auth.uid()
  union
  select other.id
  from verdikt.case_people me
  join verdikt.case_people other on other.case_id = me.case_id
  where me.portal_user_id = auth.uid() and other.portal_user_id is null
$$;
revoke all on function verdikt.my_document_person_ids() from public, anon;
grant execute on function verdikt.my_document_person_ids() to authenticated;

-- Document requests: see them, and mark them uploaded.
drop policy checklist_client_read on verdikt.checklist_items;
create policy checklist_client_read on verdikt.checklist_items for select to authenticated
  using (person_id in (select verdikt.my_document_person_ids()));

drop policy checklist_client_mark_uploaded on verdikt.checklist_items;
create policy checklist_client_mark_uploaded on verdikt.checklist_items for update to authenticated
  using (person_id in (select verdikt.my_document_person_ids()) and status in ('requested', 'rejected', 'uploaded'))
  with check (person_id in (select verdikt.my_document_person_ids()) and status = 'uploaded');

-- Documents: see, add, submit and withdraw (before submitting).
drop policy documents_client_read on verdikt.documents;
create policy documents_client_read on verdikt.documents for select to authenticated
  using (person_id in (select verdikt.my_document_person_ids()));

drop policy documents_client_upload on verdikt.documents;
create policy documents_client_upload on verdikt.documents for insert to authenticated
  with check (person_id in (select verdikt.my_document_person_ids()) and review_status = 'pending');

drop policy documents_client_submit on verdikt.documents;
create policy documents_client_submit on verdikt.documents for update to authenticated
  using (person_id in (select verdikt.my_document_person_ids()) and submitted_at is null)
  with check (person_id in (select verdikt.my_document_person_ids()));
