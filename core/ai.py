"""Small client for OpenAI-compatible chat endpoints."""
from __future__ import annotations

import re

import httpx

from .queue import ToolError
from .settings import SettingsStore

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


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

    async def _request(self, method: str, path: str, timeout: float, **extra) -> dict:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10)) as http:
                response = await http.request(
                    method, f"{self.base}{path}", headers=self.headers, **extra
                )
        except httpx.TimeoutException as exc:
            raise ToolError(f"The AI endpoint at {self.base} timed out.") from exc
        except httpx.HTTPError as exc:
            raise ToolError(f"Could not reach the AI endpoint at {self.base}.") from exc
        if response.is_error:
            raise ToolError(
                f"The AI endpoint returned {response.status_code}."
            )
        try:
            return response.json()
        except ValueError as exc:
            raise ToolError("The AI endpoint did not return JSON.") from exc

    async def models(self) -> list[str]:
        data = await self._request("GET", "/models", 15)
        return [item["id"] for item in data.get("data") or [] if item.get("id")]

    async def chat(self, system: str, user: str, timeout: float = 600) -> str:
        if not self.model:
            names = [name for name in await self.models() if "embed" not in name.lower()]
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
        text = _THINK.sub("", text).strip()
        if not text:
            raise ToolError("The AI model returned an empty reply.")
        return text
