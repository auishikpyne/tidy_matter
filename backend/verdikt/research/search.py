"""Search the legal research library (docs/legal-research.md, "How it finds passages").

Three ways to find a passage, merged into one ranked list:
  1. citation  a citation in the query ("8 CFR 204.2(a)(2)", "INA 212(a)(9)(B)", "8 U.S.C. 1153")
               is matched exactly against the stored citations. A citation that is not in the
               library is reported as not found, never replaced by a nearby one.
  2. words     full-text search over the citation, headings and text.
  3. meaning   a local model finds passages that say the same thing in other words.

Fail closed:
- Only passages that clear a confidence bar are shown. Nothing clears it -> no results, and the
  page says "No source found in the library".
- Every passage shown is read again by id, and its text must match its stored sha256. A passage
  that does not match is left out.
- Citations, headings and text are the stored ones. Nothing here writes or changes legal text.

All queries run in the caller's connection (user_tx), so the database access rules decide what
the user may see: official law for staff, and only their own firm's documents.
"""
import re

from verdikt.legal.fetch import sha256

from . import choose, embed

# The confidence bar. Measured and tuned with the test questions (evals/cases/research.yaml).
# Both signals must agree, unless the meaning is very close: a passage that only shares some words, or is only
# roughly about the same subject, is unrelated law and is not shown.
#   share    the part of the query's word weight the passage holds (a rare word weighs more), 0 to 1
#   close    how close the meaning is (cosine similarity), 0 to 1
WORDS_SHARE, WORDS_CLOSE = 0.6, 0.45       # found by words: most of the words, and not far in meaning
MEANING_CLOSE, MEANING_SHARE = 0.5, 0.5    # found by meaning: close, and half of the words
MEANING_ALONE = 0.6                        # close enough without sharing words
RRF_K = 60                 # reciprocal rank fusion: score = sum of 1 / (RRF_K + rank) over the lists
PER_LIST = 60              # how many each method returns before merging
MAX_RESULTS = 20
CANDIDATES = 45            # how many passages the relevance step reads

PARENS = r"((?:\([0-9A-Za-z]{1,5}\))*)"
CFR = re.compile(r"(?:\b(8|22)\s*C\.?\s?F\.?\s?R\.?\s*(?:(?:§|Part|Sec\.?|section)\s*)*)?\b(\d{2,3}[a-z]?\.\d{1,3})" + PARENS, re.I)
USC = re.compile(r"(?:\b8\s*U\.?\s?S\.?\s?C\.?\s*(?:§\s*)*|§\s*)(1\d{3}[a-z]?)\b" + PARENS, re.I)
INA = re.compile(r"\bINA\s*(?:§\s*|section\s*)?(\d{3}[A-Z]?)" + PARENS, re.I)


def cited(query: str) -> list[dict]:
    """The citations written in the query, in the stored formats. Several forms may be tried for
    one written citation (a CFR section number without its title may be 8 or 22 CFR)."""
    found = []
    for m in INA.finditer(query):
        found.append({"written": m.group(0).strip(), "ina": f"INA {m.group(1).upper()}{m.group(2)}"})
    for m in USC.finditer(query):
        found.append({"written": m.group(0).strip(), "citation": [f"8 U.S.C. {m.group(1)}{m.group(2)}"]})
    for m in CFR.finditer(query):
        titles = [m.group(1)] if m.group(1) else ["8", "22"]
        found.append({"written": m.group(0).strip(),
                      "citation": [f"{t} CFR {m.group(2)}{m.group(3)}" for t in titles]})
    return found


def _by_citation(conn, cites: list[dict]) -> tuple[list[int], list[str]]:
    ids, missing = [], []
    for c in cites:
        if "ina" in c:
            rows = conn.execute("select id from verdikt.research_passages where ina = %s order by position",
                                (c["ina"],)).fetchall()
        else:
            rows = conn.execute("select id from verdikt.research_passages where citation = any(%s)"
                                " order by position", (c["citation"],)).fetchall()
        if rows:
            ids += [r["id"] for r in rows if r["id"] not in ids]
        else:
            missing.append(c["written"])
    return ids, missing


