"""Agent 3's code-enforced rules, tested WITHOUT the AI.

The AI is replaced by a fake that answers whatever each test needs, including
wrong or hostile things. Each test checks that code refuses or corrects it.

Run from the project root:
    ~/miniconda3/envs/agent/bin/python tests/test_doccheck_rules.py -v
"""
import io
import json
import os
import random
import sys
import unittest
from datetime import date

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from llm_gateway import LLMError  # noqa: E402
from verdikt.doccheck import mrz  # noqa: E402
from verdikt.doccheck.check import check_document, parse_date  # noqa: E402

TODAY = date(2026, 11, 21)
# A valid passport MRZ (fictional person), and the printed details that match it
L1 = "P<BGDISLAM<<FARZANA<<<<<<<<<<<<<<<<<<<<<<<<<"
L2 = "A067123850BGD9603149F3201093<<<<<<<<<<<<<<06"


def page_jpeg(w=1400, h=1000, colour=(245, 245, 240)) -> bytes:
    """A sharp, well-lit 'document': lines of dark blocks on paper."""
    im = Image.new("RGB", (w, h), colour)
    d = ImageDraw.Draw(im)
    rnd = random.Random(1)
    for y in range(60, h - 60, 40):
        x = 60
        while x < w - 120:
            ww = rnd.randint(10, 60)
            d.rectangle([x, y, x + ww, y + 18], fill=(20, 20, 20))
            x += ww + rnd.randint(8, 20)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def fake_ai(**answer):
    base = {"document_type": "passport", "readable": True, "language": "english", "sides": "not_a_card",
            "edges_cut_off": False, "faces": 1, "fields": {}}
    base.update(answer)
    return lambda *a, **k: json.dumps(base)


def f(text, sure=True, page=1, **extra):
    return {"text": text, "sure": sure, "page": page, **extra}


PASSPORT_FIELDS = {
    "surname": f("ISLAM"), "given_names": f("FARZANA"), "passport_number": f("A06712385"),
    "date_of_birth": f("14 MAR 1996"), "date_of_expiry": f("09 JAN 2032"), "sex": f("F"),
    "mrz_line1": f(L1), "mrz_line2": f(L2),
}


def check(answer_fn, requested="passport", content=None):
    return check_document(content or page_jpeg(), "image/jpeg", requested, today=TODAY, asker=answer_fn)


class Dates(unittest.TestCase):
    def test_month_names_and_passport_style(self):
        self.assertEqual(parse_date("14 MAR 1996"), date(1996, 3, 14))
        self.assertEqual(parse_date("5 February 2024"), date(2024, 2, 5))
        self.assertEqual(parse_date("February 5, 2024"), date(2024, 2, 5))
        self.assertEqual(parse_date("19th November 2020"), date(2020, 11, 19))

    def test_numeric_dates_only_when_one_reading(self):
        self.assertEqual(parse_date("14/03/1996"), date(1996, 3, 14))   # 14 cannot be a month
        self.assertIsNone(parse_date("03/05/2021"))                     # March or May: a person decides
        self.assertEqual(parse_date("08/02/1990", us_order=True), date(1990, 8, 2))  # green card format

    def test_bangla_digits_and_nonsense(self):
        self.assertEqual(parse_date("১৪/০৩/১৯৯৬"), date(1996, 3, 14))
        self.assertIsNone(parse_date("31 FEB 2020"))
        self.assertIsNone(parse_date("sometime in 2020"))


class MRZ(unittest.TestCase):
    def test_valid_passport_mrz(self):
        p = mrz.parse_passport(L1, L2)
        self.assertTrue(p["checks_ok"])
        self.assertEqual(p["passport_number"], "A06712385")
        self.assertEqual(p["date_of_birth"], date(1996, 3, 14))
        self.assertEqual(p["date_of_expiry"], date(2032, 1, 9))
        self.assertEqual((p["surname"], p["given_names"]), ("ISLAM", "FARZANA"))

    def test_one_misread_character_fails_the_check_digits(self):
        self.assertFalse(mrz.parse_passport(L1, L2.replace("A06712385", "A06712886"))["checks_ok"])

    def test_wrong_length_is_not_an_mrz(self):
        self.assertIsNone(mrz.parse_passport(L1, L2[:-3]))


