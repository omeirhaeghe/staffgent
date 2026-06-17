"""Product-level configuration — `staffgent.toml` at the repo root.

This is the one file that makes Staffgent *yours*: the product you're building, the
release calendar your team runs on, and the default models. It is distinct from each
staff member's `staff/<name>/agent.yaml` (that's per-person: name, focus, model).

Loaded once and cached. Everything has a safe default so the app still boots before
you've run `staffgent init` — but `init`/`demo` write a real file.

Layout::

    [product]
    name  = "Atlas"
    brief = "product.md"          # the shared brief filename, under the repo root

    [release]
    cadence = "monthly"           # weekly | monthly | quarterly | <int months> | "2w"
    label   = "R{n}"              # label template; {n} = release number
    anchor  = "R3:2026-06"        # which number maps to which launch period
    freeze  = "prior-month-end"   # or an offset before launch: "-14d" / "-2w"

    [models]
    chief = "claude-sonnet-4-6"
    staff = "claude-sonnet-4-6"   # default per-staff model
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

DEFAULT_MODEL = "claude-sonnet-4-6"
CONFIG_FILENAME = "staffgent.toml"


@dataclass(frozen=True)
class ProductConfig:
    name: str = "Your Product"
    brief: str = "product.md"


@dataclass(frozen=True)
class ReleaseConfig:
    cadence: str = "monthly"          # weekly | monthly | quarterly | "<n>" | "<n>w"
    label: str = "R{n}"               # template with a single {n}
    anchor: str = "R3:2026-06"        # "<num>:<YYYY-MM>" or "<num>:<YYYY-MM-DD>"
    freeze: str = "prior-month-end"   # "prior-month-end" | "-14d" | "-2w" | "0d"


@dataclass(frozen=True)
class ModelsConfig:
    chief: str = DEFAULT_MODEL
    staff: str = DEFAULT_MODEL


@dataclass(frozen=True)
class LinearConfig:
    """Connect staff to Linear via its hosted MCP server (Messages API connector).

    Each staff member authenticates with their **own** OAuth token (set `linear_token`
    in their `staff/<name>/agent.yaml`) so issues are attributed to them. `token` here
    is an optional shared fallback for staff who don't set their own.
    """

    enabled: bool = False
    mcp_url: str = "https://mcp.linear.app/sse"
    server_name: str = "linear"
    beta: str = "mcp-client-2025-11-20"
    token: str = ""  # shared fallback; per-staff `linear_token` takes precedence


@dataclass(frozen=True)
class Settings:
    product: ProductConfig = field(default_factory=ProductConfig)
    release: ReleaseConfig = field(default_factory=ReleaseConfig)
    models: ModelsConfig = field(default_factory=ModelsConfig)
    linear: LinearConfig = field(default_factory=LinearConfig)


def config_path(root: Path) -> Path:
    return Path(root) / CONFIG_FILENAME


def _read_toml(path: Path) -> dict:
    try:
        with path.open("rb") as fh:
            return tomllib.load(fh)
    except FileNotFoundError:
        return {}
    except Exception as exc:  # noqa: BLE001 — malformed config shouldn't crash the app
        print(f"[config] ignoring {path}: {exc}")
        return {}


def _settings_from(data: dict) -> Settings:
    p = data.get("product", {}) or {}
    r = data.get("release", {}) or {}
    m = data.get("models", {}) or {}
    ln = data.get("linear", {}) or {}
    product = ProductConfig(
        name=str(p.get("name") or ProductConfig.name),
        brief=str(p.get("brief") or ProductConfig.brief),
    )
    release = ReleaseConfig(
        cadence=str(r.get("cadence") or ReleaseConfig.cadence),
        label=str(r.get("label") or ReleaseConfig.label),
        # env override stays honored for the anchor (handy for demos/tests)
        anchor=str(os.environ.get("STAFFGENT_RELEASE_ANCHOR") or r.get("anchor") or ReleaseConfig.anchor),
        freeze=str(r.get("freeze") or ReleaseConfig.freeze),
    )
    models = ModelsConfig(
        chief=str(os.environ.get("STAFFGENT_CHIEF_MODEL") or m.get("chief") or DEFAULT_MODEL),
        staff=str(m.get("staff") or DEFAULT_MODEL),
    )
    linear = LinearConfig(
        enabled=bool(ln.get("enabled", False)),
        mcp_url=str(ln.get("mcp_url") or LinearConfig.mcp_url),
        server_name=str(ln.get("server_name") or LinearConfig.server_name),
        beta=str(ln.get("beta") or LinearConfig.beta),
        token=str(os.environ.get("LINEAR_MCP_TOKEN") or ln.get("token") or ""),
    )
    return Settings(product=product, release=release, models=models, linear=linear)


@lru_cache(maxsize=8)
def _load_cached(path_str: str, mtime: float) -> Settings:  # noqa: ARG001 — mtime busts the cache
    return _settings_from(_read_toml(Path(path_str)))


def load(root: Path | None = None) -> Settings:
    """The active settings. Cached, but re-reads when `staffgent.toml` changes on disk."""
    from staffgent.common import paths

    root = Path(root) if root is not None else paths.repo_root()
    path = config_path(root)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = 0.0
    return _load_cached(str(path), mtime)
