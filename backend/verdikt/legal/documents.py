"""The document rulebook: which documents a case needs, and the law that asks for each.

One list per case type (DOCUMENTS). To add a category (F1, F2B, F3, F4...),
add its list here; nothing else changes.

Each document
  - says who gives it (`role`), its name, and plain instructions for the client;
  - says in one plain line why it is needed (`why`);
  - points to the exact words in the source library that ask for it (`source`),
    or has no source when it comes from the firm's standard list and the law
    text we hold does not name it (shown as such, never dressed up as law);
  - decides in code, never by AI, whether this case needs it (`when`):
        "needed"         the case needs it
        "if_applicable"  it may be needed: an answer is missing, or the lawyer decides
        "no"             this case does not need it (not shown)

Names must stay the same as the names the document check knows
(verdikt/doccheck/spec.py), so uploads are checked against the right rules.
"""
from dataclasses import dataclass
from typing import Callable

from . import library
from .rulebook import Source, _squash, _v

TRANSLATION = "If it is not in English, also upload a full certified English translation."
NEEDED, IF_APPLICABLE, NO = "needed", "if_applicable", "no"


@dataclass(frozen=True)
class Doc:
    id: str
    role: str                       # petitioner | beneficiary
    name: str
    instructions: str               # for the client
    why: str                        # for the lawyer, one plain line
    source: Source | None           # exact words in the library; None = firm's standard list
    when: Callable[[dict], str] = lambda f: NEEDED


def _always(f):
    return NEEDED


def _sometimes(f):
    return IF_APPLICABLE


def _prior_marriage(who):
    def when(f):
        had = _v(f, f"{who}.had_prior_marriage")
        return NO if had == "no" else NEEDED if had == "yes" else IF_APPLICABLE
    return when


def _earlier_marriage_genuine(f):
    # Only when the green card came through an earlier marriage; the lawyer checks the 5-year date.
    if _v(f, "petitioner.had_prior_marriage") == "no" or _v(f, "petitioner.lpr_through_prior_marriage") == "no":
        return NO
    return IF_APPLICABLE


def _children(f):
    n = _v(f, "beneficiary.children_unmarried_under_21")
    if n is None:
        return IF_APPLICABLE
    try:
        return NEEDED if int(n) > 0 else NO
    except (TypeError, ValueError):
        return IF_APPLICABLE


SPOUSE_EVIDENCE = "8 CFR 204.2(a)(2)"

