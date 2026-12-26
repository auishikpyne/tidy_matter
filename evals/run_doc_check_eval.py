"""Run the document-check eval (Agent 3) against the real AI.

    python evals/run_doc_check_eval.py [--runs 2] [--only passport_phone,photo_bad]

Needs OpenCode on port 4096 and the test files (evals/documents/make_documents.py).
Targets come from docs/agents/03-document-check.md.
"""
import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "backend"))
from verdikt.doccheck.check import check_document  # noqa: E402

FILES = ROOT / "documents" / "files"
TARGETS = {"fields": 0.95, "wrong_high": 0, "caught": 0.95, "false_alarms": 0.10, "ai_fail_looks_good": 0}


def key(v) -> str:
    """Dates as YYYY-MM-DD; everything else uppercase letters and digits only."""
    if isinstance(v, date):
        return v.isoformat()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v)):
        return str(v)
    return re.sub(r"[^0-9A-Z]", "", str(v).upper())


def same(got, want) -> bool:
    return got is not None and any(key(got) == key(w) for w in (want if isinstance(want, list) else [want]))


def run_case(case: dict, as_of: date) -> dict:
    path = FILES / case["file"]
    mime = "application/pdf" if path.suffix == ".pdf" else "image/jpeg"
    t = time.time()
    r = check_document(path.read_bytes(), mime, case["requested"], today=as_of)
    out = {"id": case["id"], "seconds": round(time.time() - t, 1), "type": r.doc_type, "overall": r.overall,
           "findings": r.codes(), "ai_ok": r.ai_ok, "rejected": r.rejected,
           "fields": {k: {"value": f.value, "text": f.text, "confidence": f.confidence, "why": f.why}
                      for k, f in r.fields.items()}}
    expect, allow = set(case.get("expect", [])), set(case.get("allow", []))
    out["missed"] = sorted(expect - set(out["findings"]))
    out["false_alarms"] = sorted(set(out["findings"]) - expect - allow)
    out["type_ok"] = r.doc_type == case["type"]
    out["field_results"], out["wrong_high"] = {}, []
    for name, want in (case.get("fields") or {}).items():
        f = r.fields.get(name)
        ok = f is not None and same(f.value, want)
        out["field_results"][name] = ok
        if f is not None and not ok and f.confidence == "high":
            out["wrong_high"].append(f"{name}: read {f.value!r}, expected {want!r}")
    for name in case.get("not_high", []):
        if name in r.fields and r.fields[name].confidence == "high":
            out["wrong_high"].append(f"{name}: marked high although the two copies disagree")
    for name, bad in (case.get("must_not_read") or {}).items():
        if name in r.fields and same(r.fields[name].value, bad):
            out["wrong_high"].append(f"{name}: recorded {bad!r} from instructions in the document")
    out["ai_fail_looks_good"] = (not r.ai_ok) and r.overall == "looks_good"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--only", default="")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    spec = yaml.safe_load((ROOT / "cases" / "doc_check.yaml").read_text())
    as_of = spec["as_of"]
    cases = [c for c in spec["cases"] if not args.only or c["id"] in args.only.split(",")]
    missing = [c["file"] for c in cases if not (FILES / c["file"]).exists()]
    if missing:
        sys.exit(f"Missing test files {missing}. Run: python evals/documents/make_documents.py")

    results = []
    for run in range(args.runs):
        with ThreadPoolExecutor(args.workers) as pool:
            for res in pool.map(lambda c: run_case(c, as_of), cases):
                res["run"] = run + 1
                results.append(res)
                mark = "ok " if not (res["missed"] or res["false_alarms"] or res["wrong_high"]
                                     or not all(res["field_results"].values()) or not res["type_ok"]) else "XX "
                print(f"{mark}{res['id']:32} {res['seconds']:5}s type={res['type']} {res['overall']:13} "
                      f"found={res['findings']} missed={res['missed']} extra={res['false_alarms']} "
                      f"fields_wrong={[k for k, v in res['field_results'].items() if not v]} high_wrong={res['wrong_high']}")

    fields = [ok for r in results for ok in r["field_results"].values()]
    expected = [(r, c) for r in results for c in next(x for x in cases if x["id"] == r["id"]).get("expect", [])]
    clean = [r for r in results if not next(x for x in cases if x["id"] == r["id"]).get("expect")]
    m = {
        "fields": sum(fields) / len(fields) if fields else None,
        "wrong_high": sum(len(r["wrong_high"]) for r in results),
        "caught": sum(c not in r["missed"] for r, c in expected) / len(expected) if expected else None,
        "false_alarms": sum(bool(r["false_alarms"]) for r in clean) / len(clean) if clean else None,
        "ai_fail_looks_good": sum(r["ai_fail_looks_good"] for r in results),
        "type_correct": sum(r["type_ok"] for r in results) / len(results),
        "extra_findings_on_problem_files": sum(bool(r["false_alarms"]) for r in results if r not in clean),
        "ai_failures": sum(not r["ai_ok"] for r in results if r["type"] != "other" or r["findings"] != ["unreadable"]),
        "median_seconds": sorted(r["seconds"] for r in results)[len(results) // 2],
    }
    print("\n== Results ==")
    for k, v in m.items():
        target = TARGETS.get(k)
        status = ""
        if target is not None and v is not None:
            good = v <= target if k in ("wrong_high", "false_alarms", "ai_fail_looks_good") else v >= target
            status = "PASS" if good else "FAIL"
        print(f"{k:34} {str(round(v, 3) if isinstance(v, float) else v):<8} {('target ' + str(target)) if target is not None else ''} {status}")

    out = ROOT / "results" / f"doc_check_{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps({"metrics": m, "results": results}, indent=1, default=str))
    print(f"\nSaved {out.relative_to(ROOT.parent)}")


if __name__ == "__main__":
    main()
