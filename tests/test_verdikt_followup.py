"""Follow-up questions end to end: the firm sends them, the client answers and submits, the Forms tab
suggests the answers, and the strategy is not affected.

Needs local Supabase running. From the tests folder:
    ~/miniconda3/envs/agent/bin/python test_verdikt_followup.py -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
from test_verdikt_documents import DocumentFlowTests  # noqa: E402
from strategy_helpers import confirm_strategy  # noqa: E402

from verdikt.db import service_tx  # noqa: E402

HOME = {"street": "12 Lake Road", "city": "Sylhet", "province": "Sylhet", "postal": "3100", "country": "Bangladesh",
        "from": "2019-05-01"}
PARENT = {"family": "Islam", "given": "Rafiq", "dob": "1960-02-02", "sex": "male", "birth_city": "Sylhet",
          "birth_country": "Bangladesh", "city": "Sylhet", "country": "Bangladesh"}
STEPS = {
    "about": {"city_of_birth": "Sylhet", "country_of_birth": "Bangladesh", "has_other_name": "no", "other_petition": "no"},
    "home": {"home": HOME},
    "previous": {"lived_5_years": "yes"},
    "work": {"working": "no", "had_previous_job": "no"},
    "parents": {"parent1": PARENT, "parent2": {**PARENT, "given": "Amina", "sex": "female"}},
    "contact": {"phone": "+880 1711 000000", "email": "farhana@example.test"},
}


class FollowupTests(DocumentFlowTests):
    """Reuses the document tests' firm and case (the client is the beneficiary); runs only the fu_* tests."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.path = f"/api/v2/cases/{cls.case_id}/people/{cls.beneficiary}/followup"

    def save(self, step, answers):
        return self.call("client", "PUT", f"/api/v2/me/followup/{step}", json={"answers": answers})

    def fu_1_not_before_the_strategy_and_not_by_the_client(self):
        self.assertEqual(self.call("admin", "POST", self.path).status_code, 409, "strategy first")
        self.assertEqual(self.call("client", "GET", "/api/v2/me/followup").json()["sent_at"], None)
        self.assertEqual(self.save("about", STEPS["about"]).status_code, 409, "not sent yet")
        confirm_strategy(self.case_id, self.firm)
        self.assertEqual(self.call("client", "POST", self.path).status_code, 403, "only the firm sends")
        self.assertEqual(self.call("other_firm", "POST", self.path).status_code, 404)
        res = self.call("admin", "POST", f"/api/v2/cases/{self.case_id}/people/{self.petitioner}/followup")
        self.assertEqual(res.status_code, 409, "the petitioner has no portal access yet")

    def fu_2_firm_sends_and_client_is_told(self):
        res = self.call("admin", "POST", self.path)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertIn("Your law firm needs a few more details", self.emails_to(self.client_email))
        mine = self.call("client", "GET", "/api/v2/me/case").json()
        self.assertIsNotNone(mine["followup"]["sent_at"])
        self.assertIn("followup_sent", [n["kind"] for n in mine["notices"]])
        fu = self.call("client", "GET", "/api/v2/me/followup").json()
        self.assertEqual([s["id"] for s in fu["sections"]], list(STEPS))
        self.assertEqual(len(fu["missing"]), 6)

    def fu_3_wrong_answers_are_not_saved(self):
        res = self.save("contact", {"phone": "12"})
        self.assertEqual(res.status_code, 422)
        self.assertIn("phone", res.json()["detail"]["errors"])
        self.assertEqual(self.save("nope", {}).status_code, 404)
        with service_tx() as conn:
            n = conn.execute("select count(*) as n from verdikt.facts where person_id = %s and field like 'followup.%%'",
                             (self.beneficiary,)).fetchone()["n"]
        self.assertEqual(n, 0)
        self.assertEqual(self.call("client", "POST", "/api/v2/me/followup/submit").status_code, 409, "not finished")

    def fu_4_answers_are_saved_as_client_facts_and_keep_the_strategy(self):
        for step, answers in STEPS.items():
            res = self.save(step, answers)
            self.assertEqual(res.status_code, 200, f"{step}: {res.text}")
        self.assertEqual(res.json()["missing"], [])
        self.assertEqual(res.json()["answers"]["home"]["home"]["city"], "Sylhet")
        # A change adds a new fact and supersedes the old one; the same answer again adds nothing.
        self.assertEqual(self.save("home", {"home": {**HOME, "street": "14 Lake Road"}}).status_code, 200)
        self.assertEqual(self.save("home", {"home": {**HOME, "street": "14 Lake Road"}}).status_code, 200)
        with service_tx() as conn:
            rows = conn.execute("select status::text as s, source_type::text as t, created_by_user from verdikt.facts "
                                "where person_id = %s and field = 'followup.beneficiary.home'", (self.beneficiary,)).fetchall()
            client_user = conn.execute("select portal_user_id from verdikt.case_people where id = %s",
                                       (self.beneficiary,)).fetchone()["portal_user_id"]
        self.assertEqual(sorted(r["s"] for r in rows), ["proposed", "superseded"])
        self.assertEqual({(r["t"], r["created_by_user"]) for r in rows}, {("client_answer", client_user)})
        strategy = self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["strategy"]
        self.assertFalse(strategy["stale"], "addresses and parents are not strategy facts")

    def fu_5_submit_locks_the_answers_and_tells_the_firm(self):
        res = self.call("client", "POST", "/api/v2/me/followup/submit")
        self.assertEqual(res.status_code, 200, res.text)
        self.assertIsNotNone(res.json()["submitted_at"])
        self.assertEqual(self.save("home", {"home": HOME}).status_code, 409, "locked after sending")
        people = self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["people"]
        me = next(p for p in people if p["id"] == str(self.beneficiary))
        self.assertIsNotNone(me["followup_submitted_at"])
        with service_tx() as conn:
            kinds = [r["kind"] for r in conn.execute(
                "select kind from verdikt.notifications where person_id = %s and audience = 'firm'", (self.beneficiary,))]
        self.assertIn("followup_submitted", kinds)
        seen = self.call("admin", "GET", self.path).json()
        self.assertEqual(seen["answers"]["home"]["home"]["street"], "14 Lake Road")

    def fu_5b_interview_answers_leave_out_the_followup_answers(self):
        # Follow-up answers (addresses, parents) are checked in the Forms tab, not with the interview answers.
        res = self.call("admin", "GET", f"/api/v2/cases/{self.case_id}/intake")
        self.assertEqual(res.status_code, 200, res.text)
        fields = [f["field"] for q in res.json()["questions"] for f in q["facts"]]
        self.assertFalse([f for f in fields if f.startswith("followup.")])
        with service_tx() as conn:
            interview = conn.execute(
                "select count(*) as n from verdikt.facts where case_id = %s and source_type = 'client_answer' "
                "and status = 'proposed' and field not like 'followup.%%'", (self.case_id,)).fetchone()["n"]
        detail = self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()
        self.assertEqual(detail["intake"]["to_check"], interview)

    def fu_6_forms_suggest_the_answers_but_do_not_fill_them(self):
        forms = {f["id"]: f for f in self.call("admin", "GET", f"/api/v2/cases/{self.case_id}/forms").json()["forms"]}
        self.assertEqual(set(forms), {"i130", "i130a"})
        a = {q["key"]: q for q in forms["i130a"]["questions"]}
        self.assertEqual((a["home.street"]["state"], a["home.street"]["value"], a["home.street"]["source"]),
                         ("suggested", "14 Lake Road", "Client's answers"))
        self.assertEqual(a["job1.employer"]["shown"], "Left blank")
        i = {q["key"]: q for q in forms["i130"]["questions"]}
        self.assertEqual(i["beneficiary.city_of_birth"]["value"], "Sylhet")
        # Confirm one part at once: only agreed suggestions are confirmed
        keys = [k for k, q in a.items() if q["part"].startswith("Part 1")]
        res = self.call("admin", "POST", f"/api/v2/cases/{self.case_id}/forms/i130a/answers/bulk", json={"keys": keys})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertGreater(res.json()["bulk"]["confirmed"], 10)
        a = {q["key"]: q for q in res.json()["questions"]}
        self.assertEqual((a["home.street"]["state"], a["home.street"]["source"]),
                         ("confirmed", "Confirmed from: Client's answers"))
        self.assertEqual(a["family_name"]["state"], "missing", "nothing to confirm: stays for the lawyer")

    def fu_7_sending_again_reopens_the_answers(self):
        self.assertEqual(self.call("admin", "POST", self.path).status_code, 200)
        fu = self.call("client", "GET", "/api/v2/me/followup").json()
        self.assertIsNone(fu["submitted_at"])
        self.assertEqual(fu["answers"]["home"]["home"]["street"], "14 Lake Road", "earlier answers are kept")
        self.assertEqual(self.save("home", {"home": HOME}).status_code, 200)


if __name__ == "__main__":
    loader = unittest.TestLoader()
    loader.testMethodPrefix = "fu_"
    unittest.main(testLoader=loader)
