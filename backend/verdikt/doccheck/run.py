"""Run Agent 3 on an uploaded document and save the result.

Called in the background right after an upload (the client does not wait on
the AI), and by staff with "Check again". Saves:
  - the check result on the document (findings, type found, measures),
  - every field with a value as a PROPOSED fact, sourced to the document and page,
  - an agent run with the model, findings, fields and what code refused.
Any failure ends as a finished check that says "check by hand", never as
"looks good" and never as a stuck "checking...".
"""
import json
import traceback
from datetime import date, datetime, timezone

from llm_gateway import model_for
from verdikt.db import service_tx
from verdikt.doccheck.check import CheckResult, Finding, check_document, child_age_rule, overall_of
from verdikt.doccheck.spec import CHILD_REQUESTS, FINDINGS, REQUEST_TYPES

AGENT = "doc_check"
# Cross-match and the forms use a reading only at SURE (0.75) or more: two readings agree. Until 2026-12-23 "medium" was
# saved as 0.7 and could mean "read once", so those older readings are no longer used without a person either.
CONFIDENCE = {"high": 0.95, "medium": 0.8, "once": 0.5, "low": 0.3}


# A check that has run longer than this was cut off (for example the server restarted): the slowest check, with every
# retry, takes about 12 minutes.
CHECK_CUT_OFF_MINUTES = 15
CHECK_STUCK = f"(check_status = 'pending' and check_started_at < now() - interval '{CHECK_CUT_OFF_MINUTES} minutes')"


def requested_type(item_name: str | None) -> str:
    """The type a document request expects. Requests staff wrote themselves accept any document."""
    return REQUEST_TYPES.get(item_name or "", "unspecified")


def _failed(requested: str, error: str) -> CheckResult:
    level, message, note = FINDINGS["could_not_check"]
    r = CheckResult(requested=requested, findings=[Finding("could_not_check", level, message, note)])
    r.rejected.append(error)
    r.overall = overall_of(r.findings, ai_ok=False)
    return r


def _result_json(r: CheckResult) -> dict:
    return {"requested": r.requested, "doc_type": r.doc_type, "overall": r.overall,
            "findings": [vars(f) for f in r.findings], "measures": r.measures, "ai_ok": r.ai_ok,
            "fields": {k: vars(v) for k, v in r.fields.items()}}


def _sides_cover_both(sides: set) -> bool:
    return "both" in sides or {"front", "back"} <= sides


def run_check(document_id: str, content: bytes, today: date | None = None, checker=check_document) -> CheckResult:
    with service_tx() as conn:
        doc = conn.execute(
            "select d.id, d.case_id, d.firm_id, d.person_id, d.mime_type, d.checklist_item_id, i.name as item_name, "
            "p.role::text as role from verdikt.documents d "
            "join verdikt.case_people p on p.id = d.person_id "
            "left join verdikt.checklist_items i on i.id = d.checklist_item_id where d.id = %s",
            (document_id,),
        ).fetchone()
    if not doc:
        raise LookupError(f"document {document_id} not found")

    requested = requested_type(doc["item_name"])
    started = datetime.now(timezone.utc)
    try:
        result = checker(content, doc["mime_type"], requested, today)
        status = "succeeded" if result.ai_ok else "failed"
    except Exception as e:  # noqa: BLE001  any crash: the document goes to a person
        traceback.print_exc()
        result, status = _failed(requested, f"check crashed: {type(e).__name__}: {e}"), "failed"
    child = doc["item_name"] in CHILD_REQUESTS
    if child:
        child_age_rule(result, today or date.today())
    # A child's details are the child's, not the parent's: kept apart from the person's own birth details.
    fact_type = "child_birth_certificate" if child else result.doc_type

    try:
        provider, model = model_for("doc_quality")
        model_name = f"{provider}/{model}"
    except ValueError:
        model_name = None

    with service_tx() as conn:
        # Green card sides can come in two files: together they may cover front and back.
        if requested == "green_card" and doc["checklist_item_id"]:
            others = conn.execute(
                "select id, check_result from verdikt.documents where checklist_item_id = %s and id <> %s "
                "and check_status = 'done' and review_status <> 'rejected' and withdrawn_at is null",
                (doc["checklist_item_id"], document_id),
            ).fetchall()
            sides = {result.measures.get("sides")} | {(o["check_result"] or {}).get("measures", {}).get("sides") for o in others}
            if _sides_cover_both(sides):
                result.findings = [f for f in result.findings if f.code != "missing_side"]
                result.overall = overall_of(result.findings, result.ai_ok)
                for o in others:
                    cr = o["check_result"] or {}
                    if any(f["code"] == "missing_side" for f in cr.get("findings", [])):
                        cr["findings"] = [f for f in cr["findings"] if f["code"] != "missing_side"]
                        cr["overall"] = overall_of([Finding(**f) for f in cr["findings"]], cr.get("ai_ok", False))
                        conn.execute("update verdikt.documents set check_result = %s, check_overall = %s where id = %s",
                                     (json.dumps(cr, default=str), cr["overall"], o["id"]))

        run_id = conn.execute(
            "insert into verdikt.agent_runs (case_id, firm_id, agent, model, status, input, output, error, started_at, finished_at) "
            "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, now()) returning id",
            (doc["case_id"], doc["firm_id"], AGENT, model_name, status,
             json.dumps({"document_id": str(document_id), "requested": requested}),
             json.dumps({**_result_json(result), "rejected": result.rejected}, default=str),
             "; ".join(result.rejected) or "AI check did not complete" if status == "failed" else None,
             started),
        ).fetchone()["id"]

        conn.execute(
            "update verdikt.documents set check_status = %s, check_overall = %s, check_result = %s, check_run_id = %s, "
            "checked_at = now() where id = %s",
            ("done" if status == "succeeded" else "failed", result.overall,
             json.dumps(_result_json(result), default=str), run_id, document_id),
        )

        # Earlier proposed facts from this same document (an earlier check) are replaced.
        conn.execute("update verdikt.facts set status = 'superseded' where source_document_id = %s and status = 'proposed'",
                     (document_id,))
        for name, f in result.fields.items():
            if f.value is None:
                continue  # stays in the check result as printed text, for a person
            conn.execute(
                "insert into verdikt.facts (case_id, firm_id, person_id, field, value, source_type, source_document_id, "
                "source_page, source_quote, confidence, status, created_by_run) "
                "values (%s, %s, %s, %s, %s, 'document', %s, %s, %s, %s, 'proposed', %s)",
                (doc["case_id"], doc["firm_id"], doc["person_id"], f"{doc['role']}.{fact_type}.{name}",
                 json.dumps(f.value), document_id, f.page, f.text, CONFIDENCE[f.confidence], run_id),
            )
    return result
