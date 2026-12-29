"""2026-12-28 batch: probe feed guard (#24), TL0 reference epochs
(#26), same-tool M6 (#27), override modelling (#28), and the
G91/G20 modal gaps (#30). All programs and logs are hand-written
synthetic strings; all machine numbers are synthetic test values.
"""

import dataclasses

from nccheck.checks import check_modal, check_travel_box
from nccheck.parser import parse_program
from nccheck.registry import Tl0Anchor
from nccheck.runlog import audit_runlog, parse_runlog


def _reg(example_registry, **over):
    base = dict(feed_max=2000.0, feed_max_published=2000.0,
                spindle_rpm_max=12000.0,
                spindle_rpm_published=13000.0)
    base.update(over)
    return dataclasses.replace(example_registry, **base)


def _modal(text, reg):
    prog = parse_program(text, reg.g54_offset,
                         reg.plate_top_machine_z)
    return prog, check_modal(prog, reg)


def _hits(res, severity, needle):
    return [f for f in res.findings
            if f.severity == severity and needle in f.message]


# ------------------------------------------------------------- #24 probe

def test_xy_probe_above_slow_rate_warns(example_registry):
    text = "G90 G21\nG0 X10 Y10 Z3\nG38.2 X20 F200\n"
    _p, res = _modal(text, _reg(example_registry))
    hits = _hits(res, "WARN", "side")
    assert len(hits) == 1 and "F90" in hits[0].message


def test_xy_probe_at_slow_rate_is_silent(example_registry):
    text = "G90 G21\nG0 X10 Y10 Z3\nG38.2 X20 F90\n"
    _p, res = _modal(text, _reg(example_registry))
    assert not _hits(res, "WARN", "probe")


def test_z_probe_between_rates_is_silent(example_registry):
    text = "G90 G21\nG0 X10 Y10 Z3\nG38.2 Z-5 F200\n"
    _p, res = _modal(text, _reg(example_registry))
    assert not _hits(res, "WARN", "probe")


def test_fast_probe_names_missing_clamp(example_registry):
    text = "G90 G21\nG0 X10 Y10 Z3\nG38.2 Z-5 F2000\n"
    _p, res = _modal(text, _reg(example_registry))
    hits = _hits(res, "WARN", "does not clamp")
    assert len(hits) == 1 and "F300" in hits[0].message


def test_probe_rates_fallback_is_named(example_registry):
    # Example config declares no probe rates: the fallback source
    # must be stated in the finding.
    text = "G90 G21\nG38.2 Z-5 F2000\n"
    _p, res = _modal(text, _reg(example_registry))
    assert _hits(res, "WARN", "fallback")
    reg = _reg(example_registry, probe_rates_declared=True)
    _p, res = _modal(text, reg)
    assert not _hits(res, "WARN", "fallback")


# ------------------------------------------------------- #30 G91 / G20

def test_ends_in_g91_warns_with_set_line(example_registry):
    text = "G90 G21\nG0 X10 Y10\nG91\nG1 X5 F500\nM30\n"
    prog, res = _modal(text, _reg(example_registry))
    assert prog.ends_in_g91_line == 3
    hits = _hits(res, "WARN", "incremental mode")
    assert len(hits) == 1 and hits[0].line == 3


def test_g90_restored_before_end_is_silent(example_registry):
    text = "G90 G21\nG91\nG1 X5 F500\nG90\nG0 X10 Y10\nM30\n"
    prog, res = _modal(text, _reg(example_registry))
    assert prog.ends_in_g91_line is None
    assert not _hits(res, "WARN", "incremental mode")


def test_unanchored_g91_start_is_unknown(example_registry):
    reg = _reg(example_registry)
    text = "G21\nG91\nG1 X500 Y500 F500\nG90\nG0 X10 Y10\n"
    prog, res = _modal(text, reg)
    assert prog.unanchored_g91_line == 3
    assert _hits(res, "WARN", "start position is unknown")
    # The fake-seed endpoint (500, 500) must not be judged
    # against the travel box; the anchored arrival is inside.
    travel = check_travel_box(prog, reg, {})
    assert not _hits(travel, "FAIL", "outside")
    assert not _hits(travel, "WARN", "outside")


