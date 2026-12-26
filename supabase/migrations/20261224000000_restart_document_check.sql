-- When the automatic check of a document began. If the server stops in the middle, the check never finishes: after a
-- while it counts as cut off, and staff can start it again (backend/verdikt/documents.py).
-- Only the backend service writes it: users' insert and update rights on this table list their columns, and this is not one.
alter table verdikt.documents add column check_started_at timestamptz not null default now();
update verdikt.documents set check_started_at = uploaded_at;
