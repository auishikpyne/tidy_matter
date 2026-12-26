"""Workflow controller rules (pure, no database): docs/workflow-controller.md.

From the tests folder:
    ~/miniconda3/envs/agent/bin/python test_workflow_rules.py -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
sys.path.insert(0, os.path.dirname(__file__))

from test_filing_rules import case as filing_case, detail  # noqa: E402
from verdikt import crossmatch  # noqa: E402
from verdikt.workflow import ORDER, decide  # noqa: E402

APPROVED = {"decision": "approved", "approved": True, "valid": True}


def case(**changes):
    """A case that is ready to file, with one or more things changed."""
    base = {"approval": APPROVED, "can_sign_in": True, "missing_files": 0, "sent_back": 0}
    base.update(changes)
    return filing_case(**base)


class Steps(unittest.TestCase):
    def test_a_finished_case_is_ready_to_file(self):
        r = decide(case())
        self.assertEqual(r["step"], "ready_to_file")
        self.assertEqual(r["next"]["who"], "lawyer")
        self.assertIn("Tidy Matter does not file", r["next"]["text"])
        self.assertEqual([s["state"] for s in r["steps"]], ["done"] * 7 + ["current"])

    def test_a_new_case_needs_an_invitation_first(self):
        r = decide(case(can_sign_in=False, intake={"complete": False, "to_check": 0}))
        self.assertEqual((r["step"], r["next"]["who"], r["next"]["tab"]), ("intake", "firm", "people"))
        r = decide(case(intake={"complete": False, "to_check": 0}))
        self.assertEqual((r["step"], r["next"]["who"]), ("intake", "client"))
        self.assertEqual([s["state"] for s in r["steps"]], ["current"] + ["todo"] * 7)

    def test_strategy_step_in_order_answers_then_strategy(self):
        r = decide(case(intake={"complete": True, "to_check": 3}))
        self.assertEqual((r["step"], r["next"]["text"], r["next"]["tab"]),
                         ("strategy_review", "Check 3 interview answers.", "interview"))
        r = decide(case(strategy={"latest_id": None, "confirmed": False, "stale": False}))
        self.assertEqual((r["step"], r["next"]["text"]), ("strategy_review", "Prepare the strategy."))
        r = decide(case(strategy={"latest_id": "s1", "confirmed": False, "stale": False}))
        self.assertEqual((r["step"], r["next"]["who"]), ("strategy_review", "lawyer"))

    def test_document_steps(self):
        r = decide(case(document_list_sent=False))
        self.assertEqual((r["step"], r["next"]["who"]), ("document_list_review", "firm"))
        r = decide(case(missing_files=2, sent_back=1))
        self.assertEqual((r["step"], r["next"]["who"]), ("document_collection", "client"))
        self.assertEqual(r["next"]["text"], "Waiting for the client: 2 needed documents not sent yet (1 sent back to fix).")
        pending = [{"id": "d2", "filename": "birth.pdf", "review_status": "pending", "item": "Birth certificate"}]
        r = decide(case(pending_documents=pending))
        self.assertEqual((r["step"], r["next"]["text"]), ("document_review", "Review 1 document the client sent."))
        r = decide(case(details=[detail("beneficiary_name", crossmatch.DIFFERS, needs_review=True)]))
        self.assertEqual((r["step"], r["next"]["who"]), ("document_review", "lawyer"))
        self.assertEqual(r["next"]["text"], "Look at 1 difference in the details and add a note.")

    def test_forms_then_final_review(self):
        forms = case()["forms"]
        forms[0]["questions"][0]["state"] = "suggested"
        r = decide(case(forms=forms))
        self.assertEqual((r["step"], r["next"]["tab"]), ("form_prep", "forms"))
        r = decide(case(approval=None))
        self.assertEqual((r["step"], r["next"]["text"]),
                         ("final_review", "Do the final review and approve the case for filing."))


class GoingBack(unittest.TestCase):
    """The step is worked out from the real state, so a finished case moves back when something breaks."""

    def test_answers_changed_after_the_strategy_sends_it_back_to_strategy(self):
        r = decide(case(strategy={"latest_id": "s1", "confirmed": True, "stale": True},
                        approval={"decision": "approved", "approved": True, "valid": False}))
        self.assertEqual(r["step"], "strategy_review")
        self.assertEqual(r["next"]["text"], "Answers changed after the strategy was confirmed. Prepare and confirm it again.")

    def test_a_document_sent_back_returns_to_the_client(self):
        r = decide(case(missing_files=1, sent_back=1, approval={"decision": "approved", "approved": True, "valid": False}))
        self.assertEqual((r["step"], r["next"]["who"]), ("document_collection", "client"))

    def test_a_changed_package_needs_a_new_approval(self):
        r = decide(case(approval={"decision": "approved", "approved": True, "valid": False}))
        self.assertEqual(r["step"], "final_review")
        self.assertIn("changed after the approval", r["next"]["text"])

    def test_the_earliest_problem_wins(self):
        r = decide(case(intake={"complete": True, "to_check": 1}, missing_files=4, approval=None))
        self.assertEqual(r["step"], "strategy_review")

    def test_every_step_is_reachable_and_in_order(self):
        self.assertEqual(ORDER, ["intake", "strategy_review", "document_list_review", "document_collection",
                                 "document_review", "form_prep", "final_review", "ready_to_file"])


if __name__ == "__main__":
    unittest.main()
