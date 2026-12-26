"""Intake interview API: the client answers, the firm reviews.

Client:  GET  /api/v2/me/intake          the conversation (starts it on first visit)
         POST /api/v2/me/intake/reply    one answer
Staff:   GET  /api/v2/cases/{id}/intake  answers, flags and conversations
         POST /api/v2/facts/{id}/review  verify or reject one answer
         POST /api/v2/cases/{id}/intake/answer  enter or correct one answer, with where it comes from

Who may do what is checked as the user (user_tx). The interview itself then
runs as the backend (service_tx) because it writes AI results, which no user
may write directly.
"""
import json
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from verdikt.auth import CurrentUser, current_user
from verdikt.cases import load_case, staff_membership
from verdikt.db import service_tx, user_tx
from verdikt.intake import guards, interview
from verdikt.intake.labels import FIELD_LABELS, FLAG_LABELS, QUESTION_LABELS, value_label
from verdikt.intake.questions import QUESTIONS, applies, missing_required
from verdikt.intake.reader import APPROXIMATE, check_entered, compute_flags

router = APIRouter(prefix="/api/v2", tags=["intake"])

# Facts code adds that are not one of the question's own fields
EXTRA_FIELDS = {"location_and_filing": ("beneficiary.in_united_states",)}


def intake_complete(case_id) -> bool:
    """Yes/no only. Looks across both spouses' conversations, which a client cannot read."""
    with service_tx() as conn:
        return conn.execute(
            "select exists(select 1 from verdikt.intake_messages where case_id = %s and outcome = 'complete') as done",
            (case_id,),
        ).fetchone()["done"]


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------
def _my_person(user: CurrentUser) -> dict:
    with user_tx(user) as conn:
        person = conn.execute(
            "select id, case_id, firm_id, role::text as role, full_name from verdikt.case_people "
            "where portal_user_id = auth.uid() order by created_at limit 1"
        ).fetchone()
    if not person:
        raise HTTPException(status_code=404, detail="Your account is not linked to a case yet.")
    return person


def _client_view(user: CurrentUser, person: dict) -> dict:
    with user_tx(user) as conn:  # the client's own access rules: only their own messages
        messages = conn.execute(
            "select id, sender, body, created_at from verdikt.intake_messages "
            "where person_id = %s order by created_at, id",
            (person["id"],),
        ).fetchall()
    with service_tx() as conn:
        state = interview.load_state(conn, person["case_id"])
    current = None if state.complete else interview.next_question(state.facts, state.closed)
    return {
        "complete": state.complete,
        # The other spouse finished it: this client has nothing to answer.
        "answered_by_other": state.complete and not any(m["sender"] == "client" for m in messages),
        "progress": interview.progress(current, state.facts) if current else None,
        "messages": messages,
    }


@router.get("/me/intake")
def my_intake(user: CurrentUser = Depends(current_user)) -> dict:
    person = _my_person(user)
    with service_tx() as conn:
        conn.execute("select id from verdikt.cases where id = %s for update", (person["case_id"],))
        interview.start(conn, person)
    return _client_view(user, person)


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=interview.MAX_REPLY_CHARS)


@router.post("/me/intake/reply")
def my_intake_reply(body: ReplyIn, user: CurrentUser = Depends(current_user)) -> dict:
    if not body.text.strip():
        raise HTTPException(status_code=400, detail="Please type your answer first.")
    person = _my_person(user)
    try:
        with service_tx() as conn:
            # One reply at a time per case, so two quick taps or both spouses cannot mix answers up.
            conn.execute("select id from verdikt.cases where id = %s for update", (person["case_id"],))
            if interview.last_asked(conn, person) is None:
                interview.start(conn, person)
            interview.reply(conn, person, body.text)
    except interview.InterviewFinished:
        raise HTTPException(status_code=409, detail="Your interview is already finished. Thank you.")
    return _client_view(user, person)


