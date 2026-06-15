"""`update_epic` — update an epic attached to a roadmap item (status, key, link…)."""

from __future__ import annotations

from staffgent.agent.ledger import Ledger

SCHEMA = {
    "name": "update_epic",
    "description": "Update an epic on a roadmap item by item id + epic id — e.g. set its status, tracker key, link, or make it the primary epic.",
    "input_schema": {
        "type": "object",
        "properties": {
            "item_id": {"type": "string", "description": "The ledger item id, e.g. 't3'."},
            "epic_id": {"type": "string", "description": "The epic id, e.g. 'e1'."},
            "status": {"type": "string", "description": "New status (optional)."},
            "key": {"type": "string", "description": "Tracker key (optional)."},
            "link": {"type": "string", "description": "URL (optional)."},
            "title": {"type": "string", "description": "Rename the epic (optional)."},
            "primary": {"type": "boolean", "description": "Make this the item's primary epic (optional)."},
        },
        "required": ["item_id", "epic_id"],
    },
}


def handler(ctx, item_id: str, epic_id: str, status: str = "", key: str = "",
            link: str = "", title: str = "", primary: bool = False) -> str:
    item, epic = Ledger(ctx.ledger_path).update_epic(
        item_id, epic_id, title=title or None, key=key or None, link=link or None,
        status=status or None, primary=primary or None,
    )
    if not item:
        return f"ERROR: no item with id '{item_id}'."
    if not epic:
        return f"ERROR: item '{item_id}' has no epic '{epic_id}'."
    return f"Updated epic {epic['id']} on {item_id} → status='{epic.get('status', '')}', key='{epic.get('key', '')}'."
