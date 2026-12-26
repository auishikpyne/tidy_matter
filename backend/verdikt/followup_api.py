"""Follow-up questions: the firm sends them, the client answers step by step and submits.

Each answer is a fact "followup.<role>.<answer>" (client_answer, proposed): the Forms tab shows it as a
suggestion, and the lawyer confirms each form answer. Clients may not write facts themselves (RLS), so
the backend checks who may answer as the client (user_tx) and then writes as the service (service_tx).
A changed answer adds a new fact and marks the old one superseded. See docs/client-portal.md.
"""
import json

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from verdikt import notify
from verdikt.auth import CurrentUser, current_user
from verdikt.cases import load_case, staff_membership
from verdikt.db import service_tx, user_tx
from verdikt.followup import questions as fq
from verdikt.strategy.run import strategy_state

router = APIRouter(prefix="/api/v2", tags=["followup"])

QUOTE = "Client questionnaire"


def _prefix(role: str) -> str:
    return f"followup.{role}."


def saved_answers(conn, person_id: str, role: str) -> dict[str, dict]:
    """{section id: {field id: value}} from the latest answer facts."""
    latest = {r["field"][len(_prefix(role)):]: r["value"] for r in conn.execute(
        "select field, value from verdikt.facts where person_id = %s and field like %s and source_type = 'client_answer' "
        "and status = 'proposed' order by created_at", (person_id, _prefix(role) + "%")).fetchall()}
    out: dict[str, dict] = {}
    for s in fq.sections_for(role):
        got = {f.id: latest[f.id] for f in s.fields if f.id in latest}
        if got:
            out[s.id] = got
    return out


def _state(conn, person: dict) -> dict:
    role = person["role"]
    saved = saved_answers(conn, person["id"], role)
    # A starting value the client can change: the email address the firm already has.
    prefill = {"contact": {"email": person["email"]}} if person.get("email") else {}
    return {"sent_at": person["followup_sent_at"], "submitted_at": person["followup_submitted_at"],
            "sections": fq.as_json(role), "answers": saved, "missing": fq.missing_sections(role, saved),
            "prefill": prefill}


# ---------- client ----------

def _me(user: CurrentUser) -> dict:
    with user_tx(user) as conn:
        p = conn.execute(
            "select id, case_id, firm_id, role::text as role, email, followup_sent_at, followup_submitted_at "
            "from verdikt.case_people where portal_user_id = auth.uid() order by created_at limit 1").fetchone()
    if not p:
        raise HTTPException(status_code=404, detail="Your account is not linked to a case yet.")
    return p


@router.get("/me/followup")
def my_followup(user: CurrentUser = Depends(current_user)) -> dict:
    me = _me(user)
    if not me["followup_sent_at"]:
        return {"sent_at": None, "submitted_at": None, "sections": [], "answers": {}, "missing": []}
    with service_tx() as conn:
        return _state(conn, me)


class SectionIn(BaseModel):
    answers: dict


@router.put("/me/followup/{section_id}")
def save_section(section_id: str, body: SectionIn, user: CurrentUser = Depends(current_user)) -> dict:
    """Save one step. Nothing is saved unless the whole step is answered correctly."""
    me = _me(user)
    if not me["followup_sent_at"]:
        raise HTTPException(status_code=409, detail="Your law firm has not sent these questions yet.")
    if me["followup_submitted_at"]:
        raise HTTPException(status_code=409, detail="You already sent your answers. To change one, write to your law firm in Messages.")
    if len(json.dumps(body.answers)) > 20_000:
        raise HTTPException(status_code=413, detail="Too much text.")
    try:
        answers, errors = fq.check_section(me["role"], section_id, body.answers)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown step.")
    if errors:
        raise HTTPException(status_code=422, detail={"message": "Please check the marked answers.", "errors": errors})
    with service_tx() as conn:
        for field_id, value in answers.items():
            field = _prefix(me["role"]) + field_id
            old = conn.execute(
                "select id, value from verdikt.facts where person_id = %s and field = %s and source_type = 'client_answer' "
                "and status = 'proposed' order by created_at desc limit 1", (me["id"], field)).fetchone()
            if old and old["value"] == value:
                continue
            if old:
                conn.execute("update verdikt.facts set status = 'superseded' where id = %s", (old["id"],))
            conn.execute(
                "insert into verdikt.facts (case_id, firm_id, person_id, field, value, source_type, source_quote, status, "
                "supersedes, created_by_user) values (%s, %s, %s, %s, %s, 'client_answer', %s, 'proposed', %s, %s)",
                (me["case_id"], me["firm_id"], me["id"], field, json.dumps(value), QUOTE, old["id"] if old else None,
                 user.id))
        return _state(conn, me)


