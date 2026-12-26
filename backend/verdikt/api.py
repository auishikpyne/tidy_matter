"""Tidy Matter core API (v2). Every endpoint requires a signed-in user."""
from fastapi import APIRouter, Depends

from verdikt.auth import CurrentUser, current_user
from verdikt.db import user_tx

router = APIRouter(prefix="/api/v2", tags=["verdikt"])


@router.get("/me")
def me(user: CurrentUser = Depends(current_user)) -> dict:
    """Who am I? Staff of which firm, with which role, or a client on which case.

    The screens use this to decide what to show. The answer comes from the
    database, never from anything the browser saved or the user typed in.
    """
    with user_tx(user) as conn:
        staff_of = conn.execute(
            """
            select m.firm_id, f.name as firm_name, m.role::text as role, m.full_name
            from verdikt.firm_members m
            join verdikt.firms f on f.id = m.firm_id
            where m.user_id = auth.uid() and m.active
            """
        ).fetchall()
        client_on = conn.execute(
            """
            select p.id as person_id, p.case_id, p.role::text as role, p.full_name
            from verdikt.case_people p
            where p.portal_user_id = auth.uid()
            """
        ).fetchall()

    kind = "staff" if staff_of else "client" if client_on else "none"
    return {"user_id": user.id, "email": user.email, "kind": kind, "staff_of": staff_of, "client_on": client_on}
