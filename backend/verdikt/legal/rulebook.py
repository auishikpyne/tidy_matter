"""The rulebook: plain rules for an F2A case (spouse of a green card holder), I-130 stage.

Each rule
  - says in plain words what it checks (`title`, `plain`);
  - uses only facts a lawyer has marked Correct (`facts`);
  - points to exact passages in the source library (`sources`: citation + exact quote);
  - decides in code, never by AI (`check`).

Outcomes:
  met             the facts meet the rule
  not_met         the facts do not meet the rule
  does_not_apply  the rule is not relevant to this case
  review          the lawyer must decide (the law needs judgment here)
  unknown         not enough information: says what is missing

A person (you or an attorney) must review every rule before a strategy can be
confirmed. A review is tied to the rule's fingerprint (`fingerprint()`): its
wording, its quotes, the exact text of its passages and its code. If any of
these change, the rule must be reviewed again.
"""
import hashlib
import inspect
import json
import re
from dataclasses import dataclass, field
from typing import Callable

from . import library

OUTCOMES = ("met", "not_met", "does_not_apply", "review", "unknown")
OUTCOME_LABEL = {"met": "Met", "not_met": "Not met", "does_not_apply": "Does not apply",
                 "review": "Lawyer must decide", "unknown": "Not enough information"}


@dataclass(frozen=True)
class Source:
    citation: str
    quote: str          # must appear word for word in that passage


@dataclass
class Result:
    outcome: str
    reason: str                      # plain sentence, built by code from the facts
    missing: list = field(default_factory=list)   # fact fields still needed


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    plain: str                       # what the rule says, in plain words; the reviewer checks it against the sources
    facts: tuple
    sources: tuple
    check: Callable[[dict], Result]
    key: bool = True                 # must be met for the recommended path

    def fingerprint(self, lib: dict | None = None) -> str:
        lib = lib or library.load()
        body = {
            "id": self.id, "title": self.title, "plain": self.plain, "facts": list(self.facts), "key": self.key,
            "sources": [{"citation": s.citation, "quote": s.quote,
                         "passage_sha256": library.passage(s.citation, lib)["sha256"]} for s in self.sources],
            "code": inspect.getsource(self.check),
        }
        return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def _v(facts: dict, name: str):
    """A verified fact's value; None if it is missing or the client did not know."""
    v = facts.get(name)
    return None if v in (None, "", "unknown") else v


# ---------- the rules ----------

def check_petitioner_status(f):
    s = _v(f, "petitioner.immigration_status")
    if s is None:
        return Result("unknown", "We do not know the petitioner's status yet.", ["petitioner.immigration_status"])
    if s == "permanent_resident":
        return Result("met", "The petitioner has a green card.")
    if s == "us_citizen":
        return Result("not_met", "The petitioner is a U.S. citizen. This is not an F2A case: "
                                 "the spouse of a citizen is filed in a different category.")
    return Result("not_met", "The petitioner has neither a green card nor citizenship, "
                             "so they cannot file this petition.")


def check_marriage(f):
    reg, cert = _v(f, "marriage.legally_registered"), _v(f, "marriage.certificate_available")
    missing = [n for n, v in (("marriage.legally_registered", reg), ("marriage.date", _v(f, "marriage.date"))) if v is None]
    if missing:
        return Result("unknown", "We do not have the marriage date or whether it is registered.", missing)
    if reg == "no":
        return Result("review", "The client says the marriage is not registered with the civil authority. "
                                "The petition needs a marriage certificate issued by civil authorities.")
    if cert == "no":
        return Result("review", "The marriage is registered, but the client does not have the certificate now.")
    if cert is None:
        return Result("unknown", "The marriage is registered; we do not know if they have the certificate.",
                      ["marriage.certificate_available"])
    return Result("met", "The marriage is registered and the client has the certificate.")


