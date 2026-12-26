"""The firm's team: an admin invites staff and removes access, with real users and the database rules.

Needs local Supabase running. From the tests folder:
    ~/miniconda3/envs/agent/bin/python test_verdikt_team.py -v
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
from test_verdikt_documents import DocumentFlowTests  # noqa: E402
from test_verdikt_auth import real_token  # noqa: E402


def no_email():
    """Local Supabase sends one sign-in email per address per minute; test 1 checks a real one."""
    return mock.patch("verdikt.team_api.send_sign_in_link")


class TeamTests(DocumentFlowTests):
    """Reuses the document tests' firm (with an admin), case and client; runs only the team_* tests, in order."""

    def team(self, who="admin"):
        res = self.call(who, "GET", "/api/v2/team")
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def member(self, email, who="admin"):
        return next(m for m in self.team(who)["members"] if m["email"] == email)

    def invite(self, email, role="attorney", name="New Person", who="admin"):
        return self.call(who, "POST", "/api/v2/team/invite", json={"full_name": name, "email": email, "role": role})

    def team_1_admin_invites_an_attorney_who_can_then_sign_in(self):
        email = f"Lawyer.{self.tag}@TEST.local "
        res = self.invite(email, "attorney", "  Nadia   Karim ")
        self.assertEqual(res.status_code, 200, res.text)
        clean = email.strip().lower()
        m = next(m for m in res.json()["members"] if m["email"] == clean)
        self.assertEqual((m["full_name"], m["role"], m["active"], m["signed_in"]), ("Nadia Karim", "attorney", True, False))
        self.assertIsNotNone(m["invited_at"])
        self.assertIn("Your Tidy Matter sign-in link", self.emails_to(clean))

        self.tokens["lawyer"] = real_token(clean)
        me = self.call("lawyer", "GET", "/api/v2/me").json()
        self.assertEqual((me["kind"], me["staff_of"][0]["role"]), ("staff", "attorney"))
        self.assertEqual(self.call("lawyer", "GET", f"/api/v2/cases/{self.case_id}").status_code, 200, "sees the firm's cases")
        self.assertTrue(self.member(clean)["signed_in"])

    def team_2_only_an_admin_changes_who_has_access(self):
        t = self.team("lawyer")
        self.assertFalse(t["can_manage"])
        self.assertEqual(t["firm_name"], f"Docs Firm {self.tag}")
        self.assertTrue(self.team()["can_manage"])
        self.assertEqual(self.invite(f"x.{self.tag}@test.local", who="lawyer").status_code, 403)
        admin_id = next(m["user_id"] for m in self.team()["members"] if m["is_me"])
        self.assertEqual(self.call("lawyer", "POST", f"/api/v2/team/{admin_id}/remove").status_code, 403)
        self.assertEqual(self.call("client", "GET", "/api/v2/team").status_code, 403, "clients never see the team")
        self.assertEqual(self.call("other_firm", "GET", "/api/v2/team").json()["firm_name"], f"Other Firm {self.tag}",
                         "each firm sees only its own team")
        self.assertNotIn(f"lawyer.{self.tag}@test.local",
                         [m["email"] for m in self.call("other_firm", "GET", "/api/v2/team").json()["members"]])

    def team_3_wrong_emails_are_refused(self):
        self.assertEqual(self.invite("not-an-email").status_code, 422)
        self.assertEqual(self.invite(f"y.{self.tag}@test.local", role="owner").status_code, 422)
        self.assertEqual(self.call("admin", "POST", "/api/v2/team/invite",
                                   json={"full_name": "   ", "email": f"y.{self.tag}@test.local", "role": "attorney"}).status_code, 422)
        res = self.invite(self.client_email)
        self.assertEqual(res.status_code, 409)
        self.assertIn("belongs to a client", res.json()["detail"])
        res = self.invite(f"other.{self.tag}@test.local")
        self.assertEqual(res.status_code, 409)
        self.assertIn("another firm", res.json()["detail"])
        res = self.invite(f"lawyer.{self.tag}@test.local")
        self.assertEqual(res.status_code, 409, "already on the team")
        self.assertEqual(self.call("client", "GET", "/api/v2/me").json()["kind"], "client", "the client is unchanged")

    def team_4_send_the_sign_in_link_again(self):
        email = f"lawyer.{self.tag}@test.local"
        with no_email() as sent:
            res = self.call("admin", "POST", f"/api/v2/team/{self.member(email)['user_id']}/send-link")
        self.assertEqual(res.status_code, 200, res.text)
        sent.assert_called_once_with(email, "/firm/dashboard")
        self.assertEqual(self.call("admin", "POST", "/api/v2/team/not-an-id/send-link").status_code, 404)

    def team_5_removed_member_loses_all_access_and_history_stays(self):
        email = f"lawyer.{self.tag}@test.local"
        uid = self.member(email)["user_id"]
        res = self.call("admin", "POST", f"/api/v2/team/{uid}/remove")
        self.assertEqual(res.status_code, 200, res.text)
        m = next(m for m in res.json()["members"] if m["user_id"] == uid)
        self.assertFalse(m["active"], "kept on the list, switched off")
        self.assertEqual(self.call("lawyer", "GET", "/api/v2/me").json()["kind"], "none")
        self.assertEqual(self.call("lawyer", "GET", f"/api/v2/cases/{self.case_id}").status_code, 403)
        self.assertEqual(self.call("lawyer", "GET", "/api/v2/team").status_code, 403)
        self.assertEqual(self.call("admin", "POST", f"/api/v2/team/{uid}/remove").status_code, 409, "already removed")
        self.assertEqual(self.call("admin", "POST", f"/api/v2/team/{uid}/send-link").status_code, 409, "no link without access")

    def team_6_invite_again_gives_access_back_with_the_new_role(self):
        email = f"lawyer.{self.tag}@test.local"
        with no_email():
            res = self.invite(email, "paralegal", "Nadia Karim")
        self.assertEqual(res.status_code, 200, res.text)
        m = self.member(email)
        self.assertEqual((m["active"], m["role"]), (True, "paralegal"))
        self.assertEqual(self.call("lawyer", "GET", "/api/v2/me").json()["staff_of"][0]["role"], "paralegal")

    def team_7_an_admin_cannot_remove_themselves(self):
        me = next(m for m in self.team()["members"] if m["is_me"])
        res = self.call("admin", "POST", f"/api/v2/team/{me['user_id']}/remove")
        self.assertEqual(res.status_code, 409)
        self.assertTrue(next(m for m in self.team()["members"] if m["is_me"])["active"])

    def team_8_a_new_admin_can_manage_too(self):
        email = f"admin2.{self.tag}@test.local"
        with no_email():
            self.assertEqual(self.invite(email, "admin", "Second Admin").status_code, 200)
        self.tokens["admin2"] = real_token(email)
        self.assertTrue(self.team("admin2")["can_manage"])
        first = next(m for m in self.team()["members"] if m["is_me"])["user_id"]
        # The second admin may remove the first; the first then has no access.
        self.assertEqual(self.call("admin2", "POST", f"/api/v2/team/{first}/remove").status_code, 200)
        self.assertEqual(self.call("admin", "GET", "/api/v2/me").json()["kind"], "none")
        # Give it back so the shared clean-up and other tests are not affected.
        with no_email():
            self.assertEqual(self.invite(f"admin.{self.tag}@test.local", "admin", "Admin", who="admin2").status_code, 200)


if __name__ == "__main__":
    loader = unittest.TestLoader()
    loader.testMethodPrefix = "team_"
    unittest.main(testLoader=loader)
