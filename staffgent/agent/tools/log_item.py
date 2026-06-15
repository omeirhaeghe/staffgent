"""`log_item` — capture a new work item into this PM's ledger."""

from __future__ import annotations

from staffgent.agent.ledger import Ledger, STAGES, render_board

SCHEMA = {
    "name": "log_item",
    "description": (
        "Log a NEW work item (an idea, assignment, or initiative your manager gave "
        "you) into your ledger. Do this whenever you're handed something new. "
        "Returns the item's id."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Short title of the item."},
            "stage": {
                "type": "string",
                "enum": STAGES,
                "description": "Funnel stage. Raw ideas → backlog; actively scoping → define.",
            },
            "kind": {
                "type": "string",
                "description": "Optional tag, e.g. 'feature', 'experiment', 'research', 'bug'.",
            },
            "release": {
                "type": "string",
                "description": "Target release this item is aimed at, e.g. 'R4' or 'Q2' (optional).",
            },
            "note": {"type": "string", "description": "Optional first note / context."},
        },
        "required": ["title"],
    },
}


def handler(ctx, title: str, stage: str = "backlog", kind: str = "",
            note: str = "", release: str = "") -> str:
    led = Ledger(ctx.ledger_path)
    item = led.add(title=title, stage=stage, kind=kind, note=note, release=release)
    rel = f" · {item['release']}" if item.get("release") else ""
    board = render_board(led.items())
    return f"Logged {item['id']} '{item['title']}' in {item['stage']}{rel}.\n\nYour board:\n{board}"
