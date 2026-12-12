"""Feed-scan tests: modal-F contamination, probe feed, and the
data-tier speed caps. All programs are hand-written synthetic
strings; all machine numbers are synthetic test values.
"""

import dataclasses

from nccheck.checks import check_modal
from nccheck.parser import parse_program


def _reg(example_registry, **over):
    base = dict(feed_max=2000.0, feed_max_published=2000.0,
                spindle_rpm_max=12000.0,
                spindle_rpm_published=13000.0,
                feed_firmware_clamp=2800.0)
    base.update(over)
    return dataclasses.replace(example_registry, **base)


def _modal(text, reg):
    prog = parse_program(text, reg.g54_offset,
                         reg.plate_top_machine_z)
    return check_modal(prog, reg)


def _warns(res):
    return [f for f in res.findings if f.severity == "WARN"]


# ------------------------------------------------------- plunge scan

def test_contaminated_plunge_warns(example_registry):
    # Tool plunges at its preset F200 twice; once it plunges into
    # new material at F1000 -- the stuffed generic feed.
    text = ("G90 G21\nT3 M6\nS8000 M3\n"
            "G0 X10 Y10 Z3\nG1 Z-2 F200\nG0 Z3\n"
            "G0 X20 Y10\nG1 Z-2 F200\nG0 Z3\n"
            "G0 X30 Y10\nG1 Z-2 F1000\nG0 Z3\nM5\n")
    res = _modal(text, _reg(example_registry))
    hits = [f for f in _warns(res) if "plunge" in f.message]
    assert len(hits) == 1
    assert "F1000" in hits[0].message and "F200" in hits[0].message


def test_fast_approach_above_stock_is_silent(example_registry):
    # The common CAM pattern: fast Z-down to just above the stock
    # top, then the preset plunge. Fast, but cutting nothing.
    text = ("G90 G21\nT3 M6\nS8000 M3\n"
            "G0 X10 Y10 Z3\nG1 Z0.13 F1000\nG1 Z-2 F200\nG0 Z3\n"
            "G0 X20 Y10\nG1 Z0.13 F1000\nG1 Z-2 F200\nG0 Z3\nM5\n")
    res = _modal(text, _reg(example_registry))
    assert not [f for f in _warns(res) if "plunge" in f.message]


def test_fast_reentry_to_prior_floor_is_silent(example_registry):
    # Peck-style re-entry: fast down to exactly the floor the
    # previous pass cut, then preset feed deeper. No new material
    # is cut by the fast move.
    text = ("G90 G21\nT3 M6\nS8000 M3\n"
            "G0 X10 Y10 Z2\nG1 Z-0.2 F100\nG0 Z2\n"
            "G1 Z-0.2 F1000\nG1 Z-0.6 F100\nG0 Z2\n"
            "G1 Z-0.6 F1000\nG1 Z-1.0 F100\nG0 Z2\nM5\n")
    res = _modal(text, _reg(example_registry))
    assert not [f for f in _warns(res) if "plunge" in f.message]


def test_uniform_plunge_feed_has_no_reference(example_registry):
    text = ("G90 G21\nT3 M6\nS8000 M3\n"
            "G0 X10 Y10 Z3\nG1 Z-2 F800\nG0 Z3\n"
            "G0 X20 Y10\nG1 Z-2 F800\nG0 Z3\nM5\n")
    res = _modal(text, _reg(example_registry))
    assert not [f for f in _warns(res) if "plunge" in f.message]
    assert any("no second plunge feed" in f.message
               for f in res.findings if f.severity == "INFO")


def test_absolute_plunge_ceiling_when_configured(example_registry):
    text = ("G90 G21\nT3 M6\nS8000 M3\n"
            "G0 X10 Y10 Z3\nG1 Z-2 F800\nG0 Z3\nM5\n")
    res = _modal(text, _reg(example_registry, plunge_feed_warn=500.0))
    assert [f for f in _warns(res) if "plunge" in f.message]


def test_micro_z_step_in_3d_path_is_not_a_plunge(example_registry):
    # 3D contouring at F500 with a momentary XY-stationary micro
    # Z step; the tool's real plunges run at F200.
    text = ("G90 G21\nT3 M6\nS8000 M3\n"
            "G0 X10 Y10 Z3\nG1 Z-2 F200\nG0 Z3\n"
            "G0 X20 Y20\nG1 Z-5 F200\n"
            "G1 X20.1 Y20 Z-5.01 F500\nG1 X20.1 Y20 Z-5.02\n"
            "G1 X20.2 Y20 Z-5.03\nG0 Z3\nM5\n")
    res = _modal(text, _reg(example_registry))
    assert not [f for f in _warns(res) if "plunge" in f.message]


