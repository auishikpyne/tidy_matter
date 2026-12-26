-- Agent 3 (document check): the result of the automatic check on each upload.
-- Contract: docs/agents/03-document-check.md
--
-- Only the backend service writes these columns (after the AI check). Users
-- cannot set or change them: a client must not be able to mark their own
-- upload "looks good".

alter table verdikt.documents
  add column check_status  text not null default 'pending'
    check (check_status in ('pending', 'done', 'failed')),
  add column check_overall text
    check (check_overall in ('looks_good', 'has_warnings', 'has_blocking')),
  add column check_result  jsonb,           -- type found, findings, measures (fields are saved as facts)
  add column check_run_id  uuid references verdikt.agent_runs(id) on delete set null,
  add column checked_at    timestamptz,
  add check (check_status = 'pending' or (check_overall is not null and checked_at is not null));

-- Users may insert only the upload's own columns, never the check result.
revoke insert on verdikt.documents from authenticated;
grant insert (id, case_id, firm_id, person_id, checklist_item_id, storage_path, original_filename,
              mime_type, size_bytes, sha256, uploaded_by) on verdikt.documents to authenticated;
