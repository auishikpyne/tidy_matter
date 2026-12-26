"""Agent 2 eval. Scores the rules, the path, the documents and the summary. All of it is code: no AI is used.

    ~/miniconda3/envs/agent/bin/python evals/run_strategy_eval.py

Targets (docs/agents/02-strategy.md): outcomes and path 100%; quotes and citations 100%.
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from verdikt.intake.questions import QUESTIONS  # noqa: E402
from verdikt.legal import documents, rulebook  # noqa: E402
from verdikt.strategy import engine, summary  # noqa: E402


def facts_for(case: dict, spec: dict) -> dict:
    facts = dict(spec["clean"]) if case.get("base") == "clean" else {}
    facts.update(case.get("facts", {}))
    for k in case.get("drop", []):
        facts.pop(k, None)
    return facts


def run_case(case: dict, spec: dict) -> dict:
    results = engine.evaluate(facts_for(case, spec))
    path = engine.decide_path(results)
    got = {r["rule_id"]: r["outcome"] for r in results}
    out = {"id": case["id"], "path": path["code"], "path_ok": path["code"] == case["path"],
           "wrong": {k: (got[k], v) for k, v in case["expect"].items() if got[k] != v}}
    if "to_check" in case:
        out["to_check_ok"] = sorted(path["to_check"]) == sorted(case["to_check"])
    if "documents" in case:
        docs = {f"{d['role']}: {d['name']}" for d in documents.recommend("F2A_CONSULAR", facts_for(case, spec))
                if d["need"] == "needed"}
        out["docs_missing"] = [d for d in case["documents"] if d not in docs]
    named = sorted(i for k in summary.write_summary(path, results)["kept"] for i in k["rules"])
    out["summary_ok"] = named == (sorted(got) if path["code"] != "not_eligible" else [])
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.parse_args()
    spec = yaml.safe_load((ROOT / "evals/cases/strategy.yaml").read_text())
    known = {f.name for q in QUESTIONS for f in q.fields}
    problems = rulebook.validate(known_fields=known)

    results = [run_case(c, spec) for c in spec["cases"]]

    for r in results:
        ok = r["path_ok"] and not r["wrong"] and r.get("to_check_ok", True) and not r.get("docs_missing")
        print(f"{'ok ' if ok else 'XX '} {r['id']:38} path={r['path']:15} "
              + ("" if ok else f"wrong={r['wrong']} to_check_ok={r.get('to_check_ok')} docs_missing={r.get('docs_missing')}"))

    scored = sum(len(c["expect"]) for c in spec["cases"])
    wrong = sum(len(r["wrong"]) for r in results)
    report = {
        "cases": len(results),
        "rulebook_problems": problems,
        "outcomes_correct": (scored - wrong) / scored,
        "path_correct": sum(r["path_ok"] for r in results) / len(results),
        "to_check_correct": all(r.get("to_check_ok", True) for r in results),
        "documents_correct": all(not r.get("docs_missing") for r in results),
        "summary_names_every_rule_once": all(r["summary_ok"] for r in results),
    }
    print(json.dumps(report, indent=1))
    out = ROOT / "evals/results" / f"strategy_{datetime.now():%Y%m%d-%H%M%S}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps({"report": report, "results": results}, indent=1, ensure_ascii=False))
    print(f"saved {out}")


if __name__ == "__main__":
    main()
