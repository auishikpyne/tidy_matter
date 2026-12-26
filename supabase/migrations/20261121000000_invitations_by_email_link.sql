-- Invitations work through Supabase's one-time email sign-in link: clicking it
-- proves the person owns the email, which is what links them to their case.
-- A separate invitation token is therefore not needed (yet), and a required
-- column must never be filled with a placeholder.
alter table verdikt.invitations alter column token_hash drop not null;

-- When the latest invitation email was sent (an invitation can be re-sent).
alter table verdikt.invitations add column last_sent_at timestamptz;

-- One open invitation per person: re-sending updates it instead of piling up rows.
create unique index invitations_one_per_person on verdikt.invitations (case_person_id) where case_person_id is not null;

grant update (last_sent_at, expires_at) on verdikt.invitations to authenticated;
create policy invites_staff_resend on verdikt.invitations for update to authenticated
  using (firm_id in (select verdikt.my_firm_ids()))
  with check (firm_id in (select verdikt.my_firm_ids()));
