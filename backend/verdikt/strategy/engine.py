"""Agent 2, the part that decides: apply the rulebook to the client's answers, in code.

Checked answers are used first. Where an answer is not checked yet, the client's own answer is
used and marked "not checked", so the lawyer always gets a recommendation to accept or reject.

No AI here. Same facts in, same results out.
"""
import hashlib
import json

from verdikt.intake.labels import FIELD_LABELS, value_label
from verdikt.legal import library, rulebook

PATHS = {
    "f2a_consular": "Recommended: F2A. The green card holder files Form I-130; consular processing",
    "need_more_info": "Possible path: F2A, once the missing answers are in",
    "not_eligible": "Not recommended: no F2A path on these answers",
}
# The law the F2A recommendation rests on most directly, in order. The plain line says what the
# passage provides; the quote is its exact words (checked against the library on every run).
F2A_BASIS = (
    ("8 U.S.C. 1153(a)(2)", "The F2A visa category: spouses and children of a green card holder.",
     "who are the spouses or children of an alien lawfully admitted for permanent residence"),
    ("8 CFR 204.1(a)(1)", "The green card holder starts the case by filing Form I-130.",
     "must file a Form I-130, Petition for Alien Relative"),
    ("8 CFR 204.2(a)(3)", "Once approved, the petition goes to the State Department for a visa abroad (consular processing).",
     "The approved petition will be forwarded to the Department of State's Processing Center"),
)


def _norm(t: str) -> str:
    return " ".join(t.split())


def legal_basis(code: str, basis_rules: list[dict]) -> list[dict]:
    """Ordered citations behind the recommendation, each with its official link. The first ones say why."""
    lib = library.load()
    out, seen, quotes = [], set(), set()
    top = F2A_BASIS if code in ("f2a_consular", "need_more_info") else ()
    for citation, why, quote in top:
        p = library.passage(citation, lib)
        if _norm(quote) not in _norm(p["text"]):
            raise ValueError(f"legal basis quote not found in {citation}")      # fail closed
        out.append({"citation": citation, "ina": p.get("ina"), "why": why, "quote": quote, "read_url": p["read_url"],
                    "footnotes": p.get("footnotes") or []})
        seen.add(citation)
        quotes.add(_norm(quote))
    for r in basis_rules:
        for src in r["sources"]:
            c = src["citation"]
            # The same words twice (a section and its subsection) are shown once.
            if c in seen or _norm(src["quote"]) in quotes:
                continue
            seen.add(c)
            quotes.add(_norm(src["quote"]))
            p = library.passage(c, lib)
            # Without a hand-written line, the rule it supports says why it is here.
            out.append({"citation": c, "ina": p.get("ina"), "why": r["title"] + ".", "quote": src["quote"],
                        "read_url": p["read_url"], "footnotes": p.get("footnotes") or []})
    return out


# Facts the rules may use: the client's checked answers, or facts a lawyer entered.
FACT_SOURCES = ("client_answer", "attorney")


def case_facts(conn, case_id: str) -> tuple[dict, list, list]:
    """(values by field, the fact rows used, fields whose checked answers disagree).

    Per field: checked answers win. With none, the client's latest answer is used, marked not checked.
    Wrong (rejected) and replaced answers are never used.
    """
    rows = conn.execute(
        "select f.id, f.field, f.value, f.status::text as status, f.source_type::text as source_type, "
        "       f.source_quote, f.verified_at, f.created_at, m.full_name as verified_by "
        "from verdikt.facts f left join verdikt.firm_members m on m.user_id = f.verified_by and m.firm_id = f.firm_id "
        "where f.case_id = %s and f.status in ('verified', 'proposed') and f.source_type::text = any(%s) "
        "and f.field not like 'form.%%' "     # answers confirmed for a form (Agent 5) are not strategy facts
        "and f.field not like 'followup.%%' " # nor the client's addresses, jobs and parents (follow-up questions)
        "order by f.field, f.created_at, f.id",
        (case_id, list(FACT_SOURCES)),
    ).fetchall()
    by_field: dict[str, list] = {}
    for r in rows:
        by_field.setdefault(r["field"], []).append(r)
    values, conflicts, chosen = {}, [], []
    for name, rs in by_field.items():
        checked = [r for r in rs if r["status"] == "verified"]
        if checked:
            if len({json.dumps(r["value"], sort_keys=True) for r in checked}) > 1:
                conflicts.append(name)    # two checked answers disagree: use neither
                chosen += checked
                continue
            pick = checked
        else:
            pick = [rs[-1]]               # the client's latest answer, not checked yet
        values[name] = pick[0]["value"]
        chosen += pick
    used = [{"id": str(r["id"]), "field": r["field"], "label": FIELD_LABELS.get(r["field"], r["field"]),
             "value": r["value"], "display": value_label(r["value"]), "source_type": r["source_type"],
             "checked": r["status"] == "verified",
             "client_words": r["source_quote"], "verified_by": r["verified_by"],
             "verified_at": r["verified_at"].isoformat() if r["verified_at"] else None} for r in chosen]
    return values, used, conflicts


