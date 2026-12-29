"""Lab console routes (P15 Zone B) — registered only when LAB_TOKEN is set.

Thin HTTP layer over the same conversation runner the CLI uses. Real runs
require an explicit approve flag from the Lab UI (the equivalent of typing
``approved`` in the CLI); the approval gate in the LLM client is satisfied
programmatically only after that click. No secrets are ever returned.
"""

from __future__ import annotations

import hmac
import json
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.code_checks import check_transcript
from app.config import ROOT, Settings
from app.conversation import PROFILES_BY_MODE, run_simulation
from app.data_store import DataStore
from app.judge import judge_call
from app.llm_client import LLMClient
from app.session_store import SessionStore

STATIC_DIR = Path(__file__).resolve().parent / "static"
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
NOT_FOUND = "Not found."


class LabRunRequest(BaseModel):
    mode: str = "candidate"
    profile: str = "weak"
    category: str = "system_design"
    level: str = "intermediate"
    seed: int | None = None
    dry: bool = True
    approve: bool = False


class LabSuiteRequest(BaseModel):
    category: str = "system_design"
    level: str = "intermediate"
    seed: int | None = None
    dry: bool = True
    approve: bool = False


def _counter_total() -> int:
    path = ROOT / "data" / "runs" / "call_counter.json"
    try:
        return int(json.loads(path.read_text(encoding="utf-8")).get("total", 0))
    except Exception:  # noqa: BLE001
        return 0


def _run_dir(runs_dir: Path, run_id: str) -> Path:
    if not RUN_ID_RE.match(run_id or ""):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    target = (runs_dir / run_id).resolve()
    if target.parent != runs_dir.resolve() or not target.is_dir():
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return target


def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def _summarize(run_dir: Path) -> dict | None:
    call = _load_json(run_dir / "call.json")
    if not call:
        return None
    checks = _load_json(run_dir / "code_checks.json") or {}
    judge = _load_json(run_dir / "judge.json") or {}
    return {
        "run_id": call.get("run_id", run_dir.name),
        "mode": call.get("mode"), "profile": call.get("profile"),
        "category": call.get("category"), "level": call.get("level"),
        "dry": call.get("dry"), "created_at": call.get("created_at"),
        "turns": len(call.get("turns", [])),
        "verdict": judge.get("verdict"),
        "checks_ok": checks.get("ok"),
        "violations": len(checks.get("violations", [])),
        "report_complete": bool((call.get("report") or {}).get("complete")),
    }


def _export_markdown(call: dict, checks: dict, judge: dict | None) -> str:
    lines = [f"# InterviewReady run {call.get('run_id')}", "",
             f"- Mode: {call.get('mode')} · Profile: {call.get('profile')} · "
             f"Category: {call.get('category')} · Level: {call.get('level')} · "
             f"Dry: {call.get('dry')}", "", "## Transcript", ""]
    for t in call.get("turns", []):
        lines.append(f"**[{t.get('turn_no')}] {t.get('speaker')}**: {t.get('text') or ''}")
        for tc in t.get("tool_calls", []) or []:
            result = tc.get("result")
            if isinstance(result, list):
                summary = f"{len(result)} item(s)"
            else:
                summary = str(result)[:300]
            lines.append(f"- tool `{tc.get('tool')}` args={json.dumps(tc.get('arguments', {}), ensure_ascii=False)} -> {summary}")
        lines.append("")
    lines += ["## Code checks", "",
              f"- ok: {checks.get('ok')} · violations: {len(checks.get('violations', []))}"]
    for v in checks.get("violations", []):
        lines.append(f"- turn {v.get('turn')}: {v.get('rule')} — {v.get('detail')}")
    if judge:
        lines += ["", "## Judge", "", f"- Verdict: {judge.get('verdict')}",
                  f"- Scores: {json.dumps(judge.get('scores', {}))}",
                  f"- Fix suggestion: {judge.get('fix_suggestion', '')}"]
    return "\n".join(lines) + "\n"


