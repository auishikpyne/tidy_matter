"""Client uploads and staff review, with real users and the real private bucket.

Needs local Supabase running and backend/.env filled in. From the project root:
    ~/miniconda3/envs/agent/bin/python tests/test_verdikt_documents.py -v
"""
import hashlib
import os
import sys
import unittest

import httpx

sys.path.insert(0, os.path.dirname(__file__))
from firm_case import JPEG, PDF, FirmCase  # noqa: E402

from verdikt.config import settings  # noqa: E402
from verdikt.legal import documents  # noqa: E402
from verdikt.db import service_tx  # noqa: E402

FAKE_PDF = b"MZ\x90\x00 this is really a program, not a PDF"


class DocumentFlowTests(FirmCase):
    # Tests run in name order; the numbers keep the story in sequence.
    def test_01_before_approval_client_sees_no_list_and_cannot_upload(self):
        mine = self.call("client", "GET", "/api/v2/me/case").json()
        self.assertFalse(mine["document_list_ready"])
        self.assertEqual(mine["checklist"], [])
        self.assertEqual(mine["firm_name"], f"Docs Firm {self.tag}", "the client sees their firm's name")
        res = self.upload(self.item_ids_for(self.beneficiary)[0], "passport.pdf", PDF)
        self.assertEqual(res.status_code, 409)

    def test_02_after_approval_client_sees_their_list_and_their_family_s(self):
        """One client per case uploads for everyone on it: the petitioner has no sign-in, so the client sees
        the petitioner's requests too, under the petitioner's name, after their own."""
        self.approve_list()
        recommended = documents.recommend("F2A_CONSULAR", {})
        items = self.my_items()
        self.assertEqual(set(items), {d["name"] for d in recommended if d["role"] == "beneficiary"})
        family = self.my_items(self.petitioner)
        self.assertEqual(set(family), {d["name"] for d in recommended if d["role"] == "petitioner"})
        self.assertEqual({i["person_name"] for i in family.values()}, {"Rahim Uddin"})
        order = [str(i["person_id"]) for i in self.call("client", "GET", "/api/v2/me/case").json()["checklist"]]
        self.assertEqual(order[0], str(self.beneficiary), "the client's own documents come first")

    def doc(self, name):
        with service_tx() as conn:
            return conn.execute("select * from verdikt.documents where case_id = %s and original_filename = %s "
                                "order by uploaded_at desc limit 1", (self.case_id, name)).fetchone()

    def test_02b_client_gets_an_email_and_a_notice(self):
        self.assertIn("Your document list is ready", self.emails_to(self.client_email))
        mine = self.call("client", "GET", "/api/v2/me/case").json()
        self.assertEqual([n["kind"] for n in mine["notices"]], ["list_sent"])
        self.assertEqual(self.call("client", "POST", "/api/v2/me/notifications/read").status_code, 200)
        self.assertEqual(self.call("client", "GET", "/api/v2/me/case").json()["notices"], [], "closed notices stay closed")

    def test_03_upload_is_private_and_unseen_until_submitted(self):
        item = self.my_items()["Passport (photo page)"]
        res = self.upload(item["id"], "../../passport scan.pdf", PDF)
        self.assertEqual(res.status_code, 201, res.text)
        self.assertEqual(self.my_items()["Passport (photo page)"]["status"], "requested", "not sent yet")
        doc = self.doc("passport_scan.pdf")
        self.assertEqual(doc["sha256"], hashlib.sha256(PDF).hexdigest())
        self.assertEqual(doc["original_filename"], "passport_scan.pdf", "folders and spaces stripped from the name")
        self.assertTrue(doc["storage_path"].startswith(f"{self.firm}/{self.case_id}/"))
        self.assertIsNone(doc["submitted_at"])
        # The bucket is private: no public link works
        public = httpx.get(f"{settings().supabase_url}/storage/v1/object/public/case-documents/{doc['storage_path']}", timeout=10)
        self.assertNotEqual(public.status_code, 200)
        # The firm does not see a file the client has not sent
        self.assertEqual(self.call("admin", "GET", f"/api/v2/documents/{doc['id']}/link").status_code, 404)
        detail = self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()
        self.assertEqual(detail["documents"], [])
        # Submit waits until every required document has a file
        state = self.call("client", "GET", "/api/v2/me/case").json()["submit"]
        self.assertFalse(state["can_submit"])
        self.assertEqual(state["new_files"], 1)
        self.assertIn("Birth certificate", state["missing"])
        self.assertIn("Green card (front and back) for Rahim", state["missing"], "a family document is named for them")
        self.assertEqual(self.call("client", "POST", "/api/v2/me/documents/submit").status_code, 409)

    def test_04_disguised_and_wrong_files_are_refused(self):
        item = self.my_items()["Birth certificate"]
        self.assertEqual(self.upload(item["id"], "birth.pdf", FAKE_PDF).status_code, 415, "renamed program file")
        self.assertEqual(self.upload(item["id"], "birth.exe", FAKE_PDF).status_code, 415, "program file")
        self.assertEqual(self.upload(item["id"], "birth.pdf", b"").status_code, 400, "empty file")

    def test_05_client_uploads_for_family_but_not_for_other_cases(self):
        item = self.my_items(self.petitioner)["Green card (front and back)"]
        self.assertEqual(self.upload(item["id"], "rahim-green-card.jpg", JPEG).status_code, 201)
        doc = self.doc("rahim-green-card.jpg")
        self.assertEqual(str(doc["person_id"]), str(self.petitioner), "filed under the person it belongs to")
        res = self.call("client", "POST", f"/api/v2/me/documents/{doc['id']}/withdraw")
        self.assertEqual(res.status_code, 200, "and can remove it before sending")
        # Another firm's request stays out of reach
        with service_tx() as conn:
            other = conn.execute("select id from verdikt.checklist_items where case_id <> %s limit 1",
                                 (self.case_id,)).fetchone()
        if other:
            self.assertEqual(self.upload(str(other["id"]), "x.jpg", JPEG).status_code, 404)

    def test_06_client_can_remove_a_file_before_sending(self):
        item = self.my_items()["Birth certificate"]
        self.assertEqual(self.upload(item["id"], "wrong-file.jpg", JPEG).status_code, 201)
        doc_id = self.doc("wrong-file.jpg")["id"]
        res = self.call("client", "POST", f"/api/v2/me/documents/{doc_id}/withdraw")
        self.assertEqual(res.status_code, 200, res.text)
        self.assertNotIn(str(doc_id), [str(d["id"]) for d in res.json()["documents"]])
        self.assertIsNotNone(self.doc("wrong-file.jpg")["withdrawn_at"], "kept on record, not deleted")
        self.assertEqual(self.call("client", "POST", f"/api/v2/me/documents/{doc_id}/withdraw").status_code, 409)

    def test_07_submit_sends_everything_to_the_firm(self):
        mine = self.call("client", "GET", "/api/v2/me/case").json()
        live = {d["checklist_item_id"] for d in mine["documents"]}
        for i in mine["checklist"]:
            if i["required"] and i["id"] not in live:
                self.assertEqual(self.upload(i["id"], f"{i['name'][:12]}.jpg", JPEG).status_code, 201)
        state = self.call("client", "GET", "/api/v2/me/case").json()["submit"]
        self.assertTrue(state["can_submit"], state)
        res = self.call("client", "POST", "/api/v2/me/documents/submit")
        self.assertEqual(res.status_code, 200, res.text)
        after = res.json()
        self.assertIsNotNone(after["submit"]["last_submitted_at"])
        self.assertEqual(after["submit"]["new_files"], 0)
        required = [i for i in after["checklist"] if i["required"]]
        self.assertTrue(all(i["status"] == "uploaded" for i in required), required)
        # Now the firm sees the files (not the removed one) and has a notice
        doc = self.doc("passport_scan.pdf")
        link = self.call("admin", "GET", f"/api/v2/documents/{doc['id']}/link").json()["url"]
        self.assertEqual(httpx.get(link, timeout=10).content, PDF)
        names = {d["original_filename"] for d in self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["documents"]}
        self.assertIn("passport_scan.pdf", names)
        self.assertNotIn("wrong-file.jpg", names)
        with service_tx() as conn:
            kinds = [r["kind"] for r in conn.execute(
                "select kind from verdikt.notifications where case_id = %s and audience = 'firm'", (self.case_id,)).fetchall()]
        self.assertIn("documents_submitted", kinds)
        # Sent files can no longer be removed, and there is nothing new to send
        self.assertEqual(self.call("client", "POST", f"/api/v2/me/documents/{doc['id']}/withdraw").status_code, 409)
        self.assertEqual(self.call("client", "POST", "/api/v2/me/documents/submit").status_code, 409)
        self.assertEqual(self.call("other_firm", "GET", f"/api/v2/documents/{doc['id']}/link").status_code, 404)
        self.assertEqual(self.call("client", "GET", f"/api/v2/documents/{doc['id']}/link").status_code, 200, "the owner can")

    def test_08_reject_needs_reason_and_client_sees_it(self):
        doc_id = self.doc("passport_scan.pdf")["id"]
        self.assertEqual(self.call("client", "POST", f"/api/v2/documents/{doc_id}/review", json={"decision": "verified"}).status_code,
                         403, "clients cannot review documents")
        self.assertEqual(self.call("admin", "POST", f"/api/v2/documents/{doc_id}/review", json={"decision": "rejected"}).status_code, 400)
        reason = "The photo is blurry and the bottom lines are cut off. Please retake it in good light."
        res = self.call("admin", "POST", f"/api/v2/documents/{doc_id}/review", json={"decision": "rejected", "note": reason})
        self.assertEqual(res.status_code, 200, res.text)
        mine = self.call("client", "GET", "/api/v2/me/case").json()
        self.assertEqual(self.my_items()["Passport (photo page)"]["status"], "rejected")
        self.assertEqual(next(d for d in mine["documents"] if str(d["id"]) == str(doc_id))["review_note"], reason)
        self.assertIn("Passport (photo page)", mine["submit"]["missing"], "a rejected file needs a new one")

    def test_09_reupload_submit_verify_then_all_accepted(self):
        item = self.my_items()["Passport (photo page)"]
        self.assertEqual(self.upload(item["id"], "passport-retake.jpg", JPEG).status_code, 201)
        self.assertEqual(self.call("client", "POST", "/api/v2/me/documents/submit").status_code, 200)
        self.assertEqual(self.my_items()["Passport (photo page)"]["status"], "uploaded")
        detail = self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()
        for d in detail["documents"]:
            if d["review_status"] == "pending":
                ok = self.call("admin", "POST", f"/api/v2/documents/{d['id']}/review", json={"decision": "verified"})
                self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(self.my_items()["Passport (photo page)"]["status"], "accepted")
        self.assertEqual(self.upload(item["id"], "again.jpg", JPEG).status_code, 409, "accepted items are locked for the client")
        self.assertEqual(self.emails_to(self.client_email).count("All your documents are accepted"), 1)
        kinds = [n["kind"] for n in self.call("client", "GET", "/api/v2/me/case").json()["notices"]]
        self.assertEqual(kinds, ["all_accepted"])


if __name__ == "__main__":
    unittest.main()
