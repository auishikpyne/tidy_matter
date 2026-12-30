"""Shared setup for the database tests: a firm, a second firm, one case and its client, with real sign-ins.

It has no tests of its own, so a file that uses it runs only the tests written in that file.
Needs local Supabase running and backend/.env filled in.
"""
import os
import sys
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

PDF = b"%PDF-1.4\n% Verdikt test document\n1 0 obj << >> endobj\n%%EOF\n"
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 64


class FirmCase(unittest.TestCase):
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
        emails = {"admin": f"admin.{tag}@test.local", "other_firm": f"other.{tag}@test.local"}
        ids = {k: find_or_create_user(e) for k, e in emails.items()}
        with service_tx() as conn:
            cls.firm = conn.execute("insert into verdikt.firms (name) values (%s) returning id", (f"Docs Firm {tag}",)).fetchone()["id"]
            cls.other_firm = conn.execute("insert into verdikt.firms (name) values (%s) returning id", (f"Other Firm {tag}",)).fetchone()["id"]
            conn.execute("insert into verdikt.firm_members (firm_id, user_id, role, full_name) values (%s, %s, 'admin', 'Admin')", (cls.firm, ids["admin"]))
            conn.execute("insert into verdikt.firm_members (firm_id, user_id, role, full_name) values (%s, %s, 'attorney', 'Other')", (cls.other_firm, ids["other_firm"]))
        cls.tokens = {k: real_token(e) for k, e in emails.items()}

        # A case with an invited beneficiary and the standard list (not yet approved)
        cls.client_email = f"client.{tag}@test.local"
        d = cls._call("admin", "POST", "/api/v2/cases", json={
            "petitioner": {"full_name": "Rahim Uddin"},
            "beneficiary": {"full_name": "Farhana Chowdhury", "email": cls.client_email}}).json()
        cls.case_id = d["case"]["id"]
        cls.beneficiary = next(p["id"] for p in d["people"] if p["role"] == "beneficiary")
        cls.petitioner = next(p["id"] for p in d["people"] if p["role"] == "petitioner")
        cls._call("admin", "POST", f"/api/v2/cases/{cls.case_id}/checklist/standard")
        cls._call("admin", "POST", f"/api/v2/cases/{cls.case_id}/people/{cls.beneficiary}/invite")
        cls.tokens["client"] = real_token(cls.client_email)
        # These tests are about documents: mark the intake interview as finished.
        with service_tx() as conn:
            conn.execute(
                "insert into verdikt.intake_messages (case_id, firm_id, person_id, sender, question_id, body, outcome) "
                "values (%s, %s, %s, 'assistant', 'done', 'Done (test setup)', 'complete')",
                (cls.case_id, cls.firm, cls.beneficiary))

    @classmethod
    def tearDownClass(cls):
        if not hasattr(cls, "firm"):
            return
        with service_tx() as conn:
            paths = [r["storage_path"] for r in conn.execute(
                "select storage_path from verdikt.documents where firm_id = %s", (cls.firm,)).fetchall()]
            conn.execute("alter table verdikt.gate_decisions disable trigger append_only")
            conn.execute("delete from verdikt.gate_decisions where firm_id in (%s, %s)", (cls.firm, cls.other_firm))
            conn.execute("alter table verdikt.gate_decisions enable trigger append_only")
            conn.execute("alter table verdikt.facts disable trigger review_only")
            conn.execute("alter table verdikt.intake_messages disable trigger append_only")
            for _t, _g in GUARDED:
                conn.execute(f"alter table verdikt.{_t} disable trigger {_g}")
            conn.execute("delete from verdikt.firms where id in (%s, %s)", (cls.firm, cls.other_firm))
            for _t, _g in GUARDED:
                conn.execute(f"alter table verdikt.{_t} enable trigger {_g}")
            conn.execute("alter table verdikt.intake_messages enable trigger append_only")
            conn.execute("alter table verdikt.facts enable trigger review_only")
            users = [str(r["id"]) for r in conn.execute(
                "select id from auth.users where email like %s", (f"%.{cls.tag}@test.local",)).fetchall()]
        from verdikt.supabase_admin import delete_file
        for p in paths:
            delete_file(p)
        for u in users:
            httpx.delete(f"{settings().supabase_url}/auth/v1/admin/users/{u}", headers={"apikey": SECRET}, timeout=20)

    @classmethod
    def _call(cls, who, method, path, **kw):
        return cls.client.request(method, path, headers={"Authorization": f"Bearer {cls.tokens[who]}"}, **kw)

    def call(self, who, method, path, **kw):
        return self._call(who, method, path, **kw)

    def upload(self, item_id, name, content, who="client"):
        return self.call(who, "POST", "/api/v2/me/documents",
                         data={"checklist_item_id": item_id}, files={"file": (name, content)})

    def my_items(self, person=None):
        """The client's requests for one person (default: the client themselves), by name."""
        person = str(person or self.beneficiary)
        return {i["name"]: i for i in self.call("client", "GET", "/api/v2/me/case").json()["checklist"]
                if str(i["person_id"]) == person}

    def approve_list(self):
        confirm_strategy(self.case_id, self.firm)
        res = self.call("admin", "POST", f"/api/v2/cases/{self.case_id}/gates/document_list", json={"decision": "approved"})
        self.assertEqual(res.status_code, 200, res.text)

    def item_ids_for(self, person_id):
        detail = self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()
        return [i["id"] for i in detail["checklist"] if str(i["person_id"]) == str(person_id)]

    def emails_to(self, addr):
        res = httpx.get("http://127.0.0.1:54324/api/v1/search", params={"query": f"to:{addr}"}, timeout=10)
        return [m["Subject"] for m in res.json()["messages"]]
