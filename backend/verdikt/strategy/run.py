"""Run Agent 2 for a case and save a frozen snapshot; read the strategy state."""
import json
from datetime import datetime, timezone

from verdikt.db import service_tx
from verdikt.legal import library, rulebook
from verdikt.strategy import engine, summary

AGENT = "strategy"
SNAPSHOT_VERSION = 4
# Why a strategy is out of date, in the words the firm reads.
STALE_TEXT = {"answers": "Checked answers changed after this strategy was prepared. Prepare it again.",
              "rules": "The law rules changed after this strategy was prepared. Review the changed rules, then prepare it again."}


def rule_review_state(conn, firm_id: str) -> dict:
    """For each rule: approved (at its current fingerprint), review_again, needs_change or not_reviewed."""
    rows = conn.execute(
        "select distinct on (r.rule_id) r.rule_id, r.fingerprint, r.decision, r.note, r.reviewed_at, m.full_name as reviewed_by "
        "from verdikt.rule_reviews r left join verdikt.firm_members m on m.user_id = r.reviewed_by and m.firm_id = r.firm_id "
        "where r.firm_id = %s order by r.rule_id, r.reviewed_at desc",
        (firm_id,),
    ).fetchall()
    latest = {r["rule_id"]: r for r in rows}
    lib = library.load()
    out = {}
    for rule in rulebook.RULES:
        fp = rule.fingerprint(lib)
        r = latest.get(rule.id)
        if r is None:
            state = "not_reviewed"
        elif r["fingerprint"] != fp:
            state = "review_again"
        else:
            state = r["decision"]          # approved | needs_change
        out[rule.id] = {"state": state, "fingerprint": fp,
                        "last": None if r is None else {
                            "decision": r["decision"], "note": r["note"], "reviewed_by": r["reviewed_by"],
                            "reviewed_at": r["reviewed_at"].isoformat(), "fingerprint": r["fingerprint"]}}
    return out


def run_strategy(case_id: str, requested_by: str) -> str:
    """Build and save a strategy. Returns its id. Raises if the rules cannot be applied (nothing is saved but the failed run)."""
    started = datetime.now(timezone.utc)
    with service_tx() as conn:
        case = conn.execute("select id, firm_id, case_type from verdikt.cases where id = %s", (case_id,)).fetchone()
        values, used, conflicts = engine.case_facts(conn, case_id)
        reviews = rule_review_state(conn, case["firm_id"])
    try:
        problems = rulebook.validate()
        if problems:
            raise ValueError("Rulebook does not match the source library: " + "; ".join(problems))
        results = engine.evaluate(values, conflicts, {u["field"] for u in used if not u["checked"]})
        path = engine.decide_path(results)
    except Exception as e:
        with service_tx() as conn:
            conn.execute(
                "insert into verdikt.agent_runs (case_id, firm_id, agent, status, input, error, started_at, finished_at) "
                "values (%s, %s, %s, 'failed', %s, %s, %s, now())",
                (case_id, case["firm_id"], AGENT, json.dumps({"facts": len(used)}), str(e)[:2000], started))
        raise

    written = summary.write_summary(path, results)
    lib = library.load()
    snapshot = {
        "version": SNAPSHOT_VERSION,
        "case_type": case["case_type"],
        "path": path,
        "results": results,
        "facts": used,
        "conflicts": conflicts,
        "passages": engine.passages_used(results),
        "sources": [{k: v for k, v in s.items()} for s in lib["sources"]],
        "not_checked": [{"text": t, "citations": list(c)} for t, c in rulebook.NOT_CHECKED],
        "summary": written,
        "rule_reviews": {k: v["state"] for k, v in reviews.items()},
    }
    with service_tx() as conn:
        run_id = conn.execute(
            "insert into verdikt.agent_runs (case_id, firm_id, agent, status, input, output, error, started_at, finished_at) "
            "values (%s, %s, %s, 'succeeded', %s, %s, null, %s, now()) returning id",
            (case_id, case["firm_id"], AGENT,        # no model: this agent is code only
             json.dumps({"facts": [u["id"] for u in used]}),
             json.dumps({"path": path["code"], "summary": written}, default=str), started),
        ).fetchone()["id"]
        return str(conn.execute(
            "insert into verdikt.strategies (case_id, firm_id, agent_run_id, path, facts_hash, snapshot, requested_by) "
            "values (%s, %s, %s, %s, %s, %s, %s) returning id",
            (case_id, case["firm_id"], run_id, path["code"], engine.facts_hash(used),
             json.dumps(snapshot, default=str), requested_by),
        ).fetchone()["id"])


def rules_changed(used_rules: dict, path: dict) -> bool:
    """Would today's rules be other rules than the ones this strategy was built with?
    used_rules: rule id -> fingerprint saved in the snapshot."""
    lib = library.load()
    if used_rules != {r.id: r.fingerprint(lib) for r in rulebook.RULES}:
        return True
    # Before 2026-12-23 a path with a key answer missing was saved as a recommendation. It no longer counts as one.
    return path.get("code") == "f2a_consular" and bool(path.get("unknown"))


def strategy_state(conn, case_id: str) -> dict:
    """Latest strategy run, whether it is confirmed, and whether the facts or the rules changed since."""
    latest = conn.execute(
        "select id, path, facts_hash, created_at, snapshot->'path' as path_detail, "
        "       (select jsonb_object_agg(r->>'rule_id', r->>'fingerprint') from jsonb_array_elements(snapshot->'results') r) as rules from verdikt.strategies where case_id = %s "
        "order by created_at desc limit 1", (case_id,)).fetchone()
    if not latest:
        return {"latest_id": None, "path": None, "confirmed": False, "rejected": False, "stale": False, "stale_why": None,
                "confirmed_by": None, "confirmed_at": None, "decided_by": None, "decided_at": None, "note": None}
    _, used, _ = engine.case_facts(conn, case_id)
    gate = conn.execute(
        "select g.decision::text as decision, g.note, g.decided_at, m.full_name as decided_by "
        "from verdikt.gate_decisions g left join verdikt.firm_members m on m.user_id = g.decided_by and m.firm_id = g.firm_id "
        "where g.case_id = %s and g.gate = 'strategy' and g.strategy_id = %s order by g.decided_at desc limit 1",
        (case_id, latest["id"])).fetchone()
    stale_why = ("answers" if engine.facts_hash(used) != latest["facts_hash"] else
                 "rules" if rules_changed(latest["rules"] or {}, latest["path_detail"] or {}) else None)
    confirmed = bool(gate and gate["decision"] == "approved")
    rejected = bool(gate and gate["decision"] == "returned")
    return {"latest_id": str(latest["id"]), "path": latest["path"], "created_at": latest["created_at"],
            "confirmed": confirmed, "rejected": rejected, "stale": stale_why is not None, "stale_why": stale_why,
            "confirmed_by": gate["decided_by"] if confirmed else None,
            "confirmed_at": gate["decided_at"] if confirmed else None,
            "decided_by": gate["decided_by"] if gate else None, "decided_at": gate["decided_at"] if gate else None,
            "note": gate["note"] if gate else None}
