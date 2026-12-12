"""Spindle-rotation appropriateness tests: tool kind, laser mode,
no-declaration, probe/cut/tool-change/end state. All programs are
hand-written synthetic strings with synthetic tool numbers; kind
declarations are synthetic supplement entries.
"""

import dataclasses
import json

import pytest

from nccheck.checks import Options, check_modal
from nccheck.parser import parse_program
from nccheck.supplement import OalEntry, load_oal_supplement

# Synthetic kind declarations: 41 probe, 42 laser, 43 pen,
# 44 drag knife, 45 unrecognised kind, 3 plain cutter entry.
KINDS = {
    41: OalEntry(None, "test", "probe"),
    42: OalEntry(None, "test", "laser"),
    43: OalEntry(None, "test", "pen"),
    44: OalEntry(None, "test", "drag_knife"),
    45: OalEntry(50.0, "test", "wobble"),
    3: OalEntry(50.0, "test"),
}


def _modal(text, reg, tool_oal=KINDS):
    prog = parse_program(text, reg.g54_offset,
                         reg.plate_top_machine_z)
    return check_modal(prog, reg, Options(tool_oal=tool_oal))


def _sev(res, severity):
    return [f for f in res.findings if f.severity == severity]


def _has(res, severity, needle):
    return [f for f in _sev(res, severity) if needle in f.message]


# ------------------------------------------- non-rotating attachments

@pytest.mark.parametrize("tool,kind", [(41, "probe"), (43, "pen"),
                                       (44, "drag_knife")])
def test_nonrotating_tool_commanded_to_rotate_fails(
        example_registry, tool, kind):
    text = f"G90 G21\nT{tool} M6\nS8000 M3\nG1 X10 F500\nM5\n"
    res = _modal(text, example_registry)
    hits = _has(res, "FAIL", "non-rotating")
    assert len(hits) == 1 and kind in hits[0].message
    assert res.status == "FAIL"


def test_nonrotating_tool_m4_also_fails(example_registry):
    text = "G90 G21\nT41 M6\nS8000 M4\nM5\n"
    res = _modal(text, example_registry)
    assert _has(res, "FAIL", "non-rotating")


def test_probe_tool_without_rotation_is_silent(example_registry):
    text = ("G90 G21\nT41 M6\nG0 X10 Y10 Z3\n"
            "G38.2 Z-5 F50\nG0 Z3\n")
    res = _modal(text, example_registry)
    assert not _sev(res, "FAIL")
    assert not _has(res, "WARN", "probe move")


def test_cutter_entry_without_kind_rotates_silently(
        example_registry):
    # An entry with no kind field declares a cutter (the
    # historical supplement content): no migration needed.
    text = "G90 G21\nT3 M6\nS8000 M3\nG1 X10 F500\nM5\n"
    res = _modal(text, example_registry)
    assert not _sev(res, "FAIL") and not _sev(res, "WARN")


def test_laser_kind_without_laser_mode_warns(example_registry):
    text = "G90 G21\nT42 M6\nS8000 M3\nG1 X10 F500\nM5\n"
    res = _modal(text, example_registry)
    assert _has(res, "WARN", "kind=laser")
    assert not _sev(res, "FAIL")


def test_unknown_kind_is_loud_and_not_a_cutter(example_registry):
    # Rotation is not FAILed (kind unknown, not declared
    # non-rotating), the unknown string is reported, and cutting
    # with the spindle off is still judged (unknown != exempt).
    text = ("G90 G21\nT45 M6\nS8000 M3\nM5\n"
            "G0 X10 Y10 Z3\nG1 Z-2 F200\n")
    res = _modal(text, example_registry)
    assert _has(res, "INFO", "unrecognised kind")
    assert not _sev(res, "FAIL")
    assert _has(res, "WARN", "spindle off")


# ------------------------------------------------------------ laser mode

LASER_CLEAN = ("G21\nG90\nM321\nG0 X1 Y2\nM3 S0.50\n"
               "G1 X6 F2000\nM5\nG0 X10 Y10\nM3 S0.25\n"
               "G1 X16 F2000\nM5\nG0 X0 Y0\nM322\n")


def test_laser_mode_file_is_silent(example_registry):
    # M321 + M3 S<fraction> + M5, no tool declaration: no
    # rotation findings, INFO only for the missing declaration
    # (laser mode declares the attachment class).
    res = _modal(LASER_CLEAN, example_registry)
    assert not _sev(res, "FAIL") and not _sev(res, "WARN")
    assert _has(res, "INFO", "laser mode (M321) declares")


