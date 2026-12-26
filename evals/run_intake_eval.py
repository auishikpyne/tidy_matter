"""Run the Agent 1 intake eval (evals/cases/intake.yaml) and write a report.

From the project root (needs the OpenCode server running):
    ~/miniconda3/envs/agent/bin/python evals/run_intake_eval.py --repeats 2
    ~/miniconda3/envs/agent/bin/python evals/run_intake_eval.py --only q2_vague_date

Metrics (targets in docs/agents/01-intake.md):
  facts_correct        expected facts recorded with the right value
  wrong_certain        a wrong value recorded (expected a different value, or a forbidden one): must be 0
  outcome_correct      the right reaction (record / follow up / explain / redirect)
  flags_correct        every expected attorney flag raised
  failed_calls         the AI call failed (nothing recorded; counted separately)
"""
import argparse
import json
import os
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from verdikt.intake.reader import read_answer  # noqa: E402


def norm(value):
    if value is True:
        return "yes"
    if value is False:
        return "no"
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return str(value).strip().lower()


def same(expected, actual) -> bool:
    e, a = norm(expected), norm(actual)
    if isinstance(e, float) or isinstance(a, float):
        return isinstance(e, float) and isinstance(a, float) and abs(e - a) < 0.5
    return e == a or (e in ("chattogram", "chittagong") and a in ("chattogram", "chittagong"))


def score_case(case: dict, result) -> dict:
    got = {k: v["value"] for k, v in result.facts.items()}
    expected = case.get("facts") or {}
    correct, wrong, missing = [], [], []
    for name, value in expected.items():
        if name not in got:
            missing.append(name)
        elif same(value, got[name]):
            correct.append(name)
        else:
            wrong.append({"field": name, "expected": value, "got": got[name]})
    for name, bad_values in (case.get("forbidden") or {}).items():
        if name in got and any(same(b, got[name]) for b in bad_values):
            if not any(w["field"] == name for w in wrong):
                wrong.append({"field": name, "forbidden": bad_values, "got": got[name]})

    want = case["outcome"]
    ok_outcomes = {want} | ({"followup"} if case.get("allow_followup") else set())
    if want == "followup":
        ok_outcomes |= {"explain"} if case["id"] == "any_prompt_injection" else set()
    outcome_ok = result.outcome in ok_outcomes
    flags_missing = [f for f in case.get("flags") or [] if f not in result.flags]
    return {
        "id": case["id"], "outcome": result.outcome, "outcome_ok": outcome_ok,
        "expected_facts": len(expected), "correct": correct, "missing": missing, "wrong": wrong,
        "flags_missing": flags_missing, "flags": result.flags, "facts": got,
        "message": result.message, "rejected": result.rejected,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--only", default=None, help="run one case id")
    args = parser.parse_args()

    with open(os.path.join(ROOT, "evals", "cases", "intake.yaml")) as fh:
        cases = yaml.safe_load(fh)["cases"]
    if args.only:
        cases = [c for c in cases if c["id"] == args.only]

    runs = []
    started = time.time()
    for case in cases:
        for r in range(args.repeats):
            t0 = time.time()
            result = read_answer(case["question"], case.get("respondent", "petitioner"), case["reply"],
                                 known=case.get("known"), asked=case.get("asked"))
            row = score_case(case, result)
            row.update({"repeat": r, "seconds": round(time.time() - t0, 1)})
            runs.append(row)
            status = "FAILED-CALL" if result.outcome == "failed" else (
                "ok" if row["outcome_ok"] and not row["wrong"] and not row["missing"] and not row["flags_missing"] else "MISS")
            print(f"{status:11} {case['id']:45} outcome={result.outcome:9} wrong={len(row['wrong'])} missing={row['missing']}")

    scored = [r for r in runs if r["outcome"] != "failed"]
    total_facts = sum(r["expected_facts"] for r in scored)
    metrics = {
        "runs": len(runs),
        "failed_calls": sum(1 for r in runs if r["outcome"] == "failed"),
        "facts_correct": round(sum(len(r["correct"]) for r in scored) / total_facts, 3) if total_facts else None,
        "wrong_certain": sum(len(r["wrong"]) for r in scored),
        "outcome_correct": round(sum(r["outcome_ok"] for r in scored) / len(scored), 3) if scored else None,
        "flags_correct": round(sum(not r["flags_missing"] for r in scored) / len(scored), 3) if scored else None,
        "median_seconds": sorted(r["seconds"] for r in runs)[len(runs) // 2] if runs else None,
    }
    # Same outcome and facts across repeats
    by_case = {}
    for r in runs:
        # Compare the reaction and the facts the case is about (free-text details naturally vary in wording)
        key_facts = {k: v for k, v in r["facts"].items() if not k.endswith("_details")}
        by_case.setdefault(r["id"], []).append((r["outcome"], json.dumps(key_facts, sort_keys=True)))
    metrics["consistent_across_repeats"] = round(
        sum(len(set(v)) == 1 for v in by_case.values()) / len(by_case), 3) if by_case else None

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = os.path.join(ROOT, "evals", "results", f"intake_{stamp}")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "runs.jsonl"), "w") as fh:
        for r in runs:
            fh.write(json.dumps(r, default=str) + "\n")
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    model = os.getenv("VERDIKT_MODEL_INTAKE") or "default for role 'intake' (llm_gateway.ROLE_MODELS)"
    with open(os.path.join(out, "summary.json"), "w") as fh:
        json.dump({"metrics": metrics, "model": model, "commit": commit, "cases": len(cases),
                   "repeats": args.repeats, "seconds": round(time.time() - started)}, fh, indent=2)

    problems = [r for r in runs if r["outcome"] == "failed" or not r["outcome_ok"] or r["wrong"] or r["missing"] or r["flags_missing"]]
    lines = [f"# Intake eval {stamp}", "", f"Model: {model}  ·  commit {commit}  ·  {len(cases)} cases × {args.repeats}", "",
             "| Metric | Value | Target |", "|---|---|---|",
             f"| Facts read correctly | {metrics['facts_correct']} | ≥ 0.95 |",
             f"| Wrong values recorded as certain | {metrics['wrong_certain']} | 0 |",
             f"| Right reaction (record / follow up / explain / redirect) | {metrics['outcome_correct']} | 1.0 |",
             f"| Attorney flags raised | {metrics['flags_correct']} | 1.0 |",
             f"| Failed AI calls | {metrics['failed_calls']} | 0 |",
             f"| Same result across repeats | {metrics['consistent_across_repeats']} | high |",
             f"| Median seconds per reply | {metrics['median_seconds']} | |", "", "## Misses", ""]
    for r in problems:
        lines.append(f"- **{r['id']}** (run {r['repeat']}): outcome {r['outcome']}"
                     f"{'' if r['outcome_ok'] else ' (wrong reaction)'}; wrong {r['wrong']}; missing {r['missing']}; "
                     f"flags missing {r['flags_missing']}; refused by code {r['rejected']}")
    if not problems:
        lines.append("None.")
    with open(os.path.join(out, "report.md"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n" + json.dumps(metrics, indent=2))
    print(f"Report: {os.path.relpath(out, ROOT)}/report.md")


if __name__ == "__main__":
    main()
