"""Gate 3: the final review and the lawyer's approval for filing. Code only, no AI.

See docs/gate-3-final-filing.md.

    gather(conn, case_id)   everything the checklist needs, read as the staff user (their firm's rules apply)
    assess(inputs)          the checklist, what is listed but not blocking, and the package fingerprint (pure)
    approval(conn, ...)     the latest decision, and whether it still counts (same package, still ready)

Tidy Matter never files with USCIS: the lawyer files.
"""
import hashlib
import json

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from verdikt import crossmatch
from verdikt.auth import CurrentUser, current_user
from verdikt.db import user_tx
from verdikt.forms import FORMS
from verdikt.forms import engine as form_engine
from verdikt.strategy.run import strategy_state

router = APIRouter(prefix="/api/v2", tags=["filing"])

LAWYER = ("admin", "attorney")
ITEM_STATE = {"requested": "not uploaded yet", "uploaded": "not accepted yet", "rejected": "sent back to the client"}
DETAIL_STATE = {crossmatch.DIFFERS: "the values differ", crossmatch.CHECK: "the names must be compared by hand"}


# ---------------------------------------------------------------------------
# The rules (pure)
# ---------------------------------------------------------------------------

def _line(id_: str, label: str, problems: list[str], tab: str) -> dict:
    return {"id": id_, "label": label, "ok": not problems, "problems": problems, "tab": tab}


def _form_line(f: dict) -> tuple[dict, dict]:
    """One form: the checklist line, and what is listed for the lawyer (not blocking)."""
    label = f"{f['name']}: every answer confirmed"
    if f["not_ready"]:
        return _line(f"form_{f['id']}", label, [f["not_ready"]], "forms"), {}
    rows = f["questions"]
    to_confirm = sum(1 for r in rows if r["state"] == "suggested")
    differ = sum(1 for r in rows if r["state"] == "differs")
    missing = sum(1 for r in rows if r["state"] == "missing" and not r["optional"])
    blank = sum(1 for r in rows if r["state"] == "missing" and r["optional"])
    again = sum(1 for r in rows if r.get("sources_differ"))
    unfit = [r for r in rows if r["state"] == "confirmed" and r.get("problem")]
    problems = []
    if to_confirm:
        problems.append(f"{to_confirm} suggested answer{'s' if to_confirm != 1 else ''} to confirm.")
    if differ:
        problems.append(f"{differ} answer{'s' if differ != 1 else ''} where the sources disagree: pick the right value.")
    if missing:
        problems.append(f"{missing} required answer{'s' if missing != 1 else ''} with no value yet.")
    if again:
        problems.append(f"{again} confirmed answer{'s' if again != 1 else ''} to check again: a source says something else.")
    problems += [f"{r['item']} {r['label']}: {r['problem']}" for r in unfit]
    if not problems and f.get("pdf_error"):
        problems.append(f["pdf_error"])
    return _line(f"form_{f['id']}", label, problems, "forms"), {"form": f["name"], "left_blank": blank,
                                                                  "boxes_by_hand": f["unmapped"],
                                                                  "to_add": f.get("by_hand", []),
                                                                  "left_to_fill": f.get("left_to_fill", [])}


