"""Rough $ cost estimates for a run. Estimates only — tweak to match your plan."""

from __future__ import annotations

# $ per million tokens: (input, output). Prefix-matched against the model id.
RATES: dict[str, tuple[float, float]] = {
    "claude-opus-4": (15.0, 75.0),
    "claude-sonnet-4": (3.0, 15.0),
    "claude-haiku-4": (1.0, 5.0),
}


def estimate_cost(model: str, in_tok: int, out_tok: int) -> float:
    for prefix, (i, o) in RATES.items():
        if (model or "").startswith(prefix):
            return in_tok / 1_000_000 * i + out_tok / 1_000_000 * o
    return 0.0


def fmt(cost: float) -> str:
    return f"${cost:.4f}" if cost < 1 else f"${cost:.2f}"
