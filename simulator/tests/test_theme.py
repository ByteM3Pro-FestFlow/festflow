"""The control room uses the common FestFlow theme: its page keeps a copy of the design
tokens, which must not fall behind, and writes no colour of its own."""

from __future__ import annotations

import re
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "src" / "festflow_sim" / "ui"
TOKENS = Path(__file__).resolve().parents[2] / "design" / "generated" / "tokens.css"

# #rgb, #rgba, #rrggbb, #rrggbbaa (not an element id such as #eff-speed), rgb(), hsl().
COLOR = re.compile(
    r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![\w-])|\brgba?\(|\bhsla?\("
)


def test_the_token_copy_matches_the_design_tokens():
    """`ui/tokens.css` is `design/generated/tokens.css`; README.md says how to refresh it."""
    assert (UI / "tokens.css").read_text() == TOKENS.read_text(), (
        "ui/tokens.css a rămas în urmă: cp ../design/generated/tokens.css "
        "src/festflow_sim/ui/tokens.css"
    )


def test_no_colour_is_written_in_the_page():
    found = []
    for path in sorted(UI.rglob("*")):
        if path.suffix not in {".js", ".css", ".html"} or path.name == "tokens.css":
            continue
        for number, line in enumerate(path.read_text().splitlines(), 1):
            for match in COLOR.finditer(line):
                found.append(f"{path.relative_to(UI)}:{number}: {match.group()}")
    assert not found, "culori scrise direct, în loc de variabile --ff-*:\n" + "\n".join(found)


def test_every_theme_variable_used_exists():
    defined = set(re.findall(r"(--ff-[\w-]+)\s*:", (UI / "tokens.css").read_text()))
    used = set()
    for path in [UI / "style.css", UI / "theme.js", UI / "index.html"]:
        used |= set(re.findall(r"--ff-[\w-]+", path.read_text()))
    # theme.js builds the names: `--ff-${name}` with token("name")
    used.discard("--ff-")
    used |= {
        f"--ff-{name}" for name in re.findall(r'token\("([\w-]+)"\)', (UI / "theme.js").read_text())
    }
    assert used, "pagina nu mai folosește variabilele temei"
    assert used <= defined, f"variabile care nu există în tokeni: {sorted(used - defined)}"


def test_the_fonts_are_served_with_their_licence():
    wanted = set(re.findall(r'url\("fonts/([^"]+)"\)', (UI / "style.css").read_text()))
    assert wanted, "style.css nu mai încarcă literele temei"
    assert wanted <= {p.name for p in (UI / "fonts").iterdir()}
    assert (UI / "fonts" / "OFL.txt").is_file()
