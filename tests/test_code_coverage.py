"""Code-coverage batch tests: header honesty (#21), arc geometry
(#20), unmodeled-code warnings (#15), WCS inventory (#2), and
BOM/sentinel input robustness (#21e).

All programs are hand-written synthetic strings. Header blocks
use only fields real Studio exports demonstrably carry.
"""

import dataclasses
import json

import pytest

from nccheck.checks import Options, check_modal
from nccheck.parser import parse_program
from nccheck.registry import Registry, sentinel_warnings

HEADER = """;@MKR|BEGIN
;@MKR|SCHEMA|v=1.0.0
;@MKR|CAM|id=MakeraStudio|name=MakeraStudio|v=0.1.3.0
;@MKR|MACHINE|id=Z1|name=Makera Z1
;@MKR|UNIT|value=mm
;@MKR|MAXFEEDRATE|value=1200
;@MKR|TIME|seconds=60.5
;@MKR|END
"""

BODY = "G90 G21\nT3 M6\nG0 X10 Y10\nM3 S8000\nG1 Z-1 F300\nG1 X20 F800\nM5\n"


def _modal(text, reg, opts=None):
    prog = parse_program(text, reg.g54_offset,
                         reg.plate_top_machine_z)
    return prog, check_modal(prog, reg, opts)


def _hits(res, needle):
    return [f for f in res.findings if needle in f.message]


# ------------------------------------------------------- #21 header

def test_header_well_formed_is_quiet(example_registry):
    _prog, res = _modal(HEADER + BODY, example_registry)
    assert not _hits(res, "MAXFEEDRATE")
    assert not _hits(res, "time estimate")
    assert not _hits(res, "CAM version")


def test_header_feed_hint_above_declared(example_registry):
    text = HEADER + BODY.replace("F800", "F2000")
    _prog, res = _modal(text, example_registry)
    hits = _hits(res, "MAXFEEDRATE")
    assert len(hits) == 1
    assert hits[0].severity == "INFO"  # hint only, never a cap
    assert "1200" in hits[0].message and "2000" in hits[0].message


def test_header_feed_hint_far_below_declared(example_registry):
    text = HEADER + BODY.replace("F800", "F100").replace(
        "F300", "F100")
    _prog, res = _modal(text, example_registry)
    assert len(_hits(res, "MAXFEEDRATE")) == 1


def test_header_feed_within_band_is_quiet(example_registry):
    # 800 commanded vs 1200 declared: inside the materiality band.
    _prog, res = _modal(HEADER + BODY, example_registry)
    assert not _hits(res, "MAXFEEDRATE")


def test_no_header_no_honesty_findings(example_registry):
    _prog, res = _modal(BODY, example_registry)
    assert not _hits(res, "MAXFEEDRATE")
    assert not _hits(res, "time estimate")
    assert not _hits(res, "CAM version")


def test_header_time_missing_or_zero(example_registry):
    missing = HEADER.replace(";@MKR|TIME|seconds=60.5\n", "")
    _p, res = _modal(missing + BODY, example_registry)
    hits = _hits(res, "time estimate")
    assert len(hits) == 1 and hits[0].severity == "INFO"
    zero = HEADER.replace("seconds=60.5", "seconds=0")
    _p, res = _modal(zero + BODY, example_registry)
    assert len(_hits(res, "time estimate")) == 1
    junk = HEADER.replace("seconds=60.5", "seconds=soon")
    _p, res = _modal(junk + BODY, example_registry)
    assert len(_hits(res, "time estimate")) == 1


def test_header_cam_missing_or_anomalous(example_registry):
    missing = HEADER.replace(
        ";@MKR|CAM|id=MakeraStudio|name=MakeraStudio|v=0.1.3.0\n",
        "")
    _p, res = _modal(missing + BODY, example_registry)
    hits = _hits(res, "CAM version")
    assert len(hits) == 1 and hits[0].severity == "INFO"
    junk = HEADER.replace("v=0.1.3.0", "v=beta")
    _p, res = _modal(junk + BODY, example_registry)
    assert len(_hits(res, "CAM version")) == 1


