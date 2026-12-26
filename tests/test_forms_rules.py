"""Agent 5 rules: the I-130 map, value checks, answer states, and fill + read back. No database.

    cd tests && ~/miniconda3/envs/agent/bin/python -m unittest test_forms_rules
"""
import os
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import pymupdf  # noqa: E402

from verdikt.forms import FORMS  # noqa: E402
from verdikt.forms import agree, engine  # noqa: E402
from verdikt.forms.by_hand import by_hand, not_covered  # noqa: E402
from verdikt.forms.left import left_to_fill  # noqa: E402
from verdikt.forms.spec import clean, for_pdf  # noqa: E402

FORM = FORMS["F2A_CONSULAR"][0]
Q = FORM.question


def reading(field, value, confidence=0.95, filename="file.jpg"):
    return {"field": field, "value": value, "confidence": confidence, "filename": filename}


def state(rows, key):
    return next(r for r in rows if r["key"] == key)


def boxes(data: bytes) -> dict:
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        return {w.field_name.split(".")[-1]: w.field_value for p in doc for w in p.widgets()}


class MapTests(unittest.TestCase):
    def test_every_box_exists_with_the_right_type(self):
        self.assertEqual(engine.check_map(FORM), [])

    def test_edition_matches_the_blank_pdf(self):
        with pymupdf.open(os.path.join(engine.BLANK_DIR, FORM.blank)) as doc:
            self.assertIn(f"Edition {FORM.edition}", " ".join(doc[0].get_text().split()))

    def test_blank_i130a_is_the_official_edition(self):
        """Downloaded for the next form (spouse beneficiary); see backend/data/blank_forms/SOURCES.md."""
        with pymupdf.open(os.path.join(engine.BLANK_DIR, "i-130a.pdf")) as doc:
            text = " ".join(doc[0].get_text().split())
            self.assertIn("Edition 04/01/24", text)
            self.assertEqual(sum(1 for p in doc for _ in p.widgets()), 194, "fillable by field name")

    def test_every_form_of_every_case_type_is_valid(self):
        for case_type, forms in FORMS.items():
            for f in forms:
                self.assertEqual(engine.check_map(f), [], f"{case_type} {f.id}")


class CleanTests(unittest.TestCase):
    def test_dates(self):
        self.assertEqual(clean(Q("petitioner.date_of_birth"), "1988-03-11"), "1988-03-11")
        self.assertEqual(clean(Q("petitioner.date_of_birth"), "03/11/1988"), "1988-03-11")
        self.assertIsNone(clean(Q("petitioner.date_of_birth"), "11 March 1988"), "unclear formats are refused")
        self.assertIsNone(clean(Q("petitioner.date_of_birth"), "2999-01-01"), "no dates in the future")
        self.assertEqual(for_pdf(Q("petitioner.date_of_birth"), "1988-03-11"), "03/11/1988")

    def test_choices_and_numbers(self):
        self.assertEqual(clean(Q("petitioner.sex"), "M"), "male")
        self.assertEqual(clean(Q("petitioner.sex"), "Female"), "female")
        self.assertIsNone(clean(Q("petitioner.sex"), "X"))
        self.assertEqual(clean(Q("petitioner.lpr_through_marriage"), False), "no")
        self.assertIsNone(clean(Q("petitioner.times_married"), "one"))

    def test_a_number_keeps_digits_only(self):
        self.assertEqual(clean(Q("petitioner.a_number"), "A123-456-789"), "123456789")
        self.assertIsNone(clean(Q("petitioner.a_number"), "12345"))

    def test_problems(self):
        self.assertIsNone(engine.problem(FORM, Q("petitioner.middle_name"), ""), "an 'if any' answer may be blank")
        self.assertEqual(engine.problem(FORM, Q("petitioner.family_name"), ""), "This question needs an answer.")
        self.assertIn("real date", engine.problem(FORM, Q("petitioner.date_of_birth"), "soon"))
        # The ZIP-sized boxes have limits; a long A-Number never reaches the box
        self.assertIn("7 to 9 digits", engine.problem(FORM, Q("petitioner.a_number"), "1234567890123"))