def check_prior_marriages(f):
    out, missing = [], []
    for who, label in (("petitioner", "The petitioner"), ("beneficiary", "The spouse abroad")):
        had = _v(f, f"{who}.had_prior_marriage")
        if had is None:
            missing.append(f"{who}.had_prior_marriage")
        elif had == "yes":
            how = _v(f, f"{who}.prior_marriage_ended_how")
            if how is None:
                missing.append(f"{who}.prior_marriage_ended_how")
            elif how == "not_ended":
                return Result("not_met", f"{label} says an earlier marriage has not legally ended.")
            else:
                out.append(f"{label} was married before; it ended by {how}.")
    if missing:
        return Result("unknown", "We do not know about every earlier marriage yet.", missing)
    if not out:
        return Result("does_not_apply", "Neither spouse was married before.")
    return Result("met", " ".join(out) + " Proof that it ended is needed.")


def check_five_year_rule(f):
    if _v(f, "petitioner.had_prior_marriage") == "no":
        return Result("does_not_apply", "The petitioner was not married before.")
    if _v(f, "petitioner.immigration_status") not in (None, "permanent_resident"):
        return Result("does_not_apply", "The petitioner does not have a green card.")
    through = _v(f, "petitioner.lpr_through_prior_marriage")
    if through is None:
        return Result("unknown", "We do not know if the petitioner got the green card through the earlier marriage.",
                      ["petitioner.lpr_through_prior_marriage"])
    if through == "no":
        return Result("does_not_apply", "The petitioner did not get the green card through an earlier marriage.")
    return Result("review", "The petitioner got the green card through an earlier marriage. Check the date on the "
                            "green card: if this marriage is within 5 years of it, the petition needs clear and "
                            "convincing evidence that the earlier marriage was genuine (or proof it ended by death).")


def check_petitioner_record(f):
    c = _v(f, "petitioner.criminal_history")
    if c is None:
        return Result("unknown", "We do not know about the petitioner's criminal history.", ["petitioner.criminal_history"])
    if c == "no":
        return Result("met", "The petitioner reports no arrest, charge or conviction.")
    return Result("review", "The petitioner reports an arrest, charge or conviction. Check whether it is a "
                            "\"specified offense against a minor\"; if so, the petitioner may not be able to file.")


def check_beneficiary_record(f):
    imm, crim = _v(f, "beneficiary.us_immigration_issues"), _v(f, "beneficiary.criminal_history")
    missing = [n for n, v in (("beneficiary.us_immigration_issues", imm), ("beneficiary.criminal_history", crim)) if v is None]
    if "yes" in (imm, crim):
        what = " and ".join(w for w, v in (("a past U.S. immigration problem", imm), ("a criminal history", crim)) if v == "yes")
        return Result("review", f"The spouse abroad reports {what}. This can stop the visa later. "
                                "Check the details before filing.", missing)
    if missing:
        return Result("unknown", "We do not know all of the spouse abroad's history yet.", missing)
    return Result("met", "The spouse abroad reports no U.S. immigration problem and no criminal history.")


def check_children(f):
    n = _v(f, "beneficiary.children_unmarried_under_21")
    if n is None:
        return Result("unknown", "We do not know if the spouse abroad has unmarried children under 21.",
                      ["beneficiary.children_unmarried_under_21"])
    try:
        n = int(n)
    except (TypeError, ValueError):
        return Result("unknown", "The number of children is not clear.", ["beneficiary.children_unmarried_under_21"])
    if n == 0:
        return Result("does_not_apply", "The spouse abroad has no unmarried children under 21.")
    word = "child" if n == 1 else "children"
    return Result("met", f"The spouse abroad has {n} unmarried {word} under 21, who can be included in this "
                         "petition. Watch each child's age: a child who turns 21 before the visa is issued needs "
                         "a separate petition.")


def check_location(f):
    c = _v(f, "beneficiary.current_country")
    if c is None:
        return Result("unknown", "We do not know where the spouse abroad lives now.", ["beneficiary.current_country"])
    if str(c).strip().lower() in ("united states", "usa", "us", "u.s.", "united states of america"):
        return Result("review", "The spouse is in the United States now. Consular processing may not be the right "
                                "path; check adjustment of status and any marriage-during-proceedings issue.")
    return Result("met", f"The spouse lives in {c}, so the approved petition goes to the U.S. Department of State "
                         "(consular processing).")


