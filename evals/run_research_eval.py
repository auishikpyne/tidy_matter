"""Legal research search eval: does a correct passage come back near the top?

    ~/miniconda3/envs/agent/bin/python evals/run_research_eval.py

Needs local Supabase running and the official library loaded (python -m verdikt.research.load).
Scores the official library only: firm documents are hidden inside a transaction that is always
rolled back, so nothing is changed.

Targets (docs/legal-research.md): >= 95% of citation and question cases pass; every
"not in library" case gets "No source found". Results are saved in evals/results/.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import psycopg
import yaml
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from verdikt.config import settings  # noqa: E402
from verdikt.research import embed, search  # noqa: E402


def same_family(a: str, b: str) -> bool:
    """a is b, or one contains the other ('8 CFR 204.2(a)' and '8 CFR 204.2(a)(2)')."""
    return a == b or a.startswith(b + "(") or b.startswith(a + "(")


def matches(result: dict, expected: str) -> bool:
    if " | " in expected:                       # a definition: citation and heading
        cite, heading = expected.split(" | ", 1)
        return result["citation"] == cite and result["heading"] == heading
    return same_family(result["citation"], expected)


def run(conn, case: dict, top: int) -> dict:
    found = search.search_checked(conn, case["q"])
    if found["checked"] is False:
        raise SystemExit("The AI did not answer (see the message above). No score: this run does not count.")
    results = found["results"]
    shown = [r["citation"] + (f" | {r['heading']}" if r["heading"].startswith("Definition of") else "") for r in results]
    if case.get("none"):
        return {"q": case["q"], "ok": not results, "got": shown[:top]}
    rank = next((i + 1 for i, r in enumerate(results) if any(matches(r, e) for e in case["any_of"])), None)
    return {"q": case["q"], "ok": rank is not None and rank <= top, "rank": rank,
            "expected": case["any_of"], "got": shown[:top]}


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else "research.yaml"       # or research_held_out.yaml
    spec = yaml.safe_load((ROOT / "evals/cases" / name).read_text())
    top = spec["top"]
    groups = {"citations": spec["citations"], "questions": spec["questions"], "not_in_library": spec["not_in_library"]}
    out = {"run_at": datetime.now().isoformat(timespec="seconds"), "cases": name, "top": top, "groups": {}}
    embed.vectors(["warm up"])
    official = "delete from verdikt.research_passages where firm_id is not null"      # rolled back: nothing changes
    with psycopg.connect(settings().database_url) as conn:
        firm = conn.execute("select count(*) from verdikt.research_passages where firm_id is not null").fetchone()[0]

    def one(case: dict) -> dict:
        with psycopg.connect(settings().database_url, row_factory=dict_row) as conn, conn.transaction(force_rollback=True):
            if firm:
                conn.execute(official)
            return run(conn, case, top)
    # Several at once (each waits on the AI). With firm documents loaded the rollback lock allows only one at a time.
    with ThreadPoolExecutor(1 if firm else 6) as pool:
        for group, cases in groups.items():
            if cases:
                out["groups"][group] = list(pool.map(one, cases))

    print(f"Legal research search eval (top {top})\n")
    for name, rows in out["groups"].items():
        passed = sum(r["ok"] for r in rows)
        print(f"{name:16} {passed}/{len(rows)}  ({100 * passed / len(rows):.0f}%)")
        for r in rows:
            if not r["ok"]:
                where = "" if "rank" not in r else f"  expected {r['expected']} (rank {r['rank'] or 'not found'})"
                print(f"   MISS  {r['q']}{where}\n         got {r['got']}")
    found = out["groups"].get("citations", []) + out["groups"]["questions"]
    out["score"] = {"found": sum(r["ok"] for r in found) / len(found),
                    "no_source": sum(r["ok"] for r in out["groups"]["not_in_library"]) / len(out["groups"]["not_in_library"])}
    print(f"\nfound: {out['score']['found']:.0%} (target 95%)   no source found when it should: "
          f"{out['score']['no_source']:.0%} (target 100%)")
    path = ROOT / f"evals/results/research_{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(out, indent=1) + "\n")
    print(f"saved {path.relative_to(ROOT)}")
    return 0 if out["score"]["found"] >= 0.95 and out["score"]["no_source"] == 1 else 1


if __name__ == "__main__":
    sys.exit(main())