class AnswerTests(unittest.TestCase):
    def test_states(self):
        rows = engine.answers(FORM, confirmed={
            "petitioner.city_of_birth": {"value": "Sylhet", "source": "Entered by the lawyer", "by": "Ann", "at": None}},
            interview={"marriage.date": "2022-02-14", "petitioner.had_prior_marriage": "no"},
            readings=[reading("petitioner.green_card.surname", "AHMED", filename="gc.jpg"),
                      reading("beneficiary.marriage_certificate.date_of_marriage", "2022-02-14"),
                      reading("beneficiary.passport.date_of_birth", "1996-07-01"),
                      reading("beneficiary.birth_certificate.date_of_birth", "1996-01-07"),
                      reading("petitioner.green_card.given_names", "JAMAL", confidence=0.3)])
        self.assertEqual(state(rows, "relationship")["state"], "confirmed", "follows from the case type")
        self.assertEqual(state(rows, "petitioner.city_of_birth")["state"], "confirmed")
        fam = state(rows, "petitioner.family_name")
        self.assertEqual((fam["state"], fam["value"], fam["source"]), ("suggested", "AHMED", "Green card (gc.jpg)"))
        md = state(rows, "petitioner.marriage_date")
        self.assertEqual((md["state"], len(md["candidates"])), ("suggested", 2), "interview and certificate agree")
        self.assertEqual(state(rows, "beneficiary.date_of_birth")["state"], "differs")
        self.assertEqual(state(rows, "petitioner.given_name")["state"], "missing", "an unsure reading is not offered")
        self.assertEqual(state(rows, "petitioner.times_married")["value"], "1", "no earlier marriage: married once")
        self.assertEqual(state(rows, "beneficiary.consulate_city")["ask"], "firm")

    def test_confirmed_answer_flags_new_sources_that_disagree(self):
        rows = engine.answers(FORM, confirmed={
            "petitioner.family_name": {"value": "Ahmad", "source": "Entered by the lawyer", "by": "Ann", "at": None}},
            interview={}, readings=[reading("petitioner.green_card.surname", "AHMED")])
        self.assertTrue(state(rows, "petitioner.family_name")["sources_differ"])


    def test_the_green_card_box_comes_from_the_checked_answer(self):
        def status(value):
            interview = {} if value is None else {"petitioner.immigration_status": value}
            return state(engine.answers(FORM, {}, interview, []), "petitioner.status")
        self.assertEqual((status("permanent_resident")["state"], status("permanent_resident")["value"]), ("suggested", "lpr"))
        for v in (None, "us_citizen", "other", "unknown"):
            self.assertEqual(status(v)["state"], "missing", v)
            self.assertFalse(status(v)["optional"], "so the case cannot be approved without it")

    def test_check_again(self):
        t0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
        early, late = t0 - timedelta(days=1), t0 + timedelta(days=1)

        def again(value, *sources, source="Entered by the lawyer"):
            rows = engine.answers(FORM, {"petitioner.family_name": {"value": value, "source": source, "by": "Ann", "at": t0}}, {},
                                  [{**reading("petitioner.green_card.surname", v, filename=f"{n}.jpg"), "at": at}
                                   for n, (v, at) in enumerate(sources)])
            return state(rows, "petitioner.family_name")["sources_differ"]
        self.assertFalse(again("AHMED", ("AHMED", early)))
        self.assertFalse(again("AHMED", ("AHMED", early), ("AHMAD", early)), "the lawyer saw both and picked one")
        self.assertTrue(again("AHMED", ("AHMED", early), ("AHMAD", late)), "a newer card differs, although an older one agrees")
        self.assertTrue(again("AHMED", ("AHMED", early), ("AHMAD", None)), "unknown time: ask")
        self.assertTrue(again("AHMDE", ("AHMED", early)), "a typing mistake: no source agrees")
        self.assertFalse(again("AHMDE", ("AHMED", early), source=f"{engine.KEPT}. Another source says: AHMED"))
        self.assertTrue(again("AHMDE", ("AHMED", late), source=f"{engine.KEPT}. Another source says: AHMED"))
        self.assertFalse(again("AHMED"), "no source at all")


