"""Tool discovery and per-PM assembly.

A *client tool* is any module under `staffgent/agent/tools/` exposing a `SCHEMA`
dict and a `handler(ctx, **input)` callable. A *server tool* (`web_search`) is run
by Anthropic, so it has a schema but no local handler.

`assemble(spec)` turns a PM's config into the `(tools, handlers)` pair the loop
passes to `messages.create` and dispatches against.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any, Callable

from staffgent.agent.config import AgentSpec

# Server-side tools: schema only, the provider runs them.
SERVER_TOOLS: dict[str, dict[str, Any]] = {
    "web_search": {"type": "web_search_20250305", "name": "web_search", "max_uses": 5},
}

_NON_TOOL_MODULES = {"__init__", "registry", "context"}
_TOOLS_PKG = "staffgent.agent.tools"
_TOOLS_DIR = Path(__file__).resolve().parent


class DiscoveredTool:
    def __init__(self, name: str, schema: dict, handler: Callable):
        self.name = name
        self.schema = schema
        self.handler = handler


def discover() -> dict[str, DiscoveredTool]:
    """All client tools currently on disk."""
    found: dict[str, DiscoveredTool] = {}
    for path in sorted(_TOOLS_DIR.glob("*.py")):
        stem = path.stem
        if stem in _NON_TOOL_MODULES or stem.startswith("_"):
            continue
        try:
            mod = importlib.import_module(f"{_TOOLS_PKG}.{stem}")
        except Exception as exc:  # noqa: BLE001
            print(f"[registry] failed to import {stem}: {exc}", flush=True)
            continue
        schema = getattr(mod, "SCHEMA", None)
        handler = getattr(mod, "handler", None)
        if not isinstance(schema, dict) or not callable(handler):
            continue
        name = schema.get("name", stem)
        found[name] = DiscoveredTool(name, schema, handler)
    return found


def assemble(spec: AgentSpec) -> tuple[list[dict], dict[str, Callable]]:
    """Build the (tools, handlers) for one PM from its config."""
    discovered = discover()
    tools: list[dict] = []
    handlers: dict[str, Callable] = {}
    seen: set[str] = set()

    for name in spec.tools:
        if name in seen:
            continue
        if name in SERVER_TOOLS:
            tools.append(SERVER_TOOLS[name])
            seen.add(name)
        elif name in discovered:
            t = discovered[name]
            tools.append(t.schema)
            handlers[t.name] = t.handler
            seen.add(name)
        else:
            print(f"[registry] PM '{spec.name}': unknown tool '{name}'", flush=True)

    return tools, handlers
