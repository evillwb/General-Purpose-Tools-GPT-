"""Default paths and the local settings vault (SQLite in WAL mode)."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from .vault import protect, reveal

SPOTIFY_KEYS = ("spotify_client_id", "spotify_client_secret", "spotify_access_token")
SECRETS = {*SPOTIFY_KEYS, "ai_api_key", "google_service_account_json"}
BASE_DIR = Path(__file__).resolve().parent.parent

IS_WINDOWS = sys.platform == "win32"

PROVIDER_URLS = {
    "ollama": (os.getenv("GPT_HUB_AI_URL", "http://127.0.0.1:11434/v1")),
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "nim": "https://integrate.api.nvidia.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "custom": "",
}

DEFAULTS = {
    **dict.fromkeys(SPOTIFY_KEYS, ""),
    "ai_provider": "ollama",
    "ai_base_url": PROVIDER_URLS["ollama"],
    "ai_model": "",
    "whisper_model": os.getenv("GPT_HUB_WHISPER", "tiny"),
    "whisper_device": os.getenv("GPT_HUB_WHISPER_DEVICE", "auto"),
    "ai_api_key": "",
    "google_service_account_json": "",
}


def default_data_dir() -> Path:
    override = os.environ.get("GPT_HUB_DATA")
    return Path(override).resolve() if override else BASE_DIR / "data"


def default_scratch_dir() -> Path:
    override = os.environ.get("GPT_HUB_TMP")
    if override:
        return Path(override).resolve()
    return BASE_DIR / "tmp"


class SettingsStore:
    def __init__(self, data_dir: Path) -> None:
        data_dir.mkdir(parents=True, exist_ok=True)
        self.path = data_dir / "settings.db"
        with closing(self._connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS settings "
                "(key TEXT PRIMARY KEY, value TEXT NOT NULL)"
            )
            if IS_WINDOWS:
                for key, v in db.execute("SELECT key,value FROM settings").fetchall():
                    if key in SECRETS and v and not v.startswith("dpapi:"):
                        db.execute(
                            "UPDATE settings SET value=? WHERE key=? AND value=?",
                            (protect(v), key, v),
                        )
        if not IS_WINDOWS:
            self.path.chmod(0o600)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA journal_mode=WAL")
        return db

    def journal_mode(self) -> str:
        with closing(self._connect()) as db:
            return db.execute("PRAGMA journal_mode").fetchone()[0]

    def all(self) -> dict[str, str]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT key, value FROM settings").fetchall()
        return {
            **DEFAULTS,
            **{
                k: reveal(v) if IS_WINDOWS and k in SECRETS else v
                for k, v in rows
                if k in DEFAULTS
            },
        }

    def get(self, key: str) -> str:
        return self.all()[key]

    def update(self, values: dict[str, str]) -> None:
        unknown = set(values) - set(DEFAULTS)
        if unknown:
            raise KeyError(f"Unknown settings: {sorted(unknown)}")
        with closing(self._connect()) as db, db:
            if "ai_base_url" in values and "ai_api_key" not in values:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT value FROM settings WHERE key='ai_base_url'"
                ).fetchone()
                if values["ai_base_url"] != (
                    row[0] if row else DEFAULTS["ai_base_url"]
                ):
                    values = {**values, "ai_api_key": ""}
            db.executemany(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                [
                    (k, protect(v) if IS_WINDOWS and k in SECRETS and v else v)
                    for k, v in values.items()
                ],
            )

    def public(self) -> dict:
        """Settings for the browser. Stored secrets are never returned."""
        values = self.all()
        for field in SPOTIFY_KEYS:
            values[field + "_set"] = bool(values.pop(field))
        key = values.pop("ai_api_key")
        account = values.pop("google_service_account_json")
        try:
            info = json.loads(account) if account else {}
        except json.JSONDecodeError:
            info = {}
        return {
            **values,
            "ai_api_key_set": bool(key),
            "ai_api_key_hint": f"...{key[-4:]}" if len(key) >= 12 else "",
            "google_service_account_set": bool(account),
            "google_service_account_email": (
                info.get("client_email", "") if isinstance(info, dict) else ""
            ),
            "providers": PROVIDER_URLS,
        }


class SettingsUpdate(BaseModel):
    """Omitted fields stay unchanged. An empty string clears a field."""

    model_config = ConfigDict(extra="forbid")

    spotify_client_id: str | None = None
    spotify_client_secret: str | None = None
    spotify_access_token: str | None = None
    ai_provider: str | None = None
    ai_base_url: str | None = None
    ai_model: str | None = None
    whisper_model: str | None = None
    whisper_device: str | None = None
    ai_api_key: str | None = None
    google_service_account_json: str | None = None


def validate_update(update: SettingsUpdate) -> dict[str, str]:
    values = {k: v.strip() for k, v in update.model_dump().items() if v is not None}
    from .compute import validate_options

    try:
        validate_options(
            "whisper", {k[8:]: v for k, v in values.items() if k.startswith("whisper_")}
        )
    except ValueError as exc:
        raise HTTPException(422, "Unsupported Whisper option.") from exc
    for field in SPOTIFY_KEYS:
        value = values.get(field, "")
        if len(value) > 4096 or (
            value and (not value.isascii() or not value.isprintable())
        ):
            raise ValueError("Invalid Spotify credential.")
    provider = values.get("ai_provider")
    if provider is not None:
        if provider not in PROVIDER_URLS:
            raise ValueError(f"Unknown AI provider: {provider}")
        if not values.get("ai_base_url") and PROVIDER_URLS[provider]:
            values["ai_base_url"] = PROVIDER_URLS[provider]
    if "ai_base_url" in values:
        url = values["ai_base_url"].rstrip("/") or DEFAULTS["ai_base_url"]
        parts = urlsplit(url)
        if (
            parts.scheme not in {"http", "https"}
            or not parts.hostname
            or parts.username is not None
            or parts.query
            or parts.fragment
        ):
            raise ValueError("The AI endpoint must be a full http:// or https:// URL.")
        values["ai_base_url"] = url
    account = values.get("google_service_account_json")
    if account:
        try:
            data = json.loads(account)
        except json.JSONDecodeError as exc:
            raise ValueError("The Google service account is not valid JSON.") from exc
        if (
            not isinstance(data, dict)
            or data.get("type") != "service_account"
            or not data.get("client_email")
            or not data.get("private_key")
        ):
            raise ValueError("This JSON is not a Google service account key.")
    return values


router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def read_settings(request: Request) -> dict:
    return request.app.state.settings.public()


@router.put("")
def write_settings(update: SettingsUpdate, request: Request) -> dict:
    try:
        values = validate_update(update)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    request.app.state.settings.update(values)
    return request.app.state.settings.public()


@router.post("/test-ai")
async def test_ai(request: Request):
    from .ai import AIClient
    from .queue import ToolError

    start = time.monotonic()
    models = []
    error = None
    try:
        models = await AIClient(request.app.state.settings).models()
    except (ToolError, OSError, ValueError) as exc:
        error = str(exc) if isinstance(exc, ToolError) else "Cannot read AI settings."
    return dict(
        ok=error is None,
        latency_ms=round((time.monotonic() - start) * 1000),
        models=models,
        error=error,
    )