def facts_hash(used: list) -> str:
    # Checking an answer changes the hash, so a strategy built on unchecked answers is prepared again.
    key = sorted((u["id"], u["field"], json.dumps(u["value"], sort_keys=True), u.get("checked", True)) for u in used)
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()


def evaluate(values: dict, conflicts: list | None = None, unchecked: set | None = None) -> list[dict]:
    conflicts = conflicts or []
    unchecked = unchecked or set()
    lib = library.load()
    out = []
    for rule in rulebook.RULES:
        res = rule.check(values)                 # a crash here fails the whole run (fail closed)
        if res.outcome not in rulebook.OUTCOMES:
            raise ValueError(f"{rule.id}: bad outcome {res.outcome}")
        disagree = [f for f in rule.facts if f in conflicts]
        out.append({
            "rule_id": rule.id,
            "title": rule.title,
            "plain": rule.plain,
            "key": rule.key,
            "outcome": res.outcome,
            "label": rulebook.OUTCOME_LABEL[res.outcome],
            "reason": res.reason,
            "missing": res.missing,
            "missing_labels": [FIELD_LABELS.get(m, m) for m in res.missing],
            "disagree": disagree,
            "disagree_labels": [FIELD_LABELS.get(m, m) for m in disagree],
            "facts_used": [f for f in rule.facts if f in values],
            "unchecked_labels": [FIELD_LABELS.get(f, f) for f in rule.facts if f in values and f in unchecked],
            "sources": [{"citation": s.citation, "quote": s.quote} for s in rule.sources],
            "fingerprint": rule.fingerprint(lib),
        })
    return out


def decide_path(results: list[dict]) -> dict:
    """F2A is recommended only when no key rule is Not met and none is waiting for an answer. With a key answer
    missing it is shown as a possible path, which cannot be accepted. Points for the lawyer stay listed as open."""
    key = [r for r in results if r["key"]]
    blocked = [r for r in key if r["outcome"] == "not_met"]
    unknown = [r for r in key if r["outcome"] == "unknown"]
    to_check = [r for r in results if r["outcome"] == "review"]
    if blocked:
        code = "not_eligible"
        why = " ".join(r["reason"] for r in blocked)
        basis = blocked
    else:
        code = "need_more_info" if unknown else "f2a_consular"
        open_titles = [r["title"] for r in unknown + to_check]
        why = ("Every key rule is met on the answers so far." if not open_titles else
               "No key rule fails on the answers so far. Still open: " + "; ".join(open_titles) + ".")
        # Only the law behind rules this client meets. A rule that does not apply to them
        # (for example, the 5-year rule when no one was married before) is not why we recommend.
        basis = [r for r in key if r["outcome"] == "met"]
    missing = sorted({m for r in results for m in r["missing"]})
    # What stops this from being a recommendation: the answers the open key rules wait for.
    needed = sorted({x for r in unknown for x in r["missing_labels"] + r["disagree_labels"]})
    sources = legal_basis(code, basis)
    return {"code": code, "label": PATHS[code], "why": why, "citations": [b["citation"] for b in sources],
            "basis": sources,
            "blocked_by": [r["rule_id"] for r in blocked], "unknown": [r["rule_id"] for r in unknown],
            "needed_labels": needed,
            "to_check": [r["rule_id"] for r in to_check], "missing": missing}


def passages_used(results: list[dict]) -> list[dict]:
    lib = library.load()
    cites = []
    for r in results:
        cites += [s["citation"] for s in r["sources"]]
    for _, cs in rulebook.NOT_CHECKED:
        cites += list(cs)
    cites += [c for c, _, _ in F2A_BASIS]
    out, seen = [], set()
    for c in cites:
        if c in seen:
            continue
        seen.add(c)
        p = library.passage(c, lib)
        out.append({k: p[k] for k in ("citation", "ina", "source", "section", "section_heading", "num", "heading",
                                      "text", "footnotes", "read_url", "sha256")})
    return out