@router.post("/me/followup/submit")
def submit_followup(user: CurrentUser = Depends(current_user)) -> dict:
    me = _me(user)
    if not me["followup_sent_at"]:
        raise HTTPException(status_code=409, detail="Your law firm has not sent these questions yet.")
    if me["followup_submitted_at"]:
        raise HTTPException(status_code=409, detail="You already sent your answers.")
    with service_tx() as conn:
        missing = fq.missing_sections(me["role"], saved_answers(conn, me["id"], me["role"]))
        if missing:
            raise HTTPException(status_code=409, detail="Please finish: " + ", ".join(missing) + ".")
        conn.execute("update verdikt.case_people set followup_submitted_at = now() where id = %s", (me["id"],))
        me = {**me, "followup_submitted_at": conn.execute(
            "select followup_submitted_at from verdikt.case_people where id = %s", (me["id"],)).fetchone()["followup_submitted_at"]}
        conn.execute("update verdikt.notifications set read_at = now() where person_id = %s and audience = 'client' "
                     "and kind = 'followup_sent' and read_at is null", (me["id"],))
        state = _state(conn, me)
    notify.notify(str(me["case_id"]), str(me["id"]), "followup_submitted", "firm")
    return state


# ---------- firm ----------

def _person(conn, case_id: str, person_id: str) -> dict:
    load_case(conn, case_id)                     # 404 for another firm's case
    try:
        p = conn.execute(
            "select id, case_id, role::text as role, portal_user_id, followup_sent_at, followup_submitted_at "
            "from verdikt.case_people where id = %s and case_id = %s", (person_id, case_id)).fetchone()
    except psycopg.errors.InvalidTextRepresentation:
        p = None
    if not p:
        raise HTTPException(status_code=404, detail="Person not found on this case.")
    return p


@router.get("/cases/{case_id}/people/{person_id}/followup")
def case_followup(case_id: str, person_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    """The client's answers, as they gave them."""
    with user_tx(user) as conn:
        staff_membership(conn)
        p = _person(conn, case_id, person_id)
        return _state(conn, p)


@router.post("/cases/{case_id}/people/{person_id}/followup")
def send_followup(case_id: str, person_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    """Send (or send again) the follow-up questions. Sending again lets the client change their answers."""
    with user_tx(user) as conn:
        staff_membership(conn)
        p = _person(conn, case_id, person_id)
        st = strategy_state(conn, case_id)
        if not st["confirmed"] or st["stale"]:
            raise HTTPException(status_code=409, detail="Accept the strategy first (Strategy tab).")
        if p["portal_user_id"] is None:
            raise HTTPException(status_code=409, detail="Invite this person to the portal first, so they can answer.")
        conn.execute("update verdikt.case_people set followup_sent_at = now(), followup_submitted_at = null "
                     "where id = %s", (person_id,))
        conn.execute("update verdikt.notifications set read_at = now() where person_id = %s and audience = 'firm' "
                     "and kind = 'followup_submitted' and read_at is null", (person_id,))
        p = _person(conn, case_id, person_id)
        state = _state(conn, p)
    notify.notify(case_id, person_id, "followup_sent", "client")
    return state
