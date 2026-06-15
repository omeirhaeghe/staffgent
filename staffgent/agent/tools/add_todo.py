"""`add_todo` — capture a deadline-bearing action item, separate from the roadmap."""

from __future__ import annotations

from staffgent.agent.ledger import Ledger, due_tag

SCHEMA = {
    "name": "add_todo",
    "description": (
        "Add a personal to-do / action item with an optional deadline — for time-boxed "
        "work that is INDEPENDENT of the product roadmap and releases (e.g. 'finish your "
        "KPIs by Friday', 'reply to legal', 'prep Monday's review'). For product/roadmap "
        "work, use log_item instead. Resolve any relative deadline ('Friday', 'EOD Wed', "
        "'next Tuesday') to an actual calendar date using today's date, and pass it as "
        "YYYY-MM-DD."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "What needs to get done."},
            "due": {"type": "string", "description": "Deadline as YYYY-MM-DD (optional)."},
        },
        "required": ["text"],
    },
}


def handler(ctx, text: str, due: str = "") -> str:
    todo = Ledger(ctx.ledger_path).add_todo(text=text, due=due)
    return f"Added to-do {todo['id']}: {todo['text']}{due_tag(todo.get('due', ''))}"