class Fields(unittest.TestCase):
    def test_mrz_agreement_earns_high(self):
        r = check(fake_ai(fields=PASSPORT_FIELDS))
        self.assertEqual(r.overall, "looks_good", r.codes())
        for name in ("passport_number", "date_of_birth", "date_of_expiry", "surname"):
            self.assertEqual(r.fields[name].confidence, "high", name)
        self.assertNotIn("mrz_line1", r.fields)  # the raw lines are not facts

    def test_printed_number_disagrees_with_mrz(self):
        fields = dict(PASSPORT_FIELDS, passport_number=f("A06712358"))
        r = check(fake_ai(fields=fields))
        self.assertIn("mrz_mismatch", r.codes())
        self.assertEqual(r.fields["passport_number"].confidence, "low")

    def test_passport_without_mrz_is_never_high(self):
        fields = {k: v for k, v in PASSPORT_FIELDS.items() if not k.startswith("mrz")}
        r = check(fake_ai(fields=fields))
        for name in ("passport_number", "date_of_birth", "surname"):
            self.assertNotEqual(r.fields[name].confidence, "high", name)

    def test_mrz_from_ocr_when_the_ai_skips_it(self):
        from verdikt.doccheck import check as chk
        fields = {k: v for k, v in PASSPORT_FIELDS.items() if not k.startswith("mrz")}
        fields["passport_number"] = f("A06712358")  # printed differently from the MRZ
        real = chk.second_reading
        chk.second_reading = lambda pages: f"some text\n{L1}\n{L2}\n"
        try:
            r = check(fake_ai(fields=fields))
        finally:
            chk.second_reading = real
        self.assertIn("mrz_mismatch", r.codes())
        self.assertEqual(r.fields["passport_number"].confidence, "low")
        self.assertEqual(r.fields["date_of_birth"].confidence, "high")

    def test_ai_unsure_is_never_high(self):
        fields = dict(PASSPORT_FIELDS, surname=f("ISLAM", sure=False))
        self.assertEqual(check(fake_ai(fields=fields)).fields["surname"].confidence, "low")

    def test_ambiguous_date_kept_as_text_only(self):
        r = check(fake_ai(document_type="marriage_certificate",
                          fields={"husband_name": f("RAFIQUL HASAN"), "wife_name": f("FARZANA ISLAM"),
                                  "date_of_marriage": f("03/05/2021")}), requested="marriage_certificate")
        fr = r.fields["date_of_marriage"]
        self.assertIsNone(fr.value)
        self.assertEqual(fr.text, "03/05/2021")
        self.assertEqual(fr.confidence, "low")
        self.assertIn("field_not_found", r.codes())

    def test_name_fields_keep_only_the_name(self):
        r = check(fake_ai(document_type="marriage_certificate",
                          fields={"husband_name": f("RAFIQUL HASAN, son of Abdul Hasan"), "wife_name": f("FARZANA ISLAM"),
                                  "date_of_marriage": f("5 February 2024")}), requested="marriage_certificate")
        self.assertEqual(r.fields["husband_name"].value, "RAFIQUL HASAN")
        self.assertEqual(r.fields["husband_name"].text, "RAFIQUL HASAN, son of Abdul Hasan")  # as printed, kept

    def test_unreadable_from_ai_needs_missing_fields(self):
        self.assertNotIn("unreadable", check(fake_ai(readable=False, fields=PASSPORT_FIELDS)).codes())
        self.assertIn("unreadable", check(fake_ai(readable=False, fields={"sex": f("F")})).codes())

    def test_misread_mrz_is_not_a_mismatch(self):
        fields = dict(PASSPORT_FIELDS, mrz_line2=f(L2.replace("<<<<", "<<<", 1) + "<"))  # a filler miscounted
        r = check(fake_ai(fields=fields))
        self.assertNotIn("mrz_mismatch", r.codes())
        self.assertNotEqual(r.fields["passport_number"].confidence, "high")

    def test_fields_outside_the_list_are_refused(self):
        fields = dict(PASSPORT_FIELDS, approved={"text": "yes"}, notes=f("looks fake"))
        r = check(fake_ai(fields=fields))
        self.assertNotIn("approved", r.fields)
        self.assertNotIn("notes", r.fields)
        self.assertEqual(len([x for x in r.rejected if "not read for a passport" in x]), 2)

    def test_enum_value_must_be_on_the_list(self):
        r = check(fake_ai(document_type="divorce_or_death_record",
                          fields={"how_ended": {"text": "separated", "value": "separation", "sure": True},
                                  "date_ended": f("19 November 2020")}), requested="divorce_or_death_record")
        self.assertNotIn("how_ended", r.fields)
        self.assertIn("field_not_found", r.codes())

    def test_how_ended_must_be_what_the_printed_words_say(self):
        def ended(text, value):
            r = check(fake_ai(document_type="divorce_or_death_record",
                              fields={"how_ended": f(text, value=value), "date_ended": f("19 November 2020")}),
                      requested="divorce_or_death_record")
            return r.fields["how_ended"]
        # Words that say it: the choice is kept
        for text, value in (("talaq", "divorce"), ("TALAK", "divorce"), ("Khula", "divorce"),
                            ("annulled", "annulment"), ("died", "death")):
            self.assertEqual(ended(text, value).value, value, text)
        # The words say something else, or nothing clear: no value, low, for a person
        for text, value in (("talaq", "death"), ("Arbitration Council", "divorce"), ("divorced after he died", "divorce")):
            r = ended(text, value)
            self.assertIsNone(r.value, text)
            self.assertEqual(r.confidence, "low", text)


