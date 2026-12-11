"""Colour contrast of the design tokens in frontend/static/styles.css.

Every pair of text colour and background colour that the stylesheet uses for
text must reach WCAG AA (4.5:1 for normal-size text) in light and dark mode.
The tokens are read straight from the stylesheet, so a colour change that
breaks contrast fails here.
"""
import re
from pathlib import Path

import pytest

CSS = Path(__file__).resolve().parents[1] / "frontend" / "static" / "styles.css"
AA_TEXT = 4.5


def _blocks(selector):
    text = CSS.read_text(encoding="utf-8")
    pattern = re.escape(selector) + r"\s*\{([^{}]*)\}"
    return [m.group(1) for m in re.finditer(r"(?:^|\n)" + pattern, text)]


def _declarations(body):
    return dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", body))


def tokens(theme):
    """Custom properties for a theme, with var() aliases resolved."""
    values = {}
    for body in _blocks(":root"):
        values.update(_declarations(body))
    if theme == "dark":
        for body in _blocks('html[data-theme="dark"]'):
            values.update(_declarations(body))

    def resolve(value, depth=0):
        value = value.strip()
        match = re.fullmatch(r"var\((--[\w-]+)\)", value)
        if match and depth < 10:
            return resolve(values[match.group(1)], depth + 1)
        return value

    return {name: resolve(value) for name, value in values.items()}


def luminance(hex_colour):
    h = hex_colour.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    channels = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _css():
    return CSS.read_text(encoding="utf-8")


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# (text token, background token) pairs that the stylesheet puts together.
TEXT_PAIRS = [
    ("--text", "--bg"),
    ("--text", "--surface"),
    ("--text", "--sunken"),
    ("--text", "--accent-bg"),
    ("--text-2", "--surface"),
    ("--text-2", "--sunken"),
    ("--text-2", "--accent-bg"),
    ("--muted", "--bg"),
    ("--muted", "--surface"),
    ("--muted", "--sunken"),
    ("--accent", "--surface"),
    ("--accent", "--sunken"),
    ("--on-accent", "--accent"),
    ("--ok", "--surface"),
    ("--ok", "--ok-bg"),
    ("--warn", "--surface"),
    ("--warn", "--warn-bg"),
    ("--bad", "--surface"),
    ("--bad", "--bad-bg"),
]


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("fg,bg", TEXT_PAIRS)
def test_text_pairs_meet_wcag_aa(theme, fg, bg):
    t = tokens(theme)
    ratio = contrast(t[fg], t[bg])
    assert ratio >= AA_TEXT, f"{theme}: {fg} {t[fg]} on {bg} {t[bg]} is {ratio:.2f}:1"


def test_dark_theme_only_redefines_tokens():
    """Dark mode is the same rules with a second palette: no per-component overrides."""
    text = re.sub(r"/\*.*?\*/", "", _css(), flags=re.S)
    dark_selectors = [sel.strip() for sel in re.findall(r"([^{}]+)\{", text) if 'data-theme="dark"' in sel]
    assert dark_selectors == ['html[data-theme="dark"]']
    for body in _blocks('html[data-theme="dark"]'):
        for line in body.strip().splitlines():
            line = line.strip()
            assert not line or line.startswith("--") or line == "color-scheme: dark;", line


def test_dark_palette_defines_every_colour_token():
    light = _declarations(_blocks(":root")[0])
    dark = _declarations(_blocks('html[data-theme="dark"]')[0])
    colours = {k for k, v in light.items() if v.strip().startswith("#")}
    assert colours and colours <= set(dark), sorted(colours - set(dark))


def test_contrast_helper_matches_known_values():
    assert contrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert contrast("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)


def test_no_low_contrast_greys_left_in_light_rules():
    """The light-grey text colours that failed AA are gone from the stylesheet."""
    text = CSS.read_text(encoding="utf-8").lower()
    for grey in ["#9a9eb0", "#a0a4b5", "#9297ab", "#c2c5d3", "#a2a6b7", "#7c829a"]:
        assert grey not in text, grey


# --- Typography -------------------------------------------------------------


def test_no_web_font_download():
    text = _css()
    assert "@import" not in text
    assert "fonts.googleapis.com" not in text
    assert "Manrope" not in text and "DM Sans" not in text


def test_system_font_stacks_are_tokens():
    t = tokens("light")
    assert t["--font-ui"].startswith('"Segoe UI"')
    assert "monospace" in t["--font-mono"]


def test_no_font_size_below_11px():
    sizes = [float(px) for px in re.findall(r"font-size:\s*([\d.]+)px", _css())]
    sizes += [float(v) for k, v in tokens("light").items() if k.startswith("--fs-") for v in [v.rstrip("px")]]
    assert sizes and min(sizes) >= 11, sorted(sizes)[:5]
    assert not re.search(r"font-size:\s*0?\.\d+rem", _css())


def test_numbers_use_tabular_figures():
    assert "font-variant-numeric: tabular-nums" in _css()


# --- Components and copy ------------------------------------------------------

INDEX = CSS.parent / "index.html"
APP = CSS.parent / "app.js"


def _light_rules():
    """Rules outside the dark-theme overrides."""
    text = re.sub(r"/\*.*?\*/", "", _css(), flags=re.S)
    return [(sel.strip(), body) for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text)
            if 'data-theme="dark"' not in sel]