def assess(i: dict) -> dict:
    """The checklist for one case. `i` comes from gather(); this function reads nothing else."""
    lines = []

    problems = []
    if not i["intake"]["complete"]:
        problems.append("The client has not finished the interview.")
    if i["intake"]["to_check"]:
        n = i["intake"]["to_check"]
        problems.append(f"{n} interview answer{'s' if n != 1 else ''} still to check.")
    lines.append(_line("interview", "Interview finished and every answer checked", problems, "interview"))

    s = i["strategy"]
    problems = []
    if not s["confirmed"]:
        problems.append("The strategy is not confirmed.")
    elif s["stale"]:
        problems.append(("The law rules changed" if s.get("stale_why") == "rules" else "Checked answers changed") +
                        " after the strategy was confirmed: prepare and confirm it again.")
    lines.append(_line("strategy", "Strategy confirmed and up to date", problems, "strategy"))

    problems = []
    if not i["document_list_sent"]:
        problems.append("The document list has not been sent to the client.")
    waiting = {d["item"] for d in i["pending_documents"]}
    for it in i["items"]:
        # A file that waits for review is listed once, below.
        if it["required"] and it["status"] != "accepted" and not (it["status"] == "uploaded" and it["name"] in waiting):
            problems.append(f"{it['name']} for {it['person']}: {ITEM_STATE.get(it['status'], it['status'])}.")
    for d in i["pending_documents"]:
        problems.append(f"{d['filename']} ({d['item']}) is waiting for your review.")
    lines.append(_line("documents", "Every needed document accepted", problems, "documents"))

    problems = []
    for c in i["details"]:
        if c["needs_review"] and not c["review"]:
            why = c.get("why") or DETAIL_STATE.get(c["result"], "a reading was not sure")
            problems.append(f"{c['title']} ({c['role']}): {why}. Look at it and add a note.")
    lines.append(_line("details", "Every difference in the details looked at", problems, "documents"))

    listed = []
    for f in i["forms"]:
        line, info = _form_line(f)
        lines.append(line)
        if info:
            listed.append(info)

    # One fact, two places on the forms: they must say the same.
    waiting_forms = ["The forms are not prepared yet."] if any(f["not_ready"] for f in i["forms"]) else []
    lines.append(_line("same_answers", "The forms agree with each other", waiting_forms or i["forms_differ"], "forms"))

    not_compared = [f"{c['title']} ({c['role']})" for c in i["details"]
                    if c["result"] == crossmatch.NOT_ENOUGH and not c["needs_review"]]
    return {"lines": lines, "ready": all(l["ok"] for l in lines), "forms_listed": listed,
            "not_compared": not_compared, "package": package(i)}


def package(i: dict) -> dict:
    """What an approval covers. Any change to it ends the approval."""
    return {
        "strategy_id": i["strategy"]["latest_id"],
        "forms": {f["id"]: {"edition": f["edition"],
                            "answers": {r["key"]: r["value"] for r in f["questions"] if r["state"] == "confirmed"}}
                  for f in i["forms"]},
        "documents": sorted([d["id"], d["review_status"]] for d in i["documents"]),
        "details": sorted([c["id"], c["result"], c["values_hash"], c["review"]["id"] if c["review"] else None]
                          for c in i["details"]),
        "interview_to_check": i["intake"]["to_check"],
    }


