"""Load research_library.json into the database (official law only).

Run from backend/ after verdikt.research.fetch:
    ~/miniconda3/envs/agent/bin/python -m verdikt.research.load

Fail closed, all or nothing (one transaction):
- every passage's sha256 must match its text before loading;
- the official library is replaced as a whole (firm documents are not touched);
- after loading, the database recomputes every sha256 and the count; any difference undoes it all.
"""
import json
import re
import sys

from verdikt.db import service_tx
from verdikt.legal.fetch import sha256

from . import embed
from .fetch import LIBRARY

PASSAGE_COLS = ("source_id", "position", "citation", "ina", "section", "section_heading", "heading",
                "lead_in", "text", "own_text", "footnotes", "read_url", "sha256", "embedding")


def own_texts(passages: list[dict]) -> list[str]:
    """Each passage's own words: its text with its numbered parts (number, heading and text) cut out
    (each part is its own passage). Used for searching only; the page always shows the whole text.
    A part's text must sit, word for word, inside its parent's text, or the load stops."""
    by_citation = {}
    for p in passages:
        by_citation.setdefault((p["source"], p["citation"]), []).append(p)
    kids: dict[int, list[dict]] = {}
    for p in passages:
        parent, _, _ = p["citation"].rpartition("(")
        if parent.endswith(")") or "(" in parent:
            for q in by_citation.get((p["source"], parent), []):
                kids.setdefault(id(q), []).append(p)
    out = []
    for p in passages:
        own, cur = p["text"], 0
        for k in sorted(kids.get(id(p), []), key=lambda k: k["position"]):
            i = own.find(k["text"], cur)
            if i < 0:
                raise ValueError(f"{k['citation']}: its text is not inside {p['citation']}")
            # the part's own number and heading just before its text go too ("(2) By the ... years.")
            j = own.rfind(k["num"], cur, i) if k["num"] else -1
            if j >= 0 and re.fullmatch(r"\(\w+\)\s*" + re.escape(k["heading"]) + r"[\s.—:-]*", own[j:i]):
                i0 = j
            else:
                i0 = i
            own, cur = own[:i0] + own[i + len(k["text"]):], i0
        out.append(" ".join(own.split()))
    return out


def load(lib: dict) -> int:
    passages = lib["passages"]
    for p in passages:
        if sha256(p["text"]) != p["sha256"]:
            raise ValueError(f"{p['citation']}: text does not match its sha256; refetch the library")
    owns = own_texts(passages)
    vecs = embed.vectors([embed.passage_text({**p, "text": o}) for p, o in zip(passages, owns)])

    with service_tx() as conn:
        conn.execute("delete from verdikt.research_sources where firm_id is null")   # passages go with them
        with conn.cursor() as cur:
            cur.executemany(
                "insert into verdikt.research_sources (id, title, publisher, version, download_url,"
                " download_sha256, copied_on) values (%s, %s, %s, %s, %s, %s, %s)",
                [(s["id"], s["title"], s["publisher"], s["version"], s["download_url"],
                  s["download_sha256"], s["copied_on"]) for s in lib["sources"]])
            with cur.copy(f"copy verdikt.research_passages ({', '.join(PASSAGE_COLS)}) from stdin") as copy:
                for p, o, v in zip(passages, owns, vecs):
                    copy.write_row((p["source"], p["position"], p["citation"], p["ina"], p["section"],
                                    p["section_heading"], p["heading"], p.get("lead_in"), p["text"], o,
                                    json.dumps(p["footnotes"], ensure_ascii=False), p["read_url"],
                                    p["sha256"], embed.as_sql(v)))
        row = conn.execute(
            "select count(*) as n,"
            " count(*) filter (where encode(extensions.digest(text, 'sha256'), 'hex') <> sha256) as bad,"
            " count(*) filter (where embedding is null) as no_vec"
            " from verdikt.research_passages where firm_id is null").fetchone()
        if (row["n"], row["bad"], row["no_vec"]) != (len(passages), 0, 0):
            raise RuntimeError(f"load check failed: {row}; nothing was saved")
    return len(passages)


def main() -> None:
    n = load(json.loads(LIBRARY.read_text(encoding="utf-8")))
    print(f"loaded {n} passages")


if __name__ == "__main__":
    sys.exit(main())
