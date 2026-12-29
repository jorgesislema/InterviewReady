"""Web page server (P14) + browser calling (P14B), built on the P12 adapter.

Run:  python -m app.server --dry          (browser chat forced to dry/preview)
      python -m app.server --port 8000

Serves one static page (no account, nothing to install) at ``/`` plus:

* ``GET  /api/meta``           category/level lists + feature flags (no secrets)
* ``POST /api/chat``           one dry simulated call via conversation.py
* ``POST /api/call-me``        outbound callback, only with
  ``ENABLE_OUTBOUND=true`` + Twilio configured (off by default: it spends
  Twilio credit). Limits: 1 call per number per 10 minutes,
  ``MAX_OUTBOUND_PER_DAY`` per day, E.164 numbers only.
* ``POST /api/browser-token``  P14B short-lived Voice AccessToken (10 min),
  only with ``ENABLE_BROWSER_CALL=true`` and full Twilio config; daily cap
  ``MAX_BROWSER_CALLS_PER_DAY``. Keys never reach the browser.

All API errors are fixed friendly English messages: no keys, no paths, no
internal details. Security basics: per-IP request limits, input validation,
security headers, no CORS middleware (closed).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import twilio_adapter
from app.config import ROOT, Settings, load_settings
from app.conversation import run_simulation
from app.data_store import DataStore
from app.lab import register_lab_routes
from app.llm_client import LLMClient
from app.session_store import SessionStore

APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"
REPO_URL = "https://github.com/jorgesislema/InterviewReady"
IP_LIMIT = 30          # requests per IP per 60 seconds
IP_WINDOW = 60.0
OUTBOUND_COOLDOWN = 600.0   # 10 minutes per number
E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")


class ChatRequest(BaseModel):
    mode: str = "candidate"
    profile: str = "weak"
    category: str = "system_design"
    level: str = "intermediate"
    seed: int | None = None


class CallMeRequest(BaseModel):
    phone: str = ""


class BrowserTokenRequest(BaseModel):
    identity: str = "browser_user"


def _friendly(status: int, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail=message)


def normalize_phone(raw: str) -> str | None:
    cleaned = re.sub(r"[\s\-()]", "", raw or "")
    return cleaned if E164_RE.match(cleaned) else None


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def make_voice_token(settings: Settings, identity: str = "browser_user") -> str:
    """Twilio Voice AccessToken (JWT, HS256, 10-minute TTL).

    Confirmed against the official Twilio docs: ``iss`` is the API key SID,
    ``sub`` the Account SID, ``grants.identity`` is required, and
    ``grants.voice.outgoing.application_sid`` is the TwiML App SID.
    """
    identity = re.sub(r"[^A-Za-z0-9_]", "_", identity or "browser_user")[:32] \
        or "browser_user"
    now = int(time.time())
    header = {"typ": "JWT", "alg": "HS256"}
    payload = {
        "jti": f"{settings.twilio_api_key_sid}-{now}",
        "iss": settings.twilio_api_key_sid,
        "sub": settings.twilio_account_sid,
        "iat": now,
        "nbf": now,
        "exp": now + 600,
        "grants": {
            "identity": identity,
            "voice": {
                "incoming": {"allow": False},
                "outgoing": {"application_sid": settings.twilio_twiml_app_sid},
            },
        },
    }
    signing_input = (_b64url(json.dumps(header, separators=(",", ":")).encode())
                     + "." + _b64url(json.dumps(payload, separators=(",", ":")).encode()))
    signature = hmac.new(settings.twilio_api_key_secret.encode(),
                         signing_input.encode(), hashlib.sha256).digest()
    return signing_input + "." + _b64url(signature)


def place_twilio_call(settings: Settings, to_number: str) -> dict:
    """Place an outbound call via the Twilio REST API (stdlib only)."""
    url = (f"https://api.twilio.com/2010-04-01/Accounts/"
           f"{settings.twilio_account_sid}/Calls.json")
    data = urllib.parse.urlencode({
        "From": settings.twilio_phone_number,
        "To": to_number,
        "Url": f"{settings.public_base_url}/voice",
        "Method": "POST",
        "TimeLimit": "360",  # 6 minutes max, per spec
    }).encode()
    request = urllib.request.Request(url, data=data, method="POST")
    credentials = base64.b64encode(
        f"{settings.twilio_account_sid}:{settings.twilio_auth_token}".encode()).decode()
    request.add_header("Authorization", f"Basic {credentials}")
    with urllib.request.urlopen(request, timeout=30) as resp:  # noqa: S310 (fixed host)
        return json.loads(resp.read().decode("utf-8"))


def _category_names() -> dict[str, str]:
    path = ROOT / "data" / "database" / "categories.json"
    try:
        cats = json.loads(path.read_text(encoding="utf-8"))
        return {c["id"]: c["name_en"] for c in cats}
    except Exception:  # noqa: BLE001
        return {}


def create_app(settings: Settings | None = None,
               data_store: DataStore | None = None,
               session_store: SessionStore | None = None,
               runs_dir: Path | None = None,
               place_call=None) -> FastAPI:
    settings = settings or load_settings()
    data_store = data_store or DataStore(settings.data_dir)
    session_store = session_store or SessionStore(settings.sqlite_path)
    runs_dir = runs_dir or (ROOT / "data" / "runs")
    cat_names = _category_names()

    app: FastAPI = twilio_adapter.create_app(
        settings=settings, data_store=data_store,
        session_store=session_store, runs_dir=runs_dir)

    lock = threading.Lock()
    ip_hits: dict[str, list[float]] = {}
    outbound_last: dict[str, float] = {}
    outbound_daily: dict[str, int] = {}
    browser_daily: dict[str, int] = {}

    def _today() -> str:
        return datetime.now(timezone.utc).date().isoformat()

    def _check_ip_limit(request: Request) -> None:
        ip = request.client.host if request.client else "unknown"
        now = time.time()
        with lock:
            hits = [t for t in ip_hits.get(ip, []) if now - t < IP_WINDOW]
            if len(hits) >= IP_LIMIT:
                raise _friendly(429, "Too many requests. Please wait a moment and try again.")
            hits.append(now)
            ip_hits[ip] = hits

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/meta")
    def meta() -> dict:
        return {
            "categories": [{"id": c, "name": cat_names.get(c, c)}
                           for c in sorted(data_store.categories())],
            "levels": [{"value": "beginner", "label": "Beginner"},
                       {"value": "intermediate", "label": "Intermediate"},
                       {"value": "advanced", "label": "Advanced"}],
            "profiles": ["strong", "average", "weak", "chaotic", "bad_interviewer"],
            "phone_number": settings.twilio_phone_number or None,
            "outbound_enabled": bool(settings.enable_outbound
                                     and settings.twilio_configured
                                     and settings.public_base_url),
            "browser_call_enabled": settings.browser_call_ready,
            "preview_dry": True,
            "repo_url": REPO_URL,
        }

    @app.post("/api/chat")
    def chat(req: ChatRequest, request: Request) -> dict:
        _check_ip_limit(request)
        try:
            result = run_simulation(
                mode=req.mode, profile=req.profile, category=req.category,
                level=req.level, dry=True, seed=req.seed, settings=settings,
                data_store=data_store, session_store=session_store,
                client=LLMClient(settings, dry=True), runs_dir=runs_dir)
        except ValueError:
            raise _friendly(400, "Please check the mode, category and level, then try again.")
        call = result["call"]
        report = call.get("report") or {}
        if report.get("complete") and report.get("overall") is not None:
            feedback = (f"Overall score: {report['overall']} / 100. "
                        "See the score breakdown below.")
        else:
            feedback = ("Preview session finished without a final score. "
                        "Try again with another profile or level.")
        return {
            "run_id": result["run_id"],
            "dry": True,
            "notice": "Preview mode (dry): scripted demo session, no live AI.",
            "turns": [{"speaker": t["speaker"], "text": t["text"]}
                      for t in call["turns"]],
            "feedback": feedback,
            "report": report,
        }

    @app.post("/api/call-me")
    def call_me(req: CallMeRequest, request: Request) -> dict:
        _check_ip_limit(request)
        number = normalize_phone(req.phone)
        if number is None:
            raise _friendly(400, "Please enter a valid international number, "
                                 "for example +593987654321.")
        if not settings.enable_outbound:
            raise _friendly(503, "Phone call-back is not open yet. "
                                 "Please call the number above.")
        today = _today()
        with lock:
            if outbound_daily.get(today, 0) >= settings.max_outbound_per_day:
                raise _friendly(429, "Daily limit reached, call the number above")
            last = outbound_last.get(number, 0.0)
            if time.time() - last < OUTBOUND_COOLDOWN:
                raise _friendly(429, "Please wait a few minutes before requesting "
                                     "another call to this number.")
            outbound_last[number] = time.time()
            outbound_daily[today] = outbound_daily.get(today, 0) + 1
        if not (settings.twilio_configured and settings.public_base_url):
            raise _friendly(503, "Phone call-back opens soon.")
        placer = place_call or place_twilio_call
        try:
            placer(settings, number)
        except Exception:  # noqa: BLE001 - never leak internal details
            raise _friendly(502, "We could not place the call. Please try again later.")
        return {"detail": "We will call you once shortly. Please answer your phone."}

    @app.post("/api/browser-token")
    def browser_token(req: BrowserTokenRequest, request: Request) -> dict:
        _check_ip_limit(request)
        if not settings.enable_browser_call:
            raise _friendly(503, "Browser calls are not open yet. "
                                 "Please call the number above or use the preview chat.")
        today = _today()
        with lock:
            if browser_daily.get(today, 0) >= settings.max_browser_calls_per_day:
                raise _friendly(429, "Daily limit reached, call the number above")
            browser_daily[today] = browser_daily.get(today, 0) + 1
        if not settings.browser_call_ready:
            raise _friendly(503, "Browser calls open soon.")
        try:
            token = make_voice_token(settings, req.identity)
        except Exception:  # noqa: BLE001
            raise _friendly(502, "Browser calls are unavailable right now. "
                                 "Please call the number above.")
        return {"token": token, "expires_in": 600}

    if settings.lab_token:
        register_lab_routes(app, settings=settings, data_store=data_store,
                            session_store=session_store, runs_dir=runs_dir)

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    return app


app = create_app()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry", action="store_true",
                        help="preview mode (browser chat is always dry)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    import uvicorn

    uvicorn.run(create_app(), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
