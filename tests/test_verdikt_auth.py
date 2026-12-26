"""Login checks on the new API, using real tokens from the local Supabase.

Needs local Supabase running (`supabase start`) and backend/.env filled in.
Run from the project root:
    ~/miniconda3/envs/agent/bin/python tests/test_verdikt_auth.py -v
"""
import base64
import json
import os
import sys
import time
import unittest
import uuid

import httpx
import jwt

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend", "scripts"))

from fastapi.testclient import TestClient  # noqa: E402

from verdikt.config import settings  # noqa: E402
from verdikt.db import service_tx  # noqa: E402
from create_firm import find_or_create_user  # noqa: E402

SECRET = os.getenv("SUPABASE_SECRET_KEY", "")


def real_token(email: str) -> str:
    """Sign in the way the email link does, and return the access token."""
    base = settings().supabase_url
    link = httpx.post(f"{base}/auth/v1/admin/generate_link", headers={"apikey": SECRET},
                      json={"type": "magiclink", "email": email}, timeout=20)
    link.raise_for_status()
    hashed = link.json().get("hashed_token") or link.json()["properties"]["hashed_token"]
    session = httpx.post(f"{base}/auth/v1/verify", headers={"apikey": SECRET},
                         json={"type": "magiclink", "token_hash": hashed}, timeout=20)
    session.raise_for_status()
    return session.json()["access_token"]


def tamper(token: str, **changes) -> str:
    """Change the token's contents but keep the original signature."""
    header, payload, signature = token.split(".")
    data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    data.update(changes)
    new_payload = base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()
    return f"{header}.{new_payload}.{signature}"


class LoginTests(unittest.TestCase):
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
        cls.emails = {k: f"{k}.{run}@test.local" for k in ("staff_a", "staff_b", "client", "stranger")}
        cls.ids = {k: find_or_create_user(e) for k, e in cls.emails.items()}

        with service_tx() as conn:
            cls.firm_a = conn.execute("insert into verdikt.firms (name) values (%s) returning id", (f"Firm A {run}",)).fetchone()["id"]
            cls.firm_b = conn.execute("insert into verdikt.firms (name) values (%s) returning id", (f"Firm B {run}",)).fetchone()["id"]
            conn.execute("insert into verdikt.firm_members (firm_id, user_id, role, full_name) values (%s, %s, 'admin', 'Admin A')", (cls.firm_a, cls.ids["staff_a"]))
            conn.execute("insert into verdikt.firm_members (firm_id, user_id, role, full_name) values (%s, %s, 'attorney', 'Attorney B')", (cls.firm_b, cls.ids["staff_b"]))
            case = conn.execute("insert into verdikt.cases (firm_id, title) values (%s, 'Test case') returning id", (cls.firm_a,)).fetchone()["id"]
            conn.execute(
                "insert into verdikt.case_people (case_id, firm_id, role, full_name, portal_user_id) values (%s, %s, 'beneficiary', 'Test Client', %s)",
                (case, cls.firm_a, cls.ids["client"]),
            )
        cls.tokens = {k: real_token(e) for k, e in cls.emails.items()}

    @classmethod
    def tearDownClass(cls):
        if not hasattr(cls, "firm_a"):
            return
        with service_tx() as conn:
            conn.execute("delete from verdikt.firms where id in (%s, %s)", (cls.firm_a, cls.firm_b))
        for user_id in cls.ids.values():
            httpx.delete(f"{settings().supabase_url}/auth/v1/admin/users/{user_id}", headers={"apikey": SECRET}, timeout=20)

    def me(self, token=None, raw_header=None):
        headers = {}
        if raw_header is not None:
            headers["Authorization"] = raw_header
        elif token is not None:
            headers["Authorization"] = f"Bearer {token}"
        return self.client.get("/api/v2/me", headers=headers)

    # --- Turned away ---------------------------------------------------------
    def test_no_token_is_401(self):
        self.assertEqual(self.me().status_code, 401)

    def test_garbage_token_is_401(self):
        self.assertEqual(self.me("not-a-real-token").status_code, 401)

    def test_wrong_scheme_is_401(self):
        self.assertEqual(self.me(raw_header=f"Basic {self.tokens['staff_a']}").status_code, 401)

    def test_forged_hs256_token_is_401(self):
        forged = jwt.encode(
            {"sub": self.ids["staff_a"], "role": "authenticated", "aud": "authenticated",
             "iss": settings().token_issuer, "iat": int(time.time()), "exp": int(time.time()) + 600},
            "guessed-secret", algorithm="HS256",
        )
        self.assertEqual(self.me(forged).status_code, 401)

    def test_tampered_token_is_401(self):
        # The client edits their own valid token to claim to be firm A's admin
        stolen_identity = tamper(self.tokens["client"], sub=self.ids["staff_a"])
        self.assertEqual(self.me(stolen_identity).status_code, 401)

    def test_expired_looking_token_is_401(self):
        self.assertEqual(self.me(tamper(self.tokens["staff_a"], exp=int(time.time()) - 60)).status_code, 401)

    # --- Let in, and shown only what is theirs ------------------------------
    def test_staff_sees_their_firm_and_role(self):
        body = self.me(self.tokens["staff_a"]).json()
        self.assertEqual(body["kind"], "staff")
        self.assertEqual([m["role"] for m in body["staff_of"]], ["admin"])
        self.assertEqual(str(body["staff_of"][0]["firm_id"]), str(self.firm_a))

    def test_other_firm_staff_sees_only_their_firm(self):
        body = self.me(self.tokens["staff_b"]).json()
        self.assertEqual([str(m["firm_id"]) for m in body["staff_of"]], [str(self.firm_b)])

    def test_client_is_a_client_not_staff(self):
        body = self.me(self.tokens["client"]).json()
        self.assertEqual(body["kind"], "client")
        self.assertEqual(body["staff_of"], [])
        self.assertEqual(body["client_on"][0]["role"], "beneficiary")

    def test_stranger_has_no_access(self):
        body = self.me(self.tokens["stranger"]).json()
        self.assertEqual(body["kind"], "none")
        self.assertEqual(body["staff_of"], [])
        self.assertEqual(body["client_on"], [])


if __name__ == "__main__":
    unittest.main()