def test_fast_retract_is_never_reported(example_registry):
    text = ("G90 G21\nT3 M6\nS8000 M3\n"
            "G0 X10 Y10 Z3\nG1 Z-2 F200\nG1 Z3 F1000\n"
            "G0 X20 Y10\nG1 Z-2 F200\nG1 Z3 F1000\nM5\n")
    res = _modal(text, _reg(example_registry))
    assert not _warns(res)


# -------------------------------------------------------- probe scan

def test_fast_probe_warns(example_registry):
    text = "G90 G21\nG38.2 Z-5 F1000\n"
    res = _modal(text, _reg(example_registry))
    assert [f for f in _warns(res) if "probe" in f.message]


def test_slow_probe_is_silent(example_registry):
    text = "G90 G21\nG38.2 Z-5 F50\n"
    res = _modal(text, _reg(example_registry))
    assert not [f for f in _warns(res) if "probe" in f.message]


# ------------------------------------------------------------- caps

def test_feed_over_published_warns_with_ambiguity_note(
        example_registry):
    text = "G90 G21\nS8000 M3\nG1 X100 Y10 F2500\nM5\n"
    res = _modal(text, _reg(example_registry))
    hits = [f for f in _warns(res) if "published" in f.message]
    assert len(hits) == 1
    assert "per-axis or vector" in hits[0].message
    assert res.status == "WARN"


def test_feed_over_firmware_clamp_strong_warn(example_registry):
    text = "G90 G21\nS8000 M3\nG1 X100 Y10 F3200\nM5\n"
    res = _modal(text, _reg(example_registry))
    hits = [f for f in _warns(res) if "clamp" in f.message]
    assert len(hits) == 1
    assert res.status == "WARN"


def test_spindle_tiers(example_registry):
    reg = _reg(example_registry)
    res = _modal("G90 G21\nT3 M6\nS12500 M3\nG1 X10 F500\nM5\n", reg)
    assert any("configured cap" in f.message for f in _warns(res))
    res = _modal("G90 G21\nT3 M6\nS13500 M3\nG1 X10 F500\nM5\n", reg)
    assert any("published" in f.message for f in _warns(res))
    res = _modal("G90 G21\nT3 M6\nS12000 M3\nG1 X10 F500\nM5\n", reg)
    assert not _warns(res)


def test_per_axis_component_check(example_registry):
    reg = _reg(example_registry,
               axis_feed_max={"x": 1000.0, "y": 1000.0, "z": 500.0})
    # Pure X at F2000: X component 2000 > 1000.
    res = _modal("G90 G21\nS8000 M3\nG1 X100 F2000\nM5\n", reg)
    assert any("X-axis" in f.message for f in _warns(res))
    # 45-degree diagonal at F2000: components ~1414, still over.
    res = _modal("G90 G21\nS8000 M3\nG1 X100 Y100 F2000\nM5\n", reg)
    assert any("X-axis" in f.message for f in _warns(res))
    # Diagonal at F1200: components ~849, within limits.
    res = _modal("G90 G21\nS8000 M3\nG1 X100 Y100 F1200\nM5\n", reg)
    assert not [f for f in _warns(res) if "axis" in f.message]


def test_per_axis_absent_is_loud_skip(example_registry):
    res = _modal("G90 G21\nS8000 M3\nG1 X100 F1000\nM5\n",
                 _reg(example_registry))
    assert any("per-axis" in f.message and "not checked" in f.message
               for f in res.findings if f.severity == "INFO")


def test_tool_change_feed_recorded_not_judged(example_registry):
    # A stray fast F on the tool-change line moves nothing; the
    # next motion sets its own feed. Recorded in data, no finding.
    text = ("G90 G21\nT3 M6 F7777\nS8000 M3\n"
            "G0 X10 Y10 Z3\nG1 Z-2 F200\nG0 Z3\nM5\n")
    res = _modal(text, _reg(example_registry))
    assert not _warns(res)
    assert res.data["tool_changes"] == [
        {"line": 2, "tool": 3, "feed": 7777.0}]