_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen " \
        "sixteen seventeen eighteen nineteen".split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def _spelled(n: int) -> str:
    """21 -> 'twenty-one' (the law often writes ages and years in words)."""
    if n < 20:
        return _ONES[n]
    return _TENS[n // 10] + ("-" + _ONES[n % 10] if n % 10 else "")


def _with_spelled_numbers(query: str) -> str:
    """Add the written-out form of each small number ('child turns 21' also looks for 'twenty-one').
    This only widens what is found; it never changes what is shown."""
    extra = [_spelled(int(n)) for n in re.findall(r"(?<![\d.(])\b(\d{1,2})\b(?![\d.)])", query)]
    return " ".join([query, *extra])


# What lawyers call things, in the law's own words. Only widens what is found; never changes what is shown.
SHORTHAND = (
    (r"\bgreen card holders?\b", "alien lawfully admitted for permanent residence"),
    (r"\bgreen cards?\b", "lawful permanent residence"),
    (r"\bLPRs?\b", "alien lawfully admitted for permanent residence"),
    (r"\bF-?2A\b", "spouses or children of an alien lawfully admitted for permanent residence"),
    (r"\bF-?2B\b", "unmarried sons or daughters of an alien lawfully admitted for permanent residence"),
    (r"\bRFE\b", "request for evidence"),
    (r"\bNOID\b", "notice of intent to deny"),
)


def _in_the_laws_words(query: str) -> str:
    for short, words in SHORTHAND:
        query = re.sub(short, words, query, flags=re.I)
    return query


def _by_words_and_meaning(conn, query: str, wide: bool = False) -> tuple[list[int], list[int]]:
    """(found by words, found by meaning), each best first and past the bar above. A word in no passage at all
    weighs the most, so "asylum one-year filing deadline" is not answered by passages that only say "filing"
    and "year". Citation and headings count more than the text.
    Measured with evals/run_research_eval.py (see docs/legal-research.md)."""
    query = _in_the_laws_words(query)
    vec = embed.as_sql(embed.vectors([query])[0])
    query = _with_spelled_numbers(query)
    rows = conn.execute(
        """
        with q as (select distinct lexeme from unnest(to_tsvector('english', %(q)s))),
        n as (select count(*)::float as n from verdikt.research_passages),
        w as (
          select q.lexeme, to_tsquery('english', quote_literal(q.lexeme)) as tq,
                 ln((n.n + 1) / (1 + (select count(*) from verdikt.research_passages p
                                      where p.words @@ to_tsquery('english', quote_literal(q.lexeme))))) as weight
          from q, n
        ),
        a as (
          select array_agg(tq::text) as words, array_agg(weight) as weights, sum(weight) as total,
                 to_tsquery('english', string_agg(quote_literal(lexeme), ' | ')) as any_word
          from w
        ),
        by_words as (
          select p.id, row_number() over (order by ts_rank_cd('{0.1, 0.2, 1.0, 1.0}', p.words, a.any_word, 1) desc,
                                                   p.position, p.id) as rank   -- equal scores: always the same order
          from verdikt.research_passages p, a where p.words @@ a.any_word
          order by rank limit %(n)s * 4
        ),
        by_meaning as (
          select x.id, row_number() over (order by x.far, x.position, x.id) as rank
          -- "+ 0" keeps Postgres off the approximate index, which returns too few passages (40 to 47 of 60)
          from (select id, position, (embedding operator(extensions.<=>) %(v)s::extensions.vector) + 0 as far
                from verdikt.research_passages where embedding is not null order by far, position, id limit %(n)s) x
        )
        select p.id, bw.rank as words_rank, bm.rank as meaning_rank,
               1 - (p.embedding operator(extensions.<=>) %(v)s::extensions.vector) as close,
               coalesce((select sum(x.weight) from unnest(a.words, a.weights) as x(tq, weight)
                          where p.words @@ x.tq::tsquery) / nullif(a.total, 0), 0) as share
        from a, verdikt.research_passages p
        left join by_words bw on bw.id = p.id left join by_meaning bm on bm.id = p.id
        where bw.id is not null or bm.id is not null
        """, {"q": query, "v": vec, "n": PER_LIST}).fetchall()
    if wide:                     # everything near: the relevance step chooses (choose.py)
        near = [r for r in rows if (r["close"] or 0) >= 0.3 or r["share"] >= 0.25]
        return ([r["id"] for r in sorted(near, key=lambda r: r["words_rank"] or 10**6) if r["words_rank"]][:PER_LIST],
                [r["id"] for r in sorted(near, key=lambda r: r["meaning_rank"] or 10**6) if r["meaning_rank"]])
    words = [r for r in rows if r["words_rank"] and r["share"] >= WORDS_SHARE
             and (r["close"] is None or r["close"] >= WORDS_CLOSE)]        # no stored meaning: judged by words alone
    meaning = [r for r in rows if r["meaning_rank"] and (
        r["close"] >= MEANING_ALONE or (r["close"] >= MEANING_CLOSE and r["share"] >= MEANING_SHARE))]
    return ([r["id"] for r in sorted(words, key=lambda r: r["words_rank"])[:PER_LIST]],
            [r["id"] for r in sorted(meaning, key=lambda r: r["meaning_rank"])])


def _rows(conn, ids: list[int]) -> dict[int, dict]:
    """Read passages by id, with their source. A passage whose text no longer matches its sha256
    is left out (fail closed)."""
    if not ids:
        return {}
    rows = conn.execute(
        """
        select p.id, p.source_id, p.position, p.citation, p.ina, p.section, p.section_heading,
               p.heading, p.lead_in, p.text, p.footnotes, p.read_url, p.page, p.sha256,
               s.title as source_title, s.publisher, s.version, s.copied_on, s.file_name,
               (s.firm_id is not null) as firm_document
        from verdikt.research_passages p join verdikt.research_sources s on s.id = p.source_id
        where p.id = any(%s)
        """, (ids,)).fetchall()
    return {r["id"]: r for r in rows if sha256(r["text"]) == r.pop("sha256")}


def show(r: dict) -> dict:
    """A passage as the page shows it: stored fields only."""
    return {
        "id": r["id"], "citation": r["citation"], "ina": r["ina"], "section": r["section"],
        "section_heading": r["section_heading"], "heading": r["heading"], "lead_in": r["lead_in"],
        "text": r["text"], "footnotes": r["footnotes"], "read_url": r["read_url"], "page": r["page"],
        "source": {"id": r["source_id"], "title": r["source_title"], "publisher": r["publisher"],
                   "version": r["version"], "copied_on": r["copied_on"].isoformat(),
                   "file_name": r["file_name"],
                   "kind": "firm" if r["firm_document"] else "official"},
    }


def _ancestor(a: dict, b: dict) -> bool:
    """a contains b (b is one of a's numbered parts, in the same source)."""
    return a["source_id"] == b["source_id"] and b["citation"].startswith(a["citation"] + "(")


def _candidates(conn, queries: list[str]) -> list[dict]:
    """Official passages near any of the queries, best first, one per family (rows, not yet shown)."""
    score: dict[int, float] = {}
    for q in queries:
        lists = _by_words_and_meaning(conn, q, wide=True)
        part: dict[int, float] = {}
        for ids in lists:
            for rank, pid in enumerate(ids, start=1):
                part[pid] = part.get(pid, 0) + 1 / (RRF_K + rank)
        for rank, pid in enumerate(sorted(part, key=lambda i: -part[i])[:CANDIDATES], start=1):
            score[pid] = score.get(pid, 0) + 1 / (20 + rank)
    ranked = sorted(score, key=lambda i: -score[i])
    rows = _rows(conn, ranked)
    return [rows[i] for i in ranked if i in rows and not rows[i]["firm_document"]][:CANDIDATES]


def search_checked(conn, query: str) -> dict:
    """Search, then keep only the official passages an AI judged, twice, to state the rule searched for (choose.py).
    `checked`: True (judged), False (the AI did not answer: strict words-and-meaning results, and the page says so),
    None (a citation search: exact, nothing to judge). A firm's own documents are never sent to the AI."""
    found = search(conn, query)
    query = found["query"]
    if not found["words_searched"]:
        return {**found, "checked": None}
    try:
        rows = _candidates(conn, [query, *choose.phrases(query)])
        chosen = [rows[n] for n in choose.choose(query, rows)]
        picked = [chosen[n] for n in choose.confirm(query, chosen)]
    except choose.NotChecked as e:
        print(f"[research] relevance not checked: {e}")
        return {**found, "checked": False}
    exact = [r for r in found["results"] if "citation" in r["found_by"]]
    chosen = [{**show(r), "found_by": ["meaning"]} for r in picked if r["id"] not in {x["id"] for x in exact}]
    firm = [r for r in found["results"] if r["source"]["kind"] == "firm" and r not in exact]
    return {**found, "results": (exact + chosen + firm)[:MAX_RESULTS], "checked": True}


def search(conn, query: str) -> dict:
    query = " ".join(query.split())
    cites = cited(query)
    cite_ids, missing = _by_citation(conn, cites)
    lists = {"citation": cite_ids}
    # A query that is only citations is answered by the citations alone.
    rest = query
    for c in cites:
        rest = rest.replace(c["written"], " ")
    if re.search(r"[A-Za-z]{3,}", rest):
        lists["words"], lists["meaning"] = _by_words_and_meaning(conn, query)

    score: dict[int, float] = {}
    how: dict[int, list[str]] = {}
    for name, ids in lists.items():
        for rank, pid in enumerate(ids, start=1):
            score[pid] = score.get(pid, 0) + (1.0 if name == "citation" else 1 / (RRF_K + rank))
            how.setdefault(pid, []).append(name)
    ranked = sorted(score, key=lambda i: -score[i])
    rows = _rows(conn, ranked)
    ranked = [i for i in ranked if i in rows]

    # One result per family: a passage is left out when a better-ranked result is its parent or one
    # of its parts (the parent's text already holds its parts; opening a result shows its parents).
    # Exact citation results are always kept.
    kept = []
    for i in ranked:
        if "citation" in how[i] or not any(_ancestor(rows[k], rows[i]) or _ancestor(rows[i], rows[k])
                                           for k in kept):
            kept.append(i)
    results = []
    for i in kept[:MAX_RESULTS]:
        item = show(rows[i])
        item["found_by"] = how[i]
        results.append(item)
    return {"query": query, "results": results, "citations_not_found": missing, "words_searched": "words" in lists}


def passage(conn, pid: int) -> dict | None:
    """One passage with its context: the provisions it sits under, and the passages before and
    after it in reading order (same source)."""
    rows = _rows(conn, [pid])
    if pid not in rows:
        return None
    p = rows[pid]
    near = conn.execute(
        """
        select id, citation from verdikt.research_passages
        where source_id = %(s)s and (citation = any(%(up)s)
              or position in ((select max(position) from verdikt.research_passages
                               where source_id = %(s)s and position < %(pos)s),
                              (select min(position) from verdikt.research_passages
                               where source_id = %(s)s and position > %(pos)s)))
        """,
        {"s": p["source_id"], "pos": p["position"], "up": _parents(p["citation"])}).fetchall()
    ctx = _rows(conn, [r["id"] for r in near])
    up = sorted((r for r in ctx.values() if r["citation"] in _parents(p["citation"])),
                key=lambda r: len(r["citation"]))
    before = [r for r in ctx.values() if r["position"] < p["position"] and r not in up]
    after = [r for r in ctx.values() if r["position"] > p["position"] and r not in up]
    return {"passage": show(p),
            "parents": [show(r) for r in up],
            "before": show(before[0]) if before else None,
            "after": show(after[0]) if after else None}


def _parents(citation: str) -> list[str]:
    """'8 CFR 204.2(a)(1)(iii)' -> ['8 CFR 204.2(a)', '8 CFR 204.2(a)(1)']."""
    base, _, tail = citation.partition("(")
    parts = re.findall(r"\([^)]*\)", "(" + tail) if tail else []
    return [base + "".join(parts[:k]) for k in range(1, len(parts))]


def library(conn) -> list[dict]:
    """The sources the library holds (shown with "No source found", so the lawyer knows what was searched)."""
    return conn.execute(
        """
        select s.id, s.title, s.publisher, s.version, s.copied_on, s.file_name,
               case when s.firm_id is null then 'official' else 'firm' end as kind,
               count(p.id) as passages,
               -- the sections actually copied, in reading order (a source may hold only some of a title)
               coalesce((select array_agg(x.section order by x.first)
                         from (select section, min(position) as first from verdikt.research_passages
                               where source_id = s.id group by section) x), '{}') as sections
        from verdikt.research_sources s left join verdikt.research_passages p on p.source_id = s.id
        group by s.id order by s.firm_id nulls first, min(p.position)
        """).fetchall()
