"""`list_items` — read this PM's current portfolio from the ledger."""

from __future__ import annotations

from staffgent.agent.ledger import Ledger, STAGES, render_board, render_todos

SCHEMA = {
    "name": "list_items",
    "description": (
        "List your current work items from your ledger, grouped by stage. Always "
        "use this to answer status questions — never guess. Optionally filter by "
        "stage, or include closed items for a retrospective."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "stage": {"type": "string", "enum": STAGES, "description": "Only this stage (optional)."},
            "include_closed": {"type": "boolean", "description": "Include shipped/dropped items."},
        },
    },
}


def handler(ctx, stage: str = "", include_closed: bool = False) -> str:
    led = Ledger(ctx.ledger_path)
    items = led.items(include_closed=include_closed)
    if stage:
        items = [it for it in items if it.get("stage") == stage]
    if not items:
        return "  (no matching items)"

    open_items = [it for it in items if not it.get("closed")]
    out = [render_board(open_items)]

    closed = [it for it in items if it.get("closed")]
    if closed:
        out.append("\n  ✓ Closed: " + ", ".join(f"{it['id']} {it['title']}" for it in closed))

    noted = [it for it in items if it.get("notes")]
    if noted:
        out.append("\n  Latest notes:")
        for it in noted:
            out.append(f"      {it['id']:<4} {it['notes'][-1]}")

    todos = led.todos()
    if todos:
        out.append("\n  To-dos (deadline-bearing, off-roadmap):")
        out.append(render_todos(todos))
    return "\n".join(out)
