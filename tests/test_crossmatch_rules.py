"""Agent 4 cross-match rules. No database or AI needed."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from verdikt.crossmatch import CHECK, DIFFERS, MATCH, NOT_ENOUGH, compare_names, cross_match  # noqa: E402

RECORD = {"petitioner": {"full_name": "Jamal Ahmed"}, "beneficiary": {"full_name": "Sadia Islam"}}


def doc(role, field, value, document_id="d1", filename="file.jpg", confidence=0.95):
    return {"role": role, "field": field, "value": value, "confidence": confidence,
            "document_id": document_id, "filename": filename}


def passport(surname="ISLAM", given="SADIA", dob="1995-04-12", number="A01234567", **kw):
    return [doc("beneficiary", "passport.surname", surname, "p1", "passport.jpg", **kw),
            doc("beneficiary", "passport.given_names", given, "p1", "passport.jpg", **kw),
            doc("beneficiary", "passport.date_of_birth", dob, "p1", "passport.jpg", **kw),
            doc("beneficiary", "passport.passport_number", number, "p1", "passport.jpg", **kw)]


def by_id(checks):
    return {c["id"]: c for c in checks}


class NameTests(unittest.TestCase):
    def test_order_case_and_punctuation_do_not_matter(self):
        self.assertEqual(compare_names("ISLAM, Sadia", "Sadia Islam"), MATCH)

    def test_extra_name_part_needs_a_look(self):
        self.assertEqual(compare_names("Sadia Islam", "Sadia Akter Islam"), CHECK)

    def test_spelling_difference_is_a_difference(self):
        # No guessing about transliteration: the lawyer decides.
        self.assertEqual(compare_names("Mohammad Jamal Ahmed", "Md Jamal Ahmed"), DIFFERS)

    def test_another_alphabet_is_never_a_match_and_never_skipped(self):
        # Before: Bangla letters were dropped, so "সাদিয়া Islam" counted as "Islam", or as no name at all.
        for other in ("সাদিয়া ইসলাম", "سعدية إسلام", "সাদিয়া Islam", "Łukasz Islam"):
            self.assertEqual(compare_names("Sadia Islam", other), CHECK, other)
        self.assertEqual(compare_names("সাদিয়া ইসলাম", "সাদিয়া  ইসলাম"), MATCH, "the very same letters")
        self.assertEqual(compare_names("সাদিয়া ইসলাম", "সাদিয়া আক্তার"), CHECK)
        self.assertEqual(compare_names("সাদিয়া", "সাদিয়"), CHECK, "a vowel sign is part of the name")

    def test_accents_need_a_look(self):
        self.assertEqual(compare_names("José Núñez", "JOSE NUNEZ"), CHECK)
        self.assertEqual(compare_names("José Núñez", "Josefa Nunez"), DIFFERS)


class CrossMatchTests(unittest.TestCase):
    def test_a_bangla_name_makes_the_lawyer_look(self):
        docs = passport() + [doc("beneficiary", "birth_certificate.full_name", "সাদিয়া ইসলাম", "b1")]
        c = by_id(cross_match("F2A_CONSULAR", RECORD, {}, docs))["beneficiary_name"]
        self.assertEqual((c["result"], c["needs_review"]), (CHECK, True))
        self.assertIn("by hand", c["message"])
        self.assertEqual(c["why"], "a name is written in another alphabet")

    def test_all_agree(self):
        docs = passport() + [doc("beneficiary", "birth_certificate.full_name", "Sadia Islam", "b1"),
                             doc("beneficiary", "birth_certificate.date_of_birth", "1995-04-12", "b1")]
        c = by_id(cross_match("F2A_CONSULAR", RECORD, {}, docs))
        self.assertEqual(c["beneficiary_name"]["result"], MATCH)
        self.assertEqual(len(c["beneficiary_name"]["readings"]), 3, "record, passport, birth certificate")
        self.assertEqual(c["beneficiary_dob"]["result"], MATCH)

    def test_date_of_birth_differs_and_says_both_values(self):
        docs = passport(dob="1995-04-12") + [doc("beneficiary", "birth_certificate.date_of_birth", "1995-12-04", "b1", "birth.pdf")]
        checks = cross_match("F2A_CONSULAR", RECORD, {}, docs)
        c = by_id(checks)["beneficiary_dob"]
        self.assertEqual(c["result"], DIFFERS)
        self.assertEqual({(r["source"], r["file"], r["value"]) for r in c["readings"]},
                         {("Passport", "passport.jpg", "1995-04-12"), ("Birth certificate", "birth.pdf", "1995-12-04")})
        self.assertEqual(checks[0]["id"], "beneficiary_dob", "differences come first")

    def test_unsure_reading_is_never_a_match_or_a_difference(self):
        docs = passport(dob="1995-04-12") + [doc("beneficiary", "birth_certificate.date_of_birth", "1995-12-04", "b1", confidence=0.3)]
        c = by_id(cross_match("F2A_CONSULAR", RECORD, {}, docs))["beneficiary_dob"]
        self.assertEqual(c["result"], NOT_ENOUGH)
        self.assertIn("not sure", c["message"])

    def test_one_source_is_not_enough(self):
        c = by_id(cross_match("F2A_CONSULAR", RECORD, {}, passport()))
        self.assertEqual(c["beneficiary_dob"]["result"], NOT_ENOUGH)
        self.assertEqual(c["beneficiary_passport_number"]["result"], NOT_ENOUGH)

    def test_two_passports_with_different_numbers(self):
        second = [doc("beneficiary", "passport.passport_number", "B7654321", "p2", "new-passport.jpg")]
        c = by_id(cross_match("F2A_CONSULAR", RECORD, {}, passport() + second))["beneficiary_passport_number"]
        self.assertEqual(c["result"], DIFFERS)

    def test_marriage_date_against_the_interview_answer(self):
        cert = [doc("beneficiary", "marriage_certificate.date_of_marriage", "2021-02-14", "m1")]
        unchecked = {"marriage.date": {"value": "2021-02-15", "checked": False}}
        c = by_id(cross_match("F2A_CONSULAR", RECORD, unchecked, cert))["marriage_date"]
        self.assertEqual(c["result"], DIFFERS)
        self.assertIn("Interview (not checked yet)", [r["source"] for r in c["readings"]])

    def test_marriage_certificate_lines_go_to_the_right_spouse(self):
        cert = [doc("beneficiary", "marriage_certificate.husband_name", "Jamal Ahmed", "m1"),
                doc("beneficiary", "marriage_certificate.wife_name", "Sadia Akter Islam", "m1")]
        c = by_id(cross_match("F2A_CONSULAR", RECORD, {}, cert))
        self.assertEqual(c["petitioner_name"]["result"], MATCH)
        self.assertEqual(c["beneficiary_name"]["result"], CHECK, "extra middle name on the certificate")

    def test_earlier_marriage_end_against_the_record(self):
        rec = [doc("petitioner", "divorce_or_death_record.how_ended", "death", "x1")]
        c = by_id(cross_match("F2A_CONSULAR", RECORD, {"petitioner.prior_marriage_ended_how": {"value": "divorce", "checked": True}}, rec))
        self.assertEqual(c["petitioner_prior_marriage_end"]["result"], DIFFERS)
        self.assertEqual(c["beneficiary_prior_marriage_end"]["result"], NOT_ENOUGH)

    def test_no_earlier_marriage_means_nothing_to_compare(self):
        answers = {"petitioner.had_prior_marriage": {"value": False, "checked": True},
                   "beneficiary.had_prior_marriage": {"value": "no", "checked": False}}
        c = by_id(cross_match("F2A_CONSULAR", RECORD, answers, []))
        self.assertNotIn("petitioner_prior_marriage_end", c)
        self.assertNotIn("beneficiary_prior_marriage_end", c)
        # No answer yet: the check stays, so nothing is skipped by mistake.
        self.assertIn("petitioner_prior_marriage_end", by_id(cross_match("F2A_CONSULAR", RECORD, {}, [])))

    def test_one_persons_document_is_not_used_for_the_other(self):
        gc = [doc("petitioner", "green_card.date_of_birth", "1990-01-01", "g1")]
        c = by_id(cross_match("F2A_CONSULAR", RECORD, {}, passport() + gc))
        self.assertEqual(len(c["beneficiary_dob"]["readings"]), 1)
        self.assertEqual(len(c["petitioner_dob"]["readings"]), 1)

    def test_unknown_case_type_has_no_checks(self):
        self.assertEqual(cross_match("F4_CONSULAR", RECORD, {}, passport()), [])


class LawyerLookTests(unittest.TestCase):
    """Gate 3: which details a lawyer must look at, and the fingerprint their note is tied to."""

    def test_differences_extra_parts_and_unsure_readings_need_a_look(self):
        c = by_id(cross_match("F2A_CONSULAR", RECORD, {}, passport()))
        self.assertFalse(c["beneficiary_name"]["needs_review"], "a match needs no look")
        self.assertFalse(c["beneficiary_passport_number"]["needs_review"], "one sure source needs no look")
        c = by_id(cross_match("F2A_CONSULAR", RECORD, {}, passport(surname="ISLAAM")))
        self.assertTrue(c["beneficiary_name"]["needs_review"])
        c = by_id(cross_match("F2A_CONSULAR", RECORD, {}, passport(given="SADIA AKTER")))
        self.assertEqual(c["beneficiary_name"]["result"], CHECK)
        self.assertTrue(c["beneficiary_name"]["needs_review"])
        # An unsure reading is never a match or a difference, so it could hide one: a person looks.
        c = by_id(cross_match("F2A_CONSULAR", RECORD, {}, passport(confidence=0.3)))
        self.assertEqual(c["beneficiary_name"]["result"], NOT_ENOUGH)
        self.assertTrue(c["beneficiary_name"]["needs_review"])

    def test_fingerprint_follows_the_values_not_their_order(self):
        a = by_id(cross_match("F2A_CONSULAR", RECORD, {}, passport()))["beneficiary_dob"]
        b = by_id(cross_match("F2A_CONSULAR", RECORD, {}, passport()[::-1]))["beneficiary_dob"]
        self.assertEqual(a["values_hash"], b["values_hash"])
        self.assertRegex(a["values_hash"], r"^[0-9a-f]{64}$")
        c = by_id(cross_match("F2A_CONSULAR", RECORD, {}, passport(dob="1995-04-13")))["beneficiary_dob"]
        self.assertNotEqual(a["values_hash"], c["values_hash"], "a new value needs a new look")
        d = by_id(cross_match("F2A_CONSULAR", RECORD, {}, passport(confidence=0.3)))["beneficiary_dob"]
        self.assertNotEqual(a["values_hash"], d["values_hash"], "sure or not is part of what was looked at")


if __name__ == "__main__":
    unittest.main()
