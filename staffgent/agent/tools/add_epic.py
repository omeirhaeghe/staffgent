"""`add_epic` — attach the delivery epic for a roadmap item to that item."""

from __future__ import annotations

from staffgent.agent.ledger import Ledger

SCHEMA = {
    "name": "add_epic",
    "description": (
        "Attach an epic to a roadmap item — the primary epic you created to deliver it "
        "(after the PRD and user-story breakdown). The first epic on an item is marked "
        "primary. Record the tracker key/link if it lives in Linear/Jira."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "item_id": {"type": "string", "description": "The ledger item id, e.g. 't3'."},
            "title": {"type": "string", "description": "Epic title."},
            "key": {"type": "string", "description": "Tracker key, e.g. 'PROJ-1234' (optional)."},
            "link": {"type": "string", "description": "URL to the epic in Linear/Jira (optional)."},
            "status": {"type": "string", "description": "Epic status, e.g. 'draft', 'in progress', 'done' (optional)."},
            "note": {"type": "string", "description": "Optional note recorded on the item."},
        },
        "required": ["item_id", "title"],
    },
}


def handler(ctx, item_id: str, title: str, key: str = "", link: str = "",
            status: str = "", note: str = "") -> str:
    item, epic = Ledger(ctx.ledger_path).add_epic(
        item_id, title=title, key=key, link=link, status=status, note=note
    )
    if not item:
        return f"ERROR: no item with id '{item_id}'."
    tag = " (primary)" if epic["primary"] else ""
    keytag = f" · {epic['key']}" if epic.get("key") else ""
    return f"Attached epic {epic['id']}{tag} '{epic['title']}'{keytag} to {item_id} '{item['title']}'."