class BoxTests(unittest.TestCase):
    def test_what_does_not_fit_or_print_is_refused_before_it_is_cut_off(self):
        name = Q("petitioner.family_name")
        self.assertIsNone(engine.problem(FORM, name, "José Ñúñez Çelik-Müller"))
        self.assertIsNone(engine.problem(FORM, name, "a" * 35), "the longest that fits")
        self.assertIn("Too long to show", engine.problem(FORM, name, "a" * 36))
        self.assertIn("Too long to show", engine.problem(FORM, name, "W" * 30), "wide letters")
        for bad in ("Łukasz", "সাদিয়া", "Ahmed\u200b"):
            self.assertIn("cannot print", engine.problem(FORM, name, bad), bad)

    def test_a_value_that_fits_every_rule_also_shows_in_full(self):
        """Every text question of every form, filled as long as allowed: the drawn text must stay inside its box."""
        for form in FORMS["F2A_CONSULAR"]:
            rows = [{"state": "missing", "value": None} for _ in form.questions]
            for i, q in enumerate(form.questions):
                if q.kind == "text":
                    v = next(("n" * n for n in range(60, 0, -1) if engine.problem(form, q, "n" * n) is None), None)
                    rows[i] = {"state": "confirmed", "value": v}
            boxes_ = engine.layout(form.blank)
            with pymupdf.open(stream=engine.fill(form, rows), filetype="pdf") as doc:
                for page in doc:
                    for w in page.widgets():
                        b = boxes_.get(engine._short(w.field_name))
                        if w.field_type_string == "Text" and w.field_value and b and not b["comb"] and set(w.field_value) == {"n"}:
                            self.assertGreaterEqual(w.text_fontsize, 8, "readable")
                            shown = "".join(page.get_text("text", clip=w.rect).split())
                            self.assertEqual(shown, w.field_value, f"{form.id} {w.field_name}: text is cut off")

    def test_an_old_confirmed_answer_that_does_not_fit_makes_no_pdf(self):
        rows = engine.answers(FORM, {"petitioner.family_name": {"value": "W" * 40, "source": "x", "by": "Ann", "at": None}}, {}, [])
        self.assertIn("Too long", state(rows, "petitioner.family_name")["problem"])
        with self.assertRaises(engine.FormFillError):
            engine.fill(FORM, rows)

    def test_a_draft_is_marked_on_every_page(self):
        rows = engine.answers(FORM, {}, {}, [])
        with pymupdf.open(stream=engine.fill(FORM, rows, stamp="DRAFT: not approved for filing"), filetype="pdf") as doc:
            self.assertTrue(all("DRAFT: not approved for filing" in p.get_text() for p in doc))
        with pymupdf.open(stream=engine.fill(FORM, rows), filetype="pdf") as doc:
            self.assertFalse(any("DRAFT" in p.get_text() for p in doc))


class ByHandTests(unittest.TestCase):
    TODAY = date(2026, 12, 23)

    def lines(self, values, interview=None):
        return by_hand(FORM, [{"key": k, "value": v} for k, v in values.items()], interview or {}, self.TODAY)

    def test_the_family_part_is_always_listed_with_the_interviews_count(self):
        line = self.lines({}, {"beneficiary.children_unmarried_under_21": 2})[0]
        self.assertIn("Part 4, items 25 to 44", line)
        self.assertIn("2 unmarried children under 21", line)
        self.assertIn("no checked answer about children", self.lines({})[0])
        self.assertIn("0 unmarried children", self.lines({}, {"beneficiary.children_unmarried_under_21": 0})[0])

    def test_gaps_in_five_years(self):
        home = "petitioner.home.dates.from", "petitioner.previous_home.dates.from", "petitioner.previous_home.dates.to"

        def homes(*dates_):
            return next((x for x in self.lines(dict(zip(home, dates_))) if "homes" in x), None)
        self.assertIsNone(homes("2019-01-01", None, None), "one home for the whole time")
        self.assertIsNone(homes("2024-01-01", "2018-01-01", "2023-12-31"))
        self.assertIn("Jan 1, 2024 to Jan 31, 2024", homes("2024-02-01", "2018-01-01", "2023-12-31"))
        self.assertIn("Dec 23, 2021 to Dec 31, 2022", homes("2024-01-01", "2023-01-01", "2023-12-31"), "too short")
        self.assertIn("Dec 23, 2021 to Dec 31, 2023", homes("2024-01-01", None, None))
        self.assertIn("missing or wrong", homes("2024-01-01", "2020-01-01", None))
        self.assertIn("no dates yet", homes(None, None, None))
        self.assertEqual(not_covered([(date(2020, 1, 1), date(2027, 1, 1))], self.TODAY), [])