def test_flat_surfaces_no_drop_shadows_in_light_rules():
    for sel, body in _light_rules():
        for shadow in re.findall(r"box-shadow:\s*([^;]+)", body):
            assert shadow.strip().startswith(("inset", "none")), (sel, shadow)


def test_gradients_only_draw_the_completeness_bar():
    for sel, body in _light_rules():
        if "gradient(" in body:
            assert sel == ".quality-pill::before", sel


def test_marketing_copy_is_gone():
    html = INDEX.read_text(encoding="utf-8")
    js = APP.read_text(encoding="utf-8")
    for phrase in ["DATA INTELLIGENCE", "Secure workspace", "Understand your data."]:
        assert phrase not in html, phrase
        assert phrase not in js, phrase


def test_page_heading_is_plain():
    html = INDEX.read_text(encoding="utf-8")
    assert '<h1 id="pageTitle">Data profile</h1>' in html
    js = APP.read_text(encoding="utf-8")
    # The dataset name shows under Active dataset, so the heading stays plain.
    assert re.search(r'function profileHeading\(\) \{\s*return "Data profile";', js)


# --- Type badges and completeness bars ---------------------------------------

import shutil
import subprocess

NODE = shutil.which("node")


def _js_function(name):
    js = APP.read_text(encoding="utf-8")
    match = re.search(r"function " + name + r"\([^)]*\) \{\n.*?\n\}\n", js.replace("\r\n", "\n"), re.S)
    assert match, name
    return match.group(0)


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_quality_level_thresholds():
    script = _js_function("qualityLevel") + (
        "process.stdout.write([100, 95, 94.9, 80, 79.9, 0].map(qualityLevel).join(','));"
    )
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True).stdout
    assert out == "good,good,medium,medium,low,low"


def test_column_table_sets_type_and_bar_width():
    js = APP.read_text(encoding="utf-8")
    assert "type.dataset.type = column.filterType;" in js
    assert 'pill.className = "quality-pill quality-" + qualityLevel(column.completeness);' in js
    assert 'pill.style.setProperty("--pct", `${column.completeness}%`);' in js


def test_inspector_sets_type_mark_and_completeness_level():
    html = INDEX.read_text(encoding="utf-8")
    assert 'id="detailTypeMark"' in html
    assert 'id="detailCompletenessSection"' in html
    js = APP.read_text(encoding="utf-8")
    assert "typeMark.dataset.type = column.filterType;" in js
    assert "completenessSection.dataset.level = qualityLevel(column.completeness);" in js


@pytest.mark.parametrize("data_type", ["integer", "float", "date", "boolean", "other"])
def test_every_type_filter_has_a_badge_glyph(data_type):
    assert f'[data-type="{data_type}"]::before' in _css()


@pytest.mark.parametrize("level,bar", [("medium", "--warn-bar"), ("low", "--bad-bar")])
def test_completeness_bar_colour_follows_level(level, bar):
    css = _css()
    assert f'.quality-{level} {{ --q: var({bar});' in css
    assert f'.completeness-section[data-level="{level}"] .progress-fill {{ background: var({bar}); }}' in css


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("bar", ["--ok-bar", "--warn-bar", "--bad-bar"])
def test_bars_stand_out_from_their_track(theme, bar):
    """Non-text graphics need 3:1 against what is next to them (WCAG 1.4.11)."""
    t = tokens(theme)
    assert contrast(t[bar], t["--surface"]) >= 3.0, (theme, bar)


def _rule_tokens(selector):
    body = " ".join(_blocks(selector))
    colour = re.search(r"(?<![-\w])color\s*:\s*var\((--[\w-]+)\)", body)
    background = re.search(r"background\s*:\s*var\((--[\w-]+)\)", body)
    assert colour and background, selector
    return colour.group(1), background.group(1)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_saved_profile_badge_contrast(theme):
    fg, bg = _rule_tokens(".status-saved")
    t = tokens(theme)
    ratio = contrast(t[fg], t[bg])
    assert ratio >= AA_TEXT, f"{theme}: .status-saved {fg} on {bg} = {ratio:.2f}"


def test_saved_profile_badge_is_not_the_success_green():
    assert set(_rule_tokens(".status-saved")).isdisjoint(_rule_tokens(".status-success"))


# The 300-500 MB "Large file" message under the upload box (on the panel surface).
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("selector", [".helper-text.warning", ".inline-message.warning"])
def test_warning_message_is_amber_and_readable(theme, selector):
    css = _css()
    rule = re.search(r"[^{}]*" + re.escape(selector) + r"[^{}]*\{([^{}]*)\}", css)
    assert rule, selector
    colour = re.search(r"(?<![-\w])color\s*:\s*var\((--[\w-]+)\)", rule.group(1))
    assert colour and colour.group(1) == "--warn"
    t = tokens(theme)
    ratio = contrast(t["--warn"], t["--surface"])
    assert ratio >= AA_TEXT, f"{theme}: --warn on --surface = {ratio:.2f}"
