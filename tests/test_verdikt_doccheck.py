"""Agent 3 wired into uploads: what is saved, and what the client and the firm see.

The AI is replaced by a fake checker (the checker itself is tested in
test_doccheck_rules.py and the eval). Needs local Supabase. From the project root:
    ~/miniconda3/envs/agent/bin/python tests/test_verdikt_doccheck.py -v
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
from test_verdikt_documents import JPEG, DocumentFlowTests  # noqa: E402
from strategy_helpers import confirm_strategy  # noqa: E402

import psycopg  # noqa: E402

from verdikt import documents  # noqa: E402
from verdikt.db import service_tx, user_tx  # noqa: E402
from verdikt.doccheck import run  # noqa: E402
from verdikt.doccheck.check import CheckResult, FieldRead, Finding, overall_of  # noqa: E402
from verdikt.doccheck.spec import FINDINGS  # noqa: E402


def finding(code):
    level, message, note = FINDINGS[code]
    return Finding(code, level, message, note)


def fake_checker(doc_type, findings=(), fields=None, sides="not_a_card"):
    def checker(content, mime, requested, today=None):
        r = CheckResult(requested=requested, doc_type=doc_type, ai_ok=True, findings=[finding(c) for c in findings],
                        fields=fields or {}, measures={"sides": sides})
        r.overall = overall_of(r.findings, True)
        return r
    return checker


def using(checker):
    """Uploads in this block are checked by `checker` instead of the AI."""
    return mock.patch.object(documents, "run_check", lambda doc_id, content: run.run_check(doc_id, content, checker=checker))


class DocCheckTests(DocumentFlowTests):
    """Reuses the document tests' firm, case and client; runs only the check_* tests below."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        confirm_strategy(cls.case_id, cls.firm)
        cls._call("admin", "POST", f"/api/v2/cases/{cls.case_id}/gates/document_list", json={"decision": "approved"})

    def doc_row(self, filename):
        with service_tx() as conn:
            return conn.execute("select * from verdikt.documents where case_id = %s and original_filename = %s",
                                (self.case_id, filename)).fetchone()

    def client_doc(self, filename):
        return next(d for d in self.call("client", "GET", "/api/v2/me/case").json()["documents"]
                    if d["original_filename"] == filename)

    def check_1_result_saved_and_fields_become_proposed_facts(self):
        fields = {"passport_number": FieldRead("A06712385", "A06712385", 1, "high", "machine-readable lines agree"),
                  "date_of_expiry": FieldRead("2032-01-09", "09 JAN 2032", 1, "medium"),
                  "date_of_issue": FieldRead(None, "10/01/2022", 1, "low", "date can be read more than one way")}
        with using(fake_checker("passport", ["blurry", "expires_soon"], fields)):
            res = self.upload(self.my_items()["Passport (photo page)"]["id"], "passport.jpg", JPEG)
        self.assertEqual(res.status_code, 201, res.text)

        doc = self.doc_row("passport.jpg")
        self.assertEqual(doc["check_status"], "done")
        self.assertEqual(doc["check_overall"], "has_warnings")
        with service_tx() as conn:
            facts = {f["field"]: f for f in conn.execute(
                "select * from verdikt.facts where source_document_id = %s", (doc["id"],)).fetchall()}
            run_row = conn.execute("select * from verdikt.agent_runs where id = %s", (doc["check_run_id"],)).fetchone()
        self.assertEqual(set(facts), {"beneficiary.passport.passport_number", "beneficiary.passport.date_of_expiry"})
        f = facts["beneficiary.passport.passport_number"]
        self.assertEqual((f["status"], f["source_type"], f["value"], f["source_quote"]),
                         ("proposed", "document", "A06712385", "A06712385"))
        self.assertEqual(float(f["confidence"]), 0.95)
        self.assertEqual(run_row["agent"], "doc_check")
        self.assertEqual(run_row["status"], "succeeded")

        # The client sees only the plain message for them; the firm-only finding stays with the firm.
        mine = self.client_doc("passport.jpg")
        self.assertFalse(mine["checking"])
        self.assertEqual(mine["check_messages"], [{"level": "warning", "message": FINDINGS["blurry"][1]}])
        self.assertNotIn("check_result", mine)
        with service_tx() as conn:   # the firm sees it once the client has sent it (tested in test_verdikt_documents)
            conn.execute("update verdikt.documents set submitted_at = now() where id = %s", (doc["id"],))
        firm = next(d for d in self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["documents"]
                    if d["original_filename"] == "passport.jpg")
        self.assertEqual({x["code"] for x in firm["check_result"]["findings"]}, {"blurry", "expires_soon"})
        self.assertIn("date_of_issue", firm["check_result"]["fields"])  # unconverted date kept for a person

    def check_2_crash_fails_closed(self):
        def crashing(*a, **k):
            raise RuntimeError("model server down")
        with using(crashing):
            self.upload(self.my_items()["Birth certificate"]["id"], "birth.jpg", JPEG)
        doc = self.doc_row("birth.jpg")
        self.assertEqual(doc["check_status"], "failed")
        self.assertEqual(doc["check_overall"], "has_warnings")
        self.assertEqual([f["code"] for f in doc["check_result"]["findings"]], ["could_not_check"])
        self.assertEqual(self.client_doc("birth.jpg")["check_messages"], [])  # the client is not alarmed
        with service_tx() as conn:
            n = conn.execute("select count(*) as n from verdikt.facts where source_document_id = %s", (doc["id"],)).fetchone()["n"]
            run_row = conn.execute("select status, error from verdikt.agent_runs where id = %s", (doc["check_run_id"],)).fetchone()
        self.assertEqual(n, 0)
        self.assertEqual(run_row["status"], "failed")
        self.assertIn("model server down", run_row["error"])

    def check_3_green_card_sides_in_two_files(self):
        item = self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()
        gc = next(i["id"] for i in item["checklist"] if i["name"] == "Green card (front and back)")
        # Staff upload on the petitioner's behalf is not a client route: use the petitioner item via service.
        with using(fake_checker("green_card", ["missing_side"], sides="front")):
            self._upload_as_service(gc, "gc_front.jpg")
        self.assertEqual(self.doc_row("gc_front.jpg")["check_overall"], "has_blocking")
        with using(fake_checker("green_card", ["missing_side"], sides="back")):
            self._upload_as_service(gc, "gc_back.jpg")
        for name in ("gc_front.jpg", "gc_back.jpg"):
            doc = self.doc_row(name)
            self.assertEqual(doc["check_overall"], "looks_good", name)
            self.assertEqual(doc["check_result"]["findings"], [], name)

    def _upload_as_service(self, item_id, filename):
        """Insert a document for the petitioner (no petitioner login in this test) and run the check."""
        import uuid
        doc_id = str(uuid.uuid4())
        with service_tx() as conn:
            conn.execute(
                "insert into verdikt.documents (id, case_id, firm_id, person_id, checklist_item_id, storage_path, "
                "original_filename, mime_type, size_bytes, sha256) values (%s, %s, %s, %s, %s, %s, %s, 'image/jpeg', 10, %s)",
                (doc_id, self.case_id, self.firm, self.petitioner, item_id, f"{self.firm}/{self.case_id}/{doc_id}/{filename}",
                 filename, "0" * 64))
        documents.run_check(doc_id, JPEG)

    def check_5_child_birth_certificate_age_and_kept_apart(self):
        """A child's birth certificate is checked for age, and its details are saved as the child's,
        never as the parent's own birth details (which feed the forms and the matching check)."""
        fields = {"full_name": FieldRead("FARZANA ISLAM", "FARZANA ISLAM", 1, "high"),
                  "date_of_birth": FieldRead("1996-03-14", "14 MAR 1996", 1, "high")}
        item = self.my_items()["Birth certificate of each child under 21"]
        with using(fake_checker("birth_certificate", fields=fields)):
            self.assertEqual(self.upload(item["id"], "child_birth.jpg", JPEG).status_code, 201)
        doc = self.doc_row("child_birth.jpg")
        self.assertEqual([f["code"] for f in doc["check_result"]["findings"]], ["not_under_21"])
        self.assertEqual(doc["check_overall"], "has_warnings")
        self.assertIn("21 or older", self.client_doc("child_birth.jpg")["check_messages"][0]["message"])
        with service_tx() as conn:
            got = {r["field"] for r in conn.execute("select field from verdikt.facts where source_document_id = %s",
                                                    (doc["id"],))}
        self.assertEqual(got, {"beneficiary.child_birth_certificate.full_name",
                               "beneficiary.child_birth_certificate.date_of_birth"})

    def _pending(self, item, filename):
        """An upload whose check never ran: the server stopped in the middle."""
        with mock.patch.object(documents, "run_check_safely", lambda *a: None):
            self.assertEqual(self.upload(item["id"], filename, JPEG).status_code, 201)
        return self.doc_row(filename)

    def _sent(self, *docs, minutes_ago=0):
        with service_tx() as conn:
            for d in docs:
                conn.execute("update verdikt.documents set submitted_at = now(), check_started_at = now() - make_interval(mins => %s) "
                             "where id = %s", (minutes_ago, d["id"]))

    def firm_doc(self, filename):
        return next(d for d in self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["documents"]
                    if d["original_filename"] == filename)

    def check_6_a_check_that_was_cut_off_can_be_started_again(self):
        doc = self._pending(self.my_items()["Passport (photo page)"], "cutoff.jpg")
        self._sent(doc)
        url = f"/api/v2/documents/{doc['id']}/check-again"
        self.assertTrue(self.client_doc("cutoff.jpg")["checking"])
        self.assertFalse(self.firm_doc("cutoff.jpg")["check_stuck"])
        self.assertEqual(self.call("admin", "POST", url).status_code, 409, "still running: no second check")
        self._sent(doc, minutes_ago=16)
        self.assertFalse(self.client_doc("cutoff.jpg")["checking"], "the client is not kept waiting")
        self.assertTrue(self.firm_doc("cutoff.jpg")["check_stuck"])
        self.assertEqual(self.call("client", "POST", url).status_code, 403)
        self.assertEqual(self.call("other_firm", "POST", url).status_code, 404)
        seen = []

        def checker(content, *a, **k):
            seen.append(content)
            return fake_checker("passport")(content, *a, **k)
        with using(checker):
            res = self.call("admin", "POST", url)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(seen, [JPEG], "the stored file itself was checked, once")
        d = self.firm_doc("cutoff.jpg")
        self.assertEqual((d["check_status"], d["check_stuck"]), ("done", False))
        self.assertEqual(self.call("admin", "POST", url).status_code, 409, "a finished check is not run again")

    def check_7_rejecting_a_spare_file_keeps_the_accepted_one(self):
        item = self.my_items()["Passport (photo page)"]
        good, spare = self._pending(item, "good.jpg"), self._pending(item, "spare.jpg")
        self._sent(good, spare)

        def review(doc, **body):
            return self.call("admin", "POST", f"/api/v2/documents/{doc['id']}/review", json=body)

        def status():
            return self.my_items()["Passport (photo page)"]["status"]
        self.assertEqual(review(good, decision="verified").status_code, 200)
        res = review(spare, decision="rejected", note="Same page twice.")
        self.assertEqual(res.status_code, 409, "the lawyer says if a new file is still needed")
        self.assertEqual((status(), self.doc_row("spare.jpg")["review_status"]), ("accepted", "pending"), "nothing changed yet")
        self.assertEqual(review(spare, decision="needs_review").status_code, 200)
        self.assertEqual(status(), "accepted")
        self.assertEqual(review(spare, decision="rejected", note="Same page twice.", need_new_file=False).status_code, 200)
        self.assertEqual(status(), "accepted")
        # The other side of a card, for example: the client must be able to send a new one.
        self.assertEqual(review(spare, decision="rejected", note="Too dark.", need_new_file=True).status_code, 200)
        self.assertEqual(status(), "rejected")
        self.assertEqual(review(good, decision="rejected", note="Wrong.").status_code, 200, "no other accepted file: no question")
        self.assertEqual(status(), "rejected")

    def check_4_users_cannot_write_a_check_result(self):
        from verdikt.auth import CurrentUser
        import jwt
        claims = jwt.decode(self.tokens["client"], options={"verify_signature": False})
        user = CurrentUser(id=claims["sub"], email=claims.get("email"), claims=claims)
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            with user_tx(user) as conn:
                conn.execute(
                    "insert into verdikt.documents (case_id, firm_id, person_id, storage_path, original_filename, "
                    "mime_type, size_bytes, sha256, check_status, check_overall, checked_at) "
                    "values (%s, %s, %s, 'x/y', 'x.jpg', 'image/jpeg', 1, %s, 'done', 'looks_good', now())",
                    (self.case_id, self.firm, self.beneficiary, "0" * 64))


if __name__ == "__main__":
    loader = unittest.TestLoader()
    loader.testMethodPrefix = "check_"
    unittest.main(testLoader=loader)