# ---------------------------------------------------------------------------
# Staff
# ---------------------------------------------------------------------------
def intake_summary(conn: psycopg.Connection, case_id: str) -> dict:
    """Runs as the staff user: their firm's access rules apply."""
    load_case(conn, case_id)
    # Newest answer per field, including rejected ones (so the firm sees what it rejected)
    facts = conn.execute(
        """
        select distinct on (f.field) f.id, f.field, f.value, f.source_quote, f.source_type::text as source_type, f.status::text as status,
               f.created_at, f.verified_at, m.full_name as verified_by, p.role::text as about,
               (select body from verdikt.intake_messages im
                 where im.agent_run_id = f.created_by_run and im.sender = 'client' limit 1) as reply
        from verdikt.facts f
        left join verdikt.firm_members m on m.user_id = f.verified_by and m.firm_id = f.firm_id
        left join verdikt.case_people p on p.id = f.person_id
        where f.case_id = %s and f.source_type in ('client_answer', 'attorney') and f.status <> 'superseded'
          and f.field not like 'followup.%%'  -- follow-up answers are checked in the Forms tab
          and f.field not like 'form.%%'
        order by f.field, f.created_at desc
        """,
        (case_id,),
    ).fetchall()
    messages = conn.execute(
        "select m.id, m.person_id, p.role::text as role, p.full_name, m.sender, m.question_id, m.body, m.outcome, m.created_at "
        "from verdikt.intake_messages m join verdikt.case_people p on p.id = m.person_id "
        "where m.case_id = %s order by m.created_at, m.id",
        (case_id,),
    ).fetchall()

    by_field = {f["field"]: f for f in facts}
    live = {k: f["value"] for k, f in by_field.items() if f["status"] != "rejected"}
    closed = {m["question_id"] for m in messages if m["sender"] == "client" and m["outcome"] == "unclear"}
    complete = any(m["outcome"] == "complete" for m in messages)
    started = any(m["sender"] == "client" for m in messages)

    questions = []
    for q in QUESTIONS:
        if not applies(q, live):
            continue
        rows = []
        for name in tuple(f.name for f in q.fields) + EXTRA_FIELDS.get(q.id, ()):
            f = by_field.get(name)
            if f:
                rows.append({
                    "id": f["id"], "field": name, "label": FIELD_LABELS.get(name, name),
                    "value": f["value"], "display": value_label(f["value"]), "quote": f["source_quote"],
                    "reply": f["reply"], "status": f["status"], "verified_by": f["verified_by"],
                    "verified_at": f["verified_at"], "by_firm": f["source_type"] == "attorney",
                })
        missing = missing_required(q, live)
        state = "answered" if not missing else ("unclear" if q.id in closed else "waiting")
        questions.append({"id": q.id, "label": QUESTION_LABELS[q.id], "state": state, "facts": rows, "fields": [
            {"field": f.name, "label": FIELD_LABELS.get(f.name, f.name), "kind": f.kind, "needed": f.name in missing,
             "options": [{"value": o, "label": value_label(o)} for o in (f.options or (("yes", "no", "unknown") if f.kind == "yesno" else ()))]}
            for f in q.fields]})

    # Flags come from every answer the client gave, rejected ones included:
    # rejecting "yes, I was arrested" must never make the warning disappear.
    codes = set(compute_flags({k: f["value"] for k, f in by_field.items()}))
    # The client's own earlier "yes" stays a warning after the firm corrects the answer.
    codes |= set(compute_flags({r["field"]: r["value"] for r in conn.execute(
        "select distinct on (o.field) o.field, o.value from verdikt.facts o join verdikt.facts n on n.supersedes = o.id "
        "where o.case_id = %s and o.source_type = 'client_answer' and n.source_type = 'attorney' "
        "and o.value <> '\"unknown\"'::jsonb and o.field not like 'followup.%%' order by o.field, o.created_at desc",
        (case_id,)).fetchall()}))
    # Risk words in the client's own messages, when no answer says "yes" to it.
    for m in messages:
        if m["sender"] == "client" and guards.unrecorded_risk(m["question_id"], m["body"], codes):
            codes.add("risk_not_recorded")
    # The AI could not place the client's words about an arrest or a visa problem. Kept even if a later reply says "no".
    if conn.execute("select 1 from verdikt.agent_runs where case_id = %s and agent = 'intake' "
                    "and output -> 'flags' ? 'history_unclear' limit 1", (case_id,)).fetchone():
        codes.add("history_unclear")
    # Replies in which the client corrected an earlier answer: always shown, with the words.
    corrections = conn.execute(
        "select m.id, p.full_name, m.body from verdikt.intake_messages m join verdikt.case_people p on p.id = m.person_id "
        "join verdikt.agent_runs r on r.id = m.agent_run_id where m.case_id = %s and m.sender = 'client' "
        "and r.output -> 'flags' ? 'earlier_answer_changed' order by m.created_at, m.id", (case_id,)).fetchall()
    if corrections:
        codes.add("earlier_answer_changed")
    corrected = {c["id"] for c in corrections}
    # Questions the client asked: a legal one (the client was told "your lawyer will answer it"), or a question mark inside
    # an answer. Listed until the firm has written to that client afterwards. A question about what we mean ("explain")
    # was answered on the spot.
    replied = {r["person_id"]: r["at"] for r in conn.execute(
        "select person_id, max(created_at) as at from verdikt.messages where case_id = %s and sender = 'firm' "
        "group by person_id", (case_id,)).fetchall()}
    asked = [m for m in messages if m["sender"] == "client" and m["outcome"] != "explain"
             and ((m["outcome"] == "redirect" and m["id"] not in corrected) or "?" in m["body"])
             and not (m["person_id"] in replied and replied[m["person_id"]] > m["created_at"])]
    if asked:
        codes.add("client_question")
    if any(f["status"] == "rejected" for f in facts):
        codes.add("answers_rejected")
    income = by_field.get("petitioner.annual_income")
    if income and APPROXIMATE.search(income["reply"] or income["source_quote"] or ""):
        codes.add("approximate_value")
    if closed:
        codes.add("unclear_answer")
    order = list(FLAG_LABELS)
    flags = [{"code": c, "label": FLAG_LABELS[c][0], "tone": FLAG_LABELS[c][1]}
             for c in sorted(codes, key=lambda c: order.index(c) if c in order else 99)]

    return {
        "status": "complete" if complete else ("in_progress" if started else "not_started"),
        "flags": flags,
        "client_questions": [{"id": m["id"], "full_name": m["full_name"], "body": m["body"]} for m in asked],
        "corrections": corrections,
        "questions": questions,
        "to_verify": sum(1 for f in facts if f["status"] == "proposed"),
        "messages": messages,
    }


