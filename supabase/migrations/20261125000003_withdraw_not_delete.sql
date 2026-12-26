-- A client removes a file they have not submitted by withdrawing it, not deleting it:
-- the document checker's readings point at the file and are kept as evidence.
drop policy documents_client_remove on verdikt.documents;
revoke delete on verdikt.documents from authenticated;

alter table verdikt.documents add column withdrawn_at timestamptz;
alter table verdikt.documents add constraint withdrawn_only_before_submit
  check (withdrawn_at is null or submitted_at is null);
grant update (withdrawn_at) on verdikt.documents to authenticated;
