"""One design system for both apps (v20): type, spacing and radius live in the shared tokens.json,
the website's CSS variables mirror them, and every text colour pair stays readable (WCAG AA, 4.5:1)
in light and dark mode."""

import json
import re
from pathlib import Path

import pytest

from campus_safety.official.look import contrast

ROOT = Path(__file__).resolve().parents[1]
TOKENS = json.loads((ROOT / "apps" / "web" / "src" / "shared" / "tokens.json").read_text())
CSS = (ROOT / "apps" / "web" / "src" / "app" / "globals.css").read_text()
MODES = ("light", "dark")


def _brand(name: str, mode: str) -> str:
    return str(TOKENS["brand"][name][mode])


def _css_block(selector_pattern: str) -> dict[str, str]:
    match = re.search(selector_pattern + r"\s*\{(.*?)\n\s*\}", CSS, re.S)
    assert match, f"no {selector_pattern} block in globals.css"
    return dict(re.findall(r"--([a-z-]+):\s*([^;]+);", match.group(1)))


def test_type_spacing_and_radius_scales_exist() -> None:
    for role in ("title", "section", "body", "label", "caption", "figure"):
        size, line = TOKENS["type"][role]["size"], TOKENS["type"][role]["line"]
        assert 12 <= size <= 40 and line >= size  # leading never tighter than the size
    assert list(TOKENS["space"].values()) == sorted(TOKENS["space"].values())
    assert set(TOKENS["radius"]) == {"field", "card", "pill"}


@pytest.mark.parametrize("mode", MODES)
def test_text_colours_pass_aa(mode: str) -> None:
    ink, muted = _brand("ink", mode), _brand("muted", mode)
    grounds = [_brand(name, mode) for name in ("surface", "card", "mutedSurface")]
    pairs = [(ink, g) for g in grounds] + [(muted, g) for g in grounds]
    on_primary = _brand("surface", "light") if mode == "light" else _brand("ink", "light")
    pairs.append((on_primary, _brand("crimson", mode)))
    soft = "softLight" if mode == "light" else "softDark"
    text = "textLight" if mode == "light" else "textDark"
    for alert in TOKENS["alert"].values():
        pairs += [(alert[text], alert[soft]), (alert[text], _brand("card", mode))]
    low = [(fg, bg, round(contrast(fg, bg), 2)) for fg, bg in pairs if contrast(fg, bg) < 4.5]
    assert not low


def test_website_css_mirrors_the_tokens() -> None:
    light = _css_block(r":root")
    dark = _css_block(r"prefers-color-scheme: dark\)\s*\{\s*:root")
    names = {
        "background": "surface",
        "foreground": "ink",
        "card": "card",
        "muted": "mutedSurface",
        "muted-foreground": "muted",
        "border": "border",
        "primary": "crimson",
    }
    for var, token in names.items():
        assert light[var].lower() == _brand(token, "light").lower(), var
        assert dark[var].lower() == _brand(token, "dark").lower(), var
    theme = _css_block(r"@theme inline")
    for role, spec in TOKENS["type"].items():
        assert theme[f"text-{role}"] == f"{spec['size'] / 16:g}rem", role
        assert theme[f"text-{role}--line-height"] == f"{spec['line'] / 16:g}rem", role
    assert theme["radius-card"] == f"{TOKENS['radius']['card'] / 16:g}rem"
    assert theme["radius-field"] == f"{TOKENS['radius']['field'] / 16:g}rem"
