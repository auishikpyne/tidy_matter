"""Forms tab: the prepared answers, the lawyer's confirmations, and the filled PDF (Agent 5).

Answers are facts: a confirmation is a verified fact "form.<form>.<question>" from the attorney.
The "form." prefix keeps them out of the strategy's facts (strategy/engine.py).
A change adds a new fact and marks the old one superseded. See docs/agents/05-forms.md.
"""
import json
import re

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from verdikt.auth import CurrentUser, current_user
from verdikt.cases import load_case, staff_membership
from verdikt.db import user_tx
from verdikt.forms import FORMS, form_for
from verdikt.forms import agree, engine
from verdikt.forms.by_hand import by_hand
from verdikt.forms.left import left_to_fill
from verdikt.forms.spec import Form, clean
from verdikt.strategy.run import strategy_state

router = APIRouter(prefix="/api/v2", tags=["forms"])


def _prefix(form: Form) -> str:
    return f"form.{form.id}."


def _ready(conn, case_id: str) -> str | None:
    """Why the forms cannot be prepared yet, or None."""
    st = strategy_state(conn, case_id)
    if not st["confirmed"] or st["stale"]:
        return "Accept the strategy first (Strategy tab)."
    return None


def _inputs(conn, case_id: str, form: Form) -> tuple[dict, dict, list, dict]:
    confirmed = {}
    for r in conn.execute(
            "select f.field, f.value, f.source_quote, f.verified_at, coalesce(m.full_name, 'a colleague') as by "
            "from verdikt.facts f join verdikt.cases c on c.id = f.case_id "
            "left join verdikt.firm_members m on m.user_id = f.verified_by and m.firm_id = c.firm_id "
            "where f.case_id = %s and f.field like %s and f.status = 'verified' and f.source_type = 'attorney' "
            "order by f.created_at", (case_id, _prefix(form) + "%")).fetchall():
        confirmed[r["field"][len(_prefix(form)):]] = {"value": r["value"], "source": r["source_quote"],
                                                    "by": r["by"], "at": r["verified_at"]}
    # Interview answers the lawyer marked correct, and the client's follow-up answers (still to be checked:
    # they are only suggestions until the lawyer confirms each form answer).
    given = conn.execute(
        "select field, value, greatest(created_at, verified_at) as at from verdikt.facts where case_id = %s and ("
        "  (source_type in ('client_answer', 'attorney') and status = 'verified' and field not like 'form.%%'"
        "   and field not like 'followup.%%')"
        "  or (source_type = 'client_answer' and status = 'proposed' and field like 'followup.%%')"
        ") order by created_at", (case_id,)).fetchall()
    interview = {r["field"]: r["value"] for r in given}
    interview_at = {r["field"]: r["at"] for r in given}
    readings = conn.execute(
        "select f.field, f.value, f.confidence::float as confidence, d.original_filename as filename, "
        "greatest(f.created_at, f.verified_at, d.reviewed_at) as at "
        "from verdikt.facts f join verdikt.documents d on d.id = f.source_document_id "
        "where f.case_id = %s and f.source_type = 'document' and f.status in ('proposed', 'verified') "
        "and d.review_status = 'verified' and d.withdrawn_at is null order by d.uploaded_at, f.field",
        (case_id,)).fetchall()
    return confirmed, interview, readings, interview_at


def views(conn, case_id: str, case_type: str) -> tuple[list[dict], list[str]]:
    """Every form of the case, and where two places state the same fact differently (agree.py)."""
    forms = FORMS.get(case_type, ())
    out = [_view(conn, case_id, f) for f in forms]
    return out, agree.mark(case_type, {f.id: f for f in forms}, {v["id"]: v["questions"] for v in out})


def _one(conn, case: dict, form: Form) -> dict:
    return next(v for v in views(conn, case["id"], case["case_type"])[0] if v["id"] == form.id)


