"""Coverage page (docs/coverage.md) drift gate.

The page promises every G/M code in one of three states and the
per-machine unknown data. This test mechanically checks the page
against the parser's code tables and the shipped model plugins:
a code changing state, or a machine gaining/losing a registered
limit, fails here until the page is updated in the same change.
"""

import json
import re
from pathlib import Path

from nccheck.parser import (
    DIVERGENT_M,
    MODELED_G,
    MODELED_M,
    OFFSET_G,
    WCS_SWITCH_G,
    WHITELIST_G,
    WHITELIST_M,
)

TOOL_DIR = Path(__file__).resolve().parents[1]
PAGE = (TOOL_DIR / "docs" / "coverage.md").read_text(encoding="utf-8")

_ROW = re.compile(
    r"^\|\s*([GM][0-9][0-9A-Za-z./ -]*?)\s*\|\s*"
    r"(modeled|known-skip|unknown-WARN|divergent)\s*\|",
    re.MULTILINE)


def _label(letter, value):
    if value == int(value):
        return f"{letter}{int(value)}"
    return f"{letter}{value:g}"


def _page_states():
    """code label -> set of states the page claims (both languages)."""
    states = {}
    for codes, state in _ROW.findall(PAGE):
        for token in re.split(r"\s*/\s*", codes):
            token = token.strip()
            # Expand ranges like G55-G59 / G55–G59.
            m = re.fullmatch(r"([GM])(\d+)[-–]([GM])?(\d+)", token)
            if m:
                letter, lo, hi = m.group(1), int(m.group(2)), int(m.group(4))
                for v in range(lo, hi + 1):
                    states.setdefault(f"{letter}{v}", set()).add(state)
            elif re.fullmatch(r"[GM][0-9.]+", token):
                states.setdefault(token, set()).add(state)
    return states


def _expected():
    exp = {}
    for v in MODELED_G:
        exp[_label("G", v)] = "modeled"
    for v in WHITELIST_G:
        exp[_label("G", v)] = "known-skip"
    for v in WCS_SWITCH_G | OFFSET_G:
        exp[_label("G", v)] = "unknown-WARN"
    for v in MODELED_M:
        exp[_label("M", v)] = "modeled"
    for v in WHITELIST_M:
        exp[_label("M", v)] = "known-skip"
    for v in DIVERGENT_M:
        exp[_label("M", v)] = "divergent"
    exp["M496"] = "divergent"  # 496 <= v < 497 family
    return exp


def test_every_known_code_listed_in_its_state():
    states = _page_states()
    for code, state in sorted(_expected().items()):
        assert code in states, f"{code} missing from coverage page"
        assert states[code] == {state}, (
            f"{code}: page says {states[code]}, parser state is {state}")


def test_page_claims_no_unknown_code_as_known():
    states = _page_states()
    extra = sorted(set(states) - set(_expected()))
    assert not extra, (
        f"coverage page lists codes the parser does not know: {extra}")


def test_unknown_warn_catchall_stated():
    # The fourth class is everything else; the page must say so in
    # both languages, with examples of each letter.
    assert "其余一切 G 码" in PAGE and "其余一切 M 码" in PAGE
    assert "Every other G code" in PAGE and "Every other M code" in PAGE


def _model(name):
    path = TOOL_DIR / "config" / "models" / name
    return json.loads(path.read_text(encoding="utf-8"))


def test_per_machine_unknowns_match_plugins():
    x1 = _model("tooldance-x1.json")
    assert "feed_max" not in x1["limits"]  # page: feed cap unknown
    assert x1["limits"]["spindle_rpm_max"] == 24000
    assert "dialect" not in x1 and "gantry_profile" not in x1
    assert "spindle_box" not in x1
    assert "--machine tooldance-x1" in PAGE

    c500 = _model("nestworks-c500.json")
    assert c500["reachable_box_plate"]["x"] == [0.0, 240.0]
    assert "dialect" not in c500 and "gantry_profile" not in c500
    assert "spindle_box" not in c500
    assert "--machine nestworks-c500" in PAGE

    z1 = _model("makera-z1pro.json")
    assert z1["limits"]["feed_max"] == 2000
    assert z1["limits"]["spindle_rpm_max"] == 13000
    assert "axis_feed_max" not in z1["limits"]
    assert "line_length_max" not in z1["limits"]
    assert z1["dialect"]["same_tool_m6"] == "skip"
    assert "--machine makera-z1pro" in PAGE


def test_pass_boundary_and_links():
    assert "不承诺安全" in PAGE
    assert "not a promise of safety" in PAGE
    index = (TOOL_DIR / "docs" / "index.md").read_text(encoding="utf-8")
    checks = (TOOL_DIR / "docs" / "checks.md").read_text(encoding="utf-8")
    assert "(coverage.md)" in index
    assert "(coverage.md)" in checks
