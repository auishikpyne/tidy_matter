"""The intake interview end to end: real users, the real database, the AI scripted.

The AI is replaced by scripted proposals so every run gives the same result;
everything else (access rules, saving facts, follow-up limit, the firm's
review) is real. Needs local Supabase running and backend/.env filled in:
    ~/miniconda3/envs/agent/bin/python tests/test_verdikt_intake.py -v
"""
import json
import os
import sys
import unittest
import uuid
from unittest import mock

import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend", "scripts"))
sys.path.insert(0, os.path.dirname(__file__))

from fastapi.testclient import TestClient  # noqa: E402

from llm_gateway import LLMError  # noqa: E402
from verdikt.config import settings  # noqa: E402
from verdikt.db import service_tx  # noqa: E402
from verdikt.intake import reader  # noqa: E402
from create_firm import find_or_create_user  # noqa: E402
from test_verdikt_auth import SECRET, real_token  # noqa: E402
from strategy_helpers import GUARDED, confirm_strategy  # noqa: E402


def proposes(*facts, reply_type="answer"):
    """What the scripted AI returns for one reply. facts = (field, value, quote) tuples."""
    payload = {"reply_type": reply_type, "unclear": [], "followup_question": "",
               "facts": [{"field": f, "value": v, "quote": q} for f, v, q in facts]}
    return mock.patch.object(reader, "ask", lambda *a, **k: json.dumps(payload))