def test_header_cam_time_origin_parsed(example_registry):
    text = HEADER.replace(
        ";@MKR|END",
        ";@MKR|ORIGIN|id=0|type_name=topFrontLeft|x=-10|y=-20|z=5\n"
        ";@MKR|END")
    prog, _res = _modal(text + BODY, example_registry)
    assert prog.cam_name == "MakeraStudio"
    assert prog.cam_version == "0.1.3.0"
    assert prog.time_estimate_seconds == 60.5
    assert prog.declared_origin["type_name"] == "topFrontLeft"
    for kind in ("CAM", "TIME", "ORIGIN"):
        assert kind not in prog.header_extra


# ---------------------------------------------------------- #20 arcs

ARC_OK = "G90 G21\nT3 M6\nG0 X10 Y10\nM3 S8000\nG1 Z-1 F300\n"


def test_arc_matched_radius_is_quiet(example_registry):
    # Centre (20,10): start radius 10, end (30,10) radius 10.
    text = ARC_OK + "G2 X30 Y10 I10 J0 F500\nM5\n"
    _p, res = _modal(text, example_registry)
    assert not _hits(res, "radius")
    assert not _hits(res, "chord")


def test_arc_radius_mismatch_warns(example_registry):
    # Centre (20,10): start radius 10, end (32,10) radius 12.
    text = ARC_OK + "G2 X32 Y10 I10 J0 F500\nM5\n"
    _p, res = _modal(text, example_registry)
    hits = _hits(res, "radius")
    assert len(hits) == 1
    assert hits[0].severity == "WARN"
    assert hits[0].line == 6
    assert "10.000" in hits[0].message
    assert "12.000" in hits[0].message


def test_arc_radius_tolerance_configurable(example_registry):
    # 0.05 mm mismatch: quiet at the 0.1 default, warns at 0.01.
    text = ARC_OK + "G2 X30.05 Y10 I10 J0 F500\nM5\n"
    _p, res = _modal(text, example_registry)
    assert not _hits(res, "radius")
    _p, res = _modal(text, example_registry,
                     Options(arc_radius_tolerance=0.01))
    assert len(_hits(res, "radius")) == 1


def test_arc_centreless_warns_not_notes(example_registry):
    text = ARC_OK + "G3 X30 Y10 F500\nM5\n"
    prog, res = _modal(text, example_registry)
    hits = _hits(res, "chord")
    assert len(hits) == 1 and hits[0].severity == "WARN"
    assert prog.notes == []


def test_arc_degenerate_warns(example_registry):
    text = ARC_OK + "G2 X30 Y10 I0 J0 F500\nM5\n"
    _p, res = _modal(text, example_registry)
    assert len(_hits(res, "chord")) == 1


def test_arc_r_form_sweeps_bulge(example_registry):
    # Semicircle from (10,10) to (30,10), R10 CCW: bulge reaches
    # Y=0 (centre (20,10), CCW from angle pi to 0 passes -Y? no:
    # CCW from (10,10) around (20,10) goes through (20,0)).
    text = ARC_OK + "G3 X30 Y10 R10 F500\nM5\n"
    prog, res = _modal(text, example_registry)
    assert not _hits(res, "chord")
    ys = [s.y1 for s in prog.segments]
    assert min(ys) < 1.0  # bulge sampled, not just the chord


def test_arc_r_form_major_arc(example_registry):
    # Negative R: major arc the long way around.
    text = ARC_OK + "G3 X30 Y10 R-15 F500\nM5\n"
    prog, res = _modal(text, example_registry)
    assert not _hits(res, "chord")
    ys = [s.y1 for s in prog.segments]
    # Major arc wraps most of the R15 circle: Y span far beyond
    # the chord's flat line.
    assert max(ys) - min(ys) > 25.0


