"""Messages between a client and their law firm: one conversation per client.

New messages reach the other side at once through Supabase Realtime (the
database rules decide who may see them). Sending goes through here so each
message is checked and the other side gets a notice. Messages are never
edited or deleted.
"""
import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from verdikt import notify
from verdikt.auth import CurrentUser, current_user
from verdikt.cases import load_case, staff_membership
from verdikt.db import user_tx

router = APIRouter(prefix="/api/v2", tags=["messages"])


class MessageIn(BaseModel):
    body: str = Field(max_length=4000)

    @field_validator("body")
    @classmethod
    def _not_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Write a message first.")
        return v


def _thread(conn, person_id: str) -> list[dict]:
    return conn.execute(
        "select m.id, m.sender, m.body, m.created_at, m.read_at, "
        "case when m.sender = 'client' then p.full_name else coalesce(fm.full_name, f.name) end as sender_name "
        "from verdikt.messages m join verdikt.case_people p on p.id = m.person_id "
        "join verdikt.firms f on f.id = m.firm_id "
        "left join verdikt.firm_members fm on fm.user_id = m.sender_user_id and fm.firm_id = m.firm_id "
        "where m.person_id = %s order by m.created_at, m.id", (person_id,)).fetchall()


# ---------- client ----------

def _me(conn) -> dict:
    p = conn.execute("select id, case_id, firm_id from verdikt.case_people where portal_user_id = auth.uid() "
                     "order by created_at limit 1").fetchone()
    if not p:
        raise HTTPException(status_code=404, detail="Your account is not linked to a case yet.")
    return p


@router.get("/me/messages")
def my_messages(user: CurrentUser = Depends(current_user)) -> dict:
    """The client's conversation with their firm. Opening it marks the firm's messages as read."""
    with user_tx(user) as conn:
        me = _me(conn)
        conn.execute("update verdikt.messages set read_at = now() where person_id = %s and sender = 'firm' and read_at is null",
                     (me["id"],))
        conn.execute("update verdikt.notifications set read_at = now() where person_id = %s and audience = 'client' "
                     "and kind = 'new_message' and read_at is null", (me["id"],))
        firm = conn.execute("select name from verdikt.firms where id = %s", (me["firm_id"],)).fetchone()
        return {"person_id": str(me["id"]), "firm_name": firm["name"] if firm else "Your law firm",
                "messages": _thread(conn, me["id"])}


@router.get("/me/messages/unread")
def my_unread(user: CurrentUser = Depends(current_user)) -> dict:
    """How many firm messages the client has not opened yet (for the menu badge)."""
    with user_tx(user) as conn:
        me = _me(conn)
        n = conn.execute("select count(*) as n from verdikt.messages where person_id = %s and sender = 'firm' "
                         "and read_at is null", (me["id"],)).fetchone()["n"]
        return {"person_id": str(me["id"]), "count": n}


@router.post("/me/messages", status_code=201)
def send_my_message(body: MessageIn, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        me = _me(conn)
        conn.execute(
            "insert into verdikt.messages (case_id, firm_id, person_id, sender, sender_user_id, body) "
            "values (%s, %s, %s, 'client', auth.uid(), %s)", (me["case_id"], me["firm_id"], me["id"], body.body))
    notify.notify(str(me["case_id"]), str(me["id"]), "new_message", "firm")
    return my_messages(user)


# ---------- firm ----------

def _client_on_case(conn, case_id: str, person_id: str) -> dict:
    load_case(conn, case_id)                     # 404 for another firm's case
    try:
        p = conn.execute("select id, full_name, portal_user_id from verdikt.case_people where id = %s and case_id = %s",
                         (person_id, case_id)).fetchone()
    except psycopg.errors.InvalidTextRepresentation:
        p = None
    if not p:
        raise HTTPException(status_code=404, detail="Person not found on this case.")
    return p


@router.get("/cases/{case_id}/messages/{person_id}")
def case_messages(case_id: str, person_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    """The firm's conversation with one client. Opening it marks the client's messages as read."""
    with user_tx(user) as conn:
        staff_membership(conn)
        p = _client_on_case(conn, case_id, person_id)
        conn.execute("update verdikt.messages set read_at = now() where person_id = %s and sender = 'client' and read_at is null",
                     (person_id,))
        conn.execute("update verdikt.notifications set read_at = now() where person_id = %s and audience = 'firm' "
                     "and kind = 'new_message' and read_at is null", (person_id,))
        return {"person_id": person_id, "can_sign_in": p["portal_user_id"] is not None, "messages": _thread(conn, person_id)}


@router.post("/cases/{case_id}/messages/{person_id}", status_code=201)
def send_case_message(case_id: str, person_id: str, body: MessageIn, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        staff_membership(conn)
        p = _client_on_case(conn, case_id, person_id)
        if p["portal_user_id"] is None:
            raise HTTPException(status_code=409, detail="Invite this person to the portal first, so they can read your message.")
        case = load_case(conn, case_id)
        conn.execute(
            "insert into verdikt.messages (case_id, firm_id, person_id, sender, sender_user_id, body) "
            "values (%s, %s, %s, 'firm', auth.uid(), %s)", (case_id, case["firm_id"], person_id, body.body))
    notify.notify(case_id, person_id, "new_message", "client")
    return case_messages(case_id, person_id, user)
