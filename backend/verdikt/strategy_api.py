"""Agent 2 API: the source library, rule reviews, strategy runs and gate 1 (Confirm strategy)."""
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from verdikt.auth import CurrentUser, current_user
from verdikt.cases import case_detail, load_case, staff_membership
from verdikt.db import user_tx
from verdikt.intake.labels import FIELD_LABELS
from verdikt.legal import library, rulebook
from verdikt.strategy import run

router = APIRouter(prefix="/api/v2", tags=["strategy"])
LAWYER = ("admin", "attorney")


class ReviewIn(BaseModel):
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    decision: Literal["approved", "needs_change"]
    note: str | None = Field(default=None, max_length=2000)


class ConfirmIn(BaseModel):
    strategy_id: str
    confirmed: bool = False
    note: str | None = Field(default=None, max_length=4000)     # the lawyer's own changes, if any


class RejectIn(BaseModel):
    strategy_id: str
    note: str = Field(min_length=1, max_length=4000)            # why it was rejected


# ---------- source library (read-only) ----------

@router.get("/legal/library")
def get_library(user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        staff_membership(conn)
    lib = library.load()
    return {"sources": lib["sources"], "passages": lib["passages"]}


# ---------- rulebook and reviews ----------

def _rules_view(conn, firm_id: str) -> list[dict]:
    states = run.rule_review_state(conn, firm_id)
    lib = library.load()
    out = []
    for r in rulebook.RULES:
        out.append({
            "id": r.id, "title": r.title, "plain": r.plain, "key": r.key,
            "facts": [{"field": f, "label": FIELD_LABELS.get(f, f)} for f in r.facts],
            "sources": [{"citation": s.citation, "quote": s.quote, "passage": library.passage(s.citation, lib)}
                        for s in r.sources],
            **states[r.id],
        })
    return out


@router.get("/legal/rules")
def get_rules(user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        me = staff_membership(conn)
        return {"rules": _rules_view(conn, me["firm_id"]), "can_review": me["role"] in LAWYER,
                "problems": rulebook.validate()}


@router.post("/legal/rules/{rule_id}/reviews")
def review_rule(rule_id: str, body: ReviewIn, user: CurrentUser = Depends(current_user)) -> dict:
    rule = rulebook.BY_ID.get(rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Rule not found.")
    if body.fingerprint != rule.fingerprint():
        raise HTTPException(status_code=409, detail="This rule changed since you opened it. Reload and review it again.")
    if body.decision == "needs_change" and not (body.note and body.note.strip()):
        raise HTTPException(status_code=400, detail="Say what needs to change.")
    if rulebook.validate():
        raise HTTPException(status_code=409, detail="The rulebook does not match the source library. It cannot be approved.")
    with user_tx(user) as conn:
        me = staff_membership(conn)
        if me["role"] not in LAWYER:
            raise HTTPException(status_code=403, detail="Only an attorney or admin can review rules.")
        conn.execute(
            "insert into verdikt.rule_reviews (firm_id, rule_id, fingerprint, decision, note, reviewed_by) "
            "values (%s, %s, %s, %s, %s, auth.uid())",
            (me["firm_id"], rule_id, body.fingerprint, body.decision, (body.note or "").strip() or None))
        return {"rules": _rules_view(conn, me["firm_id"]), "can_review": True, "problems": []}


# ---------- strategy for a case ----------

def _strategy_view(conn, case_id: str, me: dict) -> dict:
    case = load_case(conn, case_id)
    state = run.strategy_state(conn, case_id)
    latest = None
    if state["latest_id"]:
        row = conn.execute("select id, snapshot, created_at from verdikt.strategies where id = %s",
                           (state["latest_id"],)).fetchone()
        latest = {"id": str(row["id"]), "created_at": row["created_at"], **row["snapshot"]}
    reviews = run.rule_review_state(conn, case["firm_id"])
    detail = case_detail(conn, case_id)
    blockers = []
    if not detail["intake"]["complete"]:
        blockers.append("The client has not finished the interview yet.")
    if detail["intake"]["to_check"]:
        n = detail["intake"]["to_check"]
        blockers.append(f"{n} interview answer{'s' if n != 1 else ''} still to check.")
    unreviewed = [r.title for r in rulebook.RULES if reviews[r.id]["state"] != "approved"]
    if unreviewed:
        n = len(unreviewed)
        blockers.append(f"{n} of {len(rulebook.RULES)} rules not reviewed yet" +
                        (": " + "; ".join(unreviewed) + "." if n <= 3 else "."))
    if latest is None:
        blockers.append("Prepare the strategy first.")
    elif state["stale"]:
        blockers.append(run.STALE_TEXT[state["stale_why"]])
    elif latest["path"]["code"] == "need_more_info":
        blockers.append("Missing answers: " + ", ".join(latest["path"]["needed_labels"]) +
                        ". Ask the client, or enter them on the Interview tab, then prepare the strategy again.")
    elif latest["path"]["code"] != "f2a_consular":
        blockers.append("The recommendation is not an F2A path: " + latest["path"]["why"])
    if state["rejected"]:
        blockers.append("You rejected this recommendation. Prepare it again after the changes.")
    return {"state": state, "strategy": latest, "blockers": blockers,
            "can_confirm": not blockers and not state["confirmed"] and me["role"] in LAWYER,
            "can_reject": latest is not None and not state["confirmed"] and not state["rejected"] and me["role"] in LAWYER,
            "is_lawyer": me["role"] in LAWYER, "rule_reviews": {k: v["state"] for k, v in reviews.items()}}


@router.get("/cases/{case_id}/strategy")
def get_strategy(case_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        me = staff_membership(conn)
        return _strategy_view(conn, case_id, me)


@router.post("/cases/{case_id}/strategy")
def prepare_strategy(case_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        staff_membership(conn)
        load_case(conn, case_id)            # 404 for another firm's case
    try:
        run.run_strategy(case_id, user.id)
    except Exception:
        raise HTTPException(status_code=500, detail="The strategy could not be prepared. Nothing was saved. Try again or tell support.")
    with user_tx(user) as conn:
        return _strategy_view(conn, case_id, staff_membership(conn))


@router.post("/cases/{case_id}/gates/strategy")
def confirm_strategy(case_id: str, body: ConfirmIn, user: CurrentUser = Depends(current_user)) -> dict:
    """Gate 1: a lawyer confirms the latest strategy."""
    with user_tx(user) as conn:
        me = staff_membership(conn)
        if me["role"] not in LAWYER:
            raise HTTPException(status_code=403, detail="Only an attorney or admin can confirm the strategy.")
        view = _strategy_view(conn, case_id, me)
        if view["state"]["latest_id"] != body.strategy_id:
            raise HTTPException(status_code=409, detail="A newer strategy exists. Review the latest one.")
        if view["state"]["confirmed"]:
            raise HTTPException(status_code=409, detail="This strategy is already confirmed.")
        if view["blockers"]:
            raise HTTPException(status_code=409, detail=view["blockers"][0])
        if not body.confirmed:
            raise HTTPException(status_code=400, detail="Tick the box to confirm you reviewed the answers and this strategy.")
        case = load_case(conn, case_id)
        note = (body.note or "").strip() or "Accepted as recommended."
        try:
            conn.execute(
                "insert into verdikt.gate_decisions (case_id, firm_id, gate, decision, note, decided_by, strategy_id) "
                "values (%s, %s, 'strategy', 'approved', %s, auth.uid(), %s)",
                (case_id, case["firm_id"], note, body.strategy_id))
        except psycopg.errors.InsufficientPrivilege:
            raise HTTPException(status_code=403, detail="Your role cannot confirm the strategy.")
        return _strategy_view(conn, case_id, me)


@router.post("/cases/{case_id}/gates/strategy/reject")
def reject_strategy(case_id: str, body: RejectIn, user: CurrentUser = Depends(current_user)) -> dict:
    """Gate 1: a lawyer rejects the recommendation and says why (kept on the record)."""
    if not body.note.strip():
        raise HTTPException(status_code=400, detail="Say why you reject it.")
    with user_tx(user) as conn:
        me = staff_membership(conn)
        if me["role"] not in LAWYER:
            raise HTTPException(status_code=403, detail="Only an attorney or admin can reject the strategy.")
        view = _strategy_view(conn, case_id, me)
        if view["state"]["latest_id"] != body.strategy_id:
            raise HTTPException(status_code=409, detail="A newer strategy exists. Review the latest one.")
        if not view["can_reject"]:
            raise HTTPException(status_code=409, detail="This strategy is already decided.")
        case = load_case(conn, case_id)
        conn.execute(
            "insert into verdikt.gate_decisions (case_id, firm_id, gate, decision, note, decided_by, strategy_id) "
            "values (%s, %s, 'strategy', 'returned', %s, auth.uid(), %s)",
            (case_id, case["firm_id"], body.note.strip(), body.strategy_id))
        return _strategy_view(conn, case_id, me)
