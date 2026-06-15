"""Read every PM's ledger straight off disk to build a team-wide view.

Used by both the host's `/board` command and the conductor's `team_status` tool —
no need to wake the PM processes just to report status.
"""

from __future__ import annotations

from pathlib import Path

import datetime

from staffgent.agent.ledger import STAGES, STAGE_LABELS, Ledger, due_tag
from staffgent.common import paths
from staffgent.host import registry


def _pdate(s: str | None) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat((s or "").strip())
    except ValueError:
        return None


def team_snapshot(root: Path) -> list[dict]:
    """[{name, focus, counts:{stage:n}, items:[...]}] for every report."""
    snap = []
    for spec in registry.list_reports(root):
        items = Ledger(paths.ledger_path(root, spec.name)).items(include_closed=False)
        counts = {s: 0 for s in STAGES}
        for it in items:
            counts[it.get("stage", "backlog")] = counts.get(it.get("stage", "backlog"), 0) + 1
        snap.append({"name": spec.name, "focus": spec.focus, "counts": counts, "items": items})
    return snap


def render_team_board(root: Path) -> str:
    snap = team_snapshot(root)
    if not snap:
        return "no staff found under staff/."
    namew = max(8, max(len(p["name"]) for p in snap))
    header = f"  {'PM':<{namew}}  " + "".join(f"{STAGE_LABELS[s]:>9}" for s in STAGES) + f"{'OPEN':>9}"
    rule = "  " + "─" * (len(header) - 2)
    lines = [header, rule]
    totals = {s: 0 for s in STAGES}
    grand = 0
    for pm in snap:
        cells = ""
        row_total = 0
        for s in STAGES:
            n = pm["counts"].get(s, 0)
            totals[s] += n
            row_total += n
            cells += f"{(str(n) if n else '·'):>9}"
        grand += row_total
        lines.append(f"  {pm['name']:<{namew}}  {cells}{row_total:>9}")
    lines.append(rule)
    tcells = "".join(f"{totals[s]:>9}" for s in STAGES)
    lines.append(f"  {'TOTAL':<{namew}}  {tcells}{grand:>9}")
    return "\n".join(lines)


def render_due(root, days: int = 7, today: datetime.date | None = None) -> str:
    """Team agenda: open to-dos overdue or due within `days`, plus undated ones."""
    today = today or datetime.date.today()
    dated, undated = [], []
    for spec in registry.list_reports(root):
        for t in Ledger(paths.ledger_path(root, spec.name)).todos():
            d = _pdate(t.get("due"))
            if d is None:
                undated.append((spec.name, t))
            elif (d - today).days <= days:
                dated.append((d, spec.name, t))
    if not dated and not undated:
        return "no open to-dos. 🎉"
    dated.sort(key=lambda x: x[0])
    lines = []
    if dated:
        lines.append(f"  Due within {days} days / overdue:")
        for _d, name, t in dated:
            lines.append(f"    {name:<8} {t['text']}{due_tag(t.get('due', ''), today)}")
    if undated:
        lines.append(("\n" if dated else "") + "  No deadline set:")
        for name, t in undated:
            lines.append(f"    {name:<8} {t['text']}")
    return "\n".join(lines)