def check_not_filed(f):
    filed = _v(f, "case.i130_already_filed")
    if filed is None:
        return Result("unknown", "We do not know if Form I-130 was already filed.", ["case.i130_already_filed"])
    if filed == "yes":
        return Result("review", "Form I-130 was already filed. Check the receipt before filing anything new.")
    return Result("met", "Form I-130 has not been filed yet.")


RULES: tuple[Rule, ...] = (
    Rule("petitioner_has_green_card", "The petitioner has a green card",
         "Only a green card holder can file an F2A petition for a spouse.",
         ("petitioner.immigration_status",),
         (Source("8 U.S.C. 1154(a)(1)(B)(i)(I)", "any alien lawfully admitted for permanent residence claiming that an "
                 "alien is entitled to a classification by reason of the relationship described in section 1153(a)(2) "
                 "of this title may file a petition"),
          Source("8 U.S.C. 1153(a)(2)(A)", "who are the spouses or children of an alien lawfully admitted for permanent residence"),
          Source("8 CFR 204.2(a)(1)", "A United States citizen or alien admitted for lawful permanent residence may file "
                 "a petition on behalf of a spouse.")),
         check_petitioner_status),
    Rule("marriage_certificate", "The marriage is legally registered",
         "The petition needs a marriage certificate issued by the civil authority.",
         ("marriage.date", "marriage.legally_registered", "marriage.certificate_available"),
         (Source("8 CFR 204.2(a)(2)", "a certificate of marriage issued by civil authorities"),),
         check_marriage),
    Rule("earlier_marriages_ended", "Every earlier marriage has legally ended",
         "If either spouse was married before, that marriage must have legally ended, with proof.",
         ("petitioner.had_prior_marriage", "beneficiary.had_prior_marriage",
          "petitioner.prior_marriage_ended_how", "beneficiary.prior_marriage_ended_how"),
         (Source("8 CFR 204.2(a)(2)", "proof of the legal termination of all previous marriages of both the petitioner "
                 "and the beneficiary"),),
         check_prior_marriages),
    Rule("five_year_rule", "The 5-year rule for a green card from an earlier marriage",
         "If the petitioner got the green card through an earlier marriage and married again within 5 years, the "
         "petition is approved only with clear and convincing evidence that the earlier marriage was genuine, or if "
         "it ended by death.",
         ("petitioner.had_prior_marriage", "petitioner.immigration_status", "petitioner.lpr_through_prior_marriage"),
         (Source("8 U.S.C. 1154(a)(2)(A)", "The Attorney General may not approve a spousal second preference petition "
                 "for the classification of the spouse of an alien if the alien, by virtue of a prior marriage, has "
                 "been accorded the status of an alien lawfully admitted for permanent residence"),
          Source("8 U.S.C. 1154(a)(2)(A)(i)", "a period of 5 years has elapsed after the date the alien acquired the "
                 "status of an alien lawfully admitted for permanent residence"),
          Source("8 CFR 204.2(a)(1)(i)(A)", "may not be approved if the marriage occurred within five years of the "
                 "petitioner being accorded the status of lawful permanent resident based upon a prior marriage"),
          Source("8 CFR 204.2(a)(1)(i)(A)(2)", "The marriage through which the petitioner obtained permanent residence "
                 "was terminated through death.")),
         check_five_year_rule),
    Rule("petitioner_offense_against_minor", "The petitioner's criminal record",
         "A green card holder convicted of a specified offense against a minor cannot file, unless the Secretary of "
         "Homeland Security decides they pose no risk.",
         ("petitioner.criminal_history",),
         (Source("8 U.S.C. 1154(a)(1)(B)(i)(I) (second)", "Subclause (I) shall not apply in the case of an alien "
                 "lawfully admitted for permanent residence who has been convicted of a specified offense against a minor"),),
         check_petitioner_record),
    Rule("beneficiary_history", "The spouse abroad's immigration and criminal history",
         "Some past problems can stop the visa later: certain crimes, lying to get a visa, a past removal, or "
         "staying in the U.S. unlawfully for more than 180 days.",
         ("beneficiary.us_immigration_issues", "beneficiary.criminal_history"),
         (Source("8 U.S.C. 1182(a)(2)(A)(i)", "any alien convicted of, or who admits having committed, or who admits "
                 "committing acts which constitute the essential elements of"),
          Source("8 U.S.C. 1182(a)(6)(C)(i)", "Any alien who, by fraud or willfully misrepresenting a material fact, "
                 "seeks to procure (or has sought to procure or has procured) a visa"),
          Source("8 U.S.C. 1182(a)(9)(A)(ii)", "has been ordered removed under section 1229a of this title or any other "
                 "provision of law"),
          Source("8 U.S.C. 1182(a)(9)(B)(i)", "was unlawfully present in the United States for a period of more than 180 days")),
         check_beneficiary_record, key=False),
    Rule("children_included", "Children who can be included",
         "The spouse's unmarried children under 21 can be included in the same petition and get the same priority "
         "date. A child who turns 21 before the visa is issued needs a separate petition.",
         ("beneficiary.children_unmarried_under_21",),
         (Source("8 U.S.C. 1101(b)(1)", "The term “child” means an unmarried person under twenty-one years of age"),
          Source("8 U.S.C. 1153(d)", "be entitled to the same status, and the same order of consideration provided in "
                 "the respective subsection, if accompanying or following to join, the spouse or parent"),
          Source("8 CFR 204.2(a)(4)", "A child accompanying or following to join a principal alien under section "
                 "203(a)(2) of the Act may be included in the principal alien's second preference visa petition."),
          Source("8 CFR 204.2(a)(4)", "if the child reaches the age of twenty-one prior to the issuance of a visa to "
                 "the principal alien parent, a separate petition will be required")),
         check_children, key=False),
    Rule("consular_processing", "The spouse lives outside the U.S. (consular processing)",
         "When the spouse is abroad, the approved petition goes to the Department of State for a visa interview.",
         ("beneficiary.current_country",),
         (Source("8 CFR 204.2(a)(3)", "The approved petition will be forwarded to the Department of State's Processing Center."),
          Source("8 CFR 204.2(a)(3)", "If the beneficiary is in the United States and is eligible for adjustment of "
                 "status under section 245 of the Act, the approved petition will be retained by the Service.")),
         check_location),
    Rule("file_i130", "Form I-130 is the first filing",
         "The green card holder files Form I-130, Petition for Alien Relative.",
         ("case.i130_already_filed",),
         (Source("8 CFR 204.1(a)(1)", "must file a Form I-130, Petition for Alien Relative"),),
         check_not_filed),
)

