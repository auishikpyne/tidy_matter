"""A short plain summary of the rule results, written by code.

Until 2026-12-23 an AI wrote it and code dropped sentences it could not support. The tests showed that this cannot
catch a sentence that turns a result around ("the lawyer needs to look at nothing"), so no AI writes here any more:
every sentence is a fixed one, filled in with the rules' own titles and outcomes.
"""


def _list(items: list[str]) -> str:
    return "; ".join(items) + "."


def write_summary(path: dict, results: list[dict]) -> dict:
    if path["code"] == "not_eligible":
        # The blocking reason is the whole story. The other rules (for example "file Form I-130") would only mislead.
        return {"kept": [], "written_by": "code",
                "skipped": "No summary: there is no F2A path on these facts. See the reason above."}
    lines = (("not_met", "Not met: "), ("unknown", "Not known yet, an answer is missing: "),
             ("review", "You must decide: "), ("met", "Met on the answers so far: "),
             ("does_not_apply", "Does not apply to this couple: "))
    kept = []
    for outcome, start in lines:
        rows = [r for r in results if r["outcome"] == outcome]
        if rows:
            kept.append({"text": start + _list([r["title"] for r in rows]), "rules": [r["rule_id"] for r in rows]})
    return {"kept": kept, "written_by": "code"}