F2A_CONSULAR = [
    Doc("green_card", "petitioner", "Green card (front and back)",
        "A clear photo or scan of both sides of the Permanent Resident Card.",
        "Proves the petitioner has a green card.",
        Source("8 CFR 204.1(g)(1)(vii)", "The petitioner's Form I-551, Permanent Resident Card, or other proof given by "
                                          "the Service as evidence of lawful permanent residence")),
    Doc("petitioner_photo", "petitioner", "Passport-style photo",
        "A recent 2x2 inch color photo on a white background.",
        "The petition needs a recent photo of the petitioner.",
        Source(SPOUSE_EVIDENCE, "a recent ADIT-style photograph of the petitioner")),
    Doc("marriage_certificate", "beneficiary", "Marriage certificate",
        TRANSLATION,
        "Proves the marriage; it must be issued by the civil authority.",
        Source(SPOUSE_EVIDENCE, "a certificate of marriage issued by civil authorities")),
    Doc("beneficiary_photo", "beneficiary", "Passport-style photo",
        "A recent 2x2 inch color photo on a white background.",
        "The petition needs a recent photo of the spouse abroad.",
        Source(SPOUSE_EVIDENCE, "a recent ADIT-style photograph of the beneficiary")),
    Doc("petitioner_prior_marriage", "petitioner", "Proof that any earlier marriage ended",
        "Divorce decree, annulment, or death certificate. " + TRANSLATION,
        "Every earlier marriage of the petitioner must have legally ended.",
        Source(SPOUSE_EVIDENCE, "proof of the legal termination of all previous marriages of both the petitioner and the beneficiary"),
        _prior_marriage("petitioner")),
    Doc("beneficiary_prior_marriage", "beneficiary", "Proof that any earlier marriage ended",
        "Divorce decree, annulment, or death certificate. " + TRANSLATION,
        "Every earlier marriage of the spouse abroad must have legally ended.",
        Source(SPOUSE_EVIDENCE, "proof of the legal termination of all previous marriages of both the petitioner and the beneficiary"),
        _prior_marriage("beneficiary")),
    Doc("earlier_marriage_genuine", "petitioner", "Evidence the earlier marriage was genuine",
        "Only if the law firm asks: for example joint property or lease, shared bank records, "
        "or birth certificates of children from that marriage.",
        "Needed if the green card came through an earlier marriage less than 5 years before this one.",
        Source("8 CFR 204.2(a)(1)(i)(B)", "The petitioner should submit documents which cover the period of the prior marriage"),
        _earlier_marriage_genuine),
    Doc("children_birth_certificates", "beneficiary", "Birth certificate of each child under 21",
        "For each unmarried child under 21 who will come too. " + TRANSLATION,
        "Children under 21 can be included in this petition; each birth certificate shows the relationship.",
        Source("8 CFR 204.2(a)(4)", "A child accompanying or following to join a principal alien under section 203(a)(2) "
                                    "of the Act may be included in the principal alien's second preference visa petition"),
        _children),
    # From the firm's standard list: the law text we hold does not name these for the I-130 itself.
    Doc("marriage_genuine", "petitioner", "Evidence your marriage is genuine",
        "For example photos together over time, messages and call records, travel records of visits, "
        "or shared financial records. You can upload several files.",
        "Shows the marriage is real.",
        None),
    Doc("passport", "beneficiary", "Passport (photo page)",
        "A clear photo of the page with the photo and personal details. All four corners must be visible.",
        "Identity of the spouse abroad; also needed later for the visa.",
        None),
    Doc("birth_certificate", "beneficiary", "Birth certificate",
        TRANSLATION,
        "Identity of the spouse abroad; also needed later for the visa.",
        None),
    Doc("name_change", "petitioner", "Legal name change document",
        "Only if the name was legally changed: court order or similar record. " + TRANSLATION,
        "Only if the petitioner's name changed.",
        None, _sometimes),
]

# Notes that apply to every document of the case type, with their source.
NOTES = {
    "F2A_CONSULAR": [
        ("Documents not in English need a certified English translation.",
         Source("8 CFR 204.1(f)(3)", "Foreign language documents must be accompanied by an English translation "
                                     "which has been certified by a competent translator")),
    ],
}

DOCUMENTS = {"F2A_CONSULAR": F2A_CONSULAR}


def _cite(src: Source | None, lib: dict) -> dict:
    if src is None:
        return {"citation": None, "quote": None, "read_url": None}
    p = library.passage(src.citation, lib)
    if _squash(src.quote) not in _squash(p["text"]):
        raise ValueError(f"document source quote not found in {src.citation}")     # fail closed
    return {"citation": src.citation, "quote": src.quote, "read_url": p["read_url"]}


def recommend(case_type: str, facts: dict) -> list[dict]:
    """The documents this case needs, decided by code from the facts. Raises if a quote no longer matches the law."""
    lib = library.load()
    out = []
    for d in DOCUMENTS.get(case_type, []):
        need = d.when(facts)
        if need == NO:
            continue
        out.append({"id": d.id, "role": d.role, "name": d.name, "instructions": d.instructions, "why": d.why,
                    "need": need, "required": need == NEEDED, **_cite(d.source, lib)})
    return out


def notes(case_type: str) -> list[dict]:
    lib = library.load()
    return [{"text": t, **_cite(s, lib)} for t, s in NOTES.get(case_type, [])]


def validate(lib: dict | None = None) -> list[str]:
    """Problems with the document rulebook. Empty means every source exists and every quote matches word for word."""
    lib = lib or library.load()
    problems = []
    for case_type, docs in DOCUMENTS.items():
        sources = [(d.id, d.source) for d in docs] + [(t, s) for t, s in NOTES.get(case_type, [])]
        for name, s in sources:
            if s is None:
                continue
            p = library.passage(s.citation, lib, missing_ok=True)
            if p is None:
                problems.append(f"{case_type} {name}: {s.citation} is not in the library")
            elif _squash(s.quote) not in _squash(p["text"]):
                problems.append(f"{case_type} {name}: quote not found word for word in {s.citation}")
        ids = [d.id for d in docs]
        if len(ids) != len(set(ids)):
            problems.append(f"{case_type}: two documents share an id")
    return problems
