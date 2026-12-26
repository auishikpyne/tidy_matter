-- Workflow controller: the step after a valid final-filing approval.
-- The case is ready; the lawyer files with USCIS outside Verdikt.
-- The step is written only by the controller (backend/verdikt/workflow.py); see docs/workflow-controller.md.
alter type verdikt.case_step add value if not exists 'ready_to_file' after 'final_review';
