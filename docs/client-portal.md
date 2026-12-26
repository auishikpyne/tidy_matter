# Client portal: submit, notices and messages

Status: built 2026-11-25. Tests: `tests/test_verdikt_documents.py`,
`tests/test_verdikt_messages.py`.

## The flow

1. The lawyer accepts the strategy and sends the document list.
   The client gets an **email** ("Your document list is ready") and a
   **notice** on their dashboard.
2. The client uploads each document (PDF or photo, up to 25 MB). The
   document checker reads each file at once and tells the client in plain
   words if something is wrong, so they can fix it **before** sending.
   Until they send, the client can remove a file.
3. When every required document has a file, the client presses
   **Send to my law firm** and confirms. Only now does the firm see the files
   (a database rule, not only the screen). Sent files cannot be removed.
4. The firm reviews each file. A rejected file goes back to the client with
   the reason; the client uploads a new one and sends again.
5. When every required document is accepted, the client gets an **email**
   and a notice ("All your documents are accepted"), once.

## One client uploads for the whole case

A firm invites one client per case. That client also uploads the documents
of everyone on the case who has no sign-in of their own (in F2A, usually the
spouse abroad). Their page shows "Your documents" first, then "Documents for
<name>".

- Each file is saved under the person it belongs to, so the document checker
  and the forms read it for the right person.
- Database rule `verdikt.my_document_person_ids()` (migration
  `20261128000000_client_uploads_for_family.sql`). It widens only documents
  and document requests. Messages, notices, answers and facts stay limited
  to the client's own person.
- "All your documents are accepted" is sent once everything the client
  uploads for (theirs and their family's) is accepted.

## Follow-up questions

After the strategy is confirmed, the firm presses **Send questions** for a
client (Forms tab). The client gets an email ("Your law firm needs a few more
details") and a card on their dashboard.

- 6 short steps: about you, your home, earlier homes, your work, your
  parents, how to reach you. One step at a time, saved at each step, so the
  client can stop and come back.
- A step is saved only when every answer fits (real dates, a U.S. address
  with its state and ZIP code, text that fits the form's boxes). Problems are
  shown next to each answer in plain words.
- Addresses ask the country first, then only the boxes that apply.
- A review page, then **Send to my law firm**. After that the answers are
  locked; the firm can press **Send again** to let the client change them.
- The client can never write facts directly (database rule); the backend
  checks who they are, then saves each answer as a client fact.
- Tests: `tests/test_followup_rules.py`, `tests/test_verdikt_followup.py`.

## Messages

- One conversation per client with their firm, on the Messages page
  (client) and the Messages tab of the case (firm).
- New messages appear at once on the other side (Supabase Realtime; the
  database rules decide who receives what), with a refresh every 20 s as a
  backup.
- The client gets an email for a new firm message, at most one every 15
  minutes while messages wait unread. Emails never contain case details.
- Messages are never edited or deleted. A client sees the firm's name on
  firm messages, not the staff list.
- The firm can only message a client who can sign in (invited).

## Email setup (`backend/.env`)

| `EMAIL_PROVIDER` | What happens |
|---|---|
| `mailpit` | Local test mailbox at http://127.0.0.1:54324 (default when Supabase runs locally) |
| `smtp` | Any provider: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM` |
| `off` | No emails; dashboard notices only |

An email failure never undoes the action: the notice stays on the dashboard
and the failure is logged.

## Where the code is

| Part | File |
|---|---|
| Submit, remove, notices (client) | `backend/verdikt/documents.py` |
| Emails and notices | `backend/verdikt/notify.py` |
| Messages | `backend/verdikt/messages_api.py` |
| Database rules | `supabase/migrations/20261125000002_submit_notices_messages.sql`, `…0003_withdraw_not_delete.sql` |
| Client screens | `src/app/client/dashboard/`, `src/app/client/messages/` |
| Chat (both sides) | `src/components/messages/MessageThread.tsx` |
| Firm Messages tab | `src/components/case/CaseMessages.tsx` |
