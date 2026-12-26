"""The firm's team: see who has access, invite staff, remove access.

Rules (code here, and the database rules underneath):
- Every staff member sees the team. Only an admin invites or removes.
- One firm per staff email, and a client's email is never staff: each person
  sees exactly one side of Tidy Matter.
- Removing access switches the member off (active = false). The database then
  gives them nothing; their name stays on what they did (history is kept).
- An admin cannot remove themselves, so a firm always keeps an admin.
- Inviting a removed member again switches them back on, with the new role.
"""
from typing import Literal

import psycopg

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from verdikt.auth import CurrentUser, current_user
from verdikt.cases import clean_email, staff_membership
from verdikt.db import service_tx, user_tx
from verdikt.supabase_admin import SupabaseError, ensure_user, send_sign_in_link

router = APIRouter(prefix="/api/v2", tags=["team"])

ROLE_NAMES = {"admin": "Admin", "attorney": "Attorney", "paralegal": "Paralegal"}


class InviteIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    email: str
    role: Literal["admin", "attorney", "paralegal"]

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Enter their name.")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = clean_email(v)
        if v is None:
            raise ValueError("Enter an email address.")
        return v


def _admin(conn) -> dict:
    member = staff_membership(conn)
    if member["role"] != "admin":
        raise HTTPException(status_code=403, detail="Only an admin can change who has access.")
    return member


def _team(user: CurrentUser) -> dict:
    with user_tx(user) as conn:
        member = staff_membership(conn)
        firm = conn.execute("select name from verdikt.firms where id = %s", (member["firm_id"],)).fetchone()
        rows = conn.execute(
            "select user_id, full_name, role::text as role, active, created_at from verdikt.firm_members "
            "where firm_id = %s order by active desc, full_name", (member["firm_id"],)).fetchall()
        invited = {r["email"]: r["last_sent_at"] for r in conn.execute(
            "select email, last_sent_at from verdikt.invitations where firm_id = %s and kind = 'staff'",
            (member["firm_id"],)).fetchall()}
    # Emails and sign-in times live in the sign-in service, which the user's own access rules
    # cannot read. Safe: only for the members of the caller's own firm, read just above.
    ids = [r["user_id"] for r in rows]
    with service_tx() as conn:
        accounts = {r["id"]: r for r in conn.execute(
            "select id, email, last_sign_in_at from auth.users where id = any(%s)", (ids,)).fetchall()}
    members = []
    for r in rows:
        acc = accounts.get(r["user_id"]) or {}
        email = acc.get("email")
        members.append({
            "user_id": str(r["user_id"]), "full_name": r["full_name"], "email": email,
            "role": r["role"], "role_name": ROLE_NAMES[r["role"]], "active": r["active"],
            "signed_in": acc.get("last_sign_in_at") is not None,
            "invited_at": invited.get(email), "is_me": str(r["user_id"]) == user.id,
        })
    return {"firm_name": firm["name"], "can_manage": member["role"] == "admin", "members": members}


@router.get("/team")
def get_team(user: CurrentUser = Depends(current_user)) -> dict:
    return _team(user)


@router.post("/team/invite")
def invite_staff(body: InviteIn, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        firm_id = _admin(conn)["firm_id"]

    try:
        account_id = ensure_user(body.email)
    except SupabaseError as e:
        raise HTTPException(status_code=502, detail=str(e))

    # Must look across ALL firms and cases, which the admin's own access rules cannot see.
    # Safe: the caller is an admin (checked above), and only yes/no answers leave this query.
    with service_tx() as conn:
        seen = conn.execute(
            """
            select exists(select 1 from verdikt.case_people where portal_user_id = %(u)s) as client,
                   exists(select 1 from verdikt.firm_members where user_id = %(u)s and firm_id <> %(f)s) as other_firm
            """, {"u": account_id, "f": firm_id}).fetchone()
    if seen["client"]:
        raise HTTPException(status_code=409, detail="This email belongs to a client. Staff need their own email address.")
    if seen["other_firm"]:
        raise HTTPException(status_code=409, detail="This email already has access at another firm.")

    with user_tx(user) as conn:
        current = conn.execute("select active from verdikt.firm_members where firm_id = %s and user_id = %s",
                               (firm_id, account_id)).fetchone()
        if current and current["active"]:
            raise HTTPException(status_code=409, detail="This person is already on your team. Use 'Send sign-in link' instead.")
        if current:
            conn.execute("update verdikt.firm_members set active = true, role = %s, full_name = %s "
                         "where firm_id = %s and user_id = %s", (body.role, body.full_name, firm_id, account_id))
        else:
            conn.execute("insert into verdikt.firm_members (firm_id, user_id, role, full_name) values (%s, %s, %s, %s)",
                         (firm_id, account_id, body.role, body.full_name))
        _record_invite(conn, firm_id, body.email, body.role)

    # Send the email last: if anything above failed, nothing was sent.
    try:
        send_sign_in_link(body.email, "/firm/dashboard")
    except SupabaseError as e:
        raise HTTPException(status_code=502, detail=f"Access was given, but {e} Use 'Send sign-in link' to try again.")
    return _team(user)


@router.post("/team/{member_id}/send-link")
def resend_link(member_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        firm_id = _admin(conn)["firm_id"]
        row = _member(conn, firm_id, member_id)
        if not row["active"]:
            raise HTTPException(status_code=409, detail="This person has no access. Invite them again to give it back.")
    team = _team(user)
    email = next(m["email"] for m in team["members"] if m["user_id"] == member_id)
    with user_tx(user) as conn:
        _record_invite(conn, firm_id, email, row["role"])
    try:
        send_sign_in_link(email, "/firm/dashboard")
    except SupabaseError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return _team(user)


@router.post("/team/{member_id}/remove")
def remove_access(member_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        firm_id = _admin(conn)["firm_id"]
        if member_id == user.id:
            raise HTTPException(status_code=409, detail="You cannot remove your own access. Ask another admin.")
        row = _member(conn, firm_id, member_id)
        if not row["active"]:
            raise HTTPException(status_code=409, detail="This person already has no access.")
        # Switched off, not deleted: the database rules then give them nothing (my_firm_ids
        # counts active members only), and their name stays on what they did.
        conn.execute("update verdikt.firm_members set active = false where firm_id = %s and user_id = %s",
                     (firm_id, member_id))
    return _team(user)


def _member(conn, firm_id, member_id: str) -> dict:
    try:
        row = conn.execute("select role::text as role, active from verdikt.firm_members where firm_id = %s and user_id = %s",
                           (firm_id, member_id)).fetchone()
    except psycopg.errors.InvalidTextRepresentation:   # not an id at all
        row = None
    if not row:
        raise HTTPException(status_code=404, detail="Team member not found.")
    return row


def _record_invite(conn, firm_id, email: str, role: str) -> None:
    """One invitation row per staff email per firm: sending again updates it."""
    done = conn.execute(
        "update verdikt.invitations set last_sent_at = now(), expires_at = now() + interval '30 days' "
        "where firm_id = %s and kind = 'staff' and email = %s returning id", (firm_id, email)).fetchone()
    if not done:
        conn.execute(
            "insert into verdikt.invitations (firm_id, kind, email, staff_role, expires_at, last_sent_at, created_by) "
            "values (%s, 'staff', %s, %s, now() + interval '30 days', now(), auth.uid())", (firm_id, email, role))
