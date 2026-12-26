"""Gate 3 end to end: the checklist, a lawyer's note on a difference, approval, a change ending it, withdrawal.

Needs local Supabase running. From the tests folder:
    ~/miniconda3/envs/agent/bin/python test_verdikt_filing.py -v
"""
import json
import os
import sys
import unittest
import uuid

sys.path.insert(0, os.path.dirname(__file__))
from test_verdikt_documents import DocumentFlowTests  # noqa: E402
from strategy_helpers import confirm_strategy  # noqa: E402
from create_firm import find_or_create_user  # noqa: E402
from test_verdikt_auth import real_token  # noqa: E402

import psycopg  # noqa: E402
import pymupdf  # noqa: E402

from verdikt.db import service_tx  # noqa: E402
from verdikt.filing import fingerprint  # noqa: E402
from verdikt.forms import FORMS  # noqa: E402
from verdikt.forms.engine import problem  # noqa: E402

TRY = {"text": ("Test", "T"), "date": ("2000-01-01",), "number": ("1",), "a_number": ("123456789",),
       "state": ("NY",), "phone": ("2125550100",), "email": ("test@example.test",)}


def a_value(form, q):
    """A value this question accepts (checked by the form's own rules)."""
    for v in ([q.choices[0][0]] if q.kind == "choice" else TRY[q.kind]):
        if problem(form, q, v) is None:
            return v
    raise AssertionError(f"no test value fits {form.id}.{q.key}")


