"""8-bit launch art: a pixel wordmark logo and per-PM pixel-face avatars.

Pure terminal art — block glyphs + ANSI 256-color, with a graceful plain fallback
when stdout isn't a TTY. Each PM gets a stable avatar derived from their name, so
the same person always looks the same.
"""

from __future__ import annotations

import sys

# ----- color helpers --------------------------------------------------------
def _tty() -> bool:
    try:
        return sys.stdout.isatty()
    except Exception:  # noqa: BLE001
        return False


def _c(code: int, s: str) -> str:
    return f"\033[38;5;{code}m{s}\033[0m" if _tty() else s


# ----- pixel wordmark logo --------------------------------------------------
# 5-row, 3-col block font for the letters in STAFFGENT.
_FONT = {
    "T": ["###", " # ", " # ", " # ", " # "],
    "E": ["###", "#  ", "## ", "#  ", "###"],
    "A": ["###", "# #", "###", "# #", "# #"],
    "M": ["# #", "###", "###", "# #", "# #"],
    "S": ["###", "#  ", "###", "  #", "###"],
    "R": ["## ", "# #", "## ", "# #", "# #"],
    "C": ["###", "#  ", "#  ", "#  ", "###"],
    "K": ["# #", "## ", "#  ", "## ", "# #"],
    "F": ["###", "#  ", "## ", "#  ", "#  "],
    "G": ["###", "#  ", "# #", "# #", "###"],
    "N": ["# #", "###", "###", "###", "# #"],
}
# ----- the emblem: an 8-bit homage to Jarre's *Oxygène* (Michel Granger's cover) ----
# A planet whose burnt-orange crust peels back to bare a bone-white skull, ringed by a
# cyan atmosphere. Each char is a zone; rendered as doubled pixels (square cells).
#   b = atmosphere (cyan)  o = crust (orange)  s = bone (cream)  d = socket (dark)
_OXY_SPRITE = [
    "    bsssb    ",
    "  bsssssssb  ",
    " bsssssssssb ",
    " bosssssssob ",
    "bosddsssddsob",
    "bosssssssssob",
    "bossssdssssob",
    " bossdddssob ",
    " bosdsdsdsob ",
    "  boosssoob  ",
    "    booob    ",
]
_OXY_PAL = {"b": 45, "o": 208, "s": 230, "d": 234}   # cyan · orange · bone · dark
# Plain (no-TTY) fallback: distinct shades so the skull still reads; sockets are holes.
_OXY_SHADE = {"b": "░░", "o": "▒▒", "s": "▓▓", "d": "  ", " ": "  "}


def emblem(color: bool = True) -> list[str]:
    """The Oxygène skull-planet, 11 rows of doubled pixels."""
    out = []
    for line in _OXY_SPRITE:
        if color and _tty():
            out.append("".join("  " if c == " " else _c(_OXY_PAL[c], "██") for c in line))
        else:
            out.append("".join(_OXY_SHADE[c] for c in line))
    return out


def _word(word: str) -> list[str]:
    rows = ["", "", "", "", ""]
    for ch in word:
        g = _FONT.get(ch, ["   "] * 5)
        for i in range(5):
            rows[i] += g[i].replace("#", "█") + " "
    return rows


def logo() -> str:
    word = _word("STAFFGENT")          # 9 letters → 36 visual cols
    word_color = 51                    # bright cyan wordmark, echoing the atmosphere
    emb = emblem()                     # 13 pixels → 26 visual cols
    emb_indent = "  " + " " * 5        # centre the 26-wide emblem over the 36-wide word
    lines = [emb_indent + row for row in emb]
    lines.append("")
    lines += ["  " + _c(word_color, row) for row in word]
    sub = _c(244, "         ▸ your chief of staff, on the board — oxygène edition")
    return "\n" + "\n".join(lines) + "\n" + sub + "\n"


# ----- pixel-face avatars ---------------------------------------------------
# zone map: H=hair  S=skin  E=eye  G=glasses  M=mouth/mustache  B=shirt  (space=clear)
_HAIRS = [94, 130, 58, 235, 179, 240, 88, 142]
_SKINS = [223, 215, 180, 173, 137]
_SHIRTS = [27, 160, 34, 99, 178, 37, 208, 51, 201, 45]
_DARK = 235

# Each hairstyle is the top 2 rows of the 7-wide face.
_HAIRSTYLES = {
    "flat":  [" HHHHH ", "HHHHHHH"],
    "spiky": ["H H H H", "HHHHHHH"],
    "side":  ["HHHHHH ", "HHHHHHH"],
    "tall":  ["HHHHHHH", "HHHHHHH"],
    "mid":   ["  HHH  ", " HHHHH "],
    "bald":  ["       ", "       "],
}
_STYLE_ORDER = list(_HAIRSTYLES)


def _palette(name: str) -> dict:
    h = sum(ord(c) for c in name) or 1
    return {
        "H": _HAIRS[h % len(_HAIRS)],
        "S": _SKINS[(h // 7) % len(_SKINS)],
        "E": _DARK, "G": _DARK, "M": _DARK,
        "B": _SHIRTS[(h // 13) % len(_SHIRTS)],
    }


def _face_grid(name: str) -> list[str]:
    """Build a 7x6 zone grid, varying hair / glasses / mustache by name."""
    h = sum((i + 1) * ord(c) for i, c in enumerate(name)) or 1
    style = _STYLE_ORDER[h % len(_STYLE_ORDER)]
    glasses = (h // 5) % 3 == 0
    mustache = (h // 11) % 3 == 0
    eyes = "HGEGEGH" if glasses else "HSESESH"
    mouth = "HSMMMSH" if mustache else "HSSSSSH"
    grid = list(_HAIRSTYLES[style]) + ["HSSSSSH", eyes, mouth, " BBBBB "]
    if style == "bald":  # no stray hair pixels on a bald head
        grid = [row.replace("H", "S") for row in grid]
    return grid


# Shading for color-free rendering (used in chat, where ANSI would be mangled by
# prompt_toolkit). Distinct glyphs per zone so the face still reads without color.
_SHADE = {"H": "▓▓", "S": "░░", "E": "██", "G": "██", "M": "██", "B": "▒▒", " ": "  "}


def avatar(name: str, color: bool = True) -> list[str]:
    """6 rows of a pixel face; each pixel is a doubled block (square).

    color=True  → ANSI 256-color (use only OUTSIDE prompt_toolkit's patched stdout).
    color=False → plain shaded blocks (safe to print in chat).
    """
    grid = _face_grid(name)
    if not color:
        return ["".join(_SHADE[c] for c in line) for line in grid]
    pal = _palette(name)
    return ["".join("  " if c == " " else _c(pal[c], "██") for c in line) for line in grid]


def roster_strip(names: list[str], per_row: int = 6) -> str:
    """Avatars laid out side by side, names centered underneath."""
    if not names:
        return ""
    width = 14  # 7 cells * 2 chars
    gap = "   "
    blocks = []
    for i in range(0, len(names), per_row):
        chunk = names[i : i + per_row]
        faces = [avatar(n) for n in chunk]
        for r in range(6):
            blocks.append("  " + gap.join(f[r] for f in faces))
        label = "  " + gap.join(_c(250, n.center(width)) for n in chunk)
        blocks.append(label)
        blocks.append("")
    return "\n".join(blocks)