def test_g20_scales_geometry_and_feed(example_registry):
    reg = _reg(example_registry)
    # X4 inch = 101.6 mm (inside the 200 mm example box);
    # F100 inch/min = 2540 mm/min (over the 2000 cap).
    text = "G90\nG20\nG1 X4 Y1 F100\n"
    prog, res = _modal(text, reg)
    seg = prog.segments[-1]
    assert abs(seg.x1 - 101.6) < 1e-9
    assert abs(seg.feed - 2540.0) < 1e-9
    assert _hits(res, "FAIL", "inch units")  # modal FAIL retained
    travel = check_travel_box(prog, reg, {})
    assert not _hits(travel, "WARN", "outside")


def test_g20_word_order_does_not_matter(example_registry):
    reg = _reg(example_registry)
    prog, _res = _modal("G90\nX4 G20\n", reg)
    assert abs(prog.segments[-1].x1 - 101.6) < 1e-9
    prog, _res = _modal("G90 G20\nX4\nG21 X10\n", reg)
    assert abs(prog.segments[-1].x1 - 10.0) < 1e-9


def test_g20_arc_radius_scales(example_registry):
    reg = _reg(example_registry)
    prog, _res = _modal("G90 G20\nG0 X0 Y0\nG2 X1 Y0 I0.5 J0 F10\n",
                        reg)
    arc = [f for f in prog.arc_facts if f["kind"] == "ij"]
    assert arc and abs(arc[0]["r_start"] - 12.7) < 1e-9


# ---------------------------------------------------- #27 same-tool M6

def test_same_tool_m6_warns_when_declared_skip(example_registry):
    reg = _reg(example_registry, same_tool_m6="skip")
    text = "G90 G21\nT3 M6\nG0 X10 Y10\nT3 M6\n"
    _p, res = _modal(text, reg)
    hits = _hits(res, "WARN", "already active")
    assert len(hits) == 1 and hits[0].line == 4
    assert "no tool-length re-measurement" in hits[0].message


def test_first_m6_is_info_dependency(example_registry):
    reg = _reg(example_registry, same_tool_m6="skip")
    _p, res = _modal("G90 G21\nT3 M6\nG0 X10 Y10\n", reg)
    assert _hits(res, "INFO", "already loaded")
    assert not _hits(res, "WARN", "already active")


def test_same_tool_m6_unknown_dialect_is_loud(example_registry):
    reg = _reg(example_registry)  # dialect undeclared
    text = "G90 G21\nT3 M6\nT3 M6\n"
    _p, res = _modal(text, reg)
    assert _hits(res, "WARN", "not declared")


def test_same_tool_m6_remeasure_is_silent(example_registry):
    reg = _reg(example_registry, same_tool_m6="remeasure")
    _p, res = _modal("G90 G21\nT3 M6\nT3 M6\n", reg)
    assert not _hits(res, "WARN", "already active")
    assert not _hits(res, "INFO", "first M6")


def test_different_tool_m6_is_silent(example_registry):
    reg = _reg(example_registry, same_tool_m6="skip")
    _p, res = _modal("G90 G21\nT3 M6\nT4 M6\n", reg)
    assert not _hits(res, "WARN", "already active")


# ------------------------------------------------------ #28 overrides

def test_override_effective_spindle_over_cap(example_registry):
    reg = _reg(example_registry, override_codes=True)
    # Commanded 12000 is within the published 13000; x150% is not.
    text = ("G90 G21\nT3 M6\nM223 S150\nS12000 M3\n"
            "G1 X10 Y10 F500\nM5\nM223 S100\n")
    _p, res = _modal(text, reg)
    hits = _hits(res, "WARN", "effective speed")
    assert len(hits) == 1 and "18000" in hits[0].message


def test_override_effective_feed_over_cap(example_registry):
    reg = _reg(example_registry, override_codes=True)
    text = ("G90 G21\nT3 M6\nM220 S200\nS8000 M3\n"
            "G1 X10 Y10 F1500\nM5\nM220 S100\n")
    _p, res = _modal(text, reg)
    hits = _hits(res, "WARN", "effective feed")
    assert len(hits) == 1 and "3000" in hits[0].message


def test_override_within_caps_is_silent(example_registry):
    reg = _reg(example_registry, override_codes=True)
    text = ("G90 G21\nT3 M6\nM220 S120\nM223 S120\nS8000 M3\n"
            "G1 X10 Y10 F1000\nM5\nM220 S100\nM223 S100\n")
    _p, res = _modal(text, reg)
    assert not _hits(res, "WARN", "effective")
    assert not _hits(res, "INFO", "still set")


