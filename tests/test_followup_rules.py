"""Follow-up questions: answer checks, and that the form maps read only answers the client is asked. No database.

    cd tests && ~/miniconda3/envs/agent/bin/python -m unittest test_followup_rules
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from verdikt.followup import questions as fq  # noqa: E402
from verdikt.forms import FORMS  # noqa: E402
from verdikt.forms import engine  # noqa: E402

HOME = {"street": "12 Lake Road", "unit": "apt", "unit_no": "4B", "city": "Sylhet", "country": "Bangladesh",
        "province": "Sylhet", "postal": "3100", "from": "2019-05-01"}
US_HOME = {"street": "55 Main St", "city": "Queens", "state": "ny", "zip": "11432", "country": "USA", "from": "2020-01-10"}
PARENT = {"family": "Islam", "given": "Rafiq", "dob": "1960-02-02", "sex": "M", "birth_city": "Sylhet",
          "birth_country": "Bangladesh", "city": "Sylhet", "country": "Bangladesh"}


class SpecTests(unittest.TestCase):
    def test_every_client_answer_a_form_reads_is_asked(self):
        """A form question may only read "followup.<role>.<answer>[.<part>]" that the questionnaire asks."""
        asked = set()
        for role in ("petitioner", "beneficiary"):
            for s in fq.sections_for(role):
                for f in s.fields:
                    asked.add(f"followup.{role}.{f.id}")
                    asked.update(f"followup.{role}.{f.id}.{p.id}" for p in fq.GROUPS.get(f.kind, ()))
        for forms in FORMS.values():
            for form in forms:
                for q in form.questions:
                    for src in q.sources:
                        if src.startswith("followup."):
                            self.assertIn(src, asked, f"{form.id} {q.key}")

    def test_roles_get_their_own_questions(self):
        pet = {f.id for s in fq.sections_for("petitioner") for f in s.fields}
        ben = {f.id for s in fq.sections_for("beneficiary") for f in s.fields}
        self.assertIn("mailing", pet)
        self.assertNotIn("mailing", ben, "only the I-130 asks the petitioner's mailing address")
        self.assertIn("other_petition", ben)
        self.assertEqual(len(fq.as_json("beneficiary")), 6, "six short steps")


class CheckTests(unittest.TestCase):
    def test_home_abroad(self):
        out, errors = fq.check_section("beneficiary", "home", {"home": HOME})
        self.assertEqual(errors, {})
        self.assertEqual(out["home"]["city"], "Sylhet")
        self.assertEqual(out["home"]["state"], "", "not asked outside the U.S.")

    def test_us_address_needs_state_and_zip(self):
        out, errors = fq.check_section("petitioner", "home", {"home": {**US_HOME, "zip": ""}, "mailing_same": "yes"})
        self.assertIn("home.zip", errors)
        out, errors = fq.check_section("petitioner", "home", {"home": US_HOME, "mailing_same": "yes"})
        self.assertEqual(errors, {})
        self.assertEqual((out["home"]["state"], out["home"]["country"]), ("NY", "United States"))
        self.assertEqual(out["mailing"]["street"], "55 Main St", "mail at home: the mailing address is the home")
        self.assertNotIn("from", out["mailing"])

    def test_questions_not_asked_are_saved_empty(self):
        out, errors = fq.check_section("beneficiary", "work", {"working": "no", "had_previous_job": "no",
                                                               "job": {"employer": "ignored"}})
        self.assertEqual(errors, {})
        self.assertEqual((out["job"], out["previous_job"]), ({}, {}))

    def test_problems_are_marked_per_box(self):
        _, errors = fq.check_section("beneficiary", "previous", {"lived_5_years": "no", "previous_home": {
            **HOME, "city": "A" * 25, "from": "2018-01-01", "to": "2017-01-01"}})
        self.assertIn("at most 20", errors["previous_home.city"])
        self.assertIn("before the start", errors["previous_home.to"])
        _, errors = fq.check_section("beneficiary", "contact", {"phone": "12", "email": "nope"})
        self.assertEqual(set(errors), {"phone", "email"})

    def test_missing_sections(self):
        saved = {"about": {"city_of_birth": "Sylhet", "country_of_birth": "Bangladesh", "has_other_name": "no",
                           "other_petition": "no"},
                 "parents": {"parent1": PARENT, "parent2": {**PARENT, "given": "Amina", "sex": "female"}}}
        missing = fq.missing_sections("beneficiary", saved)
        self.assertEqual(missing, ["Your home", "Earlier homes", "Your work", "How to reach you"])


class FormTests(unittest.TestCase):
    """The answers reach the forms as suggestions, never as confirmed answers."""

    def facts(self):
        home, _ = fq.check_section("beneficiary", "home", {"home": HOME})
        work, _ = fq.check_section("beneficiary", "work", {"working": "no", "had_previous_job": "no"})
        about, _ = fq.check_section("beneficiary", "about", {"city_of_birth": "Sylhet", "country_of_birth": "Bangladesh",
                                                             "has_other_name": "no", "other_petition": "no"})
        p_home, _ = fq.check_section("petitioner", "home", {"home": US_HOME, "mailing_same": "yes"})
        facts = {}
        for role, sec in (("beneficiary", home), ("beneficiary", work), ("beneficiary", about), ("petitioner", p_home)):
            facts.update({f"followup.{role}.{k}": v for k, v in sec.items()})
        return facts

    def test_i130a_reads_the_home_and_leaves_jobs_blank(self):
        form = next(f for f in FORMS["F2A_CONSULAR"] if f.id == "i130a")
        rows = {r["key"]: r for r in engine.answers(form, confirmed={}, interview=self.facts(), readings=[])}
        self.assertEqual((rows["home.city"]["state"], rows["home.city"]["value"]), ("suggested", "Sylhet"))
        self.assertEqual(rows["home.city"]["source"], "Client's answers")
        self.assertEqual(rows["home.unit"]["value"], "apt")
        self.assertEqual(rows["home.dates.from"]["value"], "2019-05-01")
        self.assertEqual(rows["last_abroad.city"]["value"], "Sylhet", "one answer, used twice")
        self.assertEqual((rows["job1.employer"]["state"], rows["job1.employer"]["shown"]), ("suggested", "Left blank"))
        self.assertEqual(rows["parent1.name.family"]["state"], "missing")
        self.assertEqual(rows["parent1.name.family"]["comes_from"], ["the client's answers"])

    def test_i130_state_box_is_filled_and_read_back(self):
        form = next(f for f in FORMS["F2A_CONSULAR"] if f.id == "i130")
        rows = engine.answers(form, confirmed={
            "petitioner.mailing.state": {"value": "NY", "source": "x", "by": "Ann", "at": None},
            "petitioner.mailing.unit": {"value": "ste", "source": "x", "by": "Ann", "at": None}},
            interview=self.facts(), readings=[])
        r = {x["key"]: x for x in rows}
        self.assertEqual(r["beneficiary.us_address.zip"]["value"], "11432", "suggested from the petitioner's home")
        self.assertEqual(r["petitioner.mailing_same"]["value"], "yes")
        data = engine.fill(form, rows)
        import pymupdf
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            got = {w.field_name.split(".")[-1]: w.field_value for p in doc for w in p.widgets()}
        self.assertEqual(got["Pt2Line10_State[0]"], "NY")
        self.assertNotIn(got["Pt2Line10_Unit[1]"], (False, "Off"), "suite")
        self.assertFalse(got["Pt2Line10_StreetNumberName[0]"], "suggested only: blank")

    def test_a_state_not_on_the_list_is_refused(self):
        form = next(f for f in FORMS["F2A_CONSULAR"] if f.id == "i130")
        q = form.question("petitioner.mailing.state")
        self.assertIsNone(engine.problem(form, q, "NY"))
        self.assertIn("not a state", engine.problem(form, q, "ZZ"))


if __name__ == "__main__":
    unittest.main()