class SameFactTests(unittest.TestCase):
    """One person, one name: the I-130 and the I-130A may not disagree (problem 31)."""

    def check(self, i130: dict, i130a: dict, readings=()):
        def done(values):
            return {k: {"value": v, "source": "x", "by": "Ann", "at": None} for k, v in values.items()}
        forms = {f.id: f for f in FORMS["F2A_CONSULAR"]}
        rows = {"i130": engine.answers(forms["i130"], done(i130), {}, list(readings)),
                "i130a": engine.answers(forms["i130a"], done(i130a), {}, list(readings))}
        return agree.mark("F2A_CONSULAR", forms, rows), rows

    def test_every_listed_question_exists_once_on_its_form(self):
        for case_type, groups in agree.SAME.items():
            forms = {f.id: f for f in FORMS[case_type]}
            for pair in groups:
                for form, key in pair:
                    self.assertIsNotNone(forms[form].question(key), f"{form} {key}")
                a, b = (forms[f].question(k) for f, k in pair)
                self.assertEqual(a.kind, b.kind)
                self.assertEqual(set(a.sources), set(b.sources), "the same fact has the same sources")

    def test_two_names_for_one_person_are_reported_in_both_places(self):
        said, rows = self.check({"beneficiary.family_name": "ISLAM"}, {"family_name": "BEGUM"})
        self.assertEqual(said, ["Family name (last name): Form I-130 item 4.a says “ISLAM”, Form I-130A item 3.a says “BEGUM”."])
        self.assertEqual(state(rows["i130"], "beneficiary.family_name")["elsewhere"]["value"], "BEGUM")
        self.assertEqual(state(rows["i130a"], "family_name")["elsewhere"]["value"], "ISLAM")

    def test_a_name_split_on_one_form_only(self):
        passport = [reading("beneficiary.passport.given_names", "SADIA BEGUM")]
        said, _ = self.check({"beneficiary.given_name": "SADIA", "beneficiary.middle_name": "BEGUM"}, {}, passport)
        self.assertEqual(len(said), 2, said)
        self.assertIn("I-130A item 3.b says “SADIA BEGUM”", said[0])
        self.assertIn("I-130A item 3.c says “blank”", said[1])

    def test_agreement_and_undecided_answers_say_nothing(self):
        self.assertEqual(self.check({"beneficiary.family_name": "Islam"}, {"family_name": "ISLAM"})[0], [], "capitals only")
        self.assertEqual(self.check({}, {})[0], [])
        self.assertEqual(self.check({"beneficiary.family_name": "ISLAM"}, {})[0], [], "the other form has no answer yet")
        self.assertEqual(self.check({"beneficiary.middle_name": ""}, {"middle_name": ""})[0], [])

    def test_the_marriage_is_the_same_for_both_spouses(self):
        said, _ = self.check({"petitioner.marriage_date": "2021-05-03", "beneficiary.marriage_date": "2021-03-05"}, {})
        self.assertEqual(len(said), 1)
        self.assertIn("May 3, 2021", said[0])