def test_low_override_cutting_warns_rubbing(example_registry):
    reg = _reg(example_registry, override_codes=True)
    text = ("G90 G21\nT3 M6\nM220 S30\nS8000 M3\n"
            "G0 X10 Y10 Z3\nG1 Z-2 F500\nM5\nM220 S100\n")
    _p, res = _modal(text, reg)
    assert _hits(res, "WARN", "rubbing")


def test_override_left_at_end_is_info(example_registry):
    reg = _reg(example_registry, override_codes=True)
    text = "G90 G21\nM220 S150\nG1 X10 Y10 F500\n"
    _p, res = _modal(text, reg)
    assert _hits(res, "INFO", "still set")


def test_override_undeclared_keeps_unmodeled(example_registry):
    reg = _reg(example_registry)  # override semantics undeclared
    text = "G90 G21\nM220 S150\nG1 X10 Y10 F1500\n"
    _p, res = _modal(text, reg)
    assert not _hits(res, "WARN", "effective feed")
    assert _hits(res, "WARN", "M220")


# ------------------------------------------------- #26 TL0 epochs

EPOCH_LOG = """\
## 2026-11-28
### R1
- TL0(T3) = 4.000
## 2026-12-01
### R2
- material zero set in the wizard
- TL0(T3) = 9.500
## 2026-12-02
### R3
- TL0(T3) = 9.510
"""


def test_reset_segments_epochs_and_kills_false_drift(
        example_registry):
    log = parse_runlog(EPOCH_LOG)
    assert len(log.resets) == 1
    assert [r.epoch for r in log.tl0] == [0, 1, 1]
    report = audit_runlog(log, example_registry)
    # 4.000 -> 9.500 straddles the reset: not drift. Within the
    # new epoch 9.500 -> 9.510 is inside the threshold.
    assert not [f for f in report.findings
                if f.check_id == "tl0-drift"]
    assert [f for f in report.findings
            if f.check_id == "tl0-reference-reset"]


def test_drift_within_epoch_still_warns(example_registry):
    text = EPOCH_LOG.replace("9.510", "9.700")
    report = audit_runlog(parse_runlog(text), example_registry)
    assert [f for f in report.findings
            if f.check_id == "tl0-drift"]


def test_g10_z_line_is_a_reset(example_registry):
    text = ("## 2026-11-28\n### R1\n- TL0(T3) = 4.000\n"
            "- sent G10 L2 P1 Z-12.5\n"
            "## 2026-11-29\n### R2\n- TL0(T3) = 9.500\n")
    log = parse_runlog(text)
    assert len(log.resets) == 1
    assert [r.epoch for r in log.tl0] == [0, 1]


def test_anchor_stale_after_reset_refuses_conversion(
        example_registry):
    reg = dataclasses.replace(
        example_registry,
        tl0_anchor=Tl0Anchor(tool_number=3, tl0=4.0,
                             stickout_mm=30.0,
                             valid_from="2026-11-28"))
    report = audit_runlog(parse_runlog(EPOCH_LOG), reg)
    assert report.stickout == []
    assert [f for f in report.findings
            if f.check_id == "tl0-anchor-stale"]


def test_anchor_after_reset_converts(example_registry):
    reg = dataclasses.replace(
        example_registry,
        tl0_anchor=Tl0Anchor(tool_number=3, tl0=9.5,
                             stickout_mm=30.0,
                             valid_from="2026-12-01"))
    report = audit_runlog(parse_runlog(EPOCH_LOG), reg)
    assert len(report.stickout) == 1
    assert abs(report.stickout[0].stickout_mm - 30.01) < 1e-9
    assert report.stickout[0].epoch == 1


def test_no_reset_recorded_states_epoch_unknown(example_registry):
    text = "## 2026-11-28\n### R1\n- TL0(T3) = 4.000\n"
    report = audit_runlog(parse_runlog(text), example_registry)
    assert any("continuity" in n for n in report.notes)


def test_g10_z_static_warns_when_declared(example_registry):
    reg = _reg(example_registry, g10_z_resets_tl0=True)
    _p, res = _modal("G90 G21\nG10 L2 P1 Z-5\nG0 X10 Y10\n", reg)
    assert _hits(res, "WARN", "re-bases the tool-length")


def test_g10_z_static_unknown_when_undeclared(example_registry):
    reg = _reg(example_registry)
    _p, res = _modal("G90 G21\nG10 L2 P1 Z-5\nG0 X10 Y10\n", reg)
    assert _hits(res, "INFO", "not declared")
