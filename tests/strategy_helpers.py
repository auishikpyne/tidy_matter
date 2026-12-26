"""Test helpers for gate 1. Tests about later steps need a confirmed strategy first.

`confirm_strategy` prepares a real strategy and records a
lawyer's confirmation directly, so those tests do not depend on rule reviews.
The strategy gate itself is tested in test_verdikt_strategy.py.
"""
from verdikt.db import service_tx
from verdikt.strategy import run


def confirm_strategy(case_id, firm_id) -> str:
    with service_tx() as conn:
        user = conn.execute("select user_id from verdikt.firm_members where firm_id = %s and role in ('admin', 'attorney') "
                            "order by created_at limit 1", (firm_id,)).fetchone()["user_id"]
    sid = run.run_strategy(str(case_id), str(user))
    with service_tx() as conn:
        conn.execute(
            "insert into verdikt.gate_decisions (case_id, firm_id, gate, decision, note, decided_by, strategy_id) "
            "values (%s, %s, 'strategy', 'approved', 'Confirmed (test setup)', %s, %s)", (case_id, firm_id, user, sid))
    return sid


# Tables whose triggers block deletes; test teardown turns them off while it removes test firms.
GUARDED = (("gate_decisions", "append_only"), ("intake_messages", "append_only"), ("facts", "review_only"),
           ("strategies", "append_only"), ("rule_reviews", "append_only"), ("crossmatch_reviews", "append_only"))
