"""Small client for OpenAI-compatible chat endpoints."""

from __future__ import annotations

import asyncio
import math
import re
import time
from email.utils import parsedate_to_datetime

import httpx

from .diagnostics import clean
from .queue import ToolError
from .settings import SettingsStore

_THINK = re.compile(r"<think>.*?(?:</think>|$)", re.DOTALL | re.I)


def split_text(text: str, limit: int = 6000) -> list[str]:
    """Split text into chunks of at most `limit` characters, on line ends if possible."""
    chunks: list[str] = []
    rest = text.strip()
    while len(rest) > limit:
        cut = max(rest.rfind("\n", 0, limit), rest.rfind(". ", 0, limit) + 1)
        if cut < limit // 2:
            cut = limit
        chunks.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    if rest:
        chunks.append(rest)
    return chunks


class AIClient:
    def __init__(self, settings: SettingsStore) -> None:
        values = settings.all()
        self.base = values["ai_base_url"].rstrip("/")
        self.model = values["ai_model"]
        self.headers = {}
        if values["ai_api_key"]:
            self.headers["Authorization"] = f"Bearer {values['ai_api_key']}"

    _http = None

    async def __aenter__(self):
        self._http = httpx.AsyncClient()
        return self

    async def __aexit__(self, *args):
        await self._http.aclose()
        self._http = None

    async def _request(self, method, path, timeout, **extra):
        if self._http is None:
            async with self:
                return await self._request(method, path, timeout, **extra)
        for attempt in range(3):
            try:
                response = await self._http.request(
                    method,
                    self.base + path,
                    headers=self.headers,
                    timeout=httpx.Timeout(timeout, connect=10),
                    **extra,
                )
            except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
                raise ToolError("Could not reach the AI endpoint.") from exc
            if attempt == 2 or response.status_code not in {429, 502, 503, 504}:
                break
            delay = 2**attempt
            hint = response.headers.get("Retry-After")
            if hint:
                try:
                    delay = float(hint)
                except ValueError:
                    try:
                        delay = parsedate_to_datetime(hint).timestamp() - time.time()
                    except (TypeError, ValueError, OverflowError):
                        pass
            if not math.isfinite(delay) or delay > 30:
                break
            await asyncio.sleep(max(0, delay))
        if response.is_error:
            try:
                reason = response.json()["error"]["message"]
            except (ValueError, KeyError, TypeError):
                reason = ""
            if not isinstance(reason, str):
                reason = ""
            if self.headers:
                reason = reason.replace(self.headers["Authorization"][7:], "[redacted]")
            raise ToolError(
                f"AI endpoint returned {response.status_code}. "
                + clean(_THINK.sub("", reason))[:200]
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise ToolError("The AI endpoint did not return JSON.") from exc
        if not isinstance(data, dict):
            raise ToolError("Unexpected AI response.")
        return data

    async def models(self) -> list[str]:
        data = await self._request("GET", "/models", 15)
        if not isinstance(data.get("data"), list):
            raise ToolError("Invalid model list.")
        return [
            item["id"]
            for item in data["data"]
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        ]

    async def chat(self, system: str, user: str, timeout: float = 600) -> str:
        if not self.model:
            names = [
                name for name in await self.models() if "embed" not in name.lower()
            ]
            if not names:
                raise ToolError("No AI model is available. Choose one in Settings.")
            self.model = names[0]
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.2,
            "stream": False,
        }
        data = await self._request("POST", "/chat/completions", timeout, json=body)
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise ToolError("The AI endpoint sent an unexpected reply.") from exc
        if not isinstance(text, str):
            raise ToolError("Invalid AI content.")
        text = _THINK.sub("", text).strip()
        if not text:
            raise ToolError("The AI model returned an empty reply.")
        return text
