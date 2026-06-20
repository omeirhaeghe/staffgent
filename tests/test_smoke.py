"""Smoke tests — no API key required. Runs as plain `python tests/test_smoke.py`
(also collectable by pytest). Exercises config, the release calendar, the demo
seeder, spec loading, and a full system-prompt build.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


def _with_root(root: Path):
    os.environ["STAFFGENT_ROOT"] = str(root)


def test_release_calendar_configurable():
    from staffgent.common import releases as R

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        _with_root(root)
        (root / "staffgent.toml").write_text(
            '[release]\ncadence="quarterly"\nlabel="Q{n}"\nanchor="3:2026-07"\nfreeze="-14d"\n'
        )
        # label scheme + fuzzy round-trip
        assert R.label(4) == "Q4", R.label(4)
        assert R.normalize_label("q5") == "Q5"
        assert R.normalize_label("6") == "Q6"
        assert R.parse("Sprint 12") == 12
        # quarterly spacing: launch months 3 apart
        a, b = R.launch_date(3), R.launch_date(4)
        assert (b.year * 12 + b.month) - (a.year * 12 + a.month) == 3
        # freeze offset = 14 days before launch
        assert (R.launch_date(3) - R.freeze_date(3)).days == 14
        assert "quarterly" in R.cadence_human()


def test_default_settings_boot_without_config():
    from staffgent.config import load

    with tempfile.TemporaryDirectory() as d:
        _with_root(Path(d))
        s = load(Path(d))
        assert s.product.brief == "product.md"
        assert s.release.cadence == "monthly"
        assert s.models.staff


def test_demo_seed_and_system_prompt():
    from staffgent.host import setup, registry
    from staffgent.agent.loop import Agent

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        _with_root(root)
        setup.demo(root, force=True)

        assert (root / "staffgent.toml").is_file()
        assert (root / "product.md").read_text().startswith("# Acme")
        specs = {s.name for s in registry.list_reports(root)}
        assert {"alex", "sam", "jordan"} <= specs

        spec = registry.get_report(root, "alex")
        assert spec.model  # defaulted from [models].staff
        prompt = Agent(spec, root)._system_prompt()
        # the configured product name is injected throughout (manual, roster, brief) —
        # a regression guard that no other product name is hard-coded anywhere.
        assert prompt.count("Acme") >= 2
        assert "Release calendar" in prompt


def test_linear_mcp_assembly():
    """Linear attaches only when enabled + a token exists; payload shape is correct."""
    from staffgent.host import setup, registry
    from staffgent.agent.loop import Agent

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        _with_root(root)
        setup.demo(root, force=True)

        # off by default → no MCP payload, plain system prompt
        alex = Agent(registry.get_report(root, "alex"), root)
        assert alex._linear_mcp() is None
        assert "## Linear" not in alex._system_prompt()

        # enable Linear + give one staff member their own token
        (root / "staffgent.toml").write_text(
            '[product]\nname="Acme"\n[linear]\nenabled=true\n'
        )
        (root / "staff" / "sam" / "agent.yaml").write_text(
            'name: sam\nfocus: "Platform & APIs"\nlinear_token: "lin_oauth_sam"\nlinear_team: "ENG"\n'
        )
        sam = Agent(registry.get_report(root, "sam"), root)
        mcp = sam._linear_mcp()
        assert mcp is not None
        assert mcp["beta"] == "mcp-client-2025-11-20"
        assert mcp["tool"] == {"type": "mcp_toolset", "mcp_server_name": "linear"}
        server = mcp["mcp_servers"][0]
        assert server["authorization_token"] == "lin_oauth_sam"  # per-staff attribution
        assert server["url"].startswith("https://mcp.linear.app")
        assert "## Linear" in sam._system_prompt() and "ENG" in sam._system_prompt()

        # a staff member without a token stays off even when enabled
        assert Agent(registry.get_report(root, "alex"), root)._linear_mcp() is None


def _run_all():
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        fn()
        print(f"  ok  {fn.__name__}")
    print(f"\n{len(fns)} smoke tests passed.")


if __name__ == "__main__":
    _run_all()
