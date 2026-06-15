"""`complete_todo` — mark a to-do / action item done."""

from __future__ import annotations

from staffgent.agent.ledger import Ledger

SCHEMA = {
    "name": "complete_todo",
    "description": "Mark one of your to-do / action items done by its id (e.g. 'd2').",
    "input_schema": {
        "type": "object",
        "properties": {"id": {"type": "string", "description": "The to-do id, e.g. 'd2'."}},
        "required": ["id"],
    },
}


def handler(ctx, id: str) -> str:
    todo = Ledger(ctx.ledger_path).complete_todo(id)
    if not todo:
        return f"ERROR: no to-do with id '{id}'."
    return f"Completed to-do {todo['id']}: {todo['text']}"
