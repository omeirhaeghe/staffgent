---
name: backlog-scrub
description: Tidy and reconcile your backlog — dedupe, re-stage, set releases, and spot cross-PM conflicts.
---

# Backlog scrub

Call `scrub_backlog` first — it returns your open items, likely duplicate pairs, and
other PMs' open items. Then work through these passes and apply changes with your
ledger tools. Be decisive but conservative: when unsure whether to merge or close,
flag it instead of destroying information.

## 1. Dedupe / merge
- True duplicates or one item subsumed by another: keep the clearest one, `close_item`
  the rest with a note `merged into tX`.
- Near-duplicates that are genuinely distinct: don't merge — rename for clarity with
  `update_item` so the difference is obvious.

## 2. Re-stage
- Move each item to the stage that matches reality (backlog/define/prove/ship):
  actively scoping → `define`; validating with data/experiments → `prove`; building →
  `ship`.
- Stale items nobody will pick up: `close_item` with a reason.

## 3. Release alignment
- Every `prove`/`ship` item should carry a target release (`update_item release=R?`).
- `backlog`/`define` items can stay unscheduled until they firm up.

## 4. Cross-PM conflicts & overlaps
Compare your items against the other PMs' items in the briefing. Flag (do NOT edit
their items — surface to your manager):
- **Overlap / duplication** across PMs (two people building the same thing) — name who
  you think should own it.
- **Dependency** — your item needs theirs (or vice versa); note the direction.
- **Conflict** — incompatible directions or contention for the same surface; escalate.

## 5. Report
Summarize tightly: what you merged/closed, what you re-staged, releases you set, and
any cross-PM flags with the other PM named. Lead with anything that needs your
manager's decision.
