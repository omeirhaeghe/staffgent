"""Setup — `staffgent init` (guided) and `staffgent demo` (sample team).

Both write the same small set of editable files at the repo root:

  - `staffgent.toml`        the product + release + models config
  - `<brief>` (product.md)  the shared product brief, seeded from your answers
  - `staff/<name>/agent.yaml`  one declarative spec per staff member

Nothing here calls the model — it's plain scaffolding you can re-edit by hand.
"""

from __future__ import annotations

import datetime
from pathlib import Path

from staffgent.common import paths

DEFAULT_MODEL = "claude-sonnet-4-6"


# -- file writers ------------------------------------------------------------
def _toml(product: str, brief: str, cadence: str, label: str, anchor: str,
          freeze: str, chief_model: str, staff_model: str) -> str:
    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace('"', '\\"')

    return f"""\
# Staffgent configuration — your product, your release calendar, your models.
# Edit freely; re-run `staffgent init` only if you want to start over.

[product]
name  = "{esc(product)}"
brief = "{esc(brief)}"          # the shared brief filename, at the repo root

[release]
# cadence: weekly | monthly | quarterly | <int months> | "2w"
cadence = "{esc(cadence)}"
# label template; {{n}} is the release number — e.g. "R{{n}}", "Q{{n}}", "Sprint {{n}}"
label   = "{esc(label)}"
# which release number maps to which launch period ("<num>:<YYYY-MM>" or "...-DD")
anchor  = "{esc(anchor)}"
# code freeze: "prior-month-end", or an offset before launch like "-14d" / "-2w"
freeze  = "{esc(freeze)}"

[models]
chief = "{esc(chief_model)}"
staff = "{esc(staff_model)}"    # default model for staff who don't set their own
"""


def _agent_yaml(name: str, focus: str) -> str:
    safe_focus = focus.replace('"', '\\"')
    return (
        f"name: {name}\n"
        f'focus: "{safe_focus}"\n'
        "# A staff member — a variation of the shared template. The operating manual,\n"
        "# stages (backlog→define→prove→ship), toolset, and skills are built in.\n"
        "# Set `focus` so the chief of staff routes work to them well. You can also add\n"
        "# `model:`, `role:`, or a short `profile:`.\n"
    )


def _product_md(product: str, vision: str, staff: list[tuple[str, str]]) -> str:
    lines = [
        f"# {product} — Product Brief",
        "",
        "_The team's shared source of truth. The Chief of Staff keeps this current from",
        "your discussions; you can also edit it directly._",
        "",
        "## Vision",
        vision.strip() or f"_What is {product}, and why does it matter? Fill this in._",
        "",
        "## Feature map (who owns what)",
        "",
        "| Area | Owner |",
        "|---|---|",
    ]
    if staff:
        for name, focus in staff:
            lines.append(f"| {focus or '_(set a focus)_'} | **{name}** |")
    else:
        lines.append("| _add areas as you hire_ | |")
    lines += [
        "",
        "## Releases",
        "_The chief of staff records release scope and decisions here as they firm up._",
        "",
    ]
    return "\n".join(lines) + "\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    print(f"  ✓ {path}")


def _scaffold(root: Path, *, product: str, brief: str, vision: str,
              cadence: str, label: str, anchor: str, freeze: str,
              chief_model: str, staff_model: str,
              staff: list[tuple[str, str]], force: bool) -> bool:
    from staffgent import config

    cfg_path = config.config_path(root)
    brief_path = root / brief
    targets = [cfg_path, brief_path] + [
        paths.staff_dir(root) / n / "agent.yaml" for n, _ in staff
    ]
    existing = [t for t in targets if t.exists()]
    if existing and not force:
        print("Refusing to overwrite existing files (use --force to replace):")
        for t in existing:
            print(f"  • {t}")
        return False

    _write(cfg_path, _toml(product, brief, cadence, label, anchor, freeze,
                           chief_model, staff_model))
    _write(brief_path, _product_md(product, vision, staff))
    for name, focus in staff:
        _write(paths.staff_dir(root) / name / "agent.yaml", _agent_yaml(name, focus))
    # ensure the staff dir exists even if no one was added
    paths.staff_dir(root).mkdir(parents=True, exist_ok=True)
    return True


# -- prompts -----------------------------------------------------------------
def _ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        ans = input(f"{prompt}{suffix}: ").strip()
    except EOFError:
        ans = ""
    return ans or default


def _default_anchor() -> str:
    today = datetime.date.today()
    return f"1:{today.year:04d}-{today.month:02d}"


# -- entry points ------------------------------------------------------------
def init(root: Path, force: bool = False) -> None:
    """Guided setup: ask for product, release cadence, and staff; write the files."""
    print("\n  Staffgent setup — let's describe your product and your staff.\n"
          "  Press Enter to accept the [default] for any question.\n")

    product = _ask("Product name", "Your Product")
    vision = _ask("One-line vision (what it is / why it matters)", "")

    print("\n  Release cadence — how often you ship.")
    cadence = _ask("  cadence (weekly | monthly | quarterly | <N> months)", "monthly")
    label = _ask("  label template ({n} = release number)", "R{n}")
    anchor = _ask("  anchor (release <num>:<YYYY-MM>)", _default_anchor())
    freeze = _ask("  code freeze (prior-month-end | -14d | -2w)", "prior-month-end")

    print("\n  Your staff — add product managers one at a time (blank name to finish).")
    staff: list[tuple[str, str]] = []
    while True:
        name = _ask(f"  staff #{len(staff) + 1} name", "").lower()
        if not name:
            break
        if not name.isidentifier():
            print("    name must be a simple word (letters/digits/underscore) — skipping.")
            continue
        focus = _ask(f"  {name}'s focus area", "")
        staff.append((name, focus))

    brief = "product.md"
    print()
    ok = _scaffold(root, product=product, brief=brief, vision=vision,
                   cadence=cadence, label=label, anchor=anchor, freeze=freeze,
                   chief_model=DEFAULT_MODEL, staff_model=DEFAULT_MODEL,
                   staff=staff, force=force)
    if ok:
        print(f"\n  Done. {len(staff)} staff configured for {product!r}.")
        print("  Set ANTHROPIC_API_KEY, then run `staffgent` to start.\n")


DEMO_STAFF = [
    ("alex", "Growth & activation — onboarding, referrals, retention"),
    ("sam", "Platform & APIs — SDKs, integrations surface, developer experience"),
    ("jordan", "Partnerships & integrations — partner apps and content"),
]
DEMO_VISION = (
    "Acme is an AI assistant that helps small teams move faster — it captures work, "
    "routes it to the right owner, and keeps everyone in sync."
)


def demo(root: Path, force: bool = False) -> None:
    """Seed a generic sample team ('Acme' + alex/sam/jordan) to try Staffgent out."""
    print("\n  Seeding a sample Staffgent team — product 'Acme', 3 staff.\n")
    ok = _scaffold(root, product="Acme", brief="product.md", vision=DEMO_VISION,
                   cadence="monthly", label="R{n}", anchor=_default_anchor(),
                   freeze="prior-month-end", chief_model=DEFAULT_MODEL,
                   staff_model=DEFAULT_MODEL, staff=DEMO_STAFF, force=force)
    if ok:
        print("\n  Done. Run `staffgent` to open the console, then try:\n"
              "    alex, scope a self-serve onboarding flow and log it\n"
              "    what is everyone working on this week?\n"
              "  Edit or replace these under staff/ and product.md anytime.\n")
