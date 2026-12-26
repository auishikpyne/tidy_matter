"""Agent 2 rules, path, sentence checks and source library. No database or AI needed.
    ~/miniconda3/envs/agent/bin/python tests/test_strategy_rules.py -v
"""
import dataclasses
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from verdikt.intake.questions import QUESTIONS  # noqa: E402
from verdikt.legal import documents, library, rulebook  # noqa: E402
from verdikt.strategy import engine, run, summary  # noqa: E402

CLEAN = {
    "petitioner.immigration_status": "permanent_resident",
    "marriage.date": "2023-03-12", "marriage.country": "Bangladesh",
    "marriage.legally_registered": "yes", "marriage.certificate_available": "yes",
    "petitioner.had_prior_marriage": "no", "beneficiary.had_prior_marriage": "no",
    "beneficiary.us_immigration_issues": "no",
    "petitioner.criminal_history": "no", "beneficiary.criminal_history": "no",
    "beneficiary.children_unmarried_under_21": 0,
    "beneficiary.current_country": "Bangladesh",
    "case.i130_already_filed": "no",
}


def outcomes(facts, conflicts=None):
    results = engine.evaluate(facts, conflicts)
    return {r["rule_id"]: r["outcome"] for r in results}, engine.decide_path(results), results


class LibraryTests(unittest.TestCase):
    def test_every_quote_matches_and_every_fact_is_asked(self):
        known = {f.name for q in QUESTIONS for f in q.fields}
        self.assertEqual(rulebook.validate(known_fields=known), [])

    def test_passages_have_official_source_and_fingerprint(self):
        lib = library.load()
        ids = {s["id"] for s in lib["sources"]}
        for p in lib["passages"]:
            self.assertIn(p["source"], ids, p["citation"])
            self.assertRegex(p["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(p["read_url"].startswith("https://www."), p["citation"])
        for s in lib["sources"]:
            self.assertTrue(s["download_url"].startswith(("https://uscode.house.gov/", "https://www.ecfr.gov/")))

    def test_ina_number_comes_from_official_note(self):
        self.assertEqual(library.passage("8 U.S.C. 1154(a)(2)(A)")["ina"], "INA 204(a)(2)(A)")
        self.assertEqual(library.passage("8 U.S.C. 1153(a)(2)(A)")["ina"], "INA 203(a)(2)(A)")

    def test_changed_quote_is_caught_and_changes_fingerprint(self):
        rule = rulebook.BY_ID["marriage_certificate"]
        bad = dataclasses.replace(rule, sources=(rulebook.Source("8 CFR 204.2(a)(2)", "a certificate of marriage issued by a religious leader"),))
        original = rulebook.RULES
        try:
            rulebook.RULES = (bad,)
            self.assertEqual(len(rulebook.validate()), 1)
        finally:
            rulebook.RULES = original
        self.assertNotEqual(bad.fingerprint(), rule.fingerprint())

    def test_missing_citation_is_caught(self):
        rule = dataclasses.replace(rulebook.BY_ID["file_i130"], sources=(rulebook.Source("8 CFR 204.2(a)(9)", "x"),))
        original = rulebook.RULES
        try:
            rulebook.RULES = (rule,)
            self.assertIn("not in the library", rulebook.validate()[0])
        finally:
            rulebook.RULES = original


class RuleTests(unittest.TestCase):
    def test_clean_case_is_f2a_consular(self):
        o, path, _ = outcomes(CLEAN)
        self.assertEqual(path["code"], "f2a_consular")
        self.assertEqual(path["to_check"], [])
        self.assertEqual(o["five_year_rule"], "does_not_apply")
        self.assertEqual(o["children_included"], "does_not_apply")

    def test_citizen_is_not_f2a(self):
        o, path, _ = outcomes({**CLEAN, "petitioner.immigration_status": "us_citizen"})
        self.assertEqual(o["petitioner_has_green_card"], "not_met")
        self.assertEqual(path["code"], "not_eligible")

    def test_earlier_marriage_not_ended_blocks(self):
        _, path, _ = outcomes({**CLEAN, "beneficiary.had_prior_marriage": "yes", "beneficiary.prior_marriage_ended_how": "not_ended"})
        self.assertEqual(path["code"], "not_eligible")
        self.assertEqual(path["blocked_by"], ["earlier_marriages_ended"])

    def test_earlier_marriage_ended_suggests_proof(self):
        o, path, results = outcomes({**CLEAN, "beneficiary.had_prior_marriage": "yes", "beneficiary.prior_marriage_ended_how": "divorce"})
        self.assertEqual(o["earlier_marriages_ended"], "met")
        docs = documents.recommend("F2A_CONSULAR", {**CLEAN, "beneficiary.had_prior_marriage": "yes"})
        self.assertIn(("beneficiary", "Proof that any earlier marriage ended", "needed"),
                      {(d["role"], d["name"], d["need"]) for d in docs})

    def test_document_rulebook_matches_the_law(self):
        self.assertEqual(documents.validate(), [], "every document source exists and every quote matches word for word")

    def test_documents_follow_the_answers(self):
        none = {(d["name"], d["role"]): d["need"] for d in documents.recommend("F2A_CONSULAR", {})}
        self.assertEqual(none[("Proof that any earlier marriage ended", "petitioner")], "if_applicable", "unknown answer: may apply")
        self.assertEqual(none[("Green card (front and back)", "petitioner")], "needed")
        clean = {(d["name"], d["role"]) for d in documents.recommend("F2A_CONSULAR", {
            **CLEAN, "petitioner.had_prior_marriage": "no", "beneficiary.had_prior_marriage": "no",
            "beneficiary.children_unmarried_under_21": 0})}
        self.assertNotIn(("Proof that any earlier marriage ended", "beneficiary"), clean, "never married before: not asked")
        self.assertNotIn(("Birth certificate of each child under 21", "beneficiary"), clean)
        self.assertEqual(documents.recommend("F4_CONSULAR", {}), [], "a case type without a list yet gets none")

    def test_recommendation_names_its_top_legal_basis_with_links(self):
        _, path, results = outcomes(CLEAN)
        top = path["basis"][:3]
        self.assertEqual([b["citation"] for b in top], ["8 U.S.C. 1153(a)(2)", "8 CFR 204.1(a)(1)", "8 CFR 204.2(a)(3)"])
        for b in top:
            self.assertTrue(b["read_url"].startswith("https://"))
            self.assertIn(" ".join(b["quote"].split()), " ".join(library.passage(b["citation"])["text"].split()))
        self.assertIn("8 U.S.C. 1153(a)(2)", {p["citation"] for p in engine.passages_used(results)})

    def test_legal_basis_lists_only_law_behind_rules_this_client_meets(self):
        o, path, results = outcomes({**CLEAN, "petitioner.had_prior_marriage": "no", "beneficiary.had_prior_marriage": "no"})
        self.assertEqual(o["five_year_rule"], "does_not_apply")
        cited = {b["citation"] for b in path["basis"]}
        five = next(r for r in results if r["rule_id"] == "five_year_rule")
        self.assertFalse(cited & {s["citation"] for s in five["sources"]} - {b[0] for b in engine.F2A_BASIS},
                         "a rule that does not apply to this client is not why we recommend")
        quotes = [" ".join(b["quote"].split()) for b in path["basis"]]
        self.assertEqual(len(quotes), len(set(quotes)), "the same words are shown once")

    def test_missing_key_answer_is_a_possible_path_not_a_recommendation(self):
        for facts in ({k: v for k, v in CLEAN.items() if k != "petitioner.immigration_status"},
                      {**CLEAN, "petitioner.immigration_status": "unknown"}):
            o, path, results = outcomes(facts)
            self.assertEqual(o["petitioner_has_green_card"], "unknown")
            self.assertEqual(path["code"], "need_more_info")
            self.assertTrue(path["label"].startswith("Possible path: F2A"))
            self.assertEqual(path["needed_labels"], ["Petitioner's status"])
            self.assertIn("petitioner_has_green_card", path["unknown"])
            self.assertIn("Still open: The petitioner has a green card", path["why"])
            self.assertIn("petitioner.immigration_status", path["missing"])
            self.assertTrue(path["citations"])                      # the recommendation cites its legal basis

    def test_green_card_through_earlier_marriage_needs_lawyer(self):
        o, path, _ = outcomes({**CLEAN, "petitioner.had_prior_marriage": "yes", "petitioner.prior_marriage_ended_how": "divorce",
                               "petitioner.lpr_through_prior_marriage": "yes"})
        self.assertEqual(o["five_year_rule"], "review")
        self.assertEqual(path["code"], "f2a_consular")
        self.assertIn("five_year_rule", path["to_check"])

    def test_history_flags_for_lawyer(self):
        o, path, _ = outcomes({**CLEAN, "beneficiary.us_immigration_issues": "yes", "petitioner.criminal_history": "yes"})
        self.assertEqual(o["beneficiary_history"], "review")
        self.assertEqual(o["petitioner_offense_against_minor"], "review")
        self.assertEqual(set(path["to_check"]), {"beneficiary_history", "petitioner_offense_against_minor"})

    def test_children_included_and_documents_suggested(self):
        o, _, results = outcomes({**CLEAN, "beneficiary.children_unmarried_under_21": 2})
        self.assertEqual(o["children_included"], "met")
        r = next(x for x in results if x["rule_id"] == "children_included")
        self.assertIn("2 unmarried children", r["reason"])
        docs = {d["name"]: d for d in documents.recommend("F2A_CONSULAR", {**CLEAN, "beneficiary.children_unmarried_under_21": 2})}
        self.assertEqual(docs["Birth certificate of each child under 21"]["need"], "needed")

    def test_spouse_in_us_needs_lawyer(self):
        o, _, _ = outcomes({**CLEAN, "beneficiary.current_country": "United States"})
        self.assertEqual(o["consular_processing"], "review")

    def test_answers_that_disagree_are_not_used(self):
        facts = {k: v for k, v in CLEAN.items() if k != "marriage.legally_registered"}
        o, path, results = outcomes(facts, conflicts=["marriage.legally_registered"])
        self.assertEqual(o["marriage_certificate"], "unknown")
        r = next(x for x in results if x["rule_id"] == "marriage_certificate")
        self.assertEqual(r["disagree"], ["marriage.legally_registered"])
        self.assertEqual(path["code"], "need_more_info")
        self.assertIn("marriage_certificate", path["unknown"])
        self.assertIn("Marriage registered", path["needed_labels"])

    def test_facts_hash_changes_with_facts(self):
        a = [{"id": "1", "field": "x", "value": "yes"}]
        b = [{"id": "1", "field": "x", "value": "no"}]
        self.assertNotEqual(engine.facts_hash(a), engine.facts_hash(b))
        self.assertEqual(engine.facts_hash(a), engine.facts_hash(list(a)))


class SummaryTests(unittest.TestCase):
    """C10: no AI writes about the result, so no sentence can turn it around."""

    def lines(self, **change):
        _, path, results = outcomes({**CLEAN, **change})
        return summary.write_summary(path, results), path, results

    def test_every_rule_is_named_once_under_its_own_outcome(self):
        s, path, results = self.lines(**{"beneficiary.children_unmarried_under_21": 2, "marriage.legally_registered": "no"})
        self.assertNotIn("Every key rule is met", path["why"])
        self.assertEqual(sorted(i for k in s["kept"] for i in k["rules"]), sorted(r["rule_id"] for r in results))
        start = {"review": "You must decide: ", "met": "Met on the answers so far: ", "does_not_apply": "Does not apply",
                 "unknown": "Not known yet", "not_met": "Not met: "}
        for k in s["kept"]:
            for i in k["rules"]:
                r = next(x for x in results if x["rule_id"] == i)
                self.assertTrue(k["text"].startswith(start[r["outcome"]]))
                self.assertIn(r["title"], k["text"])

    def test_no_summary_when_there_is_no_f2a_path(self):
        s, _, _ = self.lines(**{"petitioner.immigration_status": "us_citizen"})
        self.assertEqual(s["kept"], [])
        self.assertIn("no F2A path", s["skipped"])

    def test_no_ai_can_be_asked(self):
        self.assertFalse(hasattr(summary, "ask"))


class RulesChangedTests(unittest.TestCase):
    """C22: a confirmed strategy says when the rules it was built on are no longer today's rules."""

    def setUp(self):
        _, self.path, results = outcomes(CLEAN)
        self.used = {r["rule_id"]: r["fingerprint"] for r in results}

    def test_same_rules_are_not_a_change(self):
        self.assertFalse(run.rules_changed(self.used, self.path))

    def test_edited_added_or_removed_rule_is_a_change(self):
        first = rulebook.RULES[0]
        edited = dataclasses.replace(first, plain=first.plain + " (edited)")
        for rules in ((edited, *rulebook.RULES[1:]), rulebook.RULES[1:], (*rulebook.RULES, dataclasses.replace(first, id="new"))):
            with mock.patch.object(rulebook, "RULES", rules):
                self.assertTrue(run.rules_changed(self.used, self.path))

    def test_old_recommendation_with_a_missing_key_answer_no_longer_counts(self):
        self.assertTrue(run.rules_changed(self.used, {"code": "f2a_consular", "unknown": ["petitioner_has_green_card"]}))


if __name__ == "__main__":
    unittest.main()