def test_arc_r_impossible_warns(example_registry):
    # Chord 20 mm, R5 cannot span it.
    text = ARC_OK + "G2 X30 Y10 R5 F500\nM5\n"
    _p, res = _modal(text, example_registry)
    assert len(_hits(res, "chord")) == 1


# ---------------------------------------------- #15 unmodeled codes

def test_unmodeled_m_code_warns_aggregated(example_registry):
    text = ("G90 G21\nT3 M6\nM497\nG0 X10 Y10\nM497\nM497\n"
            "M5\n")
    prog, res = _modal(text, example_registry)
    hits = _hits(res, "M497")
    assert len(hits) == 1  # aggregated, not one per occurrence
    assert hits[0].severity == "WARN"
    assert hits[0].line == 3
    assert "x3" in hits[0].message
    assert res.data["unmodeled_codes"]["M497"]["count"] == 3


def test_unmodeled_io_m_code_warns(example_registry):
    text = "G90 G21\nT3 M6\nM811\nG0 X10 Y10\nM5\n"
    _p, res = _modal(text, example_registry)
    assert len(_hits(res, "M811")) == 1


def test_whitelisted_codes_are_quiet(example_registry):
    text = ("G90 G21 G17 G94\nT3 M6\nM7\nM8\nG4 P1\n"
            "G0 X10 Y10\nM3 S8000\nG1 Z-1 F300\nG40 G49 G80\n"
            "M9\nM332.4\nM1\nM5\nM2\n")
    prog, res = _modal(text, example_registry)
    assert prog.unmodeled_codes == {}
    assert not _hits(res, "does not model")


def test_modeled_codes_are_quiet(example_registry):
    text = HEADER + BODY + "G28\nM2\n"
    prog, res = _modal(text, example_registry)
    assert prog.unmodeled_codes == {}


def test_message_line_text_not_codes(example_registry):
    text = ("G90 G21\nT3 M6\nM117 G55 M497 hello\n"
            "G0 X10 Y10\nM5\n")
    prog, _res = _modal(text, example_registry)
    assert prog.unmodeled_codes == {}
    assert prog.wcs_uses == {}


def test_coordinate_switch_marks_uncertain(example_registry):
    text = ("G90 G21\nT3 M6\nG0 X10 Y10\nG55\nG1 X20 F500\n"
            "M5\n")
    prog, res = _modal(text, example_registry)
    assert prog.coordinate_uncertain_from == 4
    assert len(_hits(res, "G55 x")) == 1
    assert len(_hits(res, "uncertain")) == 1
    assert res.data["coordinate_uncertain_from"] == 4


def test_g92_marks_uncertain(example_registry):
    text = "G90 G21\nT3 M6\nG0 X10 Y10\nG92 X0 Y0\nM5\n"
    prog, res = _modal(text, example_registry)
    assert prog.coordinate_uncertain_from == 4
    assert len(_hits(res, "G92")) == 1


def test_first_move_without_motion_word_info(example_registry):
    text = "X10 Y10\nG1 X20 F500\n"
    _p, res = _modal(text, example_registry)
    hits = _hits(res, "motion word")
    assert len(hits) == 1 and hits[0].severity == "INFO"
    assert hits[0].line == 1


def test_move_with_motion_word_is_quiet(example_registry):
    _p, res = _modal("G0 X10 Y10\nG1 X20 F500\n",
                     example_registry)
    assert not _hits(res, "motion word")


def test_home_then_move_start_unknown(example_registry):
    text = ("G90 G21\nT3 M6\nG0 X10 Y10\nG28\nG0 X50 Y50\n"
            "M5\n")
    prog, _res = _modal(text, example_registry)
    last = prog.segments[-1]
    assert (last.x1, last.y1) == (50.0, 50.0)
    assert last.start_known is False


# ------------------------------------------------- #2 WCS inventory

