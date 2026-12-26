"""Messages between a client and their law firm, with real users and the database rules.

Needs local Supabase running. From the tests folder:
    ~/miniconda3/envs/agent/bin/python test_verdikt_messages.py -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
from test_verdikt_documents import DocumentFlowTests  # noqa: E402

import jwt  # noqa: E402
import psycopg  # noqa: E402

from verdikt.auth import CurrentUser  # noqa: E402
from verdikt.db import service_tx, user_tx  # noqa: E402


class MessageTests(DocumentFlowTests):
    """Reuses the document tests' firm, case and client; runs only the msg_* tests below."""

    def as_user(self, who):
        claims = jwt.decode(self.tokens[who], options={"verify_signature": False})
        return CurrentUser(id=claims["sub"], email=claims.get("email"), claims=claims)

    def thread(self, who="admin", person=None):
        if who == "client":
            return self.call("client", "GET", "/api/v2/me/messages")
        return self.call(who, "GET", f"/api/v2/cases/{self.case_id}/messages/{person or self.beneficiary}")

    def msg_1_firm_asks_client_reads_and_replies(self):
        res = self.call("admin", "POST", f"/api/v2/cases/{self.case_id}/messages/{self.beneficiary}",
                        json={"body": "  Is your passport still valid for 6 months?  "})
        self.assertEqual(res.status_code, 201, res.text)
        self.assertEqual(res.json()["messages"][-1]["body"], "Is your passport still valid for 6 months?", "spaces trimmed")

        # The client has one unread message and an email
        self.assertEqual(self.call("client", "GET", "/api/v2/me/case").json()["unread_messages"], 1)
        self.assertIn("New message from your law firm", self.emails_to(self.client_email))

        mine = self.thread("client").json()
        self.assertEqual(mine["firm_name"], f"Docs Firm {self.tag}")
        self.assertEqual([(m["sender"], m["sender_name"]) for m in mine["messages"]], [("firm", f"Docs Firm {self.tag}")],
                         "the client sees the firm's name, not the staff list")
        self.assertEqual(self.call("client", "GET", "/api/v2/me/case").json()["unread_messages"], 0, "opening it marks it read")

        res = self.call("client", "POST", "/api/v2/me/messages", json={"body": "Yes, until 2031."})
        self.assertEqual(res.status_code, 201, res.text)
        people = {p["id"]: p for p in self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["people"]}
        self.assertEqual(people[self.beneficiary]["unread_messages"], 1, "the firm sees an unread reply")
        firm_view = self.thread().json()
        self.assertTrue(firm_view["can_sign_in"])
        self.assertEqual([(m["sender"], m["sender_name"]) for m in firm_view["messages"]],
                         [("firm", "Admin"), ("client", "Farhana Chowdhury")])
        people = {p["id"]: p for p in self.call("admin", "GET", f"/api/v2/cases/{self.case_id}").json()["people"]}
        self.assertEqual(people[self.beneficiary]["unread_messages"], 0, "opening it marks it read")

    def msg_2_one_email_while_messages_wait_unread(self):
        before = self.emails_to(self.client_email).count("New message from your law firm")
        for text in ("One more thing.", "And your marriage certificate, please."):
            self.assertEqual(self.call("admin", "POST", f"/api/v2/cases/{self.case_id}/messages/{self.beneficiary}",
                                       json={"body": text}).status_code, 201)
        self.assertEqual(self.emails_to(self.client_email).count("New message from your law firm"), before + 1,
                         "two quick messages, one email")

    def msg_3_empty_long_and_no_portal_are_refused(self):
        url = f"/api/v2/cases/{self.case_id}/messages/{self.beneficiary}"
        self.assertEqual(self.call("admin", "POST", url, json={"body": "   "}).status_code, 422)
        self.assertEqual(self.call("admin", "POST", url, json={"body": "x" * 4001}).status_code, 422)
        # The petitioner was never invited, so they cannot read a message
        res = self.call("admin", "POST", f"/api/v2/cases/{self.case_id}/messages/{self.petitioner}", json={"body": "Hello"})
        self.assertEqual(res.status_code, 409)

    def msg_4_others_cannot_read_or_fake_messages(self):
        self.assertEqual(self.thread("other_firm").status_code, 404, "another firm")
        self.assertEqual(self.call("client", "GET", f"/api/v2/cases/{self.case_id}/messages/{self.beneficiary}").status_code,
                         403, "a client cannot use the firm's door")
        # Straight to the database: another firm sees nothing; a client cannot write as the firm
        with user_tx(self.as_user("other_firm")) as conn:
            self.assertEqual(conn.execute("select count(*) as n from verdikt.messages where case_id = %s",
                                          (self.case_id,)).fetchone()["n"], 0)
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            with user_tx(self.as_user("client")) as conn:
                conn.execute("insert into verdikt.messages (case_id, firm_id, person_id, sender, sender_user_id, body) "
                             "values (%s, %s, %s, 'firm', auth.uid(), 'fake')", (self.case_id, self.firm, self.beneficiary))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            with user_tx(self.as_user("client")) as conn:
                conn.execute("delete from verdikt.messages where person_id = %s", (self.beneficiary,))

    def msg_5_messages_are_never_edited(self):
        with user_tx(self.as_user("admin")) as conn:
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                conn.execute("update verdikt.messages set body = 'changed' where person_id = %s", (self.beneficiary,))
        with service_tx() as conn:
            bodies = [r["body"] for r in conn.execute("select body from verdikt.messages where person_id = %s",
                                                      (self.beneficiary,)).fetchall()]
        self.assertNotIn("changed", bodies)


if __name__ == "__main__":
    loader = unittest.TestLoader()
    loader.testMethodPrefix = "msg_"
    unittest.main(testLoader=loader)
