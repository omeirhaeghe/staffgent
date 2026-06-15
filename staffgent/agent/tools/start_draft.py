"""`start_draft` — write a draft deliverable (PRD / one-pager) to a markdown file.

The PM authors the content (ideally after loading the relevant skill) and this tool
persists it under `drafts/<pm>/<slug>.md`, then links it back to a ledger item.
"""

from __future__ import annotations

import re

from staffgent.agent.ledger import Ledger

SCHEMA = {
    "name": "start_draft",
    "description": (
        "Write a draft deliverable (a PRD, one-pager, KPI plan, etc.) to a markdown "
        "file your manager can open and edit. Provide the full markdown content. If "
        "you pass an item id, the draft is linked to that ledger item."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Document title (used for the filename)."},
            "content": {"type": "string", "description": "The full markdown body of the draft."},
            "item_id": {"type": "string", "description": "Optional ledger item id to attach it to."},
        },
        "required": ["title", "content"],
    },
}


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:60] or "draft"


def handler(ctx, title: str, content: str, item_id: str = "") -> str:
    folder = ctx.output_dir / ctx.agent_name
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{_slug(title)}.md"
    header = f"# {title}\n\n_Draft by {ctx.agent_name}_\n\n"
    body = content if content.lstrip().startswith("#") else header + content
    path.write_text(body)

    linked = ""
    if item_id:
        rel = path.relative_to(ctx.root) if str(path).startswith(str(ctx.root)) else path
        item = Ledger(ctx.ledger_path).update(item_id, draft=str(rel), note=f"drafted: {title}")
        linked = f" and linked to {item_id}" if item else f" (no item '{item_id}' to link)"
    return f"Wrote draft to {path} ({len(body)} chars){linked}."