def register_lab_routes(app: FastAPI, settings: Settings, data_store: DataStore,
                        session_store: SessionStore, runs_dir: Path) -> None:
    def require_auth(request: Request) -> None:
        provided = request.headers.get("x-lab-token", "")
        if not settings.lab_token or not hmac.compare_digest(provided, settings.lab_token):
            raise HTTPException(status_code=404, detail=NOT_FOUND)

    @app.get("/lab")
    def lab_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "lab.html")

    @app.get("/api/lab/counter")
    def lab_counter(request: Request) -> dict:
        require_auth(request)
        total = _counter_total()
        return {"total_calls": total,
                "max_total": settings.max_model_calls_total,
                "max_per_run": settings.max_model_calls_per_run,
                "remaining": max(0, settings.max_model_calls_total - total)}

    def _execute_one(mode, profile, category, level, seed, dry, approve) -> dict:
        if not dry and not approve:
            raise HTTPException(status_code=403, detail=(
                "Real runs need approval: press Approve and run in the Lab."))
        client = LLMClient(settings, dry=dry,
                           input_fn=lambda prompt: "approved")
        try:
            result = run_simulation(mode=mode, profile=profile, category=category,
                                    level=level, dry=dry, seed=seed, settings=settings,
                                    data_store=data_store, session_store=session_store,
                                    client=client, runs_dir=runs_dir)
        except ValueError:
            raise HTTPException(status_code=400, detail=(
                "Please check mode, profile, category and level, then try again."))
        call = result["call"]
        out_dir = Path(runs_dir) / result["run_id"]
        ideal = [q.ideal_answer for q in data_store.questions if q.ideal_answer]
        checks = check_transcript(call, ideal_answers=ideal)
        (out_dir / "code_checks.json").write_text(
            json.dumps(checks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        try:
            judgment = judge_call(call, checks, client=client, run_id=result["run_id"])
        except Exception:  # noqa: BLE001 - friendly, no internals
            judgment = {"verdict": "unknown",
                        "detail": "Judge did not respond. The transcript and "
                                  "code checks are still available."}
        (out_dir / "judge.json").write_text(
            json.dumps(judgment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return {"run_id": result["run_id"], "mode": mode, "profile": profile,
                "category": category, "level": level,
                "verdict": judgment.get("verdict"),
                "checks_ok": checks["ok"],
                "violations": len(checks["violations"]),
                "scores": judgment.get("scores", {})}

    @app.post("/api/lab/run")
    def lab_run(req: LabRunRequest, request: Request) -> dict:
        require_auth(request)
        return _execute_one(req.mode, req.profile, req.category, req.level,
                            req.seed, req.dry, req.approve)

    @app.post("/api/lab/suite")
    def lab_suite(req: LabSuiteRequest, request: Request) -> dict:
        require_auth(request)
        if not req.dry and not req.approve:
            raise HTTPException(status_code=403, detail=(
                "Real suite runs need approval: press Approve and run suite."))
        before = _counter_total()
        rows = []
        errors = []
        for mode in ("candidate", "interviewer"):
            for profile in sorted(PROFILES_BY_MODE[mode]):
                try:
                    rows.append(_execute_one(mode, profile, req.category,
                                             req.level, req.seed, req.dry, True))
                except HTTPException as exc:
                    errors.append({"mode": mode, "profile": profile,
                                   "detail": exc.detail})
        return {"rows": rows, "errors": errors,
                "passed": sum(1 for r in rows if r["verdict"] == "pass"),
                "total_runs": len(rows),
                "calls_used": _counter_total() - before}

    @app.get("/api/lab/runs")
    def lab_runs(request: Request, mode: str | None = None,
                 profile: str | None = None, verdict: str | None = None,
                 q: str | None = None) -> dict:
        require_auth(request)
        summaries = []
        for run_dir in sorted(Path(runs_dir).glob("*"), key=lambda p: p.name, reverse=True):
            if not run_dir.is_dir():
                continue
            summary = _summarize(run_dir)
            if not summary:
                continue
            if mode and summary["mode"] != mode:
                continue
            if profile and summary["profile"] != profile:
                continue
            if verdict and summary["verdict"] != verdict:
                continue
            if q and q.lower() not in summary["run_id"].lower():
                continue
            summaries.append(summary)
            if len(summaries) >= 100:
                break
        return {"runs": summaries}

    @app.get("/api/lab/runs/{run_id}")
    def lab_run_detail(run_id: str, request: Request) -> dict:
        require_auth(request)
        run_dir = _run_dir(Path(runs_dir), run_id)
        return {"call": _load_json(run_dir / "call.json"),
                "checks": _load_json(run_dir / "code_checks.json"),
                "judge": _load_json(run_dir / "judge.json")}

    @app.get("/api/lab/runs/{run_id}/export")
    def lab_export(run_id: str, request: Request, format: str = "json") -> Response:
        require_auth(request)
        run_dir = _run_dir(Path(runs_dir), run_id)
        call = _load_json(run_dir / "call.json")
        if not call:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        checks = _load_json(run_dir / "code_checks.json") or {}
        judge = _load_json(run_dir / "judge.json")
        if format == "md":
            body = _export_markdown(call, checks, judge)
            return Response(content=body, media_type="text/markdown", headers={
                "Content-Disposition": f'attachment; filename="{run_id}.md"'})
        body = json.dumps({"call": call, "checks": checks, "judge": judge},
                          ensure_ascii=False, indent=2)
        return Response(content=body, media_type="application/json", headers={
            "Content-Disposition": f'attachment; filename="{run_id}.json"'})
