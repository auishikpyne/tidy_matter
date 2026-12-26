"""Agent 2 end to end: rule reviews, strategy runs, gate 1, and the document list after it.

Rules, path and summary are tested in test_strategy_rules.py. No AI. Needs local Supabase. From the project root:
    ~/miniconda3/envs/agent/bin/python tests/test_verdikt_strategy.py -v
"""
import dataclasses
import json
import os
import sys
import unittest
import uuid
from unittest import mock

import httpx

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend", "scripts"))

import psycopg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from verdikt.config import settings  # noqa: E402
from verdikt.db import service_tx  # noqa: E402
from verdikt.legal import rulebook  # noqa: E402
from create_firm import find_or_create_user  # noqa: E402
from test_verdikt_auth import SECRET, real_token  # noqa: E402
from strategy_helpers import GUARDED  # noqa: E402
from test_strategy_rules import CLEAN  # noqa: E402


class StrategyFlowTests(unittest.TestCase):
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
        cls.tag = tag = uuid.uuid4().hex[:8]
        emails = {k: f"{k}.{tag}@test.local" for k in ("admin", "attorney", "paralegal", "other_firm")}
        cls.ids = ids = {k: find_or_create_user(e) for k, e in emails.items()}
        with service_tx() as conn:
            cls.firm = conn.execute("insert into verdikt.firms (name) values (%s) returning id", (f"Strategy Firm {tag}",)).fetchone()["id"]
            cls.other_firm = conn.execute("insert into verdikt.firms (name) values (%s) returning id", (f"Other {tag}",)).fetchone()["id"]
            for who, role, name in (("admin", "admin", "Nadia Admin"), ("attorney", "attorney", "Ana Attorney"),
                                    ("paralegal", "paralegal", "Pat Paralegal")):
                conn.execute("insert into verdikt.firm_members (firm_id, user_id, role, full_name) values (%s, %s, %s, %s)",
                             (cls.firm, ids[who], role, name))
            conn.execute("insert into verdikt.firm_members (firm_id, user_id, role, full_name) values (%s, %s, 'attorney', 'Other')",
                         (cls.other_firm, ids["other_firm"]))
        cls.tokens = {k: real_token(e) for k, e in emails.items()}
        d = cls._call("admin", "POST", "/api/v2/cases", json={
            "petitioner": {"full_name": "Rahim Uddin"}, "beneficiary": {"full_name": "Farhana Chowdhury"}}).json()
        cls.case_id = d["case"]["id"]
        cls.beneficiary = next(p["id"] for p in d["people"] if p["role"] == "beneficiary")
        cls._call("admin", "POST", f"/api/v2/cases/{cls.case_id}/checklist/standard")
        with service_tx() as conn:   # the client finished the interview; the lawyer checked every answer
            conn.execute("insert into verdikt.intake_messages (case_id, firm_id, person_id, sender, question_id, body, outcome) "
                         "values (%s, %s, %s, 'assistant', 'done', 'Done (test setup)', 'complete')",
                         (cls.case_id, cls.firm, cls.beneficiary))
            for name, value in CLEAN.items():
                cls._fact(conn, name, value)

    @classmethod
    def _fact(cls, conn, name, value, status="verified"):
        return conn.execute(
            "insert into verdikt.facts (case_id, firm_id, field, value, source_type, source_quote, status, created_by_user, "
            "verified_by, verified_at) values (%s, %s, %s, %s, 'client_answer', 'test answer', %s, %s, %s, %s) returning id",
            (cls.case_id, cls.firm, name, json.dumps(value), status, cls.ids["admin"],
             cls.ids["admin"] if status == "verified" else None, "now()" if status == "verified" else None)).fetchone()["id"]

    @classmethod
    def tearDownClass(cls):
        if not hasattr(cls, "firm"):
            return
        with service_tx() as conn:
            for t, g in GUARDED:
                conn.execute(f"alter table verdikt.{t} disable trigger {g}")
            conn.execute("delete from verdikt.gate_decisions where firm_id in (%s, %s)", (cls.firm, cls.other_firm))
            conn.execute("delete from verdikt.firms where id in (%s, %s)", (cls.firm, cls.other_firm))
            for t, g in GUARDED:
                conn.execute(f"alter table verdikt.{t} enable trigger {g}")
            users = [str(r["id"]) for r in conn.execute(
                "select id from auth.users where email like %s", (f"%.{cls.tag}@test.local",)).fetchall()]
        for u in users:
            httpx.delete(f"{settings().supabase_url}/auth/v1/admin/users/{u}", headers={"apikey": SECRET}, timeout=20)

    @classmethod
    def _call(cls, who, method, path, **kw):
        return cls.client.request(method, path, headers={"Authorization": f"Bearer {cls.tokens[who]}"}, **kw)

    def call(self, who, method, path, **kw):
        return self._call(who, method, path, **kw)

    def strategy(self, who="attorney"):
        return self.call(who, "GET", f"/api/v2/cases/{self.case_id}/strategy").json()

    def prepare(self):
        return self.call("attorney", "POST", f"/api/v2/cases/{self.case_id}/strategy")

    def send_list(self):
        return self.call("paralegal", "POST", f"/api/v2/cases/{self.case_id}/gates/document_list", json={"decision": "approved"})

    # ---------- tests (run in order) ----------

    def test_01_library_and_rules_for_staff(self):
        lib = self.call("paralegal", "GET", "/api/v2/legal/library").json()
        self.assertGreater(len(lib["passages"]), 50)
        rules = self.call("paralegal", "GET", "/api/v2/legal/rules").json()
        self.assertFalse(rules["can_review"])
        self.assertEqual(rules["problems"], [])
        r = rules["rules"][0]
        self.assertEqual(r["state"], "not_reviewed")
        self.assertEqual(r["sources"][0]["passage"]["citation"], r["sources"][0]["citation"])
        self.assertEqual(self.call("other_firm", "GET", f"/api/v2/cases/{self.case_id}/strategy").status_code, 404)

    def test_02_who_may_review_a_rule(self):
        rule = rulebook.RULES[0]
        fp = rule.fingerprint()
        path = f"/api/v2/legal/rules/{rule.id}/reviews"
        self.assertEqual(self.call("paralegal", "POST", path, json={"fingerprint": fp, "decision": "approved"}).status_code, 403)
        self.assertEqual(self.call("attorney", "POST", path, json={"fingerprint": "0" * 64, "decision": "approved"}).status_code, 409)
        self.assertEqual(self.call("attorney", "POST", path, json={"fingerprint": fp, "decision": "needs_change"}).status_code, 400)
        self.assertEqual(self.call("attorney", "POST", "/api/v2/legal/rules/nope/reviews",
                                   json={"fingerprint": fp, "decision": "approved"}).status_code, 404)

    def test_03_prepare_saves_a_frozen_snapshot(self):
        res = self.prepare()
        self.assertEqual(res.status_code, 200, res.text)
        s = res.json()["strategy"]
        self.assertEqual(s["path"]["code"], "f2a_consular")
        self.assertEqual(len(s["facts"]), len(CLEAN))
        self.assertEqual(s["summary"]["written_by"], "code")
        self.assertTrue(s["summary"]["kept"])
        cites = {p["citation"] for p in s["passages"]}
        self.assertIn("8 CFR 204.2(a)(2)", cites)
        self.assertIn("8 U.S.C. 1154(c)", cites, "not-checked items keep their sources too")
        self.assertTrue(all(p["text"] and len(p["sha256"]) == 64 for p in s["passages"]))
        with service_tx() as conn:
            run = conn.execute("select r.agent, r.status from verdikt.strategies s join verdikt.agent_runs r on r.id = s.agent_run_id "
                               "where s.id = %s", (s["id"],)).fetchone()
        self.assertEqual((run["agent"], run["status"]), ("strategy", "succeeded"))

    def test_04_confirm_needs_every_rule_reviewed(self):
        v = self.strategy()
        self.assertFalse(v["can_confirm"])
        self.assertTrue(any("not reviewed" in b for b in v["blockers"]))
        res = self.call("attorney", "POST", f"/api/v2/cases/{self.case_id}/gates/strategy",
                        json={"strategy_id": v["strategy"]["id"], "confirmed": True})
        self.assertEqual(res.status_code, 409)
        self.assertEqual(self.send_list().status_code, 409, "no list before gate 1")

    def test_05_review_rules_then_confirm(self):
        for r in self.call("attorney", "GET", "/api/v2/legal/rules").json()["rules"]:
            res = self.call("attorney", "POST", f"/api/v2/legal/rules/{r['id']}/reviews",
                            json={"fingerprint": r["fingerprint"], "decision": "approved"})
            self.assertEqual(res.status_code, 200, res.text)
        v = self.strategy()
        self.assertEqual(v["blockers"], [])
        self.assertTrue(v["can_confirm"])
        self.assertFalse(self.strategy("paralegal")["can_confirm"])
        sid = v["strategy"]["id"]
        path = f"/api/v2/cases/{self.case_id}/gates/strategy"
        self.assertEqual(self.call("paralegal", "POST", path, json={"strategy_id": sid, "confirmed": True}).status_code, 403)
        self.assertEqual(self.call("attorney", "POST", path, json={"strategy_id": sid}).status_code, 400, "the tick box is required")
        self.assertEqual(self.call("attorney", "POST", path, json={"strategy_id": str(uuid.uuid4()), "confirmed": True}).status_code, 409)
        res = self.call("attorney", "POST", path, json={"strategy_id": sid, "confirmed": True})
        self.assertEqual(res.status_code, 200, res.text)
        st = res.json()["state"]
        self.assertTrue(st["confirmed"])
        self.assertEqual(st["confirmed_by"], "Ana Attorney")
        detail = self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()
        self.assertEqual(detail["case"]["current_step"], "document_list_review")
        self.assertTrue(detail["strategy"]["confirmed"])

    def test_06_changed_answers_block_the_list_until_confirmed_again(self):
        with service_tx() as conn:
            extra = self._fact(conn, "children.will_immigrate", "yes")
        self.assertTrue(self.strategy()["state"]["stale"])
        res = self.send_list()
        self.assertEqual(res.status_code, 409)
        self.assertIn("changed after the strategy was confirmed", res.json()["detail"])
        with service_tx() as conn:
            conn.execute("delete from verdikt.facts where id = %s", (extra,))
        self.assertFalse(self.strategy()["state"]["stale"])
        res = self.send_list()
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["case"]["current_step"], "document_collection")

    def test_07_strategies_and_reviews_cannot_be_changed(self):
        with self.assertRaises(psycopg.errors.RaiseException):
            with service_tx() as conn:
                conn.execute("update verdikt.strategies set path = 'not_eligible' where case_id = %s", (self.case_id,))
        with self.assertRaises(psycopg.errors.RaiseException):
            with service_tx() as conn:
                conn.execute("delete from verdikt.rule_reviews where firm_id = %s", (self.firm,))

    def test_08_a_changed_rule_must_be_reviewed_again(self):
        rule = rulebook.RULES[0]
        changed = dataclasses.replace(rule, plain=rule.plain + " (edited)")
        with mock.patch.object(rulebook, "RULES", (changed, *rulebook.RULES[1:])), \
             mock.patch.dict(rulebook.BY_ID, {rule.id: changed}):
            rules = {r["id"]: r for r in self.call("attorney", "GET", "/api/v2/legal/rules").json()["rules"]}
            self.assertEqual(rules[rule.id]["state"], "review_again")
            self.assertEqual(rules[rulebook.RULES[1].id]["state"], "approved")
            # C22: the case built on the old rule says so, everywhere, and nothing further can be done on it.
            v = self.strategy()
            self.assertEqual((v["state"]["confirmed"], v["state"]["stale"], v["state"]["stale_why"]), (True, True, "rules"))
            self.assertIn("The law rules changed", v["blockers"][-1])
            filing = self.call("attorney", "GET", f"/api/v2/cases/{self.case_id}/filing").json()
            line = next(x for x in filing["lines"] if x["id"] == "strategy")
            self.assertFalse(line["ok"])
            self.assertIn("The law rules changed", line["problems"][0])
        self.assertFalse(self.strategy()["state"]["stale"])

    def test_10_a_missing_key_answer_cannot_be_accepted(self):
        """C5, C7, R8: no recommendation, and no way to accept it, while a key answer is unknown."""
        with service_tx() as conn:
            old = conn.execute("select id, value from verdikt.facts where case_id = %s and field = 'petitioner.immigration_status'",
                               (self.case_id,)).fetchone()
            conn.execute("update verdikt.facts set status = 'superseded' where id = %s", (old["id"],))
            new = self._fact(conn, "petitioner.immigration_status", "unknown")
        try:
            s = self.prepare().json()["strategy"]
            self.assertEqual(s["path"]["code"], "need_more_info")
            v = self.strategy()
            self.assertFalse(v["can_confirm"])
            self.assertIn("Missing answers: Petitioner's status", " ".join(v["blockers"]))
            res = self.call("attorney", "POST", f"/api/v2/cases/{self.case_id}/gates/strategy",
                            json={"strategy_id": s["id"], "confirmed": True})
            self.assertEqual(res.status_code, 409)
        finally:
            with service_tx() as conn:
                conn.execute("delete from verdikt.facts where id = %s", (new,))
                conn.execute("update verdikt.facts set status = 'verified' where id = %s", (old["id"],))

    def test_09_unchecked_answers_are_used_and_marked_then_reject(self):
        # The client's answer, not checked yet: used for the recommendation, marked, and it blocks Accept.
        with service_tx() as conn:
            extra = self._fact(conn, "petitioner.lpr_through_prior_marriage", "yes", status="proposed")
        try:
            s = self.prepare().json()["strategy"]
            f = next(x for x in s["facts"] if x["field"] == "petitioner.lpr_through_prior_marriage")
            self.assertFalse(f["checked"])
            r = next(x for x in s["results"] if x["rule_id"] == "five_year_rule")
            self.assertTrue(r["unchecked_labels"])
            v = self.strategy()
            self.assertFalse(v["can_confirm"])
            self.assertTrue(any("to check" in b for b in v["blockers"]))
            self.assertTrue(v["can_reject"])
            path = f"/api/v2/cases/{self.case_id}/gates/strategy/reject"
            sid = s["id"]
            self.assertEqual(self.call("attorney", "POST", path, json={"strategy_id": sid, "note": ""}).status_code, 422, "a reason is required")
            self.assertEqual(self.call("paralegal", "POST", path, json={"strategy_id": sid, "note": "no"}).status_code, 403)
            res = self.call("attorney", "POST", path, json={"strategy_id": sid, "note": "Check the earlier marriage first."})
            self.assertEqual(res.status_code, 200, res.text)
            st = res.json()["state"]
            self.assertTrue(st["rejected"])
            self.assertEqual(st["note"], "Check the earlier marriage first.")
            self.assertFalse(res.json()["can_reject"])
            self.assertEqual(self.call("attorney", "POST", path, json={"strategy_id": sid, "note": "again"}).status_code, 409)
        finally:
            with service_tx() as conn:
                conn.execute("delete from verdikt.facts where id = %s", (extra,))


if __name__ == "__main__":
    unittest.main()