class IntakeFlowTests(unittest.TestCase):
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
        tag = uuid.uuid4().hex[:8]
        cls.tag = tag
        emails = {"admin": f"admin.{tag}@test.local", "other_firm": f"other.{tag}@test.local", "colleague": f"colleague.{tag}@test.local"}
        ids = {k: find_or_create_user(e) for k, e in emails.items()}
        with service_tx() as conn:
            cls.firm = conn.execute("insert into verdikt.firms (name) values (%s) returning id", (f"Intake Firm {tag}",)).fetchone()["id"]
            cls.other_firm = conn.execute("insert into verdikt.firms (name) values (%s) returning id", (f"Other Firm {tag}",)).fetchone()["id"]
            conn.execute("insert into verdikt.firm_members (firm_id, user_id, role, full_name) values (%s, %s, 'admin', 'Nadia Admin')", (cls.firm, ids["admin"]))
            conn.execute("insert into verdikt.firm_members (firm_id, user_id, role, full_name) values (%s, %s, 'attorney', 'Cole Colleague')", (cls.firm, ids["colleague"]))
            conn.execute("insert into verdikt.firm_members (firm_id, user_id, role, full_name) values (%s, %s, 'attorney', 'Other')", (cls.other_firm, ids["other_firm"]))
        cls.tokens = {k: real_token(e) for k, e in emails.items()}

        pet_email, ben_email = f"rahim.{tag}@test.local", f"farhana.{tag}@test.local"
        d = cls._call("admin", "POST", "/api/v2/cases", json={
            "petitioner": {"full_name": "Rahim Uddin", "email": pet_email},
            "beneficiary": {"full_name": "Farhana Chowdhury", "email": ben_email}}).json()
        cls.case_id = d["case"]["id"]
        for p in d["people"]:
            cls._call("admin", "POST", f"/api/v2/cases/{cls.case_id}/people/{p['id']}/invite")
        cls._call("admin", "POST", f"/api/v2/cases/{cls.case_id}/checklist/standard")
        cls.tokens["petitioner"] = real_token(pet_email)
        cls.tokens["beneficiary"] = real_token(ben_email)

    @classmethod
    def tearDownClass(cls):
        if not hasattr(cls, "firm"):
            return
        with service_tx() as conn:
            for t, trig in (("gate_decisions", "append_only"), ("intake_messages", "append_only"), ("facts", "review_only")):
                conn.execute(f"alter table verdikt.{t} disable trigger {trig}")
            conn.execute("delete from verdikt.gate_decisions where firm_id in (%s, %s)", (cls.firm, cls.other_firm))
            for _t, _g in GUARDED:
                conn.execute(f"alter table verdikt.{_t} disable trigger {_g}")
            conn.execute("delete from verdikt.firms where id in (%s, %s)", (cls.firm, cls.other_firm))
            for _t, _g in GUARDED:
                conn.execute(f"alter table verdikt.{_t} enable trigger {_g}")
            for t, trig in (("gate_decisions", "append_only"), ("intake_messages", "append_only"), ("facts", "review_only")):
                conn.execute(f"alter table verdikt.{t} enable trigger {trig}")
            users = [str(r["id"]) for r in conn.execute(
                "select id from auth.users where email like %s", (f"%.{cls.tag}@test.local",)).fetchall()]
        for u in users:
            httpx.delete(f"{settings().supabase_url}/auth/v1/admin/users/{u}", headers={"apikey": SECRET}, timeout=20)

    @classmethod
    def _call(cls, who, method, path, **kw):
        return cls.client.request(method, path, headers={"Authorization": f"Bearer {cls.tokens[who]}"}, **kw)

    def call(self, who, method, path, **kw):
        return self._call(who, method, path, **kw)

    def answer(self, text, *facts, who="petitioner"):
        with proposes(*facts):
            r = self.call(who, "POST", "/api/v2/me/intake/reply", json={"text": text})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def last(self, view):
        return view["messages"][-1]["body"]

    def summary(self, who="admin"):
        return self.call(who, "GET", f"/api/v2/cases/{self.case_id}/intake")

    # Tests run in name order: one interview, step by step.
    def test_01_first_visit_says_hello_and_asks_the_first_question(self):
        v = self.call("petitioner", "GET", "/api/v2/me/intake").json()
        self.assertFalse(v["complete"])
        self.assertEqual(v["progress"], {"number": 1, "total": 8})
        self.assertTrue(v["messages"][0]["body"].startswith("Hello Rahim."))
        self.assertEqual(self.last(v), "Are you a U.S. citizen, or do you have a green card?")
        again = self.call("petitioner", "GET", "/api/v2/me/intake").json()
        self.assertEqual(len(again["messages"]), 2, "a second visit does not repeat the hello")

    def test_02_documents_wait_until_the_interview_is_done(self):
        me = self.call("petitioner", "GET", "/api/v2/me/case").json()
        self.assertFalse(me["intake_complete"])
        self.assertFalse(me["document_list_ready"])
        self.assertEqual(me["checklist"], [])
        res = self.send_list()
        self.assertEqual(res.status_code, 409, "the lawyer cannot send the list before the interview is finished")
        self.assertIn("not finished the interview", res.json()["detail"])

    def test_03_an_answer_is_saved_with_the_clients_words_and_the_ai_run(self):
        v = self.answer("I have a green card since 2019",
                        ("petitioner.immigration_status", "permanent_resident", "I have a green card"))
        self.assertTrue(self.last(v).startswith("Thank you. When and where did you get married?"))
        self.assertEqual(v["progress"]["number"], 2)
        with service_tx() as conn:
            f = conn.execute("select f.*, r.status::text as run_status, r.agent from verdikt.facts f "
                             "join verdikt.agent_runs r on r.id = f.created_by_run "
                             "where f.case_id = %s and f.field = 'petitioner.immigration_status'", (self.case_id,)).fetchone()
        self.assertEqual((f["value"], f["source_quote"], f["status"]), ("permanent_resident", "I have a green card", "proposed"))
        self.assertEqual((f["agent"], f["run_status"]), ("intake", "succeeded"))
        self.assertIsNone(f["verified_by"], "only a person can verify")

    def test_04_after_two_follow_ups_the_question_is_left_unclear_and_the_interview_moves_on(self):
        v = self.answer("We married in my village")
        self.assertEqual(v["progress"]["number"], 2, "follow-up 1: same question")
        v = self.answer("It was a small ceremony")
        self.assertEqual(v["progress"]["number"], 2, "follow-up 2: same question")
        v = self.answer("I don't remember exactly")
        self.assertIn("Your lawyer will go over this question with you later", self.last(v))
        self.assertIn("were you or your wife or husband ever married", self.last(v))
        s = self.summary().json()
        self.assertEqual(next(q for q in s["questions"] if q["id"] == "marriage")["state"], "unclear")
        self.assertIn("unclear_answer", [f["code"] for f in s["flags"]])

    def test_05_a_correction_supersedes_the_earlier_answer(self):
        self.answer("Yes I was married before. She never was.",
                    ("petitioner.had_prior_marriage", "yes", "I was married before"),
                    ("beneficiary.had_prior_marriage", "no", "She never was"))
        self.answer("Sorry I typed wrong, I was never married before",
                    ("petitioner.had_prior_marriage", "no", "I was never married before"))
        with service_tx() as conn:
            rows = conn.execute("select value, status::text as status, supersedes from verdikt.facts "
                                "where case_id = %s and field = 'petitioner.had_prior_marriage' order by created_at",
                                (self.case_id,)).fetchall()
        self.assertEqual([(r["value"], r["status"]) for r in rows], [("yes", "superseded"), ("no", "proposed")])
        self.assertIsNotNone(rows[1]["supersedes"], "the correction points at what it replaces")

    def test_06_ai_failure_records_nothing_and_asks_again(self):
        def down(*a, **k):
            raise LLMError("outage")
        with mock.patch.object(reader, "ask", down):
            v = self.call("petitioner", "POST", "/api/v2/me/intake/reply", json={"text": "No problems ever"}).json()
        self.assertIn("something went wrong on our side", self.last(v))
        with service_tx() as conn:
            n = conn.execute("select count(*) as n from verdikt.facts where case_id = %s and field like 'beneficiary.us_immigration%%'",
                             (self.case_id,)).fetchone()["n"]
            failed = conn.execute("select count(*) as n from verdikt.agent_runs where case_id = %s and status = 'failed'",
                                  (self.case_id,)).fetchone()["n"]
        self.assertEqual((n, failed), (0, 1))

    def test_06b_unclear_words_about_a_visa_problem_stay_visible(self):
        self.assertNotIn("history_unclear", [f["code"] for f in self.summary().json()["flags"]])
        reply = {"reply_type": "answer", "facts": [], "unclear": [{"field": "beneficiary.us_immigration_issues", "reason": "x"}]}
        with mock.patch.object(reader, "ask", lambda *a, **k: json.dumps(reply)):
            self.call("petitioner", "POST", "/api/v2/me/intake/reply", json={"text": "They put her on the next plane home"})
        self.assertIn("history_unclear", [f["code"] for f in self.summary().json()["flags"]])
        # test_08 answers "No, never"; test_09 checks that the warning is still there.

    def test_06c_a_legal_question_reaches_the_lawyer(self):
        def questions():
            s = self.summary().json()
            return [q["body"] for q in s["client_questions"]], "client_question" in [f["code"] for f in s["flags"]]
        person = next(p for p in self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["people"] if p["role"] == "petitioner")
        self.assertEqual((questions(), person["unread_messages"]), (([], False), 0))
        with proposes(reply_type="legal_question"):
            v = self.call("petitioner", "POST", "/api/v2/me/intake/reply", json={"text": "Will she be refused because of this"}).json()
        self.assertIn("your lawyer, who will answer it", self.last(v))
        self.assertEqual(questions(), (["Will she be refused because of this"], True))
        url = f"/api/v2/cases/{self.case_id}/messages/{person['id']}"
        person = next(p for p in self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["people"] if p["role"] == "petitioner")
        self.assertEqual(person["unread_messages"], 1, "it shows as a new message")
        got = self.call("admin", "GET", url).json()["messages"][-1]
        self.assertEqual((got["sender"], got["body"]), ("client", "Question I asked during the interview: Will she be refused because of this"))
        self.assertEqual(self.call("admin", "POST", url, json={"body": "We will talk about it on Monday."}).status_code, 201)
        self.assertEqual(questions(), ([], False), "answered: no longer on the lawyer's list")
        # A question about what we mean is answered on the spot and does not bother the lawyer.
        with proposes(reply_type="question_back"):
            self.call("petitioner", "POST", "/api/v2/me/intake/reply", json={"text": "What do you mean by problem?"})
        self.assertEqual(questions(), ([], False))

    def test_07_each_spouse_sees_only_their_own_conversation(self):
        v = self.call("beneficiary", "GET", "/api/v2/me/intake").json()
        self.assertTrue(v["messages"][0]["body"].startswith("Hello Farhana."))
        self.assertTrue(all("green card since 2019" not in m["body"] for m in v["messages"]))
        self.assertIn("Have you ever had a problem with U.S. immigration?", self.last(v),
                      "picks up at the case's next open question, worded for the beneficiary")

    def test_08_a_reply_to_a_question_the_other_spouse_already_answered_is_not_misread(self):
        self.answer("No, never", ("beneficiary.us_immigration_issues", "no", "No, never"))
        # The beneficiary was asked the immigration question before the petitioner answered it.
        v = self.answer("Never had any problem", ("beneficiary.us_immigration_issues", "yes", "problem"), who="beneficiary")
        self.assertTrue(self.last(v).startswith("Thank you. That question has already been answered"))
        with service_tx() as conn:
            vals = [r["value"] for r in conn.execute(
                "select value from verdikt.facts where case_id = %s and field = 'beneficiary.us_immigration_issues'",
                (self.case_id,)).fetchall()]
        self.assertEqual(vals, ["no"])

    def test_09_finishing_moves_the_case_on_and_shows_documents(self):
        self.answer("There was a case against me in 2015 but dismissed. My wife has nothing.",
                    ("petitioner.criminal_history", "yes", "There was a case against me"),
                    ("beneficiary.criminal_history", "no", "My wife has nothing"))
        self.answer("No children", ("beneficiary.children_unmarried_under_21", 0, "No children"))
        self.answer("I work in a restaurant, around 3000 a month. My mother lives with me.",
                    ("petitioner.employment_status", "employed", "I work in a restaurant"),
                    ("petitioner.annual_income", 36000, "around 3000 a month"),
                    ("household.size", 2, "My mother lives with me"))
        v = self.answer("She lives in Dhaka. Not filed yet.",
                        ("beneficiary.current_city", "Dhaka", "Dhaka"),
                        ("beneficiary.current_country", "Bangladesh", "Dhaka"),
                        ("case.i130_already_filed", "no", "Not filed yet"))
        self.assertTrue(v["complete"])
        self.assertIn("that was the last question", self.last(v))
        self.assertIn("history_unclear", [f["code"] for f in self.summary().json()["flags"]], "a later no does not hide it")
        r = self.call("petitioner", "POST", "/api/v2/me/intake/reply", json={"text": "one more thing"})
        self.assertEqual(r.status_code, 409)
        me = self.call("petitioner", "GET", "/api/v2/me/case").json()
        self.assertTrue(me["intake_complete"])
        self.assertFalse(me["document_list_ready"], "no list until the lawyer reviews the answers and sends it")
        self.assertEqual(me["checklist"], [])
        self.assertEqual(self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["case"]["current_step"], "strategy_review")

    def test_09b_a_late_correction_reaches_the_firm_and_the_client_is_told(self):
        """Found by whole case R10 on 2026-12-24: the client's correction was dropped without a word."""
        r = self.call("admin", "POST", "/api/v2/cases", json={"petitioner": {"full_name": "Late Pet", "email": f"late.{self.tag}@test.local"},
                                                              "beneficiary": {"full_name": "Late Ben"}}).json()
        cid, pet = r["case"]["id"], next(p["id"] for p in r["people"] if p["role"] == "petitioner")
        self.assertIn(self.call("admin", "POST", f"/api/v2/cases/{cid}/people/{pet}/invite").status_code, (200, 201))
        self.tokens["late"] = real_token(f"late.{self.tag}@test.local")
        self.call("late", "GET", "/api/v2/me/intake")

        def say(text, *facts):
            with proposes(*facts):
                res = self.call("late", "POST", "/api/v2/me/intake/reply", json={"text": text})
            self.assertEqual(res.status_code, 200, res.text)
            return res.json()["messages"][-1]["body"]
        say("I have a green card", ("petitioner.immigration_status", "permanent_resident", "I have a green card"))
        first = "7 March 2023 in Sylhet, Bangladesh, registered"
        say(first, ("marriage.date", "2023-03-07", "7 March 2023"), ("marriage.country", "Bangladesh", "Sylhet, Bangladesh"), ("marriage.legally_registered", "yes", "registered"))
        fix = "Sorry, I made a mistake, we got married on 6 February 2024."
        told = say(fix)
        self.assertIn("Your law firm will see this", told)
        self.assertIn("married to someone else", told, "the open question is asked again")
        s = self.call("admin", "GET", f"/api/v2/cases/{cid}/intake").json()
        self.assertIn("earlier_answer_changed", [f["code"] for f in s["flags"]])
        self.assertEqual([c["body"] for c in s["corrections"]], [fix])
        self.assertEqual(s["client_questions"], [], "a correction is not shown as a question")
        date = next(f for q in s["questions"] for f in q["facts"] if f["field"] == "marriage.date")
        self.assertEqual(date["value"], "2023-03-07", "only a person changes the earlier answer")
        with service_tx() as conn:
            sent = conn.execute("select body from verdikt.messages where case_id = %s and sender = 'client'", (cid,)).fetchall()
        self.assertEqual([m["body"] for m in sent], [f"Correction I gave during the interview: {fix}"])

    def test_10_the_firm_sees_answers_and_flags(self):
        s = self.summary().json()
        self.assertEqual(s["status"], "complete")
        codes = [f["code"] for f in s["flags"]]
        for c in ("criminal_history", "approximate_value", "unclear_answer"):
            self.assertIn(c, codes)
        self.assertNotIn("beneficiary_in_us", codes)
        loc = next(q for q in s["questions"] if q["id"] == "location_and_filing")
        shown = {f["field"]: f["display"] for f in loc["facts"]}
        self.assertEqual(shown["beneficiary.in_united_states"], "No")
        income = next(f for q in s["questions"] for f in q["facts"] if f["field"] == "petitioner.annual_income")
        self.assertEqual((income["display"], income["quote"]), ("36,000", "around 3000 a month"))
        self.assertNotIn("lpr_through_prior_marriage", [q["id"] for q in s["questions"]],
                         "the 204(a)(2) question does not apply after the correction")
        self.assertEqual({m["full_name"] for m in s["messages"]}, {"Rahim Uddin", "Farhana Chowdhury"})

    def test_11_only_this_firms_staff_see_the_answers(self):
        self.assertEqual(self.summary("other_firm").status_code, 404)
        self.assertEqual(self.summary("petitioner").status_code, 403)

    def test_12_a_person_verifies_or_rejects_each_answer(self):
        s = self.summary().json()
        fact = next(f for q in s["questions"] for f in q["facts"] if f["field"] == "petitioner.immigration_status")
        self.assertEqual(self.call("petitioner", "POST", f"/api/v2/facts/{fact['id']}/review",
                                   json={"decision": "verified"}).status_code, 403)
        self.assertEqual(self.call("other_firm", "POST", f"/api/v2/facts/{fact['id']}/review",
                                   json={"decision": "verified"}).status_code, 404)
        s = self.call("admin", "POST", f"/api/v2/facts/{fact['id']}/review", json={"decision": "verified"}).json()
        after = next(f for q in s["questions"] for f in q["facts"] if f["id"] == fact["id"])
        self.assertEqual((after["status"], after["verified_by"]), ("verified", "Nadia Admin"))
        self.assertEqual(self.call("admin", "POST", f"/api/v2/facts/{fact['id']}/review",
                                   json={"decision": "rejected"}).status_code, 409, "reviewed once, recorded for good")

        crime = next(f for q in s["questions"] for f in q["facts"] if f["field"] == "petitioner.criminal_history")
        s = self.call("admin", "POST", f"/api/v2/facts/{crime['id']}/review", json={"decision": "rejected"}).json()
        codes = [f["code"] for f in s["flags"]]
        self.assertIn("criminal_history", codes, "rejecting a risky answer never hides its warning")
        self.assertIn("answers_rejected", codes)

    def test_13_the_lawyer_sends_the_list_after_checking_every_answer(self):
        res = self.send_list()
        self.assertEqual(res.status_code, 409)
        self.assertIn("Check every interview answer", res.json()["detail"])
        detail = self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()
        self.assertTrue(detail["intake"]["complete"])
        self.assertGreater(detail["intake"]["to_check"], 0)

        # "Mark all correct": only the answers sent (the ones on the attorney's screen) are marked.
        waiting = [f["id"] for q in self.summary().json()["questions"] for f in q["facts"] if f["status"] == "proposed"]
        self.assertGreater(len(waiting), 1)
        url = f"/api/v2/cases/{self.case_id}/intake/verify-all"
        self.assertEqual(self.call("petitioner", "POST", url, json={"fact_ids": waiting}).status_code, 403)
        self.assertEqual(self.call("other_firm", "POST", url, json={"fact_ids": waiting}).status_code, 404)
        self.assertEqual(self.call("admin", "POST", url, json={"fact_ids": ["not-an-id"]}).status_code, 400)
        s = self.call("admin", "POST", url, json={"fact_ids": waiting[1:]}).json()
        status = {f["id"]: (f["status"], f["verified_by"]) for q in s["questions"] for f in q["facts"]}
        self.assertEqual(status[waiting[0]][0], "proposed", "an answer not on the screen is not marked")
        self.assertTrue(all(status[i] == ("verified", "Nadia Admin") for i in waiting[1:]))
        self.call("admin", "POST", url, json={"fact_ids": [waiting[0]]})
        self.assertEqual(self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["intake"]["to_check"], 0)

        res = self.send_list()
        self.assertEqual(res.status_code, 409, "gate 1 first: the strategy is not confirmed")
        self.assertIn("Confirm the strategy first", res.json()["detail"])
        confirm_strategy(self.case_id, self.firm)
        res = self.send_list()
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["case"]["current_step"], "document_collection")
        me = self.call("petitioner", "GET", "/api/v2/me/case").json()
        self.assertTrue(me["document_list_ready"])
        self.assertGreater(len(me["checklist"]), 0)

    def enter(self, field, value, note="Phone call with the client", who="colleague"):
        return self.call(who, "POST", f"/api/v2/cases/{self.case_id}/intake/answer", json={"field": field, "value": value, "note": note})

    def test_14_the_firm_enters_a_missing_answer_and_corrects_one(self):
        before = self.summary().json()
        marriage = next(q for q in before["questions"] if q["id"] == "marriage")
        self.assertTrue(next(f for f in marriage["fields"] if f["field"] == "marriage.date")["needed"])
        for args, code in ((("marriage.date", "last year"), 422), (("marriage.date", "2999-01-01"), 422), (("form.i130.x", "a"), 422),
                           (("petitioner.immigration_status", "king"), 422)):
            self.assertEqual(self.enter(*args).status_code, code, args)
        self.assertEqual(self.enter("marriage.date", "2020-02-14", note="  ").status_code, 422)
        self.assertEqual(self.enter("marriage.date", "2020-02-14", who="petitioner").status_code, 403)
        self.assertEqual(self.enter("marriage.date", "2020-02-14", who="other_firm").status_code, 404)
        self.enter("marriage.country", "Bangladesh")
        self.enter("marriage.legally_registered", "yes")
        res = self.enter("marriage.date", "2020-02-14")
        self.assertEqual(res.status_code, 200, res.text)
        q = next(x for x in res.json()["questions"] if x["id"] == "marriage")
        f = next(x for x in q["facts"] if x["field"] == "marriage.date")
        self.assertEqual((q["state"], f["status"], f["by_firm"], f["verified_by"], f["quote"]),
                         ("answered", "verified", True, "Cole Colleague", "Phone call with the client"))

        # Correct an answer a colleague had marked correct: one answer stays, and the client's own words stay on the record.
        res = self.enter("beneficiary.current_country", "United States")
        self.assertEqual(res.status_code, 200, res.text)
        with service_tx() as conn:
            rows = conn.execute("select field, value, status::text as status, source_type::text as source from verdikt.facts where case_id = %s "
                                "and field in ('beneficiary.current_country', 'beneficiary.in_united_states') order by field, created_at",
                                (self.case_id,)).fetchall()
        self.assertEqual([(r["value"], r["status"], r["source"]) for r in rows],
                         [("Bangladesh", "superseded", "client_answer"), ("United States", "verified", "attorney"),
                          ("no", "superseded", "client_answer"), ("yes", "verified", "attorney")])

    def test_15_correcting_a_risky_answer_never_hides_the_clients_yes(self):
        s = self.enter("petitioner.criminal_history", "no", note="Court letter: another person").json()
        self.assertIn("criminal_history", [f["code"] for f in s["flags"]])

    def send_list(self):
        return self.call("admin", "POST", f"/api/v2/cases/{self.case_id}/gates/document_list",
                         json={"decision": "approved"})


if __name__ == "__main__":
    unittest.main()