def test_laser_power_fraction_out_of_range_warns(example_registry):
    text = ("G21\nM321\nG0 X1 Y2\nM3 S2000\nG1 X6 F500\n"
            "M5\nM322\n")
    res = _modal(text, example_registry)
    assert _has(res, "WARN", "power-fraction")
    # Judged as laser power, not as a spindle-speed cap breach.
    assert not _has(res, "WARN", "spindle speed")


def test_laser_feed_not_judged_by_router_feed_cap(example_registry):
    text = ("G21\nM321\nM3 S0.5\nG1 X60 F9000\nM5\nM322\n")
    res = _modal(text, example_registry)
    assert not _has(res, "WARN", "feed")


def test_laser_on_during_rapid_warns(example_registry):
    text = ("G21\nM321\nM3 S0.5\nG1 X6 F500\nG0 X20 Y20\n"
            "M5\nM322\n")
    res = _modal(text, example_registry)
    assert _has(res, "WARN", "rapid")


def test_laser_left_on_and_mode_unclosed_warn(example_registry):
    text = "G21\nM321\nM3 S0.5\nG1 X6 F500\n"
    res = _modal(text, example_registry)
    assert _has(res, "WARN", "laser output still on")
    assert _has(res, "WARN", "never closed")


def test_laser_mode_unclosed_but_output_off_warns(example_registry):
    text = "G21\nM321\nM3 S0.5\nG1 X6 F500\nM5\n"
    res = _modal(text, example_registry)
    assert _has(res, "WARN", "never closed")
    assert not _has(res, "WARN", "still on")


def test_tool_change_inside_laser_mode_warns(example_registry):
    text = "G21\nM321\nT3 M6\nM322\n"
    res = _modal(text, example_registry)
    assert _has(res, "WARN", "inside laser mode")


# ------------------------------------------------------ no declaration

def test_no_declaration_rotating_warns(example_registry):
    text = "G90 G21\nS8000 M3\nG1 X10 F500\nM5\n"
    res = _modal(text, example_registry)
    hits = _has(res, "WARN", "no tool declaration")
    assert len(hits) == 1
    assert "pre-installed" in hits[0].message
    assert "unverifiable" in hits[0].message


def test_no_declaration_cutting_warns(example_registry):
    text = "G90 G21\nG0 X10 Y10 Z3\nG1 Z-2 F200\nG0 Z3\n"
    res = _modal(text, example_registry)
    assert _has(res, "WARN", "no tool declaration")


def test_no_declaration_downgradable_to_info(example_registry):
    reg = dataclasses.replace(
        example_registry, no_tool_declaration_severity="INFO")
    text = "G90 G21\nS8000 M3\nG1 X10 F500\nM5\n"
    res = _modal(text, reg)
    assert not _has(res, "WARN", "no tool declaration")
    assert _has(res, "INFO", "no tool declaration")


def test_declared_tool_is_silent(example_registry):
    text = "G90 G21\nT3 M6\nS8000 M3\nG1 X10 F500\nM5\n"
    res = _modal(text, example_registry)
    assert not _has(res, "WARN", "no tool declaration")
    assert not _has(res, "INFO", "no tool declaration")


def test_no_declaration_idle_file_info_only(example_registry):
    text = "G90 G21\nG0 X10 Y10 Z3\nG0 X20 Y20\n"
    res = _modal(text, example_registry)
    assert not _sev(res, "WARN")
    assert _has(res, "INFO", "never rotates")


# ------------------------------------------------------- state checks

def test_probe_move_with_spindle_turning_warns(example_registry):
    text = ("G90 G21\nT3 M6\nS8000 M3\nG0 X10 Y10 Z3\n"
            "G38.2 Z-5 F50\nM5\n")
    res = _modal(text, example_registry)
    assert _has(res, "WARN", "spindle turning")


def test_cutting_new_material_spindle_off_warns(example_registry):
    text = ("G90 G21\nT3 M6\nG0 X10 Y10 Z3\nG1 Z-2 F200\n"
            "G1 X30 F500\nG0 Z3\n")
    res = _modal(text, example_registry)
    hits = _has(res, "WARN", "spindle off")
    assert len(hits) == 1  # summarised, not per-segment


def test_cutting_spindle_on_is_silent(example_registry):
    text = ("G90 G21\nT3 M6\nS8000 M3\nG0 X10 Y10 Z3\n"
            "G1 Z-2 F200\nG1 X30 F500\nG0 Z3\nM5\n")
    res = _modal(text, example_registry)
    assert not _has(res, "WARN", "spindle off")


def test_drag_knife_cutting_unrotated_is_exempt(example_registry):
    text = ("G90 G21\nT44 M6\nG0 X10 Y10 Z3\nG1 Z-2 F200\n"
            "G1 X30 F500\nG0 Z3\n")
    res = _modal(text, example_registry)
    assert not _has(res, "WARN", "spindle off")
    assert not _sev(res, "FAIL")


