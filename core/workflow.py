"""Run several tools in a row, feeding each step the previous step's files."""
from __future__ import annotations

from typing import Any

from .queue import FileRef, JobContext, ToolError
from .registry import Registry, Tool

MAX_STEPS = 12


def parse_steps(registry: Registry, raw: Any) -> list[tuple[Tool, dict[str, Any]]]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_STEPS:
        raise ToolError(f"A workflow needs between 1 and {MAX_STEPS} steps.")
    steps = []
    for number, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise ToolError(f"Step {number} is not valid.")
        tool = registry.tools.get(str(item.get("tool", "")))
        if tool is None:
            raise ToolError(f"Step {number} uses an unknown tool.")
        params = item.get("params") or {}
        if not isinstance(params, dict):
            raise ToolError(f"Step {number} has invalid options.")
        steps.append((tool, params))
    return steps


async def run_workflow(
    context: JobContext,
    files: list[FileRef],
    steps: list[tuple[Tool, dict[str, Any]]],
) -> None:
    current = files
    for index, (tool, params) in enumerate(steps):
        batches = [current] if tool.multiple else [[item] for item in current]
        context.outputs = []
        for part, batch in enumerate(batches):
            position = index + part / len(batches)
            following = index + (part + 1) / len(batches)
            context.set_range(100 * position / len(steps), 100 * following / len(steps))
            context.progress(0, f"Step {index + 1} of {len(steps)}: {tool.name}")
            try:
                tool.check_files(batch)
                await tool.handler(context, batch, dict(params))
            except ToolError as exc:
                raise ToolError(f"Step {index + 1} ({tool.name}): {exc}") from exc
        if not context.outputs and index < len(steps) - 1:
            raise ToolError(
                f"Step {index + 1} ({tool.name}) produced no file for the next step."
            )
        current = list(context.outputs)
