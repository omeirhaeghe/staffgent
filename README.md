<div align="center">

<img src="docs/logo.svg" alt="Staffgent" width="780">

### Your AI chief of staff for running a product team — from the terminal.

Declare your **product** and your **staff** once. Then just talk. Staffgent captures your
ideas, routes them to the right person by name, drives them through a real delivery funnel,
and rolls up status across the whole team — each teammate a persistent agent with its own
task ledger.

[![CI](https://github.com/omeirhaeghe/staffgent/actions/workflows/ci.yml/badge.svg)](https://github.com/omeirhaeghe/staffgent/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-58c4dd.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-2ec7e0.svg)](https://www.python.org)
[![Built with Claude](https://img.shields.io/badge/built%20with-Claude-8b78ff.svg)](https://www.anthropic.com)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-ff9d4d.svg)](CONTRIBUTING.md)
![Status: alpha](https://img.shields.io/badge/status-alpha-f3e9c6.svg)

[**Quickstart**](#-quickstart-30-seconds) ·
[Features](#-why-staffgent) ·
[How it works](#-how-it-works) ·
[Configuration](#-configuration) ·
[Commands](#-console-commands)

<img src="docs/demo.svg" alt="Staffgent demo — install, seed a team, route work, roll up status" width="760">

</div>

---

## The pitch

You don't manage a backlog. You manage **people who own slices of a product** — and the
real work is keeping context straight: who owns what, what stage it's in, which release it's
aimed at, what's blocked. Chat tools forget. Spreadsheets rot.

**Staffgent makes that loop a conversation.** You speak in plain English to a Chief of Staff.
It routes each idea to the right teammate, who logs it to a structured ledger
(**Backlog → Define → Prove → Ship**), aligns it to your release calendar, and reports back.
Ask *"what's everyone working on this week?"* and it reads every ledger and tells you — no
guessing, no status meeting.

It's a productized, **people- and product-agnostic** take on an internal tool — nothing is
hard-coded. Your product, your team, and your release cadence are all just config.

## ✨ Why Staffgent

|  |  |
|---|---|
| 🧭 **Plain-English orchestration** | One Chief of Staff routes ideas to the right teammate by name, dispatches work, and summarizes back. |
| 👥 **Staff as agents** | Each teammate runs as its own process with a persistent **task ledger** and memory — not a throwaway chat. |
| 📊 **A real delivery funnel** | Every item moves Backlog → Define → Prove → Ship, release-aligned, queryable as a live board. |
| 🗓️ **Configurable releases** | Monthly, quarterly, or 2-week sprints; `R{n}` / `Q{n}` / `Sprint {n}`; freeze rules — all in one config block. |
| 📝 **PM skills on demand** | PRD, KPIs, press release, user stories, golden tests, weekly update — loaded only when you ask. |
| 📄 **Polished docs, one tool** | `export_draft` turns any markdown deliverable into a real **.docx / .pptx** (also .html / .odt) via bundled pandoc — no system install. |
| 📲 **Run it from your phone** | Optional Telegram bridge: text the Chief of Staff, get replies, and any new draft lands in your chat — same routing, same ledgers. |
| 🧠 **A brief that stays current** | A shared `product.md` the chief curates from your conversations — the team's source of truth. |
| 🔗 **Linear, with attribution** | Staff create/update issues & projects in Linear via its MCP server — each under their own token, so credit is real. |
| ⚡ **Parallel by default** | Fan a request out to the whole team and every teammate works at once. |
| 🛠️ **No framework, no lock-in** | A hand-written Anthropic tool loop. Plain files you can read, edit, and commit. |

## 🚀 Quickstart (30 seconds)

```bash
git clone https://github.com/omeirhaeghe/staffgent && cd staffgent
./install.sh                              # venv (or uv) + install
export ANTHROPIC_API_KEY=sk-ant-...       # the chief of staff & staff call the API

staffgent demo                            # seed a sample team and try it instantly
staffgent                                 # ...or set up your own with: staffgent init
```

Then just type:

```text
staffgent ❯ alex, let's explore self-serve onboarding. scope it and draft a PRD.
staffgent ❯ what is the whole team working on this week?
staffgent ❯ /board
```

> `./install.sh` uses [uv](https://docs.astral.sh/uv/) if present, else a plain venv. Without
> uv, prefix commands with `./.venv/bin/` or `source .venv/bin/activate` first.

## 🧩 How it works

```text
  YOU (plain English)
        │
        ▼
  Chief of Staff  ──── one model loop: routes by name, rolls up status, curates the brief
        │  start/stop & relay over HTTP
        ├───────────────┬───────────────┐
        ▼               ▼               ▼
   alex (process)   sam (process)   jordan (process)     ← each its own tool loop + ledger
   Backlog→Ship     Backlog→Ship     Backlog→Ship
```

- The **host** never calls the model except through the Chief of Staff. It launches one
  process per teammate and relays over HTTP.
- Each **teammate** runs a hand-written Anthropic Messages-API tool loop
  (`staffgent/agent/loop.py`): load conversation → call model → run tools → repeat.
- **Memory** is two layers: conversation history and the structured **ledger**
  (`runtime/<name>/ledger.json`) — what a transcript can't give you.

## ⚙️ Configuration

Everything product- and team-specific lives in `staffgent.toml` and a `product.md` brief —
both written for you by `staffgent init` (or `staffgent demo`). The release block is the
differentiator:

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

| You ship… | `cadence` | `label` | `anchor` | `freeze` |
|---|---|---|---|---|
| Monthly releases | `monthly` | `R{n}` | `1:2026-06` | `prior-month-end` |
| Quarterly | `quarterly` | `Q{n}` | `3:2026-07` | `-14d` |
| Two-week sprints | `2w` | `Sprint {n}` | `1:2026-06-01` | `0d` |

Add a teammate anytime from the console with `/hire <name> [focus…]`, or by editing
`staff/<name>/agent.yaml`.

## 🔗 Linear integration (optional)

Staff can create and update **issues and projects** in [Linear](https://linear.app)
directly — Staffgent attaches Linear's hosted **MCP server** to each teammate's model
call (Anthropic's Messages API MCP connector). When a roadmap item reaches delivery, a
PM can file the Linear issue and record its key + URL back on the ledger epic, so the
roadmap ↔ Linear link is real and two-way.

**Per-person attribution.** Each teammate authenticates with their **own** Linear OAuth
token, so "Sam opened ENG-123" is genuinely Sam. Turn it on in `staffgent.toml` and give
each teammate a token in their `agent.yaml`:

```toml
# staffgent.toml
[linear]
enabled = true
mcp_url = "https://mcp.linear.app/sse"
```

```yaml
# staff/sam/agent.yaml
name: sam
focus: "Platform & APIs"
linear_token: "lin_oauth_..."   # Sam's own Linear OAuth access token
linear_team: "ENG"              # the team they write to (a hint for the agent)
```

Get a token via the MCP inspector's OAuth flow (`npx @modelcontextprotocol/inspector`,
point it at `https://mcp.linear.app/sse`, copy the access token). A teammate with no
token simply doesn't get Linear tools. Tokens expire — refresh and re-paste as needed;
a shared fallback (`[linear].token` or `LINEAR_MCP_TOKEN`) covers staff without their own.

## 📲 Run it from your phone (Telegram)

Talk to the Chief of Staff over Telegram — same routing, same ledgers, and any draft a
teammate produces comes back as a file.

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. In the console: `/telegram token <bot-token>`
3. Message your new bot once from Telegram, then: `/telegram chatid` (it auto-detects
   your chat). The bridge turns on and reconnects automatically on future launches.

```text
# from your phone, in plain English:
what is the whole team working on this week?
alex, scope self-serve onboarding and draft a PRD
/reset        # start a fresh thread
```

Only your configured chat id is accepted; anyone else who finds the bot is ignored.
Credentials persist in `runtime/telegram.json` (gitignored). `/telegram test` sends a
ping; `/telegram off` clears the credentials and stops the bridge.

## 📄 Polished documents

Markdown is the source of truth, but managers want files they can open. When a teammate
has drafted a deliverable, `export_draft` converts it to **.docx / .pptx** (also .html /
.odt) using bundled pandoc — no LaTeX, no system install, no code execution. The export
sits next to the markdown under `drafts/<name>/` and is linked back to the ledger item;
for `.pptx`, each `##` heading becomes a slide. Over Telegram, the exported file is sent
straight to your phone.

## 🎛️ Console commands

| command | what it does |
|---|---|
| *(plain English)* | hand it to the Chief of Staff — it routes & dispatches |
| `/<name> <msg>` | message a teammate directly (e.g. `/sam ...`) |
| `/team` · `/board` | roster · team dashboard by stage |
| `/brief` | the shared product brief |
| `/pm <name>` | one teammate's full ledger (items, stages, drafts, notes) |
| `/due` · `/todos [name]` | deadline-bearing action items, overdue/soon |
| `/drafts [name]` | list draft deliverables produced |
| `/hire <name> [focus…]` | add a new teammate |
| `/telegram <…>` | run the team from your phone (`token` · `chatid` · `test` · `off`) |
| `/in` · `/out` · `/restart` · `/cancel` | manage teammate processes |
| `/help` · `/quit` | help / leave |

## 🧪 What's under the hood

```text
staffgent/host/      console, supervisor, chief-of-staff orchestrator, setup, board, art
staffgent/agent/     loop, server, sessions, ledger, tools  (one process per teammate)
staffgent/common/    paths, brief, releases, pricing, schemas
staffgent/config.py  loads staffgent.toml
staff/               your team (agent.yaml each)
skills/              prd-writing, kpi-definition, press-release, weekly-update, …
```

Default model: `claude-sonnet-4-6` for staff and the chief (set in `[models]`). Override a
single teammate with `model:` in their `agent.yaml`, or the chief with `STAFFGENT_CHIEF_MODEL`.

## 🔒 Safety

Staff write files only under `drafts/` and their own ledger. `web_search` runs on Anthropic's
side. Document export (`export_draft`) is a constrained markdown→docx/pptx conversion via
pandoc — still **no shell or code-execution tool** in this build. The Telegram bridge only
accepts messages from your own configured chat id; all others are ignored.

## Contributing

Issues and PRs welcome — bug fixes, new skills, new release cadences, better board rendering.
Keep changes config-driven and product-agnostic (no hard-coded product or people). See
**[CONTRIBUTING.md](CONTRIBUTING.md)** for dev setup and the three checks CI runs.

## License

[MIT](LICENSE) © omeirhaeghe

<div align="center">

**If Staffgent is useful, drop a ⭐ — it genuinely helps.**

#ai · #agents · #ai-agents · #anthropic · #claude · #llm · #chief-of-staff ·
#product-management · #cli · #terminal · #tui · #python · #devtools · #automation ·
#multi-agent · #agentic · #orchestration · #task-management · #roadmap · #opensource

</div>