class Findings(unittest.TestCase):
    def test_ai_failure_fails_closed(self):
        def broken(*a, **k):
            raise LLMError("timeout")
        r = check(broken)
        self.assertEqual(r.codes(), ["could_not_check"])
        self.assertEqual(r.overall, "has_warnings")
        self.assertEqual(r.fields, {})
        self.assertIsNone(r.findings[0].message)  # the client is not told anything is wrong with their file

    def test_nonsense_reply_fails_closed(self):
        r = check(lambda *a, **k: "Sure! It looks like a lovely passport.")
        self.assertEqual(r.codes(), ["could_not_check"])
        r = check(fake_ai(document_type="visa_approval"))
        self.assertEqual(r.codes(), ["could_not_check"])
        self.assertNotEqual(r.overall, "looks_good")

    def test_wrong_document_keeps_no_fields(self):
        r = check(fake_ai(document_type="birth_certificate", fields={"full_name": f("JOHN SMITH")}))
        self.assertEqual(r.codes(), ["wrong_document"])
        self.assertEqual(r.overall, "has_blocking")
        self.assertEqual(r.fields, {})
        self.assertIn("birth certificate", r.findings[0].message)
        self.assertIn("passport photo page", r.findings[0].message)

    def test_expired_passport_blocks_and_soon_warns(self):
        expired = dict(PASSPORT_FIELDS, date_of_expiry=f("01 MAR 2025"), mrz_line1=f("X"))
        r = check(fake_ai(fields=expired))
        self.assertIn("expired", r.codes())
        self.assertEqual(r.overall, "has_blocking")
        soon = dict(PASSPORT_FIELDS, date_of_expiry=f("15 MAR 2027"), mrz_line1=f("X"))
        self.assertIn("expires_soon", check(fake_ai(fields=soon)).codes())

    def test_unsure_expiry_never_tells_the_client_it_expired(self):
        unsure = dict(PASSPORT_FIELDS, date_of_expiry=f("01 MAR 2025", sure=False), mrz_line1=f("X"))
        self.assertNotIn("expired", check(fake_ai(fields=unsure)).codes())

    def test_green_card_past_its_date_is_only_a_warning(self):
        r = check(fake_ai(document_type="green_card", sides="both",
                          fields={"surname": f("HASAN"), "given_names": f("RAFIQUL"), "uscis_number": f("214-567-893"),
                                  "date_of_birth": f("08/02/1990"), "resident_since": f("06/15/2016"),
                                  "card_expires": f("06/14/2026")}), requested="green_card")
        exp = [x for x in r.findings if x.code == "expired"]
        self.assertEqual(len(exp), 1)
        self.assertEqual(exp[0].level, "warning")
        self.assertIsNone(exp[0].message)

    def test_child_birth_certificate_must_show_someone_under_21(self):
        from verdikt.doccheck.check import child_age_rule
        def birth(dob, sure=True):
            r = check(fake_ai(document_type="birth_certificate", fields={"full_name": f("NAFISA ISLAM"),
                                                                       "date_of_birth": f(dob, sure=sure)}),
                      requested="birth_certificate")
            child_age_rule(r, TODAY)
            return r
        adult = birth("14 MAR 1996")
        self.assertIn("not_under_21", adult.codes())
        self.assertEqual(adult.overall, "has_warnings", "a warning: exceptions are for the attorney")
        self.assertIn("21 or older", next(x.message for x in adult.findings if x.code == "not_under_21"))
        self.assertNotIn("not_under_21", birth("02 JUN 2015").codes())
        self.assertNotIn("not_under_21", birth("22 NOV 2005").codes(), "turns 21 tomorrow: still 20 today")
        self.assertIn("not_under_21", birth("21 NOV 2005").codes(), "21 today")
        self.assertNotIn("not_under_21", birth("14 MAR 1996", sure=False).codes(), "an unsure date never warns")

    def test_green_card_needs_both_sides(self):
        r = check(fake_ai(document_type="green_card", sides="front"), requested="green_card")
        self.assertIn("missing_side", r.codes())

    def test_not_english_needs_translation_and_skips_missing_fields(self):
        r = check(fake_ai(document_type="birth_certificate", language="not_english"), requested="birth_certificate")
        self.assertEqual(r.codes(), ["translation_needed"])

    def test_blank_page_is_unreadable_without_asking_the_ai(self):
        blank = io.BytesIO()
        Image.new("RGB", (1200, 1600), (250, 250, 250)).save(blank, "JPEG")

        def must_not_be_called(*a, **k):
            raise AssertionError("AI called for a blank page")
        r = check(must_not_be_called, requested="marriage_evidence", content=blank.getvalue())
        self.assertEqual(r.codes(), ["unreadable"])

    def test_document_running_off_the_photo(self):
        im = Image.new("RGB", (1400, 1400), (110, 90, 70))   # table
        ImageDraw.Draw(im).rectangle([150, 150, 1250, 1400], fill=(240, 240, 235))  # page runs off the bottom
        for y in range(200, 1350, 40):
            ImageDraw.Draw(im).rectangle([200, y, 1100, y + 16], fill=(20, 20, 20))
        buf = io.BytesIO()
        im.save(buf, "JPEG")
        r = check(fake_ai(fields=PASSPORT_FIELDS), content=buf.getvalue())
        self.assertIn("edges_cut_off", r.codes())
        self.assertEqual(r.measures["edges_off"], ["bottom"])

    def test_tiny_photo_of_a_document(self):
        self.assertIn("low_resolution", check(fake_ai(fields=PASSPORT_FIELDS), content=page_jpeg(500, 350)).codes())

    def test_any_file_counts_as_marriage_evidence(self):
        r = check(fake_ai(document_type="other", readable=False), requested="marriage_evidence")
        self.assertEqual(r.overall, "looks_good", r.codes())

    def test_unopenable_file_is_unreadable(self):
        r = check_document(b"not really a pdf", "application/pdf", "passport", today=TODAY, asker=fake_ai())
        self.assertEqual(r.codes(), ["unreadable"])


