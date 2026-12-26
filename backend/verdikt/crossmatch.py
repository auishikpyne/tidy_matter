"""Agent 4: cross-match. Does the same detail say the same thing everywhere?

Code only, no AI. See docs/agents/04-cross-match.md.

Sources of a value:
  record    the case record (names the firm entered)
  answer    an interview answer (checked by the lawyer, or the client's latest, marked not checked)
  document  a detail read by the document checker; "sure" unless its confidence is low

To add a category (F1, F2B, F3, F4...), add its list to CHECKS.
"""
import hashlib
import json
import unicodedata
from dataclasses import dataclass

MATCH, CHECK, DIFFERS, NOT_ENOUGH = "matches", "check", "differs", "not_enough"
SURE = 0.75         # document readings below this ("once" or "low", see doccheck/run.py) need a person


@dataclass(frozen=True)
class From:
    kind: str       # record | answer | document
    field: str      # record: "full_name"; answer: fact field; document: "doctype.field" (+ joins parts)


@dataclass(frozen=True)
class Check:
    id: str
    role: str       # whose detail: petitioner | beneficiary
    title: str
    compare: str    # name | date | value
    sources: tuple
    only_if: str | None = None   # an interview yes/no answer; when it is "no", the check does not apply


def _name_parts(doc: str) -> From:
    """A name printed as surname and given names on a document."""
    return From("document", f"{doc}.given_names+{doc}.surname")


F2A_CONSULAR = (
    Check("petitioner_name", "petitioner", "Full name", "name",
          (From("record", "full_name"), _name_parts("green_card"), From("document", "marriage_certificate.spouse_name"))),
    Check("beneficiary_name", "beneficiary", "Full name", "name",
          (From("record", "full_name"), _name_parts("passport"), From("document", "birth_certificate.full_name"),
           From("document", "marriage_certificate.spouse_name"))),
    Check("petitioner_dob", "petitioner", "Date of birth", "date",
          (From("document", "green_card.date_of_birth"), From("document", "passport.date_of_birth"),
           From("document", "birth_certificate.date_of_birth"))),
    Check("beneficiary_dob", "beneficiary", "Date of birth", "date",
          (From("document", "passport.date_of_birth"), From("document", "birth_certificate.date_of_birth"))),
    Check("beneficiary_passport_number", "beneficiary", "Passport number", "value",
          (From("document", "passport.passport_number"),)),
    Check("marriage_date", "beneficiary", "Date of marriage", "date",
          (From("answer", "marriage.date"), From("document", "marriage_certificate.date_of_marriage"))),
    Check("petitioner_prior_marriage_end", "petitioner", "How the earlier marriage ended", "value",
          (From("answer", "petitioner.prior_marriage_ended_how"), From("document", "divorce_or_death_record.how_ended")),
          only_if="petitioner.had_prior_marriage"),
    Check("beneficiary_prior_marriage_end", "beneficiary", "How the earlier marriage ended", "value",
          (From("answer", "beneficiary.prior_marriage_ended_how"), From("document", "divorce_or_death_record.how_ended")),
          only_if="beneficiary.had_prior_marriage"),
)

CHECKS = {"F2A_CONSULAR": F2A_CONSULAR}

ROLE_WORD = {"petitioner": "the petitioner", "beneficiary": "the beneficiary"}


# ---------- comparing ----------

def name_tokens(name: str) -> frozenset:
    """The words of a name in any alphabet, any order, any case: 'ISLAM, Sadia' and 'Sadia Islam' are the same name."""
    s = unicodedata.normalize("NFC", str(name)).casefold()
    # Letters and the marks that belong to them (Bangla vowel signs, accents) stay; everything else separates words.
    return frozenset("".join(c if unicodedata.category(c)[0] in "LM" else " " for c in s).split())


