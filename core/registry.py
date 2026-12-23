"""Tool registry and automatic discovery of modules in routers/."""
from __future__ import annotations

import importlib
import logging
import pkgutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI

from .queue import FileRef, JobContext, ToolError

log = logging.getLogger("gpt_hub.registry")
Handler = Callable[[JobContext, list[FileRef], dict[str, Any]], Awaitable[None]]


@dataclass
class Tool:
    id: str
    name: str
    category: str
    description: str
    handler: Handler
    accept: tuple[str, ...] = (".pdf",)
    multiple: bool = False
    min_files: int = 1
    fields: list[dict[str, Any]] = field(default_factory=list)
    requires: tuple[str, ...] = ()

    def public(self, tools: dict[str, str | None]) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "description": self.description,
            "accept": list(self.accept),
            "multiple": self.multiple,
            "min_files": self.min_files,
            "fields": self.fields,
            "missing": [name for name in self.requires if not tools.get(name)],
        }

    def check_files(self, files: list[FileRef]) -> None:
        if len(files) < self.min_files:
            raise ToolError(f"{self.name} needs at least {self.min_files} file(s).")
        if len(files) > 1 and not self.multiple:
            raise ToolError(f"{self.name} takes one file at a time.")
        for item in files:
            if self.accept and item.path.suffix.lower() not in self.accept:
                raise ToolError(
                    f"{self.name} cannot read {item.name}. "
                    f"Accepted types: {', '.join(self.accept)}"
                )


class Registry:
    def __init__(self) -> None:
        self.tools: dict[str, Tool] = {}
        self.errors: dict[str, str] = {}

    def add(self, tool: Tool) -> None:
        if tool.id in self.tools:
            raise ValueError(f"Duplicate tool id: {tool.id}")
        self.tools[tool.id] = tool

    def load(self, app: FastAPI, package: str = "routers") -> None:
        """Import every module in the package.

        A module may define TOOLS (a list of Tool), router (an APIRouter), or both.
        One broken module is reported in /api/health and the rest still load.
        """
        root = importlib.import_module(package)
        for info in sorted(pkgutil.iter_modules(root.__path__), key=lambda m: m.name):
            if info.name.startswith("_"):
                continue
            name = f"{package}.{info.name}"
            try:
                module = importlib.import_module(name)
                for tool in getattr(module, "TOOLS", []):
                    self.add(tool)
                if getattr(module, "router", None) is not None:
                    app.include_router(module.router)
            except Exception as exc:
                log.exception("Could not load %s", name)
                self.errors[name] = f"{type(exc).__name__}: {exc}"
