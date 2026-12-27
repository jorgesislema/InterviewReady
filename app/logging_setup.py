"""JSONL logging: ``logs/errors.jsonl`` and ``logs/model_calls.jsonl``.

Each line is one JSON object with ``ts``, ``run_id``, ``component``,
``event`` and ``data``. Secrets are redacted and long strings truncated
to 2000 characters; API keys are never written.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import ROOT

_SECRET_KEY = re.compile(r"(api[_-]?key|secret|password|authorization)", re.IGNORECASE)
_SECRET_EXACT = {"token", "access_token", "auth_token", "id_token"}
MAX_TEXT = 2000


def default_log_dir() -> Path:
    return ROOT / "logs"


def log_paths(log_dir: Path | None = None) -> tuple[Path, Path]:
    base = log_dir or default_log_dir()
    return base / "errors.jsonl", base / "model_calls.jsonl"


def _sanitize(value: Any, key: str = "") -> Any:
    if key.lower() in _SECRET_EXACT or _SECRET_KEY.search(key):
        return "***"
    if isinstance(value, str):
        return value[:MAX_TEXT] + "...[truncated]" if len(value) > MAX_TEXT else value
    if isinstance(value, dict):
        return {k: _sanitize(v, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize(v, key) for v in value]
    return value


def _append(path: Path, run_id: str, component: str, event: str, data: dict) -> dict:
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "run_id": run_id,
        "component": component,
        "event": event,
        "data": _sanitize(data),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def log_error(run_id: str, component: str, event: str, data: dict | None = None,
              log_dir: Path | None = None) -> dict:
    errors_path, _ = log_paths(log_dir)
    return _append(errors_path, run_id, component, event, data or {})


def log_model_call(run_id: str, component: str, event: str, data: dict | None = None,
                   log_dir: Path | None = None) -> dict:
    _, calls_path = log_paths(log_dir)
    return _append(calls_path, run_id, component, event, data or {})


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()]
