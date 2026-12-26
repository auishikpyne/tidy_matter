"""The workflow controller: where each case is, and what happens next, by whom. Code only, no AI.

See docs/workflow-controller.md.

    gather(conn, case_id)   the case's real state (gate 3's inputs plus two counts), read as the staff user
    decide(i)               the current step, every step's state, and the next action (pure)
    status(conn, case_id)   both, plus saving the step on the case when it changed

The step is worked out from the real state every time, so a case moves back by itself when
something it relied on breaks. The controller never does a step's work or a lawyer's decision.
"""
import psycopg

from verdikt import filing

CLIENT, FIRM, LAWYER = "client", "firm", "lawyer"

# (id, label) in order. The ids are the database's case steps.
STEPS = [
    ("intake", "Interview"),
    ("strategy_review", "Answers and strategy"),
    ("document_list_review", "Document list"),
    ("document_collection", "Collecting documents"),
    ("document_review", "Reviewing documents"),
    ("form_prep", "Preparing forms"),
    ("final_review", "Final review"),
    ("ready_to_file", "Ready to file"),
]
ORDER = [s for s, _ in STEPS]


def _n(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else (many or one + 's')}"


def _next(step: str, i: dict, lines: dict) -> tuple[str, str, str]:
    """(who, what to do, tab) for the first step that is not done."""
    if step == "intake":
        if not i["can_sign_in"]:
            return FIRM, "Invite the client so they can start the interview.", "people"
        return CLIENT, "Waiting for the client to finish the interview.", "interview"
    if step == "strategy_review":
        s = i["strategy"]
        if i["intake"]["to_check"]:
            return FIRM, f"Check {_n(i['intake']['to_check'], 'interview answer')}.", "interview"
        if s["confirmed"] and s["stale"]:
            what = "The law rules" if s.get("stale_why") == "rules" else "Answers"
            return LAWYER, f"{what} changed after the strategy was confirmed. Prepare and confirm it again.", "strategy"
        if not s["latest_id"] or s.get("rejected"):
            return LAWYER, "Prepare the strategy.", "strategy"
        if s.get("path") == "need_more_info" and not s["stale"]:
            return FIRM, "Ask for or enter the missing answers, then prepare the strategy again.", "interview"
        return LAWYER, "Review and confirm the strategy.", "strategy"
    if step == "document_list_review":
        return FIRM, "Review the document list and send it to the client.", "documents"
    if step == "document_collection":
        back = f" ({i['sent_back']} sent back to fix)" if i["sent_back"] else ""
        return CLIENT, f"Waiting for the client: {_n(i['missing_files'], 'needed document')} not sent yet{back}.", "documents"
    if step == "document_review":
        pending = len(i["pending_documents"])
        if pending:
            return FIRM, f"Review {_n(pending, 'document')} the client sent.", "documents"
        if not lines["documents"]["ok"]:
            return FIRM, "Accept the remaining documents.", "documents"
        looks = sum(1 for c in i["details"] if c["needs_review"] and not c["review"])
        return LAWYER, f"Look at {_n(looks, 'difference')} in the details and add a note.", "documents"
    if step == "form_prep":
        return FIRM, "Confirm the answers on the forms.", "forms"
    if step == "final_review":
        if i["approval"] and i["approval"]["approved"]:
            return LAWYER, "The package changed after the approval. Check it and approve again.", "filing"
        return LAWYER, "Do the final review and approve the case for filing.", "filing"
    return LAWYER, "Download the forms and file with USCIS. Tidy Matter does not file.", "filing"


def decide(i: dict) -> dict:
    """The current step and the next action. `i` comes from gather(); this function reads nothing else."""
    lines = {l["id"]: l for l in filing.assess(i)["lines"]}
    forms_ok = all(l["ok"] for k, l in lines.items() if k.startswith("form_"))
    s = i["strategy"]
    done = {
        "intake": i["intake"]["complete"],
        "strategy_review": i["intake"]["to_check"] == 0 and s["confirmed"] and not s["stale"],
        "document_list_review": i["document_list_sent"],
        "document_collection": i["missing_files"] == 0,
        "document_review": lines["documents"]["ok"] and lines["details"]["ok"],
        "form_prep": forms_ok,
        "final_review": bool(i["approval"] and i["approval"]["valid"]),
        "ready_to_file": False,           # the last step: the lawyer files outside Tidy Matter
    }
    step = next(s_ for s_ in ORDER if not done[s_])
    at = ORDER.index(step)
    who, text, tab = _next(step, i, lines)
    return {
        "step": step,
        "label": dict(STEPS)[step],
        "steps": [{"id": s_, "label": label, "state": "done" if n < at else "current" if n == at else "todo"}
                  for n, (s_, label) in enumerate(STEPS)],
        "next": {"who": who, "text": text, "tab": tab},
    }


def gather(conn: psycopg.Connection, case_id: str) -> dict:
    """The real state of the case: gate 3's inputs, the approval, and two counts for the early steps."""
    i = filing.gather(conn, case_id)
    a = filing.assess(i)
    i["approval"] = filing.approval(conn, case_id, filing.fingerprint(a["package"]), a["ready"])
    extra = conn.execute(
        """
        select
          exists (select 1 from verdikt.case_people where case_id = %(c)s and portal_user_id is not null) as can_sign_in,
          -- needed documents with no file sent to the firm (a file sent back does not count)
          (select count(*) from verdikt.checklist_items i
            where i.case_id = %(c)s and i.required and i.status not in ('waived', 'accepted')
              and not exists (select 1 from verdikt.documents d where d.checklist_item_id = i.id
                              and d.submitted_at is not null and d.withdrawn_at is null
                              and d.review_status <> 'rejected')) as missing_files,
          (select count(*) from verdikt.checklist_items
            where case_id = %(c)s and required and status = 'rejected') as sent_back
        """, {"c": case_id}).fetchone()
    i.update(extra)
    return i


def status(conn: psycopg.Connection, case_id: str) -> dict:
    """Where the case is and what is next. Saves the step on the case when it changed (audit-logged).
    Run as a staff user of the case's firm (their access rules apply)."""
    result = decide(gather(conn, case_id))
    conn.execute("update verdikt.cases set current_step = %s where id = %s and current_step <> %s",
                 (result["step"], case_id, result["step"]))
    return result