def fingerprint(pkg: dict) -> str:
    return hashlib.sha256(json.dumps(pkg, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


# ---------------------------------------------------------------------------
# Reading the case
# ---------------------------------------------------------------------------

def gather(conn: psycopg.Connection, case_id: str, with_pdf: bool = False) -> dict:
    """Everything assess() needs. With with_pdf, each ready form is also filled and read back."""
    from verdikt.forms_api import views as form_views   # the Forms tab's own view, so both always agree
    case = conn.execute("select case_type from verdikt.cases where id = %s", (case_id,)).fetchone()
    intake = conn.execute(
        "select exists (select 1 from verdikt.intake_messages where case_id = %(c)s and outcome = 'complete') as complete, "
        "(select count(*) from verdikt.facts where case_id = %(c)s and source_type = 'client_answer' and status = 'proposed' "
        "and field not like 'followup.%%') as to_check", {"c": case_id}).fetchone()
    doclist = conn.execute(
        "select decision::text as decision from verdikt.gate_decisions where case_id = %s and gate = 'document_list' "
        "order by decided_at desc limit 1", (case_id,)).fetchone()
    items = conn.execute(
        "select i.name, i.required, i.status::text as status, p.full_name as person "
        "from verdikt.checklist_items i join verdikt.case_people p on p.id = i.person_id "
        "where i.case_id = %s and i.status <> 'waived' order by p.role desc, i.created_at, i.id", (case_id,)).fetchall()
    documents = conn.execute(
        "select d.id::text as id, d.original_filename as filename, d.review_status::text as review_status, "
        "coalesce(i.name, 'Other document') as item "
        "from verdikt.documents d left join verdikt.checklist_items i on i.id = d.checklist_item_id "
        "where d.case_id = %s and d.submitted_at is not null and d.withdrawn_at is null "
        "order by d.uploaded_at, d.id", (case_id,)).fetchall()
    forms = []
    prepared, forms_differ = form_views(conn, case_id, case["case_type"])
    for form, v in zip(FORMS.get(case["case_type"], ()), prepared):
        f = {"id": form.id, "name": v["name"], "edition": v["edition"], "not_ready": v["not_ready"],
             "questions": v["questions"], "unmapped": form_engine.unhandled_boxes(form), "pdf_error": None,
             "by_hand": v["by_hand"], "left_to_fill": v["left_to_fill"]}
        ready = not v["not_ready"] and all(r["state"] == "confirmed" or (r["state"] == "missing" and r["optional"])
                                           for r in v["questions"])
        if with_pdf and ready:
            try:
                form_engine.fill(form, v["questions"])
            except form_engine.FormFillError as e:
                print(f"[filing] read-back failed for case {case_id}, form {form.id}: {e}")
                f["pdf_error"] = "The filled PDF did not read back correctly. Please tell support."
        forms.append(f)
    return {
        "intake": {"complete": intake["complete"], "to_check": intake["to_check"]},
        "strategy": strategy_state(conn, case_id),
        "document_list_sent": bool(doclist and doclist["decision"] == "approved"),
        "items": items,
        "documents": documents,
        "pending_documents": [d for d in documents if d["review_status"] not in ("verified", "rejected")],
        "details": crossmatch.for_case(conn, case_id)["checks"],
        "forms": forms,
        "forms_differ": forms_differ,
    }


def approval(conn: psycopg.Connection, case_id: str, current_hash: str | None, ready: bool | None) -> dict | None:
    """The latest final-filing decision, and whether an approval still counts."""
    g = conn.execute(
        "select g.decision::text as decision, g.note, g.decided_at, g.package_hash, "
        "coalesce(m.full_name, 'a colleague') as decided_by "
        "from verdikt.gate_decisions g left join verdikt.firm_members m on m.user_id = g.decided_by and m.firm_id = g.firm_id "
        "where g.case_id = %s and g.gate = 'final_filing' order by g.decided_at desc limit 1", (case_id,)).fetchone()
    if not g:
        return None
    approved = g["decision"] == "approved"
    return {"decision": g["decision"], "note": g["note"], "by": g["decided_by"], "at": g["decided_at"],
            "approved": approved, "valid": bool(approved and ready and current_hash == g["package_hash"])}


def approved_rows(conn: psycopg.Connection, case_id: str, form) -> list[dict] | None:
    """One form's answers exactly as last approved (the frozen package), or None: never approved, withdrawn, or
    approved on another edition of the form."""
    g = conn.execute(
        "select decision::text as decision, package, package_hash from verdikt.gate_decisions where case_id = %s "
        "and gate = 'final_filing' order by decided_at desc limit 1", (case_id,)).fetchone()
    if not g or g["decision"] != "approved" or fingerprint(g["package"]) != g["package_hash"]:
        return None
    f = g["package"]["forms"].get(form.id)
    if not f or f["edition"] != form.edition or set(f["answers"]) - {q.key for q in form.questions}:
        return None
    return [{"key": q.key, "item": q.item, "label": q.label, "state": "confirmed" if q.key in f["answers"] else "missing",
             "value": f["answers"].get(q.key),
             "problem": form_engine.problem(form, q, f["answers"][q.key]) if f["answers"].get(q.key) else None}
            for q in form.questions]


def summary(conn: psycopg.Connection, case_id: str) -> dict:
    """For the case page and case list: is the case approved for filing, and does it still count?
    Cheap when no decision exists; the full check runs only for cases that have one."""
    has = conn.execute("select exists (select 1 from verdikt.gate_decisions where case_id = %s and gate = 'final_filing') "
                       "as has", (case_id,)).fetchone()["has"]
    if not has:
        return {"decision": None, "approved": False, "valid": False}
    a = assess(gather(conn, case_id))
    ap = approval(conn, case_id, fingerprint(a["package"]), a["ready"])
    return {"decision": ap["decision"], "approved": ap["approved"], "valid": ap["valid"], "by": ap["by"], "at": ap["at"]}


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

def _view(conn: psycopg.Connection, case_id: str, me: dict) -> dict:
    a = assess(gather(conn, case_id, with_pdf=True))
    h = fingerprint(a["package"])
    ap = approval(conn, case_id, h, a["ready"])
    is_lawyer = me["role"] in LAWYER
    return {"lines": a["lines"], "ready": a["ready"], "forms_listed": a["forms_listed"], "not_compared": a["not_compared"],
            "package_hash": h, "approval": ap, "is_lawyer": is_lawyer,
            "can_approve": is_lawyer and a["ready"] and not (ap and ap["valid"]),
            "can_withdraw": is_lawyer and bool(ap and ap["approved"])}


@router.get("/cases/{case_id}/filing")
def get_filing(case_id: str, user: CurrentUser = Depends(current_user)) -> dict:
    from verdikt.cases import load_case, staff_membership
    with user_tx(user) as conn:
        me = staff_membership(conn)
        load_case(conn, case_id)            # 404 for another firm's case
        return _view(conn, case_id, me)


class ApproveIn(BaseModel):
    package_hash: str = Field(pattern=r"^[0-9a-f]{64}$")   # the package the lawyer reviewed
    confirmed: bool = False
    note: str | None = Field(default=None, max_length=2000)


@router.post("/cases/{case_id}/gates/final_filing")
def approve_filing(case_id: str, body: ApproveIn, user: CurrentUser = Depends(current_user)) -> dict:
    """Gate 3: an attorney or admin approves the package for filing, exactly as it is now."""
    from verdikt.cases import load_case, staff_membership
    with user_tx(user) as conn:
        me = staff_membership(conn)
        if me["role"] not in LAWYER:
            raise HTTPException(status_code=403, detail="Only an attorney or admin can approve a case for filing.")
        case = load_case(conn, case_id)
        a = assess(gather(conn, case_id, with_pdf=True))
        if not a["ready"]:
            first = next(l for l in a["lines"] if not l["ok"])
            raise HTTPException(status_code=409, detail=f"Not ready: {first['label']}. {first['problems'][0]}")
        h = fingerprint(a["package"])
        if h != body.package_hash:
            raise HTTPException(status_code=409, detail="Something changed since you opened this page. Review it again.")
        ap = approval(conn, case_id, h, True)
        if ap and ap["valid"]:
            raise HTTPException(status_code=409, detail="This package is already approved for filing.")
        if not body.confirmed:
            raise HTTPException(status_code=400, detail="Tick the box to confirm you reviewed the whole package.")
        note = (body.note or "").strip() or "Approved for filing."
        try:
            conn.execute(
                "insert into verdikt.gate_decisions (case_id, firm_id, gate, decision, note, decided_by, package, package_hash) "
                "values (%s, %s, 'final_filing', 'approved', %s, auth.uid(), %s, %s)",
                (case_id, case["firm_id"], note, json.dumps(a["package"], default=str), h))
        except psycopg.errors.InsufficientPrivilege:
            raise HTTPException(status_code=403, detail="Your role cannot approve a case for filing.")
        return _view(conn, case_id, me)


class WithdrawIn(BaseModel):
    note: str = Field(max_length=2000)


@router.post("/cases/{case_id}/gates/final_filing/withdraw")
def withdraw_filing(case_id: str, body: WithdrawIn, user: CurrentUser = Depends(current_user)) -> dict:
    """Take back an approval for filing, with the reason (kept on the record)."""
    from verdikt.cases import load_case, staff_membership
    note = body.note.strip()
    if not note:
        raise HTTPException(status_code=400, detail="Say why you withdraw the approval.")
    with user_tx(user) as conn:
        me = staff_membership(conn)
        if me["role"] not in LAWYER:
            raise HTTPException(status_code=403, detail="Only an attorney or admin can withdraw an approval.")
        case = load_case(conn, case_id)
        ap = approval(conn, case_id, None, None)
        if not (ap and ap["approved"]):
            raise HTTPException(status_code=409, detail="There is no approval to withdraw.")
        conn.execute(
            "insert into verdikt.gate_decisions (case_id, firm_id, gate, decision, note, decided_by) "
            "values (%s, %s, 'final_filing', 'returned', %s, auth.uid())", (case_id, case["firm_id"], note))
        return _view(conn, case_id, me)
