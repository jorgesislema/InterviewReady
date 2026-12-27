"""Thin Twilio adapter (P12).

No new conversation logic: previews call ``app.conversation.run_simulation``
exactly like the CLI. Live voice still needs the hackathon credit:

* ``GET  /health``       — liveness + whether Twilio credentials are set.
* ``POST /voice``        — Twilio webhook. Without credentials it answers
  503 with a clear message; with them it returns TwiML connecting the call
  to Conversation Relay (``TWILIO_RELAY_URL`` or this host's /twilio/relay).
* ``WS   /twilio/relay`` — Conversation Relay socket stub. It accepts the
  connection and replies honestly that the live relay agent is pending the
  credit; text previews below already exercise the same conversation code.
* ``POST /preview-call`` — JSON dry preview of one simulated call through
  the real conversation runner. Real model calls are refused here (403):
  they must go through the CLI approval flow (``approved``).

Run:  uvicorn app.twilio_adapter:app --port 8000
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel

from app.config import ROOT, Settings, load_settings
from app.conversation import run_simulation
from app.data_store import DataStore
from app.llm_client import LLMClient
from app.session_store import SessionStore


class PreviewRequest(BaseModel):
    mode: str = "candidate"
    profile: str = "weak"
    category: str = "system_design"
    level: str = "intermediate"
    seed: int | None = None
    dry: bool = True


def create_app(settings: Settings | None = None,
               data_store: DataStore | None = None,
               session_store: SessionStore | None = None,
               runs_dir: Path | None = None) -> FastAPI:
    settings = settings or load_settings()
    data_store = data_store or DataStore(settings.data_dir)
    session_store = session_store or SessionStore(settings.sqlite_path)
    runs_dir = runs_dir or (ROOT / "data" / "runs")

    app = FastAPI(title="InterviewReady Twilio adapter")

    @app.get("/health")
    def health() -> dict:
        return {"ok": True,
                "twilio_configured": settings.twilio_configured,
                "relay_configured": bool(settings.twilio_relay_url)}

    @app.post("/voice")
    def voice(request: Request) -> Response:
        if not settings.twilio_configured:
            return PlainTextResponse(
                "Twilio is not configured yet (waiting for hackathon credit).",
                status_code=503)
        relay = settings.twilio_relay_url or \
            f"wss://{request.headers.get('host', 'localhost')}/twilio/relay"
        twiml = ('<?xml version="1.0" encoding="UTF-8"?>'
                 "<Response><Connect>"
                 f'<ConversationRelay url="{relay}"/>'
                 "</Connect></Response>")
        return Response(content=twiml, media_type="application/xml")

    @app.websocket("/twilio/relay")
    async def relay(ws: WebSocket) -> None:
        await ws.accept()
        try:
            while True:
                msg = await ws.receive_json()
                if msg.get("type") in ("setup", "prompt"):
                    await ws.send_json({
                        "type": "text",
                        "token": "This practice line is not live yet: the "
                                 "Twilio credit is still pending. You can "
                                 "preview calls over HTTP instead."})
        except Exception:  # noqa: BLE001 - client disconnects end the socket
            return

    @app.post("/preview-call")
    def preview_call(req: PreviewRequest) -> dict:
        if not req.dry:
            raise HTTPException(
                status_code=403,
                detail="Real model calls are not allowed through the HTTP "
                       "adapter; use the CLI approval flow (approved).")
        try:
            result = run_simulation(
                mode=req.mode, profile=req.profile, category=req.category,
                level=req.level, dry=True, seed=req.seed, settings=settings,
                data_store=data_store, session_store=session_store,
                client=LLMClient(settings, dry=True), runs_dir=runs_dir)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        call = result["call"]
        return {"run_id": result["run_id"],
                "session_id": result["session_id"],
                "mode": req.mode, "profile": req.profile,
                "category": req.category, "level": req.level,
                "turns": len(call["turns"]),
                "report": call.get("report", {})}

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
