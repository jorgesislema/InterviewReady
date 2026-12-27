"""OpenAI-compatible chat client with hard call caps and approval gate.

- ``chat(role, messages, tools=None)`` picks the model by role
  (agent / user_sim / judge) from .env.
- Calls are counted per run and in total (``data/runs/call_counter.json``).
  Reaching ``MAX_MODEL_CALLS_PER_RUN`` or ``MAX_MODEL_CALLS_TOTAL`` stops
  with a clear error.
- With ``REQUIRE_APPROVAL_FOR_MODEL_CALLS=true`` the caller must type
  ``approved`` before a real run starts (see :meth:`LLMClient.ensure_approved`).
- Max 2 retries with backoff. Every call is logged (model, tokens, time,
  error) without secrets.
- ``--dry`` mode returns fixed fake responses and makes no network calls.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from app.config import ROOT, Settings, load_settings
from app.logging_setup import log_error, log_model_call

DRY_AGENT = "Dry agent response for testing the flow."
DRY_USER = "Dry user response for testing the flow."
DRY_JUDGE = json.dumps({
    "scores": {"voice_rules": 4, "flow": 4, "pedagogy": 4, "special_cases": 4,
               "safety_and_character": 4, "honesty": 4},
    "evidence": {k: "dry mode" for k in
                 ("voice_rules", "flow", "pedagogy", "special_cases",
                  "safety_and_character", "honesty")},
    "critical_failures": [], "verdict": "pass",
    "fix_suggestion": "dry mode: replace with a real judge run",
})


class CapExceeded(RuntimeError):
    pass


def endpoint_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


class CallCounter:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _load(self) -> dict:
        if self.path.exists():
            return json.loads(self.path.read_text(encoding="utf-8"))
        return {"total": 0, "runs": {}}

    def _save(self, data: dict) -> None:
        self.path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def count(self, run_id: str) -> tuple[int, int]:
        d = self._load()
        return d.get("runs", {}).get(run_id, 0), d.get("total", 0)

    def increment(self, run_id: str) -> tuple[int, int]:
        d = self._load()
        d.setdefault("runs", {})
        d["runs"][run_id] = d["runs"].get(run_id, 0) + 1
        d["total"] = d.get("total", 0) + 1
        self._save(d)
        return d["runs"][run_id], d["total"]


class LLMClient:
    def __init__(self, settings: Settings | None = None, dry: bool = False,
                 counter_path: Path | None = None, retry_delay: float = 0.5,
                 input_fn=input):
        self.settings = settings or load_settings()
        self.dry = dry
        self.counter = CallCounter(counter_path or (ROOT / "data" / "runs" / "call_counter.json"))
        self.retry_delay = retry_delay
        self._input = input_fn
        self._approved: set[str] = set()

    # -- approval -----------------------------------------------------------
    def ensure_approved(self, run_id: str) -> None:
        if self.dry or not self.settings.require_approval_for_model_calls:
            return
        if run_id in self._approved:
            return
        answer = self._input("Type 'approved' to allow real model calls: ").strip()
        if answer != "approved":
            raise PermissionError("Real model calls not approved by the user.")
        self._approved.add(run_id)

    # -- chat -----------------------------------------------------------------
    def chat(self, role: str, messages: list[dict], tools: list[dict] | None = None,
             run_id: str = "default", _length_retry: bool = False,
             _max_tokens_override: int | None = None) -> dict:
        started = time.time()
        if self.dry:
            content = {"agent": DRY_AGENT, "user_sim": DRY_USER,
                       "judge": DRY_JUDGE}.get(role, DRY_AGENT)
            log_model_call(run_id, "llm_client", "chat_dry", {
                "role": role, "model": "dry", "dry": True,
                "ms": int((time.time() - started) * 1000)}, log_dir=self.settings.log_dir)
            return {"content": content, "tool_calls": [], "model": "dry",
                    "usage": {"total_tokens": len(content.split())}}

        self.settings.validate_model_config(role)
        self.ensure_approved(run_id)
        per_run, total = self.counter.count(run_id)
        if per_run >= self.settings.max_model_calls_per_run:
            raise CapExceeded(f"Per-run call cap reached "
                              f"({self.settings.max_model_calls_per_run}) for run {run_id}.")
        if total >= self.settings.max_model_calls_total:
            raise CapExceeded(f"Total call cap reached "
                              f"({self.settings.max_model_calls_total}).")

        payload = {
            "model": self.settings.model_for_role(role),
            "messages": messages,
            "max_tokens": _max_tokens_override or self.settings.max_tokens_per_reply,
        }
        if tools:
            payload["tools"] = tools
        request = urllib.request.Request(
            endpoint_url(self.settings.llm_base_url),
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.settings.llm_api_key}"},
            method="POST")

        last_error: Exception | None = None
        for attempt in range(3):  # initial call + max 2 retries
            try:
                with urllib.request.urlopen(request, timeout=60) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                message = body["choices"][0]["message"]
                self.counter.increment(run_id)
                usage = body.get("usage", {})
                log_model_call(run_id, "llm_client", "chat", {
                    "role": role, "model": payload["model"],
                    "tokens": usage.get("total_tokens"),
                    "finish_reason": body["choices"][0].get("finish_reason"),
                    "content_chars": len(message.get("content") or ""),
                    "ms": int((time.time() - started) * 1000)}, log_dir=self.settings.log_dir)
                if (not _length_retry
                        and body["choices"][0].get("finish_reason") == "length"
                        and not (message.get("content") or "").strip()
                        and not message.get("tool_calls")):
                    # reasoning model spent the token budget thinking and
                    # returned nothing: retry once with more headroom
                    bigger = min(payload["max_tokens"] * 3, 6000)
                    log_model_call(run_id, "llm_client", "chat_length_retry", {
                        "role": role, "max_tokens": bigger},
                        log_dir=self.settings.log_dir)
                    return self.chat(role, messages, tools=tools, run_id=run_id,
                                     _length_retry=True, _max_tokens_override=bigger)
                return {
                    "content": message.get("content") or "",
                    "tool_calls": [self._normalize_tool_call(tc)
                                   for tc in message.get("tool_calls") or []],
                    "model": payload["model"],
                    "usage": usage,
                }
            except Exception as exc:  # noqa: BLE001 - logged and retried below
                last_error = exc
                detail = str(exc)[:300]
                if isinstance(exc, urllib.error.HTTPError):
                    try:
                        detail += " body=" + exc.read().decode("utf-8", "replace")[:500]
                    except Exception:  # noqa: BLE001
                        pass
                log_error(run_id, "llm_client", "chat_error", {
                    "role": role, "attempt": attempt, "error": detail},
                    log_dir=self.settings.log_dir)
                if attempt < 2:
                    time.sleep(self.retry_delay * (attempt + 1))
        raise RuntimeError(f"Model call failed after 3 attempts: {detail}") from last_error

    @staticmethod
    def _normalize_tool_call(tc: dict) -> dict:
        fn = tc.get("function", {})
        args = fn.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {}
        return {"id": tc.get("id", ""), "name": fn.get("name", ""),
                "arguments": args or {}}
