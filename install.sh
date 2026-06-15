#!/usr/bin/env bash
# Staffgent installer — sets up a local environment and tells you how to run.
set -euo pipefail
cd "$(dirname "$0")"

echo "▸ Installing Staffgent…"

if command -v uv >/dev/null 2>&1; then
  uv sync
  RUN="uv run staffgent"
else
  PY="$(command -v python3 || command -v python)"
  if [ -z "$PY" ]; then
    echo "✗ Python 3.11+ is required but not found on PATH." >&2
    exit 1
  fi
  "$PY" -m venv .venv
  ./.venv/bin/pip install -q -U pip
  ./.venv/bin/pip install -q -e .
  RUN="./.venv/bin/staffgent"
fi

cat <<EOF

✓ Installed.

Next steps:
  1. export ANTHROPIC_API_KEY=sk-ant-...     # the chief of staff & staff call the API
  2. $RUN demo                               # seed a sample team to try it out
     #  …or:  $RUN init                       # set up YOUR product & staff (guided)
  3. $RUN                                     # launch the console

Then just type, e.g.:  "alex, scope a self-serve onboarding flow and log it"
EOF