@router.get("/cases/{case_id}/intake")
def case_intake(case_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        staff_membership(conn)
        return intake_summary(conn, case_id)


class FactReviewIn(BaseModel):
    decision: Literal["verified", "rejected"]


@router.post("/facts/{fact_id}/review")
def review_fact(fact_id: str, body: FactReviewIn, user: CurrentUser = Depends(current_user)) -> dict:
    """A person confirms an answer is right, or rejects it to follow up with the client."""
    with user_tx(user) as conn:
        staff_membership(conn)
        try:
            fact = conn.execute("select id, case_id, status::text as status from verdikt.facts where id = %s",
                                (fact_id,)).fetchone()
        except psycopg.errors.InvalidTextRepresentation:
            fact = None
        if not fact:
            raise HTTPException(status_code=404, detail="Answer not found.")
        if fact["status"] != "proposed":
            raise HTTPException(status_code=409, detail="This answer has already been reviewed.")
        conn.execute(
            "update verdikt.facts set status = %s, verified_by = auth.uid(), verified_at = now() where id = %s",
            (body.decision, fact_id),
        )
        return intake_summary(conn, fact["case_id"])


class EnterIn(BaseModel):
    field: str = Field(max_length=100)
    value: str = Field(min_length=1, max_length=500)
    note: str = Field(min_length=3, max_length=500)      # where the firm has it from, e.g. "Phone call with the client"


@router.post("/cases/{case_id}/intake/answer")
def enter_answer(case_id: str, body: EnterIn, user: CurrentUser = Depends(current_user)) -> dict:
    """The firm enters a missing answer or corrects one. Saved as the firm's own, with who, when and where it comes from.
    The client's earlier answer is kept and marked replaced."""
    note = body.note.strip()
    if len(note) < 3:
        raise HTTPException(status_code=400, detail="Say where you have this answer from.")
    value, why = check_entered(body.field, body.value.strip())
    if why:
        raise HTTPException(status_code=422, detail=why)
    with user_tx(user) as conn:
        staff_membership(conn)
        case = load_case(conn, case_id)
        if not conn.execute("select exists(select 1 from verdikt.intake_messages where case_id = %s and outcome = 'complete') as done",
                            (case_id,)).fetchone()["done"]:
            raise HTTPException(status_code=409, detail="The client is still in the interview. Wait until it is finished.")
        people = {r["role"]: r["id"] for r in conn.execute(
            "select id, role::text as role from verdikt.case_people where case_id = %s", (case_id,)).fetchall()}
        new = {body.field: value}
        if body.field == "beneficiary.current_country":
            new["beneficiary.in_united_states"] = {"United States": "yes", "unknown": "unknown"}.get(value, "no")
        for name, v in new.items():
            old = conn.execute("select id from verdikt.facts where case_id = %s and field = %s and status in ('proposed', 'verified', 'rejected') "
                               "and source_type in ('client_answer', 'attorney') order by created_at desc, id desc", (case_id, name)).fetchall()
            for o in old:
                conn.execute("update verdikt.facts set status = 'superseded' where id = %s", (o["id"],))
            conn.execute(
                "insert into verdikt.facts (case_id, firm_id, person_id, field, value, source_type, source_quote, status, supersedes, "
                "created_by_user, verified_by, verified_at) values (%s, %s, %s, %s, %s, 'attorney', %s, 'verified', %s, "
                "auth.uid(), auth.uid(), now())",
                (case_id, case["firm_id"], interview.person_for_field(name, people), name, json.dumps(v), note, old[0]["id"] if old else None))
        return intake_summary(conn, case_id)


class VerifyAllIn(BaseModel):
    # The answers the attorney saw on screen. Only these are marked, so an answer
    # that arrives after the page loaded is never approved without being seen.
    fact_ids: list[str] = Field(min_length=1, max_length=200)


@router.post("/cases/{case_id}/intake/verify-all")
def verify_all_facts(case_id: str, body: VerifyAllIn, user: CurrentUser = Depends(current_user)) -> dict:
    """The attorney confirms every answer they were shown in one step."""
    with user_tx(user) as conn:
        staff_membership(conn)
        load_case(conn, case_id)
        try:
            # The firm's access rules apply; answers from another case, or already reviewed, are left alone.
            conn.execute(
                """
                update verdikt.facts set status = 'verified', verified_by = auth.uid(), verified_at = now()
                where case_id = %s and status = 'proposed' and id = any(%s::uuid[])
                """,
                (case_id, body.fact_ids),
            )
        except psycopg.errors.InvalidTextRepresentation:
            raise HTTPException(status_code=400, detail="Some answers were not recognized. Refresh and try again.")
        return intake_summary(conn, case_id)
