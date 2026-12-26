"""The intake interview: which question comes next, and saving each answer.

The workflow is code; only reading one reply is AI (reader.read_answer).

  * Questions go in a fixed order. A question is skipped when it does not
    apply or its required facts are already known.
  * At most two follow-ups per question. After that the question is marked
    "unclear" for the attorney and the interview moves on (contract rule 5).
  * Facts are saved as "proposed", with the client's exact words and the AI
    run that read them. Only firm staff can verify them.
  * The interview is per case: if both spouses are invited, whoever answers
    first fills the facts, and each sees only their own conversation.
  * Once finished, the interview stays finished. Staff follow up on anything
    they reject.

Every function that writes takes a service connection (service_tx). The
caller must already have checked who the client is (intake_api.py).
"""
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone

import psycopg

from llm_gateway import model_for
from verdikt.intake.questions import BY_ID, QUESTIONS, Question, applies, missing_required
from verdikt.intake.reader import ReadResult, read_answer

FOLLOWUP_LIMIT = 2
MAX_REPLY_CHARS = 2000

WELCOME = ("Hello {name}. I will ask you a few short questions about your case, one at a time. "
           "Please answer in your own words. Your law firm will check every answer.")
DONE = ("Thank you, that was the last question. Your law firm will read your answers "
        "and contact you about the next step.")
UNCLEAR = "Thank you. Your lawyer will go over this question with you later. Let's go on."
FROM_INTERVIEW = "Question I asked during the interview: "
CORRECTION = "Correction I gave during the interview: "
CORRECTION_SEEN = "Thank you for telling us. Your law firm will see this and correct your earlier answer."
ALREADY_ANSWERED = "Thank you. That question has already been answered for your case. Here is the next one."


# ---------------------------------------------------------------------------
# Pure logic (tested without a database)
# ---------------------------------------------------------------------------
def next_question(facts: dict, closed: set[str]) -> Question | None:
    """First question that applies, is not closed as unclear, and still has missing required facts."""
    for q in QUESTIONS:
        if q.id in closed or not applies(q, facts):
            continue
        if missing_required(q, facts):
            return q
    return None


def progress(question: Question | None, facts: dict) -> dict:
    """'Question 3 of 8' for the client."""
    applicable = [q for q in QUESTIONS if applies(q, facts)]
    number = applicable.index(question) + 1 if question in applicable else len(applicable)
    return {"number": number, "total": len(applicable)}


def person_for_field(field: str, people: dict) -> str | None:
    """Which person a fact is about: 'petitioner.x' -> petitioner, 'marriage.x' -> nobody in particular."""
    who = field.split(".", 1)[0]
    return people.get(who)


# ---------------------------------------------------------------------------
# State from the database
# ---------------------------------------------------------------------------
@dataclass
class CaseState:
    facts: dict            # field -> value (current, not rejected)
    fact_rows: dict        # field -> current fact row
    closed: set            # question ids left unclear
    followups: dict        # question id -> follow-ups already asked
    complete: bool


def load_state(conn: psycopg.Connection, case_id) -> CaseState:
    rows = conn.execute(
        "select id, field, value, status::text as status from verdikt.current_facts where case_id = %s", (case_id,)
    ).fetchall()
    msgs = conn.execute(
        "select question_id, outcome from verdikt.intake_messages where case_id = %s and sender = 'client'", (case_id,)
    ).fetchall()
    complete = conn.execute(
        "select exists(select 1 from verdikt.intake_messages where case_id = %s and outcome = 'complete') as done",
        (case_id,),
    ).fetchone()["done"]
    followups: dict = {}
    for m in msgs:
        if m["outcome"] == "followup":
            followups[m["question_id"]] = followups.get(m["question_id"], 0) + 1
    return CaseState(
        facts={r["field"]: r["value"] for r in rows},
        fact_rows={r["field"]: r for r in rows},
        closed={m["question_id"] for m in msgs if m["outcome"] == "unclear"},
        followups=followups,
        complete=complete,
    )


def _add_message(conn, person: dict, sender: str, question_id: str, body: str, outcome: str | None, run_id=None) -> None:
    conn.execute(
        "insert into verdikt.intake_messages (case_id, firm_id, person_id, sender, question_id, body, outcome, agent_run_id) "
        "values (%s, %s, %s, %s, %s, %s, %s, %s)",
        (person["case_id"], person["firm_id"], person["id"], sender, question_id, body, outcome, run_id),
    )


def _ask_next(conn, person: dict, state: CaseState, lead: str = "") -> None:
    """Send the next question, or finish the interview."""
    q = next_question(state.facts, state.closed)
    if q is None:
        _add_message(conn, person, "assistant", "done", DONE, "complete")
        # The case's step follows by itself (backend/verdikt/workflow.py).
        state.complete = True
        return
    text = f"{lead} {q.ask[person['role']]}".strip()
    _add_message(conn, person, "assistant", q.id, text, "asked")


def _last_assistant(conn, person: dict) -> dict | None:
    return conn.execute(
        "select question_id, body from verdikt.intake_messages where person_id = %s and sender = 'assistant' "
        "order by created_at desc, id desc limit 1",
        (person["id"],),
    ).fetchone()


def last_asked(conn, person: dict) -> str | None:
    row = _last_assistant(conn, person)
    return row["question_id"] if row else None


