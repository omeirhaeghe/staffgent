# Staffgent

A **configurable chief-of-staff for your product team**, run from a shell. You declare
your **product** and your **staff** once; then you talk to a Chief of Staff in plain
English. It captures your ideas, routes them to the right staff member by name, and rolls
up status across the whole team.

<p align="center">
  <img src="docs/demo.svg" alt="Staffgent demo — install, seed a team, and route work in the console" width="760">
</p>

Each staff member is an **agent PM** with its own persistent **task ledger**. Nothing
about the product, the people, or the release calendar is hard-coded — it's all config.

> Staffgent is a product- and people-agnostic productization of the same hand-written
> agent loop used in TeamsTrack: no agent framework, one process per staff member.

## Concepts

- **Your product.** A single brief (`product.md`) is the team's shared source of truth:
  vision, scope, releases, and a feature map of who owns what. The Chief of Staff keeps
  it current; you can also edit it directly.
- **Staff (PMs).** Each person is declared in `staff/<name>/agent.yaml` — a thin
  variation of one shared template. You mainly set each one's `focus`.
- **The ledger.** Every staff member keeps a structured portfolio of work items at
  `runtime/<name>/ledger.json`, moving each through a funnel:
  **Backlog → Define → Prove → Ship**. That's what makes status real and queryable.