def test_approach_above_stock_spindle_off_is_silent(
        example_registry):
    # Fast approach ending above the stock top cuts nothing;
    # spindle state is irrelevant until material entry.
    text = ("G90 G21\nT3 M6\nG0 X10 Y10 Z3\nG1 Z0.13 F1000\n"
            "G0 Z3\n")
    res = _modal(text, example_registry)
    assert not _has(res, "WARN", "spindle off")


def test_reentry_to_prior_floor_spindle_off_is_silent(
        example_registry):
    # The floor at this XY was already cut (spindle on); a later
    # unrotated re-entry to exactly that floor cuts no new
    # material.
    text = ("G90 G21\nT3 M6\nS8000 M3\nG0 X10 Y10 Z3\n"
            "G1 Z-2 F200\nG0 Z3\nM5\nG1 Z-2 F1000\nG0 Z3\n")
    res = _modal(text, example_registry)
    assert not _has(res, "WARN", "spindle off")


def test_tool_change_while_spinning_warns(example_registry):
    text = "G90 G21\nT3 M6\nS8000 M3\nT41 M6\nM5\n"
    res = _modal(text, example_registry)
    assert _has(res, "WARN", "tool change")
    # The probe tool also ends up rotating: state, not just the
    # M3 word, is judged.
    assert _has(res, "FAIL", "non-rotating")


def test_tool_change_after_stop_is_silent(example_registry):
    text = "G90 G21\nT3 M6\nS8000 M3\nM5\nT41 M6\n"
    res = _modal(text, example_registry)
    assert not _has(res, "WARN", "tool change")
    assert not _sev(res, "FAIL")


def test_stop_and_change_same_block_is_silent(example_registry):
    text = "G90 G21\nT3 M6\nS8000 M3\nM5 T41 M6\n"
    res = _modal(text, example_registry)
    assert not _has(res, "WARN", "tool change")
    assert not _sev(res, "FAIL")


def test_program_end_spindle_on_warns(example_registry):
    res = _modal("G90 G21\nT3 M6\nS8000 M3\nG1 X10 F500\nM30\n",
                 example_registry)
    assert _has(res, "WARN", "still turning")


def test_program_end_after_stop_is_silent(example_registry):
    res = _modal(
        "G90 G21\nT3 M6\nS8000 M3\nG1 X10 F500\nM5\nM30\n",
        example_registry)
    assert not _sev(res, "WARN")


def test_eof_spindle_on_warns(example_registry):
    res = _modal("G90 G21\nT3 M6\nS8000 M3\nG1 X10 F500\n",
                 example_registry)
    assert _has(res, "WARN", "still turning")


# ------------------------------------------------------ supplement I/O

def test_supplement_kind_entries_load(tmp_path):
    path = tmp_path / "tools.json"
    path.write_text(json.dumps({"tools": {
        "41": {"kind": "probe", "source": "declared"},
        "3": {"oal_mm": 50.0, "kind": "cutter"},
        "8": 63.5}}))
    out = load_oal_supplement(path)
    assert out[41].kind == "probe" and out[41].oal_mm is None
    assert out[3].kind == "cutter" and out[3].oal_mm == 50.0
    assert out[8].kind is None and out[8].oal_mm == 63.5


def test_supplement_entry_without_oal_or_kind_fails(tmp_path):
    path = tmp_path / "tools.json"
    path.write_text(json.dumps({"tools": {"41": {"source": "x"}}}))
    with pytest.raises(ValueError):
        load_oal_supplement(path)


# ------------------------------------------------------------ .mks gate

def test_project_program_skips_spindle_state_loudly(
        example_registry):
    # Synthesised project program: no modal stream. Even a
    # spindle left "on" in synthesised state must not fire the
    # state checks; the skip is stated.
    prog = parse_program("G90 G21\nS8000 M3\nG1 X10 Z-2 F500\n",
                         example_registry.g54_offset,
                         example_registry.plate_top_machine_z)
    prog.has_modal_stream = False
    prog.tools_used = [3]
    prog.tools = {}
    res = check_modal(prog, example_registry,
                      Options(tool_oal=KINDS))
    assert _has(res, "INFO", "not checked")
    assert not _has(res, "WARN", "still turning")
    assert not _has(res, "WARN", "spindle off")
    assert not _has(res, "WARN", "no tool declaration")


def test_project_program_without_tool_identity_warns(
        example_registry):
    prog = parse_program("G90 G21\nG1 X10 Z-2 F500\n",
                         example_registry.g54_offset,
                         example_registry.plate_top_machine_z)
    prog.has_modal_stream = False
    prog.tools_used = []
    prog.tools = {}
    res = check_modal(prog, example_registry,
                      Options(tool_oal=KINDS))
    assert _has(res, "WARN", "no tool identity")