def start(conn: psycopg.Connection, person: dict) -> None:
    """First visit: say hello and ask the first open question. Does nothing if already started or finished."""
    state = load_state(conn, person["case_id"])
    if state.complete or last_asked(conn, person):
        return
    first_name = person["full_name"].split(" ")[0]
    _add_message(conn, person, "assistant", "welcome", WELCOME.format(name=first_name), "asked")
    _ask_next(conn, person, state)


# ---------------------------------------------------------------------------
# One reply
# ---------------------------------------------------------------------------
def _save_facts(conn, person: dict, people: dict, state: CaseState, result: ReadResult, run_id) -> None:
    for name, fact in result.facts.items():
        old = state.fact_rows.get(name)
        if old is not None and old["value"] == fact["value"]:
            continue  # same answer again: nothing new to record
        new_id = conn.execute(
            "insert into verdikt.facts (case_id, firm_id, person_id, field, value, source_type, source_quote, "
            "supersedes, created_by_run) values (%s, %s, %s, %s, %s, 'client_answer', %s, %s, %s) returning id",
            (person["case_id"], person["firm_id"], person_for_field(name, people), name,
             json.dumps(fact["value"]), fact["quote"], old["id"] if old else None, run_id),
        ).fetchone()["id"]
        if old is not None:
            # A correction never overwrites: the earlier fact is kept and marked superseded.
            conn.execute("update verdikt.facts set status = 'superseded' where id = %s", (old["id"],))
        state.facts[name] = fact["value"]
        state.fact_rows[name] = {"id": new_id, "field": name, "value": fact["value"], "status": "proposed"}


def _record_run(conn, person: dict, question_id: str, started: datetime, result: ReadResult) -> str:
    provider, model = model_for("intake")
    failed = result.outcome == "failed"
    return conn.execute(
        "insert into verdikt.agent_runs (case_id, firm_id, agent, model, status, input, output, error, started_at, finished_at) "
        "values (%s, %s, 'intake', %s, %s, %s, %s, %s, %s, now()) returning id",
        (person["case_id"], person["firm_id"], f"{provider}/{model}", "failed" if failed else "succeeded",
         json.dumps({"question_id": question_id, "respondent": person["role"]}),
         json.dumps({"outcome": result.outcome, "facts": result.facts, "flags": result.flags,
                     "rejected": result.rejected}, default=str),
         ("; ".join(r.get("reason", "") for r in result.rejected) or "reader failed") if failed else None,
         started),
    ).fetchone()["id"]


def reply(conn: psycopg.Connection, person: dict, text: str) -> None:
    """Handle one client reply. The caller holds a lock on the case (one reply at a time per case)."""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text).strip()
    state = load_state(conn, person["case_id"])
    if state.complete:
        raise InterviewFinished()

    people = {r["role"]: r["id"] for r in conn.execute(
        "select id, role::text as role from verdikt.case_people where case_id = %s", (person["case_id"],)).fetchall()}
    current = next_question(state.facts, state.closed)
    last = _last_assistant(conn, person)
    asked = last["question_id"] if last else None

    if current is None:
        _add_message(conn, person, "client", asked or "done", text, None)
        _ask_next(conn, person, state)
        return
    if asked != current.id:
        # The other spouse answered this question meanwhile. Do not read the reply against the wrong question.
        _add_message(conn, person, "client", asked or current.id, text, None)
        _ask_next(conn, person, state, ALREADY_ANSWERED)
        return

    started = datetime.now(timezone.utc)
    # The reader also sees the assistant's last message, so a short reply to a follow-up keeps its meaning.
    result = read_answer(current.id, person["role"], text, known=state.facts, asked=last["body"])
    run_id = _record_run(conn, person, current.id, started, result)
    # The client corrected an earlier answer. A person changes it, never the AI: the words go to the firm, and the client is told.
    corrected = "earlier_answer_changed" in result.flags
    if corrected:
        _pass_on(conn, person, CORRECTION + text)

    if result.outcome == "followup" and state.followups.get(current.id, 0) >= FOLLOWUP_LIMIT:
        # Third incomplete answer: keep what was read, mark the rest unclear, move on.
        _save_facts(conn, person, people, state, result, run_id)
        _add_message(conn, person, "client", current.id, text, "unclear", run_id)
        state.closed.add(current.id)
        _ask_next(conn, person, state, f"{CORRECTION_SEEN} {UNCLEAR}" if corrected else UNCLEAR)
        return

    _save_facts(conn, person, people, state, result, run_id)
    _add_message(conn, person, "client", current.id, text, result.outcome, run_id)
    if result.outcome == "recorded":
        _ask_next(conn, person, state, CORRECTION_SEEN if corrected else "Thank you.")
    else:
        # followup / explain / redirect / failed: stay on the same question
        if result.outcome == "redirect" and not corrected:
            _pass_on(conn, person, FROM_INTERVIEW + text)
        message = f"{CORRECTION_SEEN} {result.message.removeprefix('Thank you. ')}" if corrected else result.message
        _add_message(conn, person, "assistant", current.id, message, result.outcome)


def _pass_on(conn, person: dict, text: str) -> None:
    """The client is told that the lawyer will answer a question, or that the firm will see a correction. So it goes to the firm:
    into Messages, in the client's own words, unread, where the firm replies."""
    conn.execute(
        "insert into verdikt.messages (case_id, firm_id, person_id, sender, sender_user_id, body) "
        "select case_id, firm_id, id, 'client', portal_user_id, %s from verdikt.case_people "
        "where id = %s and portal_user_id is not null", (text, person["id"]))


class InterviewFinished(Exception):
    pass
