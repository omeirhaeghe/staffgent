"""`close_item` — retire a shipped or dropped item so the board stays clean."""

from __future__ import annotations

from staffgent.agent.ledger import Ledger

SCHEMA = {
    "name": "close_item",
    "description": "Close a ledger item once it has shipped or been dropped. Keeps your board focused.",
    "input_schema": {
        "type": "object",
        "properties": {
            "id": {"type": "string", "description": "The item id, e.g. 't3'."},
            "note": {"type": "string", "description": "Optional reason / outcome."},
        },
        "required": ["id"],
    },
}


def handler(ctx, id: str, note: str = "") -> str:
    led = Ledger(ctx.ledger_path)
    item = led.close(id, note=note)
    if not item:
        return f"ERROR: no item with id '{id}'."
    return f"Closed {item['id']} '{item['title']}'."
