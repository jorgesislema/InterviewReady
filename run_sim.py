#!/usr/bin/env python3
"""Run one simulated practice call, or the full dry suite.

Examples:
    python run_sim.py --mode candidate --profile weak --category system_design --level intermediate --dry --seed 1
    python run_sim.py --suite --dry --category system_design --level intermediate

Real mode needs a filled .env and the user typing ``approved``.
Outputs per run: data/runs/<run_id>/call.json, code_checks.json, judge.json.
Suite summary: runs/summary.md (table of passes and failures).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from app.code_checks import check_transcript
from app.config import ROOT, load_settings
from app.conversation import PROFILES_BY_MODE, run_simulation
from app.data_store import DataStore
from app.judge import judge_call
from app.llm_client import LLMClient
from app.session_store import SessionStore

SUITE_CATEGORY = "system_design"
SUITE_LEVEL = "intermediate"


def run_one(mode: str, profile: str, category: str, level: str, dry: bool,
            seed: int | None, data_store: DataStore, settings,
            session_store: SessionStore, runs_dir: Path) -> dict:
    client = LLMClient(settings, dry=dry)
    result = run_simulation(mode=mode, profile=profile, category=category,
                            level=level, dry=dry, seed=seed, settings=settings,
                            data_store=data_store, session_store=session_store,
                            client=client, runs_dir=runs_dir)
    run_id, call = result["run_id"], result["call"]
    out_dir = Path(runs_dir) / run_id
    ideal = [q.ideal_answer for q in data_store.questions if q.ideal_answer]
    checks = check_transcript(call, ideal_answers=ideal)
    (out_dir / "code_checks.json").write_text(
        json.dumps(checks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    judgment = judge_call(call, checks, client=client, run_id=run_id)
    (out_dir / "judge.json").write_text(
        json.dumps(judgment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"run_id": run_id, "mode": mode, "profile": profile,
            "category": category, "level": level, "verdict": judgment["verdict"],
            "scores": judgment["scores"], "checks_ok": checks["ok"],
            "violations": len(checks["violations"]),
            "critical_failures": judgment["critical_failures"],
            "path": str(out_dir)}


def write_summary(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Suite summary", "",
             "| run_id | mode | profile | category | level | verdict | checks | violations | critical failures |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(
            f"| {r['run_id']} | {r['mode']} | {r['profile']} | {r['category']} | {r['level']} "
            f"| {r['verdict']} | {'ok' if r['checks_ok'] else 'fail'} | {r['violations']} "
            f"| {'; '.join(r['critical_failures']) or '-'} |")
    passed = sum(1 for r in rows if r["verdict"] == "pass")
    lines += ["", f"Passed: {passed}/{len(rows)}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["candidate", "interviewer"], default="candidate")
    parser.add_argument("--profile", default="weak",
                        help="strong|average|weak|chaotic|bad_interviewer")
    parser.add_argument("--category", default=SUITE_CATEGORY)
    parser.add_argument("--level", default=SUITE_LEVEL,
                        help="beginner|intermediate|advanced (junior|semi_senior|senior also work)")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--dry", action="store_true",
                        help="scripted dry mode: no model calls, no spend")
    parser.add_argument("--suite", action="store_true",
                        help="modes x valid profiles matrix with one category")
    args = parser.parse_args(argv)

    settings = load_settings()
    data_store = DataStore(settings.data_dir)
    runs_dir = ROOT / "data" / "runs"
    summary_path = ROOT / "runs" / "summary.md"

    combos = [(m, p) for m in ("candidate", "interviewer")
              for p in sorted(PROFILES_BY_MODE[m])] if args.suite else [(args.mode, args.profile)]

    rows: list[dict] = []
    with SessionStore(settings.sqlite_path) as store:
        for mode, profile in combos:
            row = run_one(mode, profile, args.category, args.level, args.dry,
                          args.seed, data_store, settings, store, runs_dir)
            rows.append(row)
            print(f"{row['run_id']}: {row['mode']}/{row['profile']} "
                  f"verdict={row['verdict']} checks_ok={row['checks_ok']} "
                  f"violations={row['violations']}")

    if args.suite:
        write_summary(rows, summary_path)
        print(f"Summary written to {summary_path}")
    passed = sum(1 for r in rows if r["verdict"] == "pass")
    print(f"Passed {passed}/{len(rows)}")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
