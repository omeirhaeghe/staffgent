# Contributing to Staffgent

Thanks for your interest! Staffgent is a small, hackable codebase — a hand-written
Anthropic tool loop, no agent framework. Contributions of all sizes are welcome.

## Dev setup

```bash
git clone https://github.com/omeirhaeghe/staffgent && cd staffgent
./install.sh                 # venv (or uv) + editable install
pip install ruff             # for linting (CI uses it)
```

## Before you open a PR

Run the same three checks CI runs:

```bash
python -m compileall -q staffgent     # syntax
python tests/test_smoke.py            # smoke tests (no API key needed)
ruff check staffgent tests            # lint
```

No `ANTHROPIC_API_KEY` is needed for the checks above — the smoke tests exercise config,
the release calendar, the demo seeder, and system-prompt assembly without calling the API.

## Design principles

- **Config-driven, product- & people-agnostic.** Nothing about a specific product, team,
  or cadence should be hard-coded. If you need a constant, it probably belongs in
  `staffgent.toml` (see `staffgent/config.py`) or a per-staff `agent.yaml`.
- **Stable public surfaces.** `staffgent/common/releases.py` keeps its function signatures
  so callers don't churn — extend behavior behind them.
- **Plain files over magic.** Ledgers, briefs, and specs are readable JSON/Markdown/YAML.

## Common contributions

- **A new skill** — add `skills/<name>/SKILL.md` and list it in
  `staffgent/agent/config.py` (`DEFAULT_SKILLS`). Skills are loaded on demand by the model.
- **A new release cadence or freeze rule** — extend `_period` / `freeze_date` in
  `staffgent/common/releases.py` and add a case to `tests/test_smoke.py`.
- **Board / console UX** — `staffgent/host/board.py`, `staffgent/host/shell.py`.

## Commit & PR

- Keep commits focused; write a clear subject line.
- Fill out the PR checklist.
- Update the README/docs if you change behavior or config.

## Code of conduct

Be kind and constructive. Assume good intent.