def test_wcs_inventory_g54_undeclared(example_registry):
    text = "G90 G21\nG54\nT3 M6\nG0 X10 Y10\nG54\nM5\n"
    _p, res = _modal(text, example_registry)
    hits = _hits(res, "G54 used")
    assert len(hits) == 1 and hits[0].severity == "INFO"
    assert "x2" in hits[0].message
    assert "not declared" in hits[0].message
    assert res.data["wcs"]["G54"]["count"] == 2
    assert res.data["wcs"]["G54"]["declared_origin"] is None


def test_wcs_inventory_no_switch_no_section(example_registry):
    _p, res = _modal(BODY, example_registry)
    assert not _hits(res, "used x")
    assert not (res.data or {}).get("wcs")


def test_wcs_declared_origin_recorded(example_registry):
    text = ("G90 G21\nG10 L2 P2 X100 Y80 Z0\nG55\nT3 M6\n"
            "G0 X10 Y10\nM5\n")
    _p, res = _modal(text, example_registry)
    hits = _hits(res, "G55 used")
    assert len(hits) == 1
    assert "declared in file" in hits[0].message
    origin = res.data["wcs"]["G55"]["declared_origin"]
    assert origin == {"X": 100.0, "Y": 80.0, "Z": 0.0}


def test_wcs_declared_origin_outside_box_warns(example_registry):
    text = ("G90 G21\nG10 L2 P2 X9999 Y80 Z0\nG55\nT3 M6\n"
            "G0 X10 Y10\nM5\n")
    _p, res = _modal(text, example_registry)
    hits = _hits(res, "outside the registered reachable box")
    assert len(hits) == 1 and hits[0].severity == "WARN"


# ------------------------------------------- #21e BOM and sentinel

def test_bom_registry_loads_identically(tmp_path,
                                        example_registry):
    from pathlib import Path
    src = Path(__file__).resolve().parents[1] / "config" \
        / "machine.example.json"
    bom = tmp_path / "bom.json"
    bom.write_bytes(b"\xef\xbb\xbf" + src.read_bytes())
    reg = Registry.load(bom)
    assert reg.box_x == example_registry.box_x
    assert reg.identity.label() == \
        example_registry.identity.label()


def test_bom_plugin_and_supplement_load(tmp_path):
    from nccheck.plugins import _read_json
    from nccheck.supplement import load_oal_supplement
    p = tmp_path / "x.json"
    p.write_bytes(b"\xef\xbb\xbf" + json.dumps(
        {"a": 1}).encode())
    assert _read_json(p) == {"a": 1}
    oal = tmp_path / "oal.json"
    oal.write_bytes(b"\xef\xbb\xbf" + json.dumps(
        {"tools": {"3": {"oal_mm": 50.0}}}).encode())
    entries = load_oal_supplement(oal)
    assert entries[3].oal_mm == 50.0


def test_sentinel_warnings_paths():
    data = {"a": {"b": 999999999}, "c": [1, -2_000_000],
            "d": 10000, "e": True, "f": "999999999"}
    assert sentinel_warnings(data) == ["a.b", "c[1]"]


def test_sentinel_config_warns_in_modal(example_registry):
    reg = dataclasses.replace(
        example_registry, load_warnings=["limits.feed_max"])
    _p, res = _modal(BODY, reg)
    hits = _hits(res, "sentinel")
    assert len(hits) == 1 and hits[0].severity == "WARN"
    assert "limits.feed_max" in hits[0].message


def test_sentinel_from_data(example_registry):
    from pathlib import Path
    src = Path(__file__).resolve().parents[1] / "config" \
        / "machine.example.json"
    data = json.loads(src.read_text(encoding="utf-8-sig"))
    assert Registry.from_data(data).load_warnings == []
    data["limits"] = dict(data.get("limits") or {},
                          feed_max=999999999)
    # A sentinel placeholder must not flow into checks: the
    # config is refused at load, naming the path.
    with pytest.raises(ValueError, match=r"limits\.feed_max"):
        Registry.from_data(data)