class FilingTests(DocumentFlowTests):
    documents_disagree = True      # fil_2 adds document readings that differ from the test values of fil_4
    """Reuses the document tests' firm and case; runs only the fil_* tests, in order."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        email = f"para.{cls.tag}@test.local"
        uid = find_or_create_user(email)
        with service_tx() as conn:
            conn.execute("insert into verdikt.firm_members (firm_id, user_id, role, full_name) "
                         "values (%s, %s, 'paralegal', 'Para')", (cls.firm, uid))
            cls.admin_id = conn.execute("select user_id from verdikt.firm_members where firm_id = %s and role = 'admin'",
                                        (cls.firm,)).fetchone()["user_id"]
        cls.tokens["paralegal"] = real_token(email)
        cls.path = f"/api/v2/cases/{cls.case_id}/filing"
        cls.approve_path = f"/api/v2/cases/{cls.case_id}/gates/final_filing"

    def filing(self, who="admin"):
        res = self.call(who, "GET", self.path)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def step(self):
        """(step, whose turn) from the workflow controller, as the case page shows it."""
        w = self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["workflow"]
        return w["step"], w["next"]["who"]

    def line(self, view, id_):
        return next(l for l in view["lines"] if l["id"] == id_)

    def approve(self, who="admin", **body):
        return self.call(who, "POST", self.approve_path, json=body)

    def ready_to_file(self):
        cases = self.call("admin", "GET", "/api/v2/cases").json()["cases"]
        return next(c for c in cases if c["id"] == self.case_id)["ready_to_file"]

    def pdf(self, form="i130", **params):
        return self.call("admin", "GET", f"/api/v2/cases/{self.case_id}/forms/{form}/pdf", params=params)

    def pages_marked(self, res, words):
        with pymupdf.open(stream=res.content, filetype="pdf") as doc:
            return {words in p.get_text() for p in doc}

    def boxes(self, res):
        with pymupdf.open(stream=res.content, filetype="pdf") as doc:
            return {w.field_name.split(".")[-1]: w.field_value for p in doc for w in p.widgets()}

    # ------------------------------------------------------------------
    def fil_1_not_ready_says_what_is_missing_and_is_staff_only(self):
        v = self.filing()
        self.assertFalse(v["ready"])
        self.assertFalse(v["can_approve"])
        self.assertTrue(self.line(v, "interview")["ok"])
        self.assertEqual(self.line(v, "strategy")["problems"], ["The strategy is not confirmed."])
        self.assertIn("The document list has not been sent to the client.", self.line(v, "documents")["problems"])
        self.assertEqual([l["id"] for l in v["lines"]],
                         ["interview", "strategy", "documents", "details", "form_i130", "form_i130a", "same_answers"])
        res = self.approve(package_hash=v["package_hash"], confirmed=True)
        self.assertEqual(res.status_code, 409)
        self.assertIn("Not ready", res.json()["detail"])
        self.assertEqual(self.call("client", "GET", self.path).status_code, 403, "clients never see it")
        self.assertEqual(self.call("other_firm", "GET", self.path).status_code, 404)
        self.assertIsNone(self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["filing"]["decision"])

    def fil_2_documents_accepted_but_a_difference_needs_a_look(self):
        confirm_strategy(self.case_id, self.firm)
        res = self.call("admin", "POST", f"/api/v2/cases/{self.case_id}/gates/document_list", json={"decision": "approved"})
        self.assertEqual(res.status_code, 200, res.text)
        with service_tx() as conn:
            items = conn.execute("select id, person_id, name from verdikt.checklist_items where case_id = %s "
                                 "and required and status <> 'waived'", (self.case_id,)).fetchall()
            for it in items:
                doc = conn.execute(
                    "insert into verdikt.documents (case_id, firm_id, person_id, checklist_item_id, storage_path, "
                    "original_filename, mime_type, size_bytes, sha256, review_status, reviewed_by, reviewed_at, submitted_at) "
                    "values (%s, %s, %s, %s, %s, %s, 'image/jpeg', 1, %s, 'verified', %s, now(), now()) returning id",
                    (self.case_id, self.firm, it["person_id"], it["id"], f"test/{uuid.uuid4()}", f"{it['name'][:20]}.jpg",
                     "0" * 64, self.admin_id)).fetchone()["id"]
                conn.execute("update verdikt.checklist_items set status = 'accepted' where id = %s", (it["id"],))
                if it["name"].startswith("Passport"):        # the passport spells the surname differently
                    for field, value in (("beneficiary.passport.surname", "CHOUDHURY"),
                                         ("beneficiary.passport.given_names", "FARHANA")):
                        conn.execute(
                            "insert into verdikt.facts (case_id, firm_id, person_id, field, value, source_type, "
                            "source_document_id, confidence, status, created_by_user) "
                            "values (%s, %s, %s, %s, %s, 'document', %s, 0.95, 'proposed', %s)",
                            (self.case_id, self.firm, it["person_id"], field, json.dumps(value), doc, self.admin_id))
        self.assertTrue(items, "the standard list has required items")
        v = self.filing()
        self.assertTrue(self.line(v, "strategy")["ok"])
        self.assertTrue(self.line(v, "documents")["ok"], self.line(v, "documents")["problems"])
        self.assertEqual(self.line(v, "details")["problems"],
                         ["Full name (beneficiary): the values differ. Look at it and add a note."])
        self.assertFalse(self.line(v, "form_i130")["ok"])

    def fil_3_a_lawyer_notes_the_difference_for_the_values_shown(self):
        cm = self.call("admin", "GET", f"/api/v2/cases/{self.case_id}/crossmatch").json()
        name = next(c for c in cm["checks"] if c["id"] == "beneficiary_name")
        self.assertTrue(name["needs_review"])
        self.assertIsNone(name["review"])
        self.assertEqual(cm["counts"]["to_look_at"], 1)
        url = f"/api/v2/cases/{self.case_id}/crossmatch/beneficiary_name/review"
        good = {"values_hash": name["values_hash"], "note": "Same person: the passport uses another English spelling."}
        self.assertEqual(self.call("paralegal", "POST", url, json=good).status_code, 403, "the lawyer decides")
        self.assertEqual(self.call("client", "POST", url, json=good).status_code, 403)
        self.assertEqual(self.call("admin", "POST", url, json={**good, "values_hash": "b" * 64}).status_code, 409)
        self.assertEqual(self.call("admin", "POST", url, json={**good, "note": "   "}).status_code, 400)
        res = self.call("admin", "POST", f"/api/v2/cases/{self.case_id}/crossmatch/beneficiary_dob/review", json=good)
        self.assertEqual(res.status_code, 409, "this detail does not need a look")
        res = self.call("admin", "POST", url, json=good)
        self.assertEqual(res.status_code, 200, res.text)
        name = next(c for c in res.json()["checks"] if c["id"] == "beneficiary_name")
        self.assertEqual((name["review"]["note"], name["review"]["by"]), (good["note"], "Admin"))
        self.assertEqual(res.json()["counts"]["to_look_at"], 0)
        self.assertEqual(self.call("admin", "POST", url, json=good).status_code, 409, "already looked at")
        self.assertTrue(self.line(self.filing(), "details")["ok"])

    def fil_4_every_form_answer_confirmed_makes_it_ready(self):
        with service_tx() as conn:
            for form in FORMS["F2A_CONSULAR"]:
                for q in form.questions:
                    if q.fixed:
                        continue
                    conn.execute(
                        "insert into verdikt.facts (case_id, firm_id, field, value, source_type, source_quote, status, "
                        "created_by_user, verified_by, verified_at) values (%s, %s, %s, %s, 'attorney', "
                        "'Entered by the lawyer', 'verified', %s, %s, now())",
                        (self.case_id, self.firm, f"form.{form.id}.{q.key}", json.dumps(a_value(form, q)),
                         self.admin_id, self.admin_id))
        # The test values differ from the documents: each one must be looked at again before the case is ready.
        if self.documents_disagree:
            v = self.filing()
            self.assertFalse(v["ready"])
            self.assertIn("to check again", self.line(v, "form_i130")["problems"][0])
        for form in self.call("admin", "GET", f"/api/v2/cases/{self.case_id}/forms").json()["forms"]:
            for x in form["questions"]:
                if x.get("sources_differ"):
                    res = self.call("admin", "POST", f"/api/v2/cases/{self.case_id}/forms/{form['id']}/answers",
                                    json={"key": x["key"], "value": x["value"], "keep": True, "seen": [c["value"] for c in x["candidates"]]})
                    self.assertEqual(res.status_code, 200, res.text)
        v = self.filing()
        self.assertTrue(v["ready"], [l for l in v["lines"] if not l["ok"]])
        self.assertTrue(v["can_approve"])
        self.assertTrue(any("Part 4, items 25 to 44" in t for t in v["forms_listed"][0]["to_add"]), "told about the children")
        self.assertIn("Draft-", self.pdf().headers["content-disposition"])
        self.assertIsNone(v["approval"])
        self.assertEqual([f["left_blank"] for f in v["forms_listed"]], [0, 0])
        self.assertGreater(v["forms_listed"][0]["boxes_by_hand"], 0)
        p = self.filing("paralegal")
        self.assertTrue(p["ready"])
        self.assertFalse(p["can_approve"], "a paralegal sees the checklist but cannot approve")
        self.assertEqual(self.step(), ("final_review", "lawyer"), "the workflow waits for the lawyer's approval")

    def fil_4b_two_names_for_one_person_block_the_filing_until_they_agree(self):
        def surname(value, form="i130a", key="family_name"):
            res = self.call("admin", "POST", f"/api/v2/cases/{self.case_id}/forms/{form}/answers", json={"key": key, "value": value})
            self.assertEqual(res.status_code, 200, res.text)
            return next(q for q in res.json()["questions"] if q["key"] == key)
        old = next(q for q in self.call("admin", "GET", f"/api/v2/cases/{self.case_id}/forms").json()["forms"][1]["questions"]
                   if q["key"] == "family_name")["value"]
        q = surname("BEGUM")
        self.assertEqual((q["elsewhere"]["form"], q["elsewhere"]["value"]), ("Form I-130", old))
        v = self.filing()
        self.assertFalse(v["ready"])
        self.assertIn("“BEGUM”", self.line(v, "same_answers")["problems"][0])
        self.assertEqual(self.approve(package_hash=v["package_hash"], confirmed=True).status_code, 409, "cannot be approved")
        self.assertNotIn("elsewhere", surname(old))
        for x in self.call("admin", "GET", f"/api/v2/cases/{self.case_id}/forms").json()["forms"][1]["questions"]:
            if x.get("sources_differ"):
                self.call("admin", "POST", f"/api/v2/cases/{self.case_id}/forms/i130a/answers", json={
                    "key": x["key"], "value": x["value"], "keep": True, "seen": [c["value"] for c in x["candidates"]]})
        v = self.filing()
        self.assertTrue(v["ready"], [l for l in v["lines"] if not l["ok"]])
        self.assertEqual(sum(p["boxes"] for p in v["forms_listed"][0]["left_to_fill"]), v["forms_listed"][0]["boxes_by_hand"])

    def fil_5_only_a_lawyer_approves_the_package_as_shown(self):
        v = self.filing()
        self.assertEqual(self.approve("paralegal", package_hash=v["package_hash"], confirmed=True).status_code, 403)
        self.assertEqual(self.approve(package_hash=v["package_hash"]).status_code, 400, "the box must be ticked")
        res = self.approve(package_hash="c" * 64, confirmed=True)
        self.assertEqual(res.status_code, 409)
        self.assertIn("Something changed", res.json()["detail"])
        self.assertFalse(self.ready_to_file())
        res = self.approve(package_hash=v["package_hash"], confirmed=True, note="Reviewed with the client.")
        self.assertEqual(res.status_code, 200, res.text)
        ap = res.json()["approval"]
        self.assertEqual((ap["decision"], ap["approved"], ap["valid"], ap["by"], ap["note"]),
                         ("approved", True, True, "Admin", "Reviewed with the client."))
        self.assertFalse(res.json()["can_approve"])
        self.assertTrue(res.json()["can_withdraw"])
        self.assertEqual(self.approve(package_hash=v["package_hash"], confirmed=True).status_code, 409, "already approved")
        self.assertTrue(self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["filing"]["valid"])
        self.assertTrue(self.ready_to_file())
        self.assertEqual(self.step(), ("ready_to_file", "lawyer"))
        # The PDF now is the approved package: no mark, and exactly its answers
        res = self.pdf()
        self.assertIn("Approved-", res.headers["content-disposition"])
        self.assertEqual(self.pages_marked(res, "not approved for filing"), {False})
        type(self).approved_boxes = self.boxes(res)
        # The frozen package is on the record, with its fingerprint
        with service_tx() as conn:
            g = conn.execute("select package, package_hash from verdikt.gate_decisions where case_id = %s "
                             "and gate = 'final_filing' order by decided_at desc limit 1", (self.case_id,)).fetchone()
        self.assertEqual(g["package_hash"], v["package_hash"])
        self.assertEqual(fingerprint(g["package"]), g["package_hash"])
        self.assertIn("i130a", g["package"]["forms"])

    def fil_6_any_change_ends_the_approval(self):
        form = FORMS["F2A_CONSULAR"][0]
        q = next(q for q in form.questions if q.kind == "text" and not q.fixed and problem(form, q, "Tester") is None)
        res = self.call("admin", "POST", f"/api/v2/cases/{self.case_id}/forms/i130/answers",
                        json={"key": q.key, "value": "Tester"})
        self.assertEqual(res.status_code, 200, res.text)
        v = self.filing()
        self.assertTrue(v["ready"], "still complete, but not the package that was approved")
        self.assertEqual((v["approval"]["approved"], v["approval"]["valid"]), (True, False))
        self.assertTrue(v["can_approve"])
        res = self.pdf()
        self.assertEqual(self.pages_marked(res, "CHANGED AFTER APPROVAL: not approved for filing"), {True})
        self.assertIn("Not-approved-changed-", res.headers["content-disposition"])
        self.assertNotEqual(self.boxes(res), self.approved_boxes)
        res = self.pdf(version="approved")                       # what the lawyer approved can still be opened
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(self.boxes(res), self.approved_boxes)
        self.assertFalse(self.ready_to_file())
        self.assertFalse(self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["filing"]["valid"])
        self.assertEqual(self.step(), ("final_review", "lawyer"), "the workflow goes back to the final review")
        # A new upload waiting for review also ends it, and blocks a new approval
        res = self.approve(package_hash=v["package_hash"], confirmed=True)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertTrue(self.ready_to_file())
        with service_tx() as conn:
            conn.execute(
                "insert into verdikt.documents (case_id, firm_id, person_id, storage_path, original_filename, mime_type, "
                "size_bytes, sha256, review_status, submitted_at) values (%s, %s, %s, %s, 'late.jpg', 'image/jpeg', 1, %s, "
                "'pending', now())", (self.case_id, self.firm, self.beneficiary, f"test/{uuid.uuid4()}", "0" * 64))
        v = self.filing()
        self.assertFalse(v["ready"])
        self.assertIn("late.jpg (Other document) is waiting for your review.", self.line(v, "documents")["problems"])
        self.assertFalse(v["approval"]["valid"])
        self.assertFalse(self.ready_to_file())
        self.assertEqual(self.step(), ("document_review", "firm"), "back to reviewing documents, further than before")
        with service_tx() as conn:   # every step change is in the audit log: the history of how the case moved
            moves = [r["s"] for r in conn.execute(
                "select after->>'current_step' as s from verdikt.audit_log where table_name = 'cases' "
                "and row_id = %s and action = 'UPDATE' order by id", (str(self.case_id),)).fetchall()]
        self.assertEqual(moves[-4:], ["ready_to_file", "final_review", "ready_to_file", "document_review"])

    def fil_7_a_lawyer_withdraws_with_a_reason_and_nothing_is_erased(self):
        url = f"{self.approve_path}/withdraw"
        self.assertEqual(self.call("paralegal", "POST", url, json={"note": "x"}).status_code, 403)
        self.assertEqual(self.call("admin", "POST", url, json={"note": " "}).status_code, 400)
        res = self.call("admin", "POST", url, json={"note": "The client sent a newer passport."})
        self.assertEqual(res.status_code, 200, res.text)
        ap = res.json()["approval"]
        self.assertEqual((ap["decision"], ap["approved"], ap["valid"]), ("returned", False, False))
        self.assertFalse(res.json()["can_withdraw"])
        self.assertEqual(self.pdf(version="approved").status_code, 409, "withdrawn: there is no approved version")
        self.assertEqual(self.pages_marked(self.pdf(), "DRAFT: not approved for filing"), {True})
        self.assertEqual(self.call("admin", "POST", url, json={"note": "again"}).status_code, 409)
        with service_tx() as conn:
            rows = conn.execute("select decision::text as d from verdikt.gate_decisions where case_id = %s "
                                "and gate = 'final_filing' order by decided_at", (self.case_id,)).fetchall()
            self.assertEqual([r["d"] for r in rows], ["approved", "approved", "returned"])
            with self.assertRaises(psycopg.Error):
                conn.execute("update verdikt.gate_decisions set note = 'changed' where case_id = %s "
                             "and gate = 'final_filing'", (self.case_id,))
        with service_tx() as conn:
            with self.assertRaises(psycopg.Error):
                conn.execute("delete from verdikt.crossmatch_reviews where case_id = %s", (self.case_id,))


if __name__ == "__main__":
    loader = unittest.TestLoader()
    loader.testMethodPrefix = "fil_"
    unittest.main(testLoader=loader)