- **Releases.** A configurable calendar — cadence, label scheme, anchor, and code-freeze
  rule — that work is targeted at (see [Configuration](#configuration)).
- **Chief of Staff.** The thing you talk to. It routes by name, dispatches work, reads
  every ledger to roll up status, and curates the product brief.
- **Skills.** Playbooks a PM loads on demand: `prd-writing`, `kpi-definition`,
  `press-release`, `user-stories`, `golden-tests`, `weekly-update`, and more.
- **Drafts.** When a PM "starts a draft" it writes a markdown PRD/one-pager under
  `drafts/<name>/` and links it to the ledger item.

## Quick start

```bash
./install.sh                             # sets up a venv (or uses uv) and installs
export ANTHROPIC_API_KEY=sk-ant-...      # the chief of staff and staff call the API

# Option A — try it immediately with a generic sample team:
staffgent demo

# Option B — set up your own product & staff (guided):
staffgent init

# then launch the console:
staffgent
```

`./install.sh` uses [uv](https://docs.astral.sh/uv/) if you have it, otherwise a plain
`python3 -m venv`. Without uv, prefix the commands with `./.venv/bin/` (e.g.
`./.venv/bin/staffgent demo`) or activate the venv with `source .venv/bin/activate`.

Then just talk to it:

```text
# hand an idea to a staff member by name — they log it and can draft a one-pager
staffgent ❯ alex, let's explore self-serve onboarding. scope it and draft a PRD.

# message someone directly (shortcut)
staffgent ❯ /sam define the billing revamp and pick success metrics

# ask for status across everyone
staffgent ❯ what is the whole team working on this week?

# see the board yourself, no model call
staffgent ❯ /board
staffgent ❯ /pm alex
```

## Setup

`staffgent init` walks you through it and writes the files; `staffgent demo` seeds a
generic example you can explore and then replace. Both produce the same layout:

```text
staffgent.toml         # your product + release calendar + models
product.md             # the shared product brief
staff/<name>/agent.yaml  # one declarative spec per staff member
```

Add someone later from the console with `/hire <name> [focus…]`, or by hand:

```yaml
# staff/alex/agent.yaml
name: alex
focus: "Growth & activation"
# optional: model:, role:, profile:
```

## Configuration

`staffgent.toml` (see `staffgent.example.toml` for the annotated version):

```toml
[product]
name  = "Atlas"
brief = "product.md"

[release]
cadence = "monthly"      # weekly | monthly | quarterly | <int months> | "2w"
label   = "R{n}"         # label template; {n} = release number
anchor  = "1:2026-06"    # release <num> launches in this period
freeze  = "prior-month-end"   # or an offset before launch: "-14d" / "-2w"

[models]
chief = "claude-sonnet-4-6"
staff = "claude-sonnet-4-6"
```

The release block is what makes the calendar yours. A few shapes:

| You ship… | `cadence` | `label` | `anchor` | `freeze` |
|---|---|---|---|---|
| Monthly releases | `monthly` | `R{n}` | `1:2026-06` | `prior-month-end` |
| Quarterly | `quarterly` | `Q{n}` | `3:2026-07` | `-14d` |
| Two-week sprints | `2w` | `Sprint {n}` | `1:2026-06-01` | `0d` |

The anchor may also be overridden at runtime with `STAFFGENT_RELEASE_ANCHOR`.

## Console commands

| command | what it does |
|---|---|
| *(plain English)* | hand it to the Chief of Staff — it routes & dispatches |
| `/<name> <msg>` | message a staff member directly (e.g. `/sam ...`) |
| `/team` | roster: each person, focus, open items, in/out |
| `/board` | team dashboard — open items per person by stage |
| `/brief` | the shared product brief (compacted product memory) |
| `/pm <name>` | one person's full ledger (items, stages, drafts, notes) |
| `/due` · `/todos [name]` | deadline-bearing action items, overdue/soon |
| `/drafts [name]` | list draft deliverables produced |
| `/send <name> "<msg>" [--wait]` | explicit direct send; `--wait` blocks |
| `/status` · `/runs <name>` · `/logs <name>` | in-flight runs / history / process log |
| `/ps` | staff process status |
| `/in <name>` · `/out <name>` · `/restart <name>` | bring someone in / send them out |
| `/hire <name> [focus…]` | add a new staff member (scaffolds the yaml) |
| `/reset [chief\|all\|<name>]` | start a fresh conversation thread (ledgers kept) |
| `/help` · `/quit` | help / leave |

## How it works

```text
  HOST (console)  ──Chief of Staff (one model loop)──┐
        │  start/stop & relay over HTTP              │ routes by name, rolls up status
        ▼                                            ▼
  staff process: alex (http)   staff process: sam (http)  ...   each its own tool loop + ledger
```

- The **host** never calls the model except through the Chief of Staff. It launches one
  process per staff member and relays messages over HTTP.
- Each **staff member** runs a hand-written Anthropic Messages-API tool loop
  (`staffgent/agent/loop.py`): load conversation → call model → run tools → repeat.
- **Memory** is two layers: conversation history (`runtime/<name>/sessions/`) and the
  structured **ledger** (`runtime/<name>/ledger.json`).
- **Tools** a PM has: `log_item`, `update_item`, `list_items`, `close_item`, `add_epic`,
  `update_epic`, `add_todo`, `complete_todo`, `scrub_backlog`, `start_draft`,
  `load_skill`, and `web_search` (run server-side by Anthropic).

## Layout

```text
staffgent/host/      console, supervisor, chief-of-staff orchestrator, setup, board
staffgent/agent/     loop, server, sessions, ledger, tools  (one process per staff member)
staffgent/common/    paths, brief, releases, pricing, schemas
staffgent/config.py  loads staffgent.toml
staff/               your staff (agent.yaml each — thin template variations)
skills/              prd-writing, kpi-definition, press-release, weekly-update, …
runtime/  drafts/    per-staff state and draft deliverables (gitignored)
```

## Models

Default: `claude-sonnet-4-6` for staff and the chief of staff (set in `[models]`).
Override a single staff member's model with `model:` in their `agent.yaml`, or the
chief's with `STAFFGENT_CHIEF_MODEL`.

## Safety

Staff write files only under `drafts/` and their own ledger. `web_search` runs on
Anthropic's side. There's no shell/code execution tool in this build.

---

#ai #agents #ai-agents #anthropic #claude #claude-code #llm #llms #chief-of-staff
#product-management #productivity #cli #terminal #tui #python #devtools #automation
#multi-agent #agentic #orchestration #task-management #roadmap #opensource
