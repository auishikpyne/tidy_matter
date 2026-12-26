"""Case, invitation and document-list API, with real users on local Supabase.

Needs local Supabase running and backend/.env filled in. From the project root:
    ~/miniconda3/envs/agent/bin/python tests/test_verdikt_cases.py -v
"""
import json
import os
import sys
import time
import unittest
import uuid

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend", "scripts"))
sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient  # noqa: E402

from verdikt.config import settings  # noqa: E402
from verdikt.db import service_tx  # noqa: E402
from create_firm import find_or_create_user  # noqa: E402
from test_verdikt_auth import SECRET, real_token  # noqa: E402
from strategy_helpers import GUARDED, confirm_strategy  # noqa: E402
from verdikt.legal import documents  # noqa: E402

MAILPIT = "http://127.0.0.1:54324/api/v1"


def mails_to(address: str) -> int:
    msgs = httpx.get(f"{MAILPIT}/messages", timeout=10).json()["messages"]
    return sum(1 for m in msgs if any(t["Address"] == address for t in m["To"]))


class CaseFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not SECRET:
            raise unittest.SkipTest("SUPABASE_SECRET_KEY missing in backend/.env")
        try:
            httpx.get(settings().jwks_url, timeout=3).raise_for_status()
        except Exception:
            raise unittest.SkipTest("local Supabase is not running (supabase start)")

        import main
        cls.client = TestClient(main.app)
        run = uuid.uuid4().hex[:8]
        cls.tag = run
        cls.emails = {k: f"{k}.{run}@test.local" for k in ("admin_a", "paralegal_a", "attorney_b", "admin_c")}
        cls.ids = {k: find_or_create_user(e) for k, e in cls.emails.items()}
        cls.client_email = f"beneficiary.{run}@test.local"
        cls.petitioner_email = f"petitioner.{run}@test.local"

        with service_tx() as conn:
            cls.firm_a = conn.execute("insert into verdikt.firms (name) values (%s) returning id", (f"Firm A {run}",)).fetchone()["id"]
            cls.firm_b = conn.execute("insert into verdikt.firms (name) values (%s) returning id", (f"Firm B {run}",)).fetchone()["id"]
            cls.firm_c = conn.execute("insert into verdikt.firms (name, clients_per_case) values (%s, 1) returning id", (f"Firm C {run}",)).fetchone()["id"]
            for firm, key, role in ((cls.firm_a, "admin_a", "admin"), (cls.firm_a, "paralegal_a", "paralegal"),
                                    (cls.firm_b, "attorney_b", "attorney"), (cls.firm_c, "admin_c", "admin")):
                conn.execute("insert into verdikt.firm_members (firm_id, user_id, role, full_name) values (%s, %s, %s, %s)",
                             (firm, cls.ids[key], role, key.replace("_", " ").title()))
        cls.tokens = {k: real_token(e) for k, e in cls.emails.items()}

    @classmethod
    def tearDownClass(cls):
        if not hasattr(cls, "firm_a"):
            return
        with service_tx() as conn:
            # Gate decisions are append-only by design; tests remove them with the trigger paused.
            conn.execute("alter table verdikt.gate_decisions disable trigger append_only")
            conn.execute("delete from verdikt.gate_decisions where firm_id in (%s, %s, %s)", (cls.firm_a, cls.firm_b, cls.firm_c))
            conn.execute("alter table verdikt.gate_decisions enable trigger append_only")
            conn.execute("alter table verdikt.intake_messages disable trigger append_only")
            for _t, _g in GUARDED:
                conn.execute(f"alter table verdikt.{_t} disable trigger {_g}")
            conn.execute("delete from verdikt.firms where id in (%s, %s, %s)", (cls.firm_a, cls.firm_b, cls.firm_c))
            for _t, _g in GUARDED:
                conn.execute(f"alter table verdikt.{_t} enable trigger {_g}")
            conn.execute("alter table verdikt.intake_messages enable trigger append_only")
            extra = [r["id"] for r in conn.execute(
                "select id from auth.users where email like %s", (f"%.{cls.tag}@test.local",)).fetchall()]
        for user_id in set(map(str, extra)) | set(cls.ids.values()):
            httpx.delete(f"{settings().supabase_url}/auth/v1/admin/users/{user_id}", headers={"apikey": SECRET}, timeout=20)

    # -- helpers ---------------------------------------------------------------
    def call(self, who, method, path, **kw):
        token = self.tokens[who] if who in self.tokens else who
        return self.client.request(method, path, headers={"Authorization": f"Bearer {token}"}, **kw)

    def new_case(self, who="admin_a", beneficiary_email=None, petitioner_email=None):
        res = self.call(who, "POST", "/api/v2/cases", json={
            "petitioner": {"full_name": "Rahim  Uddin", "email": petitioner_email},
            "beneficiary": {"full_name": "Farhana Chowdhury", "email": beneficiary_email},
        })
        self.assertEqual(res.status_code, 201, res.text)
        return res.json()

    def person(self, detail, role):
        return next(p for p in detail["people"] if p["role"] == role)

    # -- cases -----------------------------------------------------------------
    def test_create_case_with_two_people(self):
        d = self.new_case()
        self.assertEqual(d["case"]["current_step"], "intake")
        self.assertEqual(sorted(p["role"] for p in d["people"]), ["beneficiary", "petitioner"])
        self.assertEqual(self.person(d, "petitioner")["full_name"], "Rahim Uddin", "extra spaces are cleaned")
        self.assertEqual(d["case"]["title"], "Farhana Chowdhury")

    def test_other_firm_cannot_see_or_open_the_case(self):
        d = self.new_case()
        listed = [c["id"] for c in self.call("attorney_b", "GET", "/api/v2/cases").json()["cases"]]
        self.assertNotIn(d["case"]["id"], listed)
        self.assertEqual(self.call("attorney_b", "GET", f"/api/v2/cases/{d['case']['id']}").status_code, 404)

    def test_bad_case_id_is_404_not_500(self):
        self.assertEqual(self.call("admin_a", "GET", "/api/v2/cases/not-a-uuid").status_code, 404)

    def test_invalid_email_is_rejected(self):
        res = self.call("admin_a", "POST", "/api/v2/cases", json={
            "petitioner": {"full_name": "A", "email": "not-an-email"}, "beneficiary": {"full_name": "B"}})
        self.assertEqual(res.status_code, 422)

    def test_non_staff_cannot_create_cases(self):
        stranger = f"stranger.{self.tag}@test.local"
        find_or_create_user(stranger)
        res = self.call(real_token(stranger), "POST", "/api/v2/cases", json={
            "petitioner": {"full_name": "A"}, "beneficiary": {"full_name": "B"}})
        self.assertEqual(res.status_code, 403)

    # -- document list and gate 2 ---------------------------------------------------
    def test_standard_list_is_added_once(self):
        d = self.new_case()
        cid = d["case"]["id"]
        first = self.call("admin_a", "POST", f"/api/v2/cases/{cid}/checklist/standard").json()
        second = self.call("admin_a", "POST", f"/api/v2/cases/{cid}/checklist/standard").json()
        n = len(documents.recommend("F2A_CONSULAR", {}))
        self.assertEqual(len(first["checklist"]), n)
        self.assertEqual(len(second["checklist"]), n, "adding again must not duplicate items")

    def test_standard_list_keeps_its_order_after_edits(self):
        d = self.new_case()
        cid = d["case"]["id"]
        items = self.call("admin_a", "POST", f"/api/v2/cases/{cid}/checklist/standard").json()["checklist"]
        self.call("admin_a", "PATCH", f"/api/v2/checklist/{items[0]['id']}", json={"required": False})
        after = [i["name"] for i in self.call("admin_a", "GET", f"/api/v2/cases/{cid}").json()["checklist"]]
        expected = [d["name"] for d in documents.recommend("F2A_CONSULAR", {})]
        self.assertEqual(after, expected, "items stay in the order they were added, even after an edit")

    def test_recommended_documents_follow_the_accepted_strategy(self):
        d = self.new_case()
        cid, bid = d["case"]["id"], self.person(d, "beneficiary")["id"]
        url = f"/api/v2/cases/{cid}/documents/recommended"
        rec = self.call("admin_a", "GET", url).json()
        self.assertEqual((rec["ready"], rec["documents"]), (False, []), "nothing before the strategy is accepted")
        self.assertEqual(self.call("admin_a", "POST", f"/api/v2/cases/{cid}/checklist/recommended", json={}).status_code, 409)
        with service_tx() as conn:   # the client's answers: no earlier marriages, two children
            for field, value in (("petitioner.had_prior_marriage", "no"), ("beneficiary.had_prior_marriage", "no"),
                                 ("beneficiary.children_unmarried_under_21", 2)):
                conn.execute("insert into verdikt.facts (case_id, firm_id, person_id, field, value, source_type, source_quote, status, created_by_user) "
                             "values (%s, %s, %s, %s, %s, 'client_answer', 'test answer', 'proposed', %s)",
                             (cid, self.firm_a, bid, field, json.dumps(value), self.ids["admin_a"]))
        confirm_strategy(cid, self.firm_a)
        rec = self.call("admin_a", "GET", url).json()
        names = {(x["role"], x["name"]): x for x in rec["documents"]}
        self.assertTrue(rec["ready"])
        self.assertNotIn(("petitioner", "Proof that any earlier marriage ended"), names, "not married before: not asked")
        self.assertEqual(names[("beneficiary", "Birth certificate of each child under 21")]["need"], "needed")
        cert = names[("beneficiary", "Marriage certificate")]
        self.assertEqual(cert["citation"], "8 CFR 204.2(a)(2)")
        self.assertIn("a certificate of marriage issued by civil authorities", cert["quote"])
        self.assertTrue(cert["read_url"].startswith("https://www.ecfr.gov/"))
        self.assertEqual(rec["notes"][0]["citation"], "8 CFR 204.1(f)(3)")
        # The lawyer adds one, then all: nothing is added twice, and each item keeps its law
        one = self.call("admin_a", "POST", f"/api/v2/cases/{cid}/checklist/recommended", json={"ids": ["marriage_certificate"]}).json()
        self.assertEqual([i["name"] for i in one["checklist"]], ["Marriage certificate"])
        self.assertEqual(one["checklist"][0]["source_citation"], "8 CFR 204.2(a)(2)")
        self.assertTrue(one["checklist"][0]["source_url"].startswith("https://www.ecfr.gov/"))
        full = self.call("admin_a", "POST", f"/api/v2/cases/{cid}/checklist/recommended", json={}).json()
        self.assertEqual(len(full["checklist"]), len(rec["documents"]))
        after = self.call("admin_a", "GET", url).json()
        self.assertTrue(all(x["on_list"] for x in after["documents"]))
        self.assertEqual(self.call("attorney_b", "GET", url).status_code, 404, "another firm cannot see it")

    def test_cross_match_reads_record_and_documents(self):
        d = self.new_case()     # beneficiary in the record: "Farhana Chowdhury"
        cid, bid = d["case"]["id"], self.person(d, "beneficiary")["id"]

        def upload(name, fields, rejected=False):
            with service_tx() as conn:
                doc_id = conn.execute(
                    "insert into verdikt.documents (case_id, firm_id, person_id, storage_path, original_filename, mime_type, "
                    "size_bytes, sha256, review_status, reviewed_by, reviewed_at, submitted_at) values (%s, %s, %s, %s, %s, 'image/jpeg', 1, %s, %s, %s, %s, now()) "
                    "returning id", (cid, self.firm_a, bid, f"test/{uuid.uuid4()}", name, "0" * 64,
                                     "rejected" if rejected else "pending", self.ids["admin_a"] if rejected else None,
                                     "now()" if rejected else None)).fetchone()["id"]
                for field, value, conf in fields:
                    conn.execute(
                        "insert into verdikt.facts (case_id, firm_id, person_id, field, value, source_type, source_document_id, "
                        "confidence, status, created_by_user) values (%s, %s, %s, %s, %s, 'document', %s, %s, 'proposed', %s)",
                        (cid, self.firm_a, bid, field, json.dumps(value), doc_id, conf, self.ids["admin_a"]))

        upload("passport.jpg", [("beneficiary.passport.surname", "CHOWDHURY", 0.95),
                                ("beneficiary.passport.given_names", "FARHANA", 0.95),
                                ("beneficiary.passport.date_of_birth", "1996-07-01", 0.95)])
        upload("birth.jpg", [("beneficiary.birth_certificate.full_name", "Farhana Chowdhury", 0.8),
                             ("beneficiary.birth_certificate.date_of_birth", "1996-01-07", 0.8)])
        upload("old-birth.jpg", [("beneficiary.birth_certificate.date_of_birth", "1990-01-01", 0.95)], rejected=True)

        res = self.call("paralegal_a", "GET", f"/api/v2/cases/{cid}/crossmatch")
        self.assertEqual(res.status_code, 200, res.text)
        checks = {c["id"]: c for c in res.json()["checks"]}
        self.assertEqual(checks["beneficiary_name"]["result"], "matches", "record, passport and birth certificate agree")
        self.assertEqual(checks["beneficiary_dob"]["result"], "differs")
        self.assertNotIn("1990-01-01", [r["value"] for r in checks["beneficiary_dob"]["readings"]], "a rejected document is not used")
        self.assertEqual(res.json()["counts"]["differs"], 1)
        self.assertEqual(self.call("attorney_b", "GET", f"/api/v2/cases/{cid}/crossmatch").status_code, 404)

    def test_cannot_approve_an_empty_list(self):
        d = self.new_case()
        res = self.call("admin_a", "POST", f"/api/v2/cases/{d['case']['id']}/gates/document_list", json={"decision": "approved"})
        self.assertEqual(res.status_code, 400)

    def test_sending_back_needs_a_reason(self):
        d = self.new_case()
        res = self.call("admin_a", "POST", f"/api/v2/cases/{d['case']['id']}/gates/document_list", json={"decision": "returned"})
        self.assertEqual(res.status_code, 400)

    def test_paralegal_approves_list_and_case_moves_on(self):
        d = self.new_case()
        cid = d["case"]["id"]
        self.call("admin_a", "POST", f"/api/v2/cases/{cid}/checklist/standard")
        with service_tx() as conn:  # the client finished the interview (no answers left to check)
            conn.execute(
                "insert into verdikt.intake_messages (case_id, firm_id, person_id, sender, question_id, body, outcome) "
                "values (%s, %s, %s, 'assistant', 'done', 'Done (test setup)', 'complete')",
                (cid, self.firm_a, self.person(d, "beneficiary")["id"]))
        res = self.call("paralegal_a", "POST", f"/api/v2/cases/{cid}/gates/document_list", json={"decision": "approved"})
        self.assertEqual(res.status_code, 409, "gate 1 first: no confirmed strategy yet")
        self.assertIn("Confirm the strategy first", res.json()["detail"])
        confirm_strategy(cid, self.firm_a)
        res = self.call("paralegal_a", "POST", f"/api/v2/cases/{cid}/gates/document_list", json={"decision": "approved"})
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertTrue(body["document_list_approved"])
        self.assertEqual(body["case"]["current_step"], "document_collection")
        self.assertEqual(body["gates"][0]["decided_by"], "Paralegal A", "the record says who approved it")

    def test_removing_an_item_keeps_history(self):
        d = self.new_case()
        cid = d["case"]["id"]
        items = self.call("admin_a", "POST", f"/api/v2/cases/{cid}/checklist/standard").json()["checklist"]
        after = self.call("admin_a", "PATCH", f"/api/v2/checklist/{items[0]['id']}", json={"removed": True}).json()
        self.assertEqual(len(after["checklist"]), len(items) - 1)
        with service_tx() as conn:
            status = conn.execute("select status::text from verdikt.checklist_items where id = %s", (items[0]["id"],)).fetchone()["status"]
        self.assertEqual(status, "waived", "removed items are kept and marked waived, not deleted")

    def test_custom_item_must_belong_to_this_case(self):
        d1, d2 = self.new_case(), self.new_case()
        other_person = self.person(d2, "beneficiary")["id"]
        res = self.call("admin_a", "POST", f"/api/v2/cases/{d1['case']['id']}/checklist",
                        json={"person_id": other_person, "name": "Something"})
        self.assertEqual(res.status_code, 400)

    # -- invitations -----------------------------------------------------------------
    def test_invite_links_account_and_sends_email(self):
        email = f"invitee.{self.tag}@test.local"
        d = self.new_case(beneficiary_email=email)
        cid, pid = d["case"]["id"], self.person(d, "beneficiary")["id"]
        before = mails_to(email)
        res = self.call("admin_a", "POST", f"/api/v2/cases/{cid}/people/{pid}/invite")
        self.assertEqual(res.status_code, 200, res.text)
        self.assertTrue(self.person(res.json(), "beneficiary")["has_portal_access"])
        time.sleep(1)
        self.assertEqual(mails_to(email), before + 1, "one sign-in email was sent")
        me = self.call(real_token(email), "GET", "/api/v2/me").json()
        self.assertEqual(me["kind"], "client")
        self.assertEqual(str(me["client_on"][0]["case_id"]), str(cid))

    def test_resending_keeps_one_invitation(self):
        email = f"resend.{self.tag}@test.local"
        d = self.new_case(beneficiary_email=email)
        cid, pid = d["case"]["id"], self.person(d, "beneficiary")["id"]
        self.call("admin_a", "POST", f"/api/v2/cases/{cid}/people/{pid}/invite")
        time.sleep(1.2)
        self.call("admin_a", "POST", f"/api/v2/cases/{cid}/people/{pid}/invite")
        with service_tx() as conn:
            n = conn.execute("select count(*) as n from verdikt.invitations where case_person_id = %s", (pid,)).fetchone()["n"]
        self.assertEqual(n, 1)

    def test_invite_needs_an_email(self):
        d = self.new_case()
        res = self.call("admin_a", "POST", f"/api/v2/cases/{d['case']['id']}/people/{self.person(d, 'beneficiary')['id']}/invite")
        self.assertEqual(res.status_code, 400)

    # -- adding or correcting an email ------------------------------------------
    def test_add_missing_email_then_invite(self):
        d = self.new_case()
        cid, pid = d["case"]["id"], self.person(d, "beneficiary")["id"]
        email = f"added.{self.tag}@test.local"
        res = self.call("paralegal_a", "PATCH", f"/api/v2/cases/{cid}/people/{pid}", json={"email": f"  {email.upper()} "})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(self.person(res.json(), "beneficiary")["email"], email, "trimmed and lower-cased")
        res = self.call("admin_a", "POST", f"/api/v2/cases/{cid}/people/{pid}/invite")
        self.assertEqual(res.status_code, 200, res.text)

    def test_email_must_look_like_an_email(self):
        d = self.new_case()
        url = f"/api/v2/cases/{d['case']['id']}/people/{self.person(d, 'beneficiary')['id']}"
        for bad in ("not-an-email", "", "   "):
            self.assertEqual(self.call("admin_a", "PATCH", url, json={"email": bad}).status_code, 422, bad)

    def test_changing_email_removes_old_access_until_invited_again(self):
        old, new = f"typo.{self.tag}@test.local", f"fixed.{self.tag}@test.local"
        d = self.new_case(beneficiary_email=old)
        cid, pid = d["case"]["id"], self.person(d, "beneficiary")["id"]
        self.call("admin_a", "POST", f"/api/v2/cases/{cid}/people/{pid}/invite")
        res = self.call("admin_a", "PATCH", f"/api/v2/cases/{cid}/people/{pid}", json={"email": new})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertFalse(self.person(res.json(), "beneficiary")["has_portal_access"], "old address loses access")
        old_me = self.call(real_token(old), "GET", "/api/v2/me").json()
        self.assertNotIn(str(cid), [str(c["case_id"]) for c in old_me.get("client_on") or []], "old address sees no case")
        with service_tx() as conn:
            inv = conn.execute("select email, expires_at <= now() as expired from verdikt.invitations "
                               "where case_person_id = %s", (pid,)).fetchone()
        self.assertEqual((inv["email"], inv["expired"]), (new, True))
        before = mails_to(new)
        res = self.call("admin_a", "POST", f"/api/v2/cases/{cid}/people/{pid}/invite")
        self.assertEqual(res.status_code, 200, res.text)
        self.assertTrue(self.person(res.json(), "beneficiary")["has_portal_access"])
        time.sleep(1)
        self.assertEqual(mails_to(new), before + 1)
        me = self.call(real_token(new), "GET", "/api/v2/me").json()
        self.assertEqual(str(me["client_on"][0]["case_id"]), str(cid))

    def test_other_firm_cannot_change_email(self):
        d = self.new_case()
        url = f"/api/v2/cases/{d['case']['id']}/people/{self.person(d, 'beneficiary')['id']}"
        self.assertEqual(self.call("attorney_b", "PATCH", url, json={"email": f"x.{self.tag}@test.local"}).status_code, 404)

    def test_staff_email_cannot_be_invited_as_client(self):
        d = self.new_case(beneficiary_email=self.emails["paralegal_a"])
        res = self.call("admin_a", "POST", f"/api/v2/cases/{d['case']['id']}/people/{self.person(d, 'beneficiary')['id']}/invite")
        self.assertEqual(res.status_code, 409)

    def test_other_firms_staff_email_cannot_be_invited_as_client(self):
        # Firm A's admin cannot see firm B's staff list, but the check must still catch it
        d = self.new_case(beneficiary_email=self.emails["attorney_b"])
        res = self.call("admin_a", "POST", f"/api/v2/cases/{d['case']['id']}/people/{self.person(d, 'beneficiary')['id']}/invite")
        self.assertEqual(res.status_code, 409)

    def test_one_client_per_case_firm_setting(self):
        d = self.new_case("admin_c", beneficiary_email=f"c1.{self.tag}@test.local", petitioner_email=f"c2.{self.tag}@test.local")
        cid = d["case"]["id"]
        first = self.call("admin_c", "POST", f"/api/v2/cases/{cid}/people/{self.person(d, 'beneficiary')['id']}/invite")
        self.assertEqual(first.status_code, 200, first.text)
        time.sleep(1.2)
        second = self.call("admin_c", "POST", f"/api/v2/cases/{cid}/people/{self.person(d, 'petitioner')['id']}/invite")
        self.assertEqual(second.status_code, 409)


if __name__ == "__main__":
    unittest.main()
