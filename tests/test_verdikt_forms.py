"""Agent 5 end to end: prepared answers, confirming them, the filled PDF, and who may see it.

Needs local Supabase running. From the tests folder:
    ~/miniconda3/envs/agent/bin/python test_verdikt_forms.py -v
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

import pymupdf  # noqa: E402

from verdikt.db import service_tx  # noqa: E402


class FormTests(DocumentFlowTests):
    """Reuses the document tests' firm and case; runs only the form_* tests below."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with service_tx() as conn:
            cls.admin_id = conn.execute("select user_id from verdikt.firm_members where firm_id = %s",
                                        (cls.firm,)).fetchone()["user_id"]
            # Interview answers the lawyer marked correct
            for field, value in (("marriage.date", "2022-02-14"), ("marriage.city", "Dhaka"),
                                 ("marriage.country", "Bangladesh"), ("petitioner.had_prior_marriage", "no"),
                                 ("petitioner.immigration_status", "permanent_resident")):
                conn.execute(
                    "insert into verdikt.facts (case_id, firm_id, field, value, source_type, source_quote, status, "
                    "created_by_user, verified_by, verified_at) values (%s, %s, %s, %s, 'client_answer', 'test answer', "
                    "'verified', %s, %s, now())", (cls.case_id, cls.firm, field, json.dumps(value), cls.admin_id, cls.admin_id))
        confirm_strategy(cls.case_id, cls.firm)
        cls._call("admin", "POST", f"/api/v2/cases/{cls.case_id}/gates/document_list", json={"decision": "approved"})
        # An accepted green card, and a passport the firm has not reviewed yet
        cls.add_document(cls.petitioner, "gc.jpg", "verified", [("petitioner.green_card.surname", "AHMED", 0.95),
                                                               ("petitioner.green_card.date_of_birth", "1988-03-11", 0.95),
                                                               ("petitioner.green_card.given_names", "RAHIM", 0.3)])
        cls.add_document(cls.beneficiary, "passport.jpg", "pending", [("beneficiary.passport.surname", "CHOWDHURY", 0.95)])

    @classmethod
    def add_document(cls, person, name, review, fields):
        with service_tx() as conn:
            doc = conn.execute(
                "insert into verdikt.documents (case_id, firm_id, person_id, storage_path, original_filename, mime_type, "
                "size_bytes, sha256, review_status, reviewed_by, reviewed_at, submitted_at) "
                "values (%s, %s, %s, %s, %s, 'image/jpeg', 1, %s, %s, %s, %s, now()) returning id",
                (cls.case_id, cls.firm, person, f"test/{uuid.uuid4()}", name, "0" * 64, review,
                 cls.admin_id if review == "verified" else None, "now()" if review == "verified" else None)).fetchone()["id"]
            for field, value, conf in fields:
                conn.execute(
                    "insert into verdikt.facts (case_id, firm_id, person_id, field, value, source_type, source_document_id, "
                    "confidence, status, created_by_user) values (%s, %s, %s, %s, %s, 'document', %s, %s, 'proposed', %s)",
                    (cls.case_id, cls.firm, person, field, json.dumps(value), doc, conf, cls.admin_id))

    def form(self, who="admin"):
        res = self.call(who, "GET", f"/api/v2/cases/{self.case_id}/forms")
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()["forms"][0]

    def q(self, form, key):
        return next(x for x in form["questions"] if x["key"] == key)

    def answer(self, key, value, who="admin", **more):
        return self.call(who, "POST", f"/api/v2/cases/{self.case_id}/forms/i130/answers", json={"key": key, "value": value, **more})

    def form_1_answers_come_from_accepted_documents_and_checked_answers(self):
        f = self.form()
        self.assertEqual((f["name"], f["edition"], f["not_ready"]), ("Form I-130", "04/01/24", None))
        fam = self.q(f, "petitioner.family_name")
        self.assertEqual((fam["state"], fam["value"], fam["source"]), ("suggested", "AHMED", "Green card (gc.jpg)"))
        self.assertEqual(self.q(f, "petitioner.marriage_date")["value"], "2022-02-14")
        self.assertEqual(self.q(f, "petitioner.times_married")["value"], "1")
        self.assertEqual(self.q(f, "relationship")["state"], "confirmed")
        self.assertEqual(self.q(f, "beneficiary.family_name")["state"], "missing", "a document not yet accepted is not used")
        self.assertEqual(self.q(f, "petitioner.given_name")["state"], "missing", "an unsure reading is not used")

    def form_2_confirming_saves_where_it_came_from_and_keeps_the_strategy(self):
        res = self.answer("petitioner.family_name", "ahmed")
        self.assertEqual(res.status_code, 200, res.text)
        fam = self.q(res.json(), "petitioner.family_name")
        self.assertEqual((fam["state"], fam["value"], fam["by"]), ("confirmed", "ahmed", "Admin"))
        self.assertEqual(fam["source"], "Confirmed from: Green card (gc.jpg)")
        # Changing it adds a new fact and supersedes the old one
        self.assertEqual(self.answer("petitioner.family_name", "Ahmad").status_code, 200)
        fam = self.q(self.form(), "petitioner.family_name")
        self.assertEqual((fam["value"], fam["source"], fam["sources_differ"]), ("Ahmad", "Entered by the lawyer", True))
        with service_tx() as conn:
            rows = conn.execute("select status::text as s from verdikt.facts where case_id = %s and field = %s",
                                (self.case_id, "form.i130.petitioner.family_name")).fetchall()
        self.assertEqual(sorted(r["s"] for r in rows), ["superseded", "verified"])
        strategy = self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["strategy"]
        self.assertTrue(strategy["confirmed"])
        self.assertFalse(strategy["stale"], "form answers are not strategy facts")

    def form_2b_keeping_an_answer_and_a_source_that_arrives_later(self):
        key = "petitioner.family_name"
        self.assertEqual(self.answer(key, "Ahmad", keep=True, seen=["SOMETHING ELSE"]).status_code, 409, "a source changed since")
        self.assertEqual(self.answer(key, "Ahmed", keep=True).status_code, 409, "keep is only for the answer shown")
        res = self.answer(key, "Ahmad", keep=True, seen=["AHMED"])
        self.assertEqual(res.status_code, 200, res.text)
        fam = self.q(res.json(), key)
        self.assertFalse(fam["sources_differ"])
        self.assertEqual(fam["source"], "Kept by the lawyer. Another source says: AHMED (Green card (gc.jpg))")
        # A newer accepted card that says something else asks the lawyer again.
        self.add_document(self.petitioner, "gc-new.jpg", "verified", [("petitioner.green_card.surname", "AHMEDD", 0.95)])
        self.assertTrue(self.q(self.form(), key)["sources_differ"])
        with service_tx() as conn:
            conn.execute("update verdikt.documents set review_status = 'rejected' where case_id = %s and original_filename = 'gc-new.jpg'",
                         (self.case_id,))
        self.assertFalse(self.q(self.form(), key)["sources_differ"])

    def form_2c_a_colleague_can_change_a_confirmed_answer(self):
        """Found 2026-12-23: only the person who confirmed an answer could replace it."""
        email = f"colleague.{self.tag}@test.local"
        uid = find_or_create_user(email)
        with service_tx() as conn:
            conn.execute("insert into verdikt.firm_members (firm_id, user_id, role, full_name) values (%s, %s, 'attorney', 'Cole')",
                         (self.firm, uid))
        self.tokens["colleague"] = real_token(email)
        res = self.answer("petitioner.family_name", "Ahmed", who="colleague")
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(self.q(res.json(), "petitioner.family_name")["by"], "Cole")
        self.assertEqual(self.answer("petitioner.family_name", "Ahmad").status_code, 200)
        with service_tx() as conn:
            rows = conn.execute("select verified_by::text as v from verdikt.facts where case_id = %s and field = %s "
                                "and status = 'superseded'", (self.case_id, "form.i130.petitioner.family_name")).fetchall()
        self.assertIn(str(uid), {r["v"] for r in rows}, "the replaced answer still says who confirmed it")

    def form_3_values_that_do_not_fit_are_refused(self):
        self.assertEqual(self.answer("petitioner.date_of_birth", "11 March 1988").status_code, 422)
        self.assertEqual(self.answer("petitioner.family_name", " ").status_code, 422, "a needed answer cannot be blank")
        for bad in ("W" * 40, "সাদিয়া", "Łukasz"):
            self.assertEqual(self.answer("petitioner.family_name", bad).status_code, 422, bad)
        self.assertEqual(self.answer("relationship", "spouse").status_code, 409, "follows from the case type")
        self.assertEqual(self.answer("no.such.question", "x").status_code, 404)
        self.assertEqual(self.answer("petitioner.middle_name", "").status_code, 200, "'if any' may be left blank")
        self.assertEqual(self.answer("petitioner.date_of_birth", "03/11/1988").status_code, 200)
        self.assertEqual(self.answer("petitioner.sex", "M").status_code, 200)

    def form_4_pdf_has_confirmed_answers_only(self):
        res = self.call("admin", "GET", f"/api/v2/cases/{self.case_id}/forms/i130/pdf")
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.headers["content-type"], "application/pdf")
        self.assertIn("Draft-", res.headers["content-disposition"])
        with pymupdf.open(stream=res.content, filetype="pdf") as doc:
            self.assertTrue(all("DRAFT: not approved for filing" in p.get_text() for p in doc), "every page is marked")
        self.assertEqual(self.call("admin", "GET", f"/api/v2/cases/{self.case_id}/forms/i130/pdf",
                                   params={"version": "approved"}).status_code, 409, "never approved")
        with pymupdf.open(stream=res.content, filetype="pdf") as doc:
            b = {w.field_name.split(".")[-1]: w.field_value for p in doc for w in p.widgets()}
        self.assertEqual(b["Pt2Line4a_FamilyName[0]"], "Ahmad")
        self.assertEqual(b["Pt2Line8_DateofBirth[0]"], "03/11/1988")
        self.assertNotIn(b["Pt2Line9_Male[0]"], (False, "Off"))
        self.assertFalse(b["Pt2Line18_DateOfMarriage[0]"], "a suggestion is not filled until confirmed")

    def form_5_only_this_firm_can_see_or_change_it(self):
        self.assertEqual(self.call("other_firm", "GET", f"/api/v2/cases/{self.case_id}/forms").status_code, 404)
        self.assertEqual(self.call("other_firm", "GET", f"/api/v2/cases/{self.case_id}/forms/i130/pdf").status_code, 404)
        self.assertEqual(self.call("client", "GET", f"/api/v2/cases/{self.case_id}/forms").status_code, 403)
        self.assertEqual(self.call("client", "POST", f"/api/v2/cases/{self.case_id}/forms/i130/answers",
                                   json={"key": "petitioner.family_name", "value": "X"}).status_code, 403)


if __name__ == "__main__":
    loader = unittest.TestLoader()
    loader.testMethodPrefix = "form_"
    unittest.main(testLoader=loader)