def _plain(tokens: frozenset) -> frozenset:
    """The same words without accent marks: 'josé' becomes 'jose'."""
    return frozenset("".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn") for t in tokens)


def _latin(tokens: frozenset) -> bool:
    return all("a" <= c <= "z" for t in _plain(tokens) for c in t)


def compare_names(a: str, b: str) -> str:
    return compare_names_why(a, b)[0]


def compare_names_why(a: str, b: str) -> tuple[str, str | None]:
    """(result, why a person must compare them). Tidy Matter never guesses how a name is spelled in another alphabet."""
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return NOT_ENOUGH, None
    if ta == tb:
        return MATCH, None
    if not (_latin(ta) and _latin(tb)):
        return CHECK, "alphabet"
    if _plain(ta) == _plain(tb):
        return CHECK, "accents"
    if _plain(ta) < _plain(tb) or _plain(tb) < _plain(ta):
        return CHECK, "extra"       # one has extra name parts, for example a middle name
    return DIFFERS, None


def _same(compare: str, a, b) -> str:
    if compare == "name":
        return compare_names(a, b)
    return MATCH if str(a).strip().lower() == str(b).strip().lower() else DIFFERS


def judge(compare: str, readings: list[dict]) -> str:
    """The worst result over every pair of sure readings."""
    sure = [r for r in readings if r["sure"]]
    if len(sure) < 2:
        return NOT_ENOUGH
    order = (MATCH, CHECK, DIFFERS)
    worst = MATCH
    for i, a in enumerate(sure):
        for b in sure[i + 1:]:
            r = _same(compare, a["value"], b["value"])
            if r == NOT_ENOUGH:
                continue
            worst = max(worst, r, key=order.index)
    return worst


# Why two names need a person, the most important first: (short words for the checklist, sentence for the table).
WHY = {
    "alphabet": ("a name is written in another alphabet", "One name has letters Tidy Matter cannot compare. Compare the names by hand"),
    "extra": ("one name has an extra part", "The names agree, but one has more name parts. Decide if this is fine"),
    "accents": ("the names differ in accent marks", "The names differ only in accent marks. Decide which spelling is right"),
}


def check_reason(compare: str, readings: list[dict]) -> str | None:
    if compare != "name":
        return None
    sure = [r["value"] for r in readings if r["sure"]]
    found = {compare_names_why(a, b)[1] for i, a in enumerate(sure) for b in sure[i + 1:]}
    return next((w for w in WHY if w in found), None)


def _message(check: Check, result: str, readings: list[dict]) -> str:
    who = ROLE_WORD[check.role]
    sure = [r for r in readings if r["sure"]]
    if result == NOT_ENOUGH:
        unsure = len(readings) - len(sure)
        base = "Only one source so far." if len(sure) == 1 else "No source yet."
        return base + (f" {unsure} reading{'s' if unsure != 1 else ''} not sure: check by hand." if unsure else "")
    if result == MATCH:
        return f"The same in all {len(sure)} sources."
    if result == CHECK:
        return f"{WHY[check_reason(check.compare, readings)][1]} for {who}."
    return f"These do not match for {who}. Decide which is right before filing."


# ---------- gathering the values ----------

# Short names for the table; the file name is given separately.
DOC_LABEL = {"passport": "Passport", "green_card": "Green card", "birth_certificate": "Birth certificate",
             "marriage_certificate": "Marriage certificate", "divorce_or_death_record": "Divorce or death record"}


def readings_for(src: From, role: str, record: dict, answers: dict, documents: list[dict], other_name: str | None) -> list[dict]:
    """Every value one source gives for one person.

    `documents`: rows {role, field (doctype.field), value, confidence, document_id, filename}.
    `other_name`: the other spouse's name, used to pick their line on the marriage certificate.
    """
    if src.kind == "record":
        v = record.get(role, {}).get(src.field)
        return [] if not v else [{"value": v, "source": "Case record", "file": None, "sure": True}]
    if src.kind == "answer":
        a = answers.get(src.field)
        if not a or a["value"] in (None, "", "unknown", "not_ended"):
            return []
        return [{"value": a["value"], "sure": True, "file": None,
                 "source": "Interview" + ("" if a["checked"] else " (not checked yet)")}]

    doc_type = src.field.split(".")[0]
    rows = [d for d in documents if d["field"].split(".")[0] == doc_type
            and (d["role"] == role or doc_type == "marriage_certificate")]
    by_doc: dict = {}
    for d in rows:
        by_doc.setdefault(d["document_id"], {"filename": d["filename"], "fields": {}})["fields"][d["field"]] = d
    out = []
    for doc in by_doc.values():
        f = doc["fields"]
        if src.field == "marriage_certificate.spouse_name":
            names = [f[k] for k in ("marriage_certificate.husband_name", "marriage_certificate.wife_name") if k in f]
            if not names:
                continue
            mine = _spouse_line(names, record.get(role, {}).get("full_name"), other_name)
            parts = [mine]
        else:
            parts = [f.get(p) for p in src.field.split("+")]
            if any(p is None for p in parts):
                continue
        out.append({"value": " ".join(str(p["value"]) for p in parts),
                    "source": DOC_LABEL.get(doc_type, doc_type), "file": doc["filename"],
                    "sure": all(p["confidence"] is None or p["confidence"] >= SURE for p in parts)})
    return out


def _spouse_line(lines: list[dict], my_name: str | None, other_name: str | None) -> dict:
    """On a marriage certificate, the line that belongs to this spouse: the one closer to their name,
    or else the one that is not the other spouse."""
    def score(line, name):
        if not name:
            return 0
        r = compare_names(line["value"], name)
        return {MATCH: 3, CHECK: 2}.get(r, 0)
    if len(lines) == 1:
        return lines[0]
    return max(lines, key=lambda l: (score(l, my_name) - score(l, other_name)))


def values_hash(readings: list[dict]) -> str:
    """Fingerprint of the values shown for one detail. A lawyer's note counts only for these exact values."""
    key = sorted((r["source"], r["file"] or "", str(r["value"]), bool(r["sure"])) for r in readings)
    return hashlib.sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()


def needs_review(result: str, readings: list[dict]) -> bool:
    """A lawyer must look: the values differ, one name has extra parts, or a reading was not sure
    (an unsure reading is never used to say "matches", so it could hide a difference)."""
    return result in (DIFFERS, CHECK) or any(not r["sure"] for r in readings)


def _yes_or_unknown(answer: dict | None) -> bool:
    """False only for a clear "no" answer. A missing answer keeps the check, so nothing is skipped by mistake."""
    return not (answer and str(answer["value"]).strip().lower() in ("false", "no"))


def cross_match(case_type: str, record: dict, answers: dict, documents: list[dict]) -> list[dict]:
    """All checks for a case, differences first. Pure function: same input, same output."""
    out = []
    for c in CHECKS.get(case_type, ()):
        if c.only_if and not _yes_or_unknown(answers.get(c.only_if)):
            continue        # for example: nobody was married before, so there is no earlier marriage to compare
        other = "beneficiary" if c.role == "petitioner" else "petitioner"
        readings = [r for s in c.sources
                    for r in readings_for(s, c.role, record, answers, documents, record.get(other, {}).get("full_name"))]
        result = judge(c.compare, readings)
        why = check_reason(c.compare, readings) if result == CHECK else None
        out.append({"id": c.id, "role": c.role, "title": c.title, "compare": c.compare, "result": result,
                    "why": WHY[why][0] if why else None,
                    "message": _message(c, result, readings), "readings": readings,
                    "values_hash": values_hash(readings), "needs_review": needs_review(result, readings)})
    rank = {DIFFERS: 0, CHECK: 1, NOT_ENOUGH: 2, MATCH: 3}
    return sorted(out, key=lambda x: rank[x["result"]])


def for_case(conn, case_id: str) -> dict:
    """Gather the case's values from the database and cross-match them."""
    from verdikt.strategy.engine import case_facts        # checked answers first, else the latest, marked
    case = conn.execute("select case_type from verdikt.cases where id = %s", (case_id,)).fetchone()
    record = {p["role"]: {"full_name": p["full_name"]} for p in conn.execute(
        "select role::text as role, full_name from verdikt.case_people where case_id = %s", (case_id,)).fetchall()}
    _, used, _ = case_facts(conn, case_id)
    answers = {u["field"]: {"value": u["value"], "checked": u["checked"]} for u in used}
    documents = [{"role": r["field"].split(".")[0], "field": r["field"].split(".", 1)[1], "value": r["value"],
                  "confidence": float(r["confidence"]) if r["confidence"] is not None else None,
                  "document_id": str(r["document_id"]), "filename": r["filename"]}
                 for r in conn.execute(
                     "select f.field, f.value, f.confidence, d.id as document_id, d.original_filename as filename "
                     "from verdikt.facts f join verdikt.documents d on d.id = f.source_document_id "
                     "where f.case_id = %s and f.source_type = 'document' and f.status in ('proposed', 'verified') "
                     "and d.review_status <> 'rejected' order by d.uploaded_at, f.field", (case_id,)).fetchall()]
    checks = cross_match(case["case_type"], record, answers, documents)
    # The lawyer's latest note on each detail, if it was written for the values shown now.
    latest: dict = {}
    for r in conn.execute(
            "select distinct on (r.check_id) r.id, r.check_id, r.values_hash, r.note, r.reviewed_at, "
            "coalesce(m.full_name, 'a colleague') as reviewed_by "
            "from verdikt.crossmatch_reviews r left join verdikt.firm_members m "
            "on m.user_id = r.reviewed_by and m.firm_id = r.firm_id "
            "where r.case_id = %s order by r.check_id, r.reviewed_at desc", (case_id,)).fetchall():
        latest[r["check_id"]] = r
    for c in checks:
        r = latest.get(c["id"])
        c["review"] = ({"id": str(r["id"]), "note": r["note"], "by": r["reviewed_by"], "at": r["reviewed_at"]}
                       if r and r["values_hash"] == c["values_hash"] else None)
    counts = {k: sum(1 for c in checks if c["result"] == k) for k in (DIFFERS, CHECK, MATCH, NOT_ENOUGH)}
    counts["to_look_at"] = sum(1 for c in checks if c["needs_review"] and not c["review"])
    return {"checks": checks, "counts": counts}