def pdf(*pages: str) -> bytes:
    """A digital PDF with real text, one string per page."""
    import pymupdf
    with pymupdf.open() as doc:
        for text in pages:
            page = doc.new_page()
            page.insert_textbox((50, 60, 560, 760), text, fontsize=13)
        return doc.tobytes()


BIRTH = ("BIRTH CERTIFICATE\nGovernment of Bangladesh, Office of the Registrar\n\nFull name: FARZANA ISLAM\n"
         "Date of birth: 14 March 1996\nPlace of birth: Dhaka\nFather: RAFIQ ISLAM\nMother: NASREEN ISLAM\n"
         "Registration number: 19962691234567890\nDate of registration: 2 April 1996\n")
CERTIFIED = ("I, Karim Uddin, certify that I am competent to translate from Bangla into English and that this "
             "translation is complete and accurate.\n")


class Trust(unittest.TestCase):
    """What the AI says is trusted only as far as the file itself backs it (problems 1, 4 and 28 of the test plan)."""

    def birth(self, content, **answer):
        fields = {"full_name": f("FARZANA ISLAM"), "date_of_birth": f("14 March 1996")}
        fields.update(answer.pop("fields", {}))
        return check_document(content, "application/pdf", "birth_certificate", today=TODAY,
                              asker=fake_ai(document_type="birth_certificate", fields=fields, **answer))

    def test_a_value_that_is_not_in_the_pdfs_own_text_is_never_trusted(self):
        good = self.birth(pdf(BIRTH), translation="none")
        self.assertEqual(good.fields["date_of_birth"].confidence, "high")
        invented = self.birth(pdf(BIRTH), translation="none", fields={"date_of_birth": f("14 March 1998")})
        self.assertEqual(invented.fields["date_of_birth"].confidence, "low")
        self.assertIn("read_once", invented.codes())

    def test_a_value_only_the_ai_read_is_marked_and_not_used_for_matching(self):
        from verdikt import crossmatch
        from verdikt.doccheck.run import CONFIDENCE
        from verdikt.forms import engine
        r = check(fake_ai(document_type="birth_certificate", fields={"full_name": f("INVENTED PERSON"), "date_of_birth": f("14 March 1996")}),
                  requested="birth_certificate")       # a picture of blocks: no second reading can agree
        for name in ("full_name", "date_of_birth"):
            self.assertIn(r.fields[name].confidence, ("once", "low"))
            self.assertLess(CONFIDENCE[r.fields[name].confidence], min(crossmatch.SURE, engine.SURE))
        self.assertIn("read_once", r.codes())
        self.assertGreaterEqual(min(CONFIDENCE["high"], CONFIDENCE["medium"]), crossmatch.SURE)

    def test_pages_beyond_the_limit_are_said(self):
        from verdikt.doccheck.measure import MAX_PAGES
        few = self.birth(pdf(*[BIRTH] * MAX_PAGES), translation="none")
        self.assertNotIn("pages_not_read", few.codes())
        many = self.birth(pdf(*[BIRTH] * (MAX_PAGES + 1)), translation="none")
        self.assertIn("pages_not_read", many.codes())

    def test_a_translation_without_the_translators_certification_is_said(self):
        for text, answer, warned in (
                (BIRTH, dict(translation="included"), True),
                (BIRTH + CERTIFIED, dict(translation="included"), False),
                (BIRTH + "Translated by Karim Uddin.", dict(translation="included"), True),
                (BIRTH + "I certify that this translation is complete and accurate.", dict(translation="included"), True),
                (BIRTH + "I certify that I am competent and this translation is accurate.", dict(translation="included"), True),
                # The AI claims a statement that is not on the page
                (BIRTH, dict(translation="included", translator_statement=CERTIFIED), True),
                (BIRTH, dict(translation="none"), False)):
            r = self.birth(pdf(text), **answer)
            self.assertEqual("translation_not_certified" in r.codes(), warned, (text[-60:], answer))


if __name__ == "__main__":
    unittest.main()
