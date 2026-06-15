"""`update_item` — move an item's stage, rename it, or add a progress note."""

from __future__ import annotations

from staffgent.agent.ledger import Ledger, STAGES

SCHEMA = {
    "name": "update_item",
    "description": (
        "Update an existing ledger item by id: move it to a new stage, add a "
        "progress note, or rename it. Use this whenever work moves forward."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "id": {"type": "string", "description": "The item id, e.g. 't3'."},
            "stage": {"type": "string", "enum": STAGES, "description": "New stage (optional)."},
            "release": {"type": "string", "description": "Target release, e.g. 'R4' or 'Q2' (optional)."},
            "note": {"type": "string", "description": "A short progress note (optional)."},
            "title": {"type": "string", "description": "Rename the item (optional)."},
        },
        "required": ["id"],
    },
}


def handler(ctx, id: str, stage: str = "", note: str = "", title: str = "", release: str = "") -> str:
    led = Ledger(ctx.ledger_path)
    item = led.update(id, stage=stage or None, note=note or None,
                      title=title or None, release=release or None)
    if not item:
        return f"ERROR: no item with id '{id}'."
    rel = f" · {item['release']}" if item.get("release") else ""
    return f"Updated {item['id']} → stage={item['stage']}{rel}, title='{item['title']}'."
