-- Staff can correct a person's email. If the person was already invited, the
-- old address loses access and the invitation is re-sent to the new address,
-- so the invitation row must be able to carry the new email.
grant update (email) on verdikt.invitations to authenticated;
