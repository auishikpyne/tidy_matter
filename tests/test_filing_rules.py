"""Gate 3 rules (pure, no database): docs/gate-3-final-filing.md.

From the tests folder:
    ~/miniconda3/envs/agent/bin/python test_filing_rules.py -v
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from verdikt import crossmatch  # noqa: E402
from verdikt.filing import assess, fingerprint  # noqa: E402


def q(key, state, value=None, optional=False):
    return {"key": key, "state": state, "value": value, "optional": optional}


def detail(id_, result, needs_review=False, review=None, values_hash="a" * 64):
    return {"id": id_, "title": id_.replace("_", " ").title(), "role": "beneficiary", "result": result,
            "needs_review": needs_review, "review": review, "values_hash": values_hash}


EYES = [{"part": "Part 3", "title": "Biographic Information", "boxes": 9,
         "items": [{"item": "5", "text": "Eye Color", "boxes": 9}]}]
READY = {
    "intake": {"complete": True, "to_check": 0},
    "strategy": {"latest_id": "s1", "confirmed": True, "stale": False},
    "document_list_sent": True,
    "items": [{"name": "Passport", "person": "Sadia Islam", "required": True, "status": "accepted"},
              {"name": "Name change", "person": "Sadia Islam", "required": False, "status": "requested"}],
    "documents": [{"id": "d1", "filename": "passport.jpg", "review_status": "verified", "item": "Passport"}],
    "pending_documents": [],
    "details": [detail("beneficiary_name", crossmatch.MATCH),
                detail("beneficiary_dob", crossmatch.NOT_ENOUGH)],
    "forms_differ": [],
    "forms": [{"id": "i130", "name": "Form I-130", "edition": "04/01/24", "not_ready": None, "unmapped": 276,
               "by_hand": ["Part 4: add the children."],
               "pdf_error": None, "left_to_fill": EYES,
               "questions": [q("family_name", "confirmed", "ISLAM"), q("middle_name", "missing", optional=True),
                             q("relationship", "confirmed", "spouse")]}],
}


def case(**changes):
    i = copy.deepcopy(READY)
    for k, v in changes.items():
        i[k] = v
    return i


def line(result, id_):
    return next(l for l in result["lines"] if l["id"] == id_)


class Checklist(unittest.TestCase):
    def test_a_complete_package_is_ready(self):
        r = assess(case())
        self.assertTrue(r["ready"], [l for l in r["lines"] if not l["ok"]])
        self.assertEqual([l["id"] for l in r["lines"]], ["interview", "strategy", "documents", "details", "form_i130",
                                                        "same_answers"])
        self.assertEqual(r["forms_listed"], [{"form": "Form I-130", "left_blank": 1, "boxes_by_hand": 276,
                                              "to_add": ["Part 4: add the children."], "left_to_fill": EYES}])
        self.assertEqual(r["not_compared"], ["Beneficiary Dob (beneficiary)"])

    def test_interview_must_be_finished_and_checked(self):
        r = assess(case(intake={"complete": False, "to_check": 2}))
        self.assertFalse(r["ready"])
        self.assertEqual(line(r, "interview")["problems"],
                         ["The client has not finished the interview.", "2 interview answers still to check."])

    def test_strategy_must_be_confirmed_and_current(self):
        self.assertFalse(assess(case(strategy={"latest_id": "s1", "confirmed": False, "stale": False}))["ready"])
        r = assess(case(strategy={"latest_id": "s1", "confirmed": True, "stale": True}))
        self.assertIn("changed after the strategy was confirmed", line(r, "strategy")["problems"][0])

    def test_documents_sent_accepted_and_reviewed(self):
        self.assertIn("has not been sent", line(assess(case(document_list_sent=False)), "documents")["problems"][0])
        items = [{"name": "Passport", "person": "Sadia Islam", "required": True, "status": "rejected"}]
        self.assertEqual(line(assess(case(items=items)), "documents")["problems"],
                         ["Passport for Sadia Islam: sent back to the client."])
        # An uploaded file waiting for review is listed once, by its file name
        items = [{"name": "Passport", "person": "Sadia Islam", "required": True, "status": "uploaded"}]
        pending = [{"id": "d2", "filename": "new.jpg", "review_status": "pending", "item": "Passport"}]
        self.assertEqual(line(assess(case(items=items, pending_documents=pending)), "documents")["problems"],
                         ["new.jpg (Passport) is waiting for your review."])
        # Optional requests not uploaded do not block; a waived request is not in the list at all
        self.assertTrue(line(assess(case()), "documents")["ok"])

    def test_every_difference_needs_a_lawyer_note_for_the_values_shown(self):
        needs = [detail("beneficiary_name", crossmatch.DIFFERS, needs_review=True),
                 {**detail("petitioner_name", crossmatch.CHECK, needs_review=True), "why": "one name has an extra part"},
                 detail("beneficiary_dob", crossmatch.NOT_ENOUGH, needs_review=True)]   # an unsure reading
        r = assess(case(details=needs))
        self.assertEqual(len(line(r, "details")["problems"]), 3)
        self.assertIn("the values differ", line(r, "details")["problems"][0])
        self.assertIn("an extra part", line(r, "details")["problems"][1])
        self.assertIn("a reading was not sure", line(r, "details")["problems"][2])
        looked = [{**d, "review": {"id": f"r{n}"}} for n, d in enumerate(needs)]
        self.assertTrue(line(assess(case(details=looked)), "details")["ok"])

    def test_forms_every_required_answer_confirmed_no_suggestion_left(self):
        def form(*questions, not_ready=None, pdf_error=None):
            return [{**READY["forms"][0], "questions": list(questions), "not_ready": not_ready, "pdf_error": pdf_error}]
        r = assess(case(forms=form(q("a", "suggested", "X"), q("b", "suggested", "Y", optional=True),
                                   q("c", "differs"), q("d", "missing"), q("e", "missing", optional=True))))
        self.assertEqual(line(r, "form_i130")["problems"], [
            "2 suggested answers to confirm.",
            "1 answer where the sources disagree: pick the right value.",
            "1 required answer with no value yet."])
        again = {**q("a", "confirmed", "X"), "sources_differ": True}
        self.assertEqual(line(assess(case(forms=form(again))), "form_i130")["problems"],
                         ["1 confirmed answer to check again: a source says something else."])
        unfit = {**q("a", "confirmed", "X"), "item": "4.a", "label": "Family name", "problem": "Too long."}
        self.assertEqual(line(assess(case(forms=form(unfit))), "form_i130")["problems"], ["4.a Family name: Too long."])
        r = assess(case(forms=form(q("a", "confirmed", "X"), not_ready="Accept the strategy first (Strategy tab).")))
        self.assertEqual(line(r, "form_i130")["problems"], ["Accept the strategy first (Strategy tab)."])
        r = assess(case(forms=form(q("a", "confirmed", "X"), pdf_error="The filled PDF did not read back correctly.")))
        self.assertFalse(r["ready"])


class Fingerprint(unittest.TestCase):
    def test_two_forms_that_disagree_block_the_filing(self):
        r = assess(case(forms_differ=["Family name: Form I-130 item 4.a says “ISLAM”, Form I-130A item 3.a says “BEGUM”."]))
        self.assertFalse(r["ready"])
        self.assertIn("BEGUM", line(r, "same_answers")["problems"][0])
        i = case()
        i["forms"][0]["not_ready"] = "Accept the strategy first."
        self.assertFalse(line(assess(i), "same_answers")["ok"], "no tick for forms that were never compared")

    def test_any_change_to_the_package_changes_the_fingerprint(self):
        base = fingerprint(assess(case())["package"])
        self.assertEqual(base, fingerprint(assess(case())["package"]), "same input, same fingerprint")
        changed = [
            case(strategy={"latest_id": "s2", "confirmed": True, "stale": False}),
            case(documents=READY["documents"] + [{"id": "d9", "filename": "x.jpg", "review_status": "pending", "item": "x"}]),
            case(documents=[{**READY["documents"][0], "review_status": "rejected"}]),
            case(details=[detail("beneficiary_name", crossmatch.MATCH, values_hash="b" * 64),
                          READY["details"][1]]),
            case(details=[detail("beneficiary_name", crossmatch.MATCH, review={"id": "r1"}), READY["details"][1]]),
        ]
        f = copy.deepcopy(READY["forms"])
        f[0]["questions"][0]["value"] = "ISLAAM"
        changed.append(case(forms=f))
        for n, c in enumerate(changed):
            self.assertNotEqual(base, fingerprint(assess(c)["package"]), f"change {n}")

    def test_order_of_documents_does_not_matter(self):
        docs = [{"id": "d1", "filename": "a", "review_status": "verified", "item": "x"},
                {"id": "d2", "filename": "b", "review_status": "verified", "item": "y"}]
        self.assertEqual(fingerprint(assess(case(documents=docs))["package"]),
                         fingerprint(assess(case(documents=docs[::-1]))["package"]))


if __name__ == "__main__":
    unittest.main()
