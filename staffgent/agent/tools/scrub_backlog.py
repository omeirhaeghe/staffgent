"""`scrub_backlog` — gather a scrub briefing so the PM can tidy and reconcile.

This tool only *gathers* (your items, likely-duplicate pairs, and other PMs' open
items for cross-team conflict detection). The actual reorganization is done by you,
the agent, afterwards with close_item / update_item — semantic dedupe and conflict
calls need judgment. Load the `backlog-scrub` skill for the method.
"""

from __future__ import annotations

import re

from staffgent.agent.ledger import Ledger
from staffgent.common import paths


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _similar(a: str, b: str) -> bool:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return False
    if na == nb or na in nb or nb in na:
        return True
    ta, tb = set(na.split()), set(nb.split())
    if not ta or not tb:
        return False
    return len(ta & tb) / len(ta | tb) >= 0.6  # token Jaccard


SCHEMA = {
    "name": "scrub_backlog",
    "description": (
        "Get a scrub briefing for your backlog: your full open-item list, likely "
        "duplicate/overlap pairs within it, and a digest of OTHER PMs' open items so "
        "you can spot cross-team overlaps and conflicts. After calling this, reorganize: "
        "merge/close duplicates with close_item, re-stage and set releases with "
        "update_item, and flag any cross-PM conflict to your manager. Load the "
        "'backlog-scrub' skill for the full method."
    ),
    "input_schema": {"type": "object", "properties": {}},
}


def handler(ctx) -> str:
    me = ctx.agent_name
    items = Ledger(ctx.ledger_path).items()
    lines = [f"BACKLOG SCRUB — {me}", ""]

    if not items:
        lines.append("Your backlog is empty — nothing to scrub.")
    else:
        lines.append(f"Your open items ({len(items)}):")
        for it in items:
            rel = f" · {it['release']}" if it.get("release") else ""
            lines.append(f"  [{it.get('stage')}] {it['id']} {it['title']}{rel}")
        dups = [
            (items[i], items[j])
            for i in range(len(items))
            for j in range(i + 1, len(items))
            if _similar(items[i]["title"], items[j]["title"])
        ]
        lines.append("")
        if dups:
            lines.append("Possible duplicates / overlaps to merge:")
            for a, b in dups:
                lines.append(f"  {a['id']} \"{a['title']}\"  ~  {b['id']} \"{b['title']}\"")
        else:
            lines.append("No obvious duplicates within your backlog.")

    # Cross-PM digest — read teammates' open items (read-only).
    peers = []
    rdir = paths.reports_dir(ctx.root)
    if rdir.is_dir():
        for child in sorted(rdir.iterdir()):
            name = child.name
            if name == me or not (child / "agent.yaml").is_file():
                continue
            for it in Ledger(paths.ledger_path(ctx.root, name)).items():
                peers.append((name, it))
    lines.append("")
    if peers:
        lines.append("Other PMs' open items (scan for overlap / conflict / dependency):")
        for name, it in peers:
            rel = f" · {it['release']}" if it.get("release") else ""
            lines.append(f"  {name}: {it['id']} {it['title']} [{it.get('stage')}{rel}]")
    else:
        lines.append("No other PM items found.")

    lines.append("")
    lines.append(
        "Now scrub: close_item duplicates (keep the clearest, note 'merged into tX'), "
        "update_item to fix stages and set releases on prove/ship items, and flag any "
        "cross-PM overlap/conflict/dependency to your manager (don't edit others' items). "
        "Then summarize what you changed."
    )
    return "\n".join(lines)
