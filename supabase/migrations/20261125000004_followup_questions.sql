-- =============================================================================
-- Follow-up questions: what only the client knows (addresses, jobs, parents).
-- The firm sends them after the strategy is confirmed; the client answers and submits.
-- Answers are facts "followup.<role>.<answer>" (client_answer, proposed), written by the
-- backend service after it has checked the client may answer (see backend/verdikt/followup).
-- =============================================================================
alter table verdikt.case_people
  add column followup_sent_at      timestamptz,
  add column followup_submitted_at timestamptz;

alter table verdikt.notifications drop constraint notifications_kind_check;
alter table verdikt.notifications add constraint notifications_kind_check check (kind in (
  'list_sent', 'documents_submitted', 'all_accepted', 'new_message', 'followup_sent', 'followup_submitted'));
