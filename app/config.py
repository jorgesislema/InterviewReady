"""Configuration loaded from ``.env`` (see ``.env.example``).

Values are exposed through :class:`Settings`. Real model calls require
``LLM_BASE_URL``, ``LLM_API_KEY`` and the model name for the requested role;
``validate_model_config`` raises a clear error listing what is missing.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent

ROLE_ENV_VARS = {
    "agent": "LLM_MODEL_AGENT",
    "user_sim": "LLM_MODEL_USER_SIM",
    "judge": "LLM_MODEL_JUDGE",
}


def _bool(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(value: str | None, default: int) -> int:
    try:
        return int(value) if value else default
    except ValueError:
        return default


def _path(value: str | None, default: str) -> Path:
    p = Path(value) if value else Path(default)
    return p if p.is_absolute() else ROOT / p


@dataclass
class Settings:
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model_agent: str = ""
    llm_model_user_sim: str = ""
    llm_model_judge: str = ""
    max_model_calls_per_run: int = 60
    max_model_calls_total: int = 500
    max_tokens_per_reply: int = 150
    require_approval_for_model_calls: bool = True
    data_dir: Path = ROOT / "data" / "database" / "curated"
    sqlite_path: Path = ROOT / "data" / "runs" / "interviewready.sqlite"
    log_dir: Path = ROOT / "logs"
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""
    twilio_relay_url: str = ""
    twilio_api_key_sid: str = ""
    twilio_api_key_secret: str = ""
    twilio_twiml_app_sid: str = ""
    enable_outbound: bool = False
    max_outbound_per_day: int = 10
    enable_browser_call: bool = False
    max_browser_calls_per_day: int = 10
    public_base_url: str = ""
    lab_token: str = ""

    @property
    def twilio_configured(self) -> bool:
        return bool(self.twilio_account_sid and self.twilio_auth_token
                    and self.twilio_phone_number)

    @property
    def browser_call_ready(self) -> bool:
        return bool(self.enable_browser_call and self.twilio_configured
                    and self.twilio_api_key_sid and self.twilio_api_key_secret
                    and self.twilio_twiml_app_sid)

    def model_for_role(self, role: str) -> str:
        return {
            "agent": self.llm_model_agent,
            "user_sim": self.llm_model_user_sim,
            "judge": self.llm_model_judge,
        }.get(role, "")

    def missing_model_config(self, role: str | None = None) -> list[str]:
        missing = []
        if not self.llm_base_url:
            missing.append("LLM_BASE_URL")
        if not self.llm_api_key:
            missing.append("LLM_API_KEY")
        if role is not None:
            var = ROLE_ENV_VARS.get(role)
            if var and not self.model_for_role(role):
                missing.append(var)
        return missing

    def validate_model_config(self, role: str | None = None) -> None:
        missing = self.missing_model_config(role)
        if missing:
            raise RuntimeError(
                "Missing model configuration in .env: " + ", ".join(missing)
                + ". Copy values from .env.example and fill them in .env "
                "(never commit .env)."
            )


def load_settings(env_file: Path | None = None) -> Settings:
    """Load settings from ``.env`` (repo root by default) and the environment."""
    load_dotenv(env_file or (ROOT / ".env"), override=False)
    get = os.environ.get
    return Settings(
        llm_base_url=(get("LLM_BASE_URL") or "").strip(),
        llm_api_key=(get("LLM_API_KEY") or "").strip(),
        llm_model_agent=(get("LLM_MODEL_AGENT") or "").strip(),
        llm_model_user_sim=(get("LLM_MODEL_USER_SIM") or "").strip(),
        llm_model_judge=(get("LLM_MODEL_JUDGE") or "").strip(),
        max_model_calls_per_run=_int(get("MAX_MODEL_CALLS_PER_RUN"), 60),
        max_model_calls_total=_int(get("MAX_MODEL_CALLS_TOTAL"), 500),
        max_tokens_per_reply=_int(get("MAX_TOKENS_PER_REPLY"), 150),
        require_approval_for_model_calls=_bool(
            get("REQUIRE_APPROVAL_FOR_MODEL_CALLS"), True),
        data_dir=_path(get("DATA_DIR"), "data/database/curated"),
        sqlite_path=_path(get("SQLITE_PATH"), "data/runs/interviewready.sqlite"),
        log_dir=_path(get("LOG_DIR"), "logs"),
        twilio_account_sid=(get("TWILIO_ACCOUNT_SID") or "").strip(),
        twilio_auth_token=(get("TWILIO_AUTH_TOKEN") or "").strip(),
        twilio_phone_number=(get("TWILIO_PHONE_NUMBER") or "").strip(),
        twilio_relay_url=(get("TWILIO_RELAY_URL") or "").strip(),
        twilio_api_key_sid=(get("TWILIO_API_KEY_SID") or "").strip(),
        twilio_api_key_secret=(get("TWILIO_API_KEY_SECRET") or "").strip(),
        twilio_twiml_app_sid=(get("TWILIO_TWIML_APP_SID") or "").strip(),
        enable_outbound=_bool(get("ENABLE_OUTBOUND"), False),
        max_outbound_per_day=_int(get("MAX_OUTBOUND_PER_DAY"), 10),
        enable_browser_call=_bool(get("ENABLE_BROWSER_CALL"), False),
        max_browser_calls_per_day=_int(get("MAX_BROWSER_CALLS_PER_DAY"), 10),
        public_base_url=(get("PUBLIC_BASE_URL") or "").strip().rstrip("/"),
        lab_token=(get("LAB_TOKEN") or "").strip(),
    )