BY_ID = {r.id: r for r in RULES}

# Said on every strategy: what these rules do NOT check.
NOT_CHECKED = (
    ("Whether anyone was ever found to have married to get around immigration law (marriage fraud bar).",
     ("8 U.S.C. 1154(c)", "8 CFR 204.2(a)(1)(ii)")),
    ("Whether the marriage took place while the spouse was in removal proceedings.",
     ("8 U.S.C. 1154(g)", "8 CFR 204.2(a)(1)(iii)")),
    ("Whether the marriage is genuine: the evidence is reviewed by the lawyer.", ()),
    ("The petitioner's income and the affidavit of support (Form I-864): checked later with tax papers.", ()),
    ("Visa waiting times (priority dates and the Visa Bulletin).", ()),
    ("Every other ground that can stop a visa, beyond the history questions asked.", ()),
)


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s)


def validate(lib: dict | None = None, known_fields: set | None = None) -> list[str]:
    """Problems with the rulebook. Empty means every citation exists and every quote matches word for word."""
    lib = lib or library.load()
    problems = []
    for r in RULES:
        if not r.sources:
            problems.append(f"{r.id}: no sources")
        for s in r.sources:
            p = library.passage(s.citation, lib, missing_ok=True)
            if p is None:
                problems.append(f"{r.id}: {s.citation} is not in the library")
            elif _squash(s.quote) not in _squash(p["text"]):
                problems.append(f"{r.id}: quote not found word for word in {s.citation}: {s.quote[:60]}")
        for name in r.facts:
            if known_fields is not None and name not in known_fields:
                problems.append(f"{r.id}: unknown fact {name}")
    for _, cites in NOT_CHECKED:
        for c in cites:
            if library.passage(c, lib, missing_ok=True) is None:
                problems.append(f"not-checked list: {c} is not in the library")
    return problems