class LeftToFillTests(unittest.TestCase):
    """Every box the app does not fill is listed, not only counted (problem 15)."""

    def test_the_list_holds_every_box_once(self):
        for form in FORMS["F2A_CONSULAR"]:
            parts = left_to_fill(form)
            self.assertEqual(sum(p["boxes"] for p in parts), engine.unhandled_boxes(form), form.id)
            self.assertEqual(sum(i["boxes"] for p in parts for i in p["items"]), engine.unhandled_boxes(form), form.id)
            self.assertTrue(all(i["text"] and p["title"] for p in parts for i in p["items"]))

    def test_known_items_carry_the_forms_own_words(self):
        lines = {(p["part"], i["item"]): i for p in left_to_fill(FORM) for i in p["items"]}
        self.assertEqual((lines["Part 3", "5"]["text"], lines["Part 3", "5"]["boxes"]), ("Eye Color", 9))
        self.assertEqual(lines["Part 2", "3"]["text"], "U.S. Social Security Number")
        self.assertEqual(lines["Part 2", "36"]["text"], "I am a: U.S. Citizen")
        self.assertEqual(lines["Part 1", "1"]["text"], "I am filing this petition for my (the other choices)", "the app ticks Spouse")
        self.assertIn("Was the beneficiary EVER in the United States?", lines["Part 4", "45"]["text"])
        self.assertIn("Person 1", lines["Part 4", "25"]["text"])
        self.assertIn("Attorney State Bar Number", lines["", ""]["text"])
        self.assertNotIn(("Part 4", "8"), lines, "the date of birth is filled by the app")


class FillTests(unittest.TestCase):
    def rows(self):
        return engine.answers(FORM, confirmed={
            "petitioner.family_name": {"value": "AHMED", "source": "x", "by": "Ann", "at": None},
            "petitioner.date_of_birth": {"value": "1988-03-11", "source": "x", "by": "Ann", "at": None},
            "petitioner.sex": {"value": "male", "source": "x", "by": "Ann", "at": None},
            "petitioner.middle_name": {"value": "", "source": "x", "by": "Ann", "at": None}},
            interview={}, readings=[reading("beneficiary.passport.surname", "ISLAM")])

    def test_only_confirmed_answers_are_filled_and_read_back(self):
        b = boxes(engine.fill(FORM, self.rows()))
        self.assertEqual(b["Pt2Line4a_FamilyName[0]"], "AHMED")
        self.assertEqual(b["Pt2Line4a_FamilyName[1]"], "AHMED", "the repeated name on the last page too")
        self.assertEqual(b["Pt2Line8_DateofBirth[0]"], "03/11/1988")
        self.assertNotIn(b["Pt2Line9_Male[0]"], (False, "Off"))
        self.assertIn(b["Pt2Line9_Female[0]"], (False, "Off"))
        self.assertNotIn(b["Pt1Line1_Spouse[0]"], (False, "Off"), "case-type answers are filled")
        self.assertIn(b["Pt2Line36_LPR[0]"], (False, "Off", "", None), "the green card box waits for the lawyer to confirm it")
        self.assertFalse(b["Pt4Line4a_FamilyName[0]"], "a suggestion stays blank until confirmed")
        self.assertFalse(b["Pt2Line4c_MiddleName[0]"], "confirmed blank stays blank")

    def test_a_box_that_does_not_hold_the_value_fails_closed(self):
        real = pymupdf.Widget.update

        def broken(self):
            if self.field_name.endswith("Pt2Line4a_FamilyName[1]"):
                self.field_value = "AHMEX"
            return real(self)
        with mock.patch.object(pymupdf.Widget, "update", broken):
            with self.assertRaises(engine.FormFillError):
                engine.fill(FORM, self.rows())

    def test_every_choice_of_every_question_fills_and_reads_back(self):
        # Found by gate 3: the "Apt." box's "on" name is "APT " (stored as APT#20), and copying it
        # left the box empty, so no PDF was made for any address with an apartment.
        for form in FORMS["F2A_CONSULAR"]:
            choice_qs = [q for q in form.questions if q.kind == "choice" and not q.fixed]
            for n in range(max(len(q.choices) for q in choice_qs)):
                rows = [{"state": "missing", "value": None} for _ in form.questions]
                picked = 0
                for i, q in enumerate(form.questions):
                    if q in choice_qs and n < len(q.choices):
                        rows[i] = {"state": "confirmed", "value": q.choices[n][0]}
                        picked += 1
                with self.subTest(form=form.id, choice=n):
                    self.assertGreater(picked, 0)
                    b = boxes(engine.fill(form, rows))
                    for i, q in enumerate(form.questions):
                        if rows[i]["state"] == "confirmed":
                            for value, box in q.pdf.items():
                                on = b[box] not in (False, "Off", "", None)
                                self.assertEqual(on, value == rows[i]["value"], f"{q.key}: {box}")


if __name__ == "__main__":
    unittest.main()