def _view(conn, case_id: str, form: Form) -> dict:
    out = {"id": form.id, "name": form.name, "edition": form.edition, "not_ready": _ready(conn, case_id),
           "questions": [], "counts": {}, "by_hand": [], "left_to_fill": left_to_fill(form)}
    if out["not_ready"]:
        return out
    inputs = _inputs(conn, case_id, form)
    rows = engine.answers(form, *inputs)
    out["questions"] = rows
    out["by_hand"] = by_hand(form, rows, inputs[1])
    out["counts"] = {s: sum(r["state"] == s for r in rows) for s in ("confirmed", "suggested", "differs", "missing")}
    return out


def _form(conn, case_id: str, form_id: str) -> tuple[dict, Form]:
    case = load_case(conn, case_id)
    form = form_for(case["case_type"], form_id)
    if not form:
        raise HTTPException(status_code=404, detail="This form is not prepared for this kind of case.")
    return case, form


@router.get("/cases/{case_id}/forms")
def list_forms(case_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    with user_tx(user) as conn:
        staff_membership(conn)
        case = load_case(conn, case_id)
        return {"forms": views(conn, case_id, case["case_type"])[0]}


class AnswerIn(BaseModel):
    key: str = Field(max_length=100)
    value: str = Field(max_length=500)     # "" = leave blank (only for "if any" questions)
    keep: bool = False                     # keep this answer although a source says something else
    seen: list[str] | None = Field(default=None, max_length=50)   # the source values the screen showed


def _save(conn, case: dict, form: Form, q, value: str, rows: list[dict], keep: bool = False) -> None:
    """Save one confirmed answer as a verified attorney fact. Where it came from is worked out here."""
    row = next(r for r in rows if r["key"] == q.key)
    from_sources = [c["source"] for c in row["candidates"] if c["value"].casefold() == value.casefold()]
    other = [f"{c['shown'] or 'blank'} ({c['source']})" for c in row["candidates"] if c["value"].casefold() != value.casefold()]
    source = f"{engine.KEPT}. Another source says: {', '.join(dict.fromkeys(other))}" if keep and other else ("Confirmed from: " + " · ".join(dict.fromkeys(from_sources))) if from_sources \
        else "Left blank by the lawyer" if value == "" else "Entered by the lawyer"
    field = _prefix(form) + q.key
    old = conn.execute("select id from verdikt.facts where case_id = %s and field = %s and status = 'verified' "
                       "and source_type = 'attorney' order by created_at desc limit 1", (case["id"], field)).fetchone()
    if old:
        conn.execute("update verdikt.facts set status = 'superseded' where id = %s", (old["id"],))
    conn.execute(
        "insert into verdikt.facts (case_id, firm_id, field, value, source_type, source_quote, status, supersedes, "
        "created_by_user, verified_by, verified_at) values (%s, %s, %s, %s, 'attorney', %s, 'verified', %s, "
        "auth.uid(), auth.uid(), now())",
        (case["id"], case["firm_id"], field, json.dumps(value), source, old["id"] if old else None))


def _open(conn, case_id: str, form_id: str) -> tuple[dict, Form]:
    staff_membership(conn)
    case, form = _form(conn, case_id, form_id)
    if why := _ready(conn, case_id):
        raise HTTPException(status_code=409, detail=why)
    return case, form


@router.post("/cases/{case_id}/forms/{form_id}/answers")
def confirm_answer(case_id: str, form_id: str, body: AnswerIn, user: CurrentUser = Depends(current_user)) -> dict:
    """The lawyer confirms or types one answer."""
    with user_tx(user) as conn:
        case, form = _open(conn, case_id, form_id)
        q = form.question(body.key)
        if not q:
            raise HTTPException(status_code=404, detail="Unknown question.")
        if q.fixed:
            raise HTTPException(status_code=409, detail="This answer follows from the case type.")
        raw = re.sub(r"\s+", " ", body.value).strip()
        if why := engine.problem(form, q, raw):
            raise HTTPException(status_code=422, detail=why)
        value = "" if raw == "" else clean(q, raw)
        rows = engine.answers(form, *_inputs(conn, case_id, form))
        row = next(r for r in rows if r["key"] == q.key)
        if body.seen is not None and set(body.seen) != {c["value"] for c in row["candidates"]}:
            raise HTTPException(status_code=409, detail="A source changed since you opened this page. Refresh and look again.")
        if body.keep and (row["state"] != "confirmed" or row["value"] != value):
            raise HTTPException(status_code=409, detail="This answer changed since you opened this page. Refresh and look again.")
        _save(conn, case, form, q, value, rows, body.keep)
        return _one(conn, case, form)


class BulkIn(BaseModel):
    keys: list[str] = Field(max_length=300)


@router.post("/cases/{case_id}/forms/{form_id}/answers/bulk")
def confirm_suggestions(case_id: str, form_id: str, body: BulkIn, user: CurrentUser = Depends(current_user)) -> dict:
    """Confirm several suggestions at once (e.g. one part of the form). Only answers whose sources all agree
    ("suggested") and that fit the form are confirmed; the rest stay for the lawyer, one by one."""
    with user_tx(user) as conn:
        case, form = _open(conn, case_id, form_id)
        rows = engine.answers(form, *_inputs(conn, case_id, form))
        by_key = {r["key"]: r for r in rows}
        done, skipped = 0, 0
        for key in dict.fromkeys(body.keys):
            q, row = form.question(key), by_key.get(key)
            if not q or row["state"] != "suggested" or engine.problem(form, q, row["value"]):
                skipped += 1
                continue
            _save(conn, case, form, q, row["value"], rows)
            done += 1
        return {**_one(conn, case, form), "bulk": {"confirmed": done, "skipped": skipped}}


DRAFT = "DRAFT: not approved for filing"
CHANGED = "CHANGED AFTER APPROVAL: not approved for filing"


@router.get("/cases/{case_id}/forms/{form_id}/pdf")
def form_pdf(case_id: str, form_id: str, version: str = "current", user: CurrentUser = Depends(current_user)) -> Response:
    """The official PDF with the confirmed answers only. Every box is read back before it is given.

    version=current   the answers as they are now. Unmarked only while the approval for filing counts.
    version=approved  the answers exactly as the lawyer last approved them, from the frozen package.
    """
    from verdikt import filing               # filing reads this module's view
    if version not in ("current", "approved"):
        raise HTTPException(status_code=422, detail="Unknown version.")
    with user_tx(user) as conn:
        staff_membership(conn)
        case, form = _form(conn, case_id, form_id)
        if version == "approved":
            rows, stamp, mark = filing.approved_rows(conn, case_id, form), None, "Approved "
            if rows is None:
                raise HTTPException(status_code=409, detail="There is no approved version of this form.")
        else:
            view = _view(conn, case_id, form)
            if view["not_ready"]:
                raise HTTPException(status_code=409, detail=view["not_ready"])
            rows = view["questions"]
            state = filing.summary(conn, case_id)
            stamp, mark = ((None, "Approved ") if state["valid"] else
                           (CHANGED, "Not approved changed ") if state["approved"] else (DRAFT, "Draft "))
    if bad := [r for r in rows if r["state"] == "confirmed" and r.get("problem")]:
        raise HTTPException(status_code=409, detail=f"{bad[0]['item']} {bad[0]['label']}: {bad[0]['problem']}")
    try:
        data = engine.fill(form, rows, stamp)
    except engine.FormFillError as e:
        print(f"[forms] fill check failed for case {case_id}: {e}")
        raise HTTPException(status_code=500, detail="The form could not be filled correctly, so no PDF was made. "
                                                    "Please tell support.") from e
    name = re.sub(r"[^A-Za-z0-9]+", "-", f"{mark}{form.name} {case['title']}").strip("-")
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{name}.pdf"', "Cache-Control": "no-store"})
