"""3D forbidden-zone tests: the setter blade sweep with per-segment
height ranges, declared-obstacle gantry fit, and the spindle-box
sweep. Machine data is the example registry (placeholder values:
setter zone [180,200]x[180,200], top 15, column centre (190,190)
radius 5; gantry profile widths 220/230/230/150 at z 0/10/80/120,
centre 100, east warning line 205; spindle box 100x100x200).
"""

from dataclasses import replace
from pathlib import Path

from nccheck.checks import Obstacle, Options, run_checks
from nccheck.parser import parse_program

FIXTURES = Path(__file__).parent / "fixtures"


def run(fixture: str, registry, lib, **opt_kwargs):
    prog = parse_program((FIXTURES / fixture).read_text(),
                         registry.g54_offset, registry.plate_top_machine_z)
    ts = opt_kwargs.pop("stock_thickness", None)
    if ts is None and prog.stock:
        ts = prog.stock["height"]
    opts = Options(stock_thickness=ts, **opt_kwargs)
    results = {r.check_id: r for r in run_checks(prog, registry, lib, opts)}
    return results


def failures(results):
    return [(cid, f.message) for cid, r in results.items()
            for f in r.findings if f.severity == "FAIL"]


# ------------------------------------------------------- setter sweep
def test_setter_dip_below_top_outside_zone_clears(
        example_registry, synthetic_library):
    # The move dips below the setter top west of the zone and only
    # crosses the zone's X range after rising above it. The old
    # min-height (2.5D) logic failed this; the 3D sweep must not.
    res = run("setter_dip.nc", example_registry, synthetic_library)
    assert res["setter-zone"].status == "PASS"
    assert not failures(res)


def test_setter_plunge_from_above_fails_on_column(
        example_registry, synthetic_library):
    res = run("bad_setter3d.nc", example_registry, synthetic_library)
    assert res["setter-zone"].status == "FAIL"
    assert any("column" in f.message for f in res["setter-zone"].findings
               if f.severity == "FAIL")


def test_rapid_through_column_fails(example_registry, synthetic_library):
    # A rapid is not cutting, but the blade still physically occupies
    # the space: crossing the column below its top is a crash.
    res = run("bad_column_rapid.nc", example_registry, synthetic_library)
    assert res["setter-zone"].status == "FAIL"
    assert any("column" in f.message for f in res["setter-zone"].findings
               if f.severity == "FAIL")


def test_rapid_across_zone_corner_warns_only(
        example_registry, synthetic_library):
    # Rapid through the declared zone but clear of the column itself:
    # WARN (margin area), not FAIL.
    res = run("rapid_zone_corner.nc", example_registry, synthetic_library)
    assert res["setter-zone"].status == "WARN"
    assert not failures(res)


# ------------------------------------------------------- gantry fit
def test_gantry_fit_obstacle_too_wide_fails(
        example_registry, synthetic_library):
    # Narrowest width over 0..50 mm is 220 (at the plate) -> allowed
    # [-10, 210]; the obstacle starts at -20.
    ob = [Obstacle("clamp", -20.0, 0.0, 100.0, 50.0, 50.0)]
    res = run("clean.nc", example_registry, synthetic_library,
              obstacles=ob)
    assert res["gantry-fit"].status == "FAIL"


def test_gantry_fit_obstacle_passes(example_registry, synthetic_library):
    ob = [Obstacle("clamp", 0.0, 0.0, 200.0, 50.0, 50.0)]
    res = run("clean.nc", example_registry, synthetic_library,
              obstacles=ob)
    assert res["gantry-fit"].status == "PASS"


def test_gantry_fit_east_warning_line(example_registry, synthetic_library):
    # Fits the symmetric profile (limit 210) but passes the
    # conservative east warning line (205).
    ob = [Obstacle("clamp", 0.0, 0.0, 208.0, 50.0, 50.0)]
    res = run("clean.nc", example_registry, synthetic_library,
              obstacles=ob)
    assert res["gantry-fit"].status == "WARN"


def test_gantry_fit_above_profile_unverified(
        example_registry, synthetic_library):
    # Top at 130 > profile data top (120): fits below, WARN above.
    ob = [Obstacle("tall part", 50.0, 0.0, 150.0, 50.0, 130.0)]
    res = run("clean.nc", example_registry, synthetic_library,
              obstacles=ob)
    assert res["gantry-fit"].status == "WARN"
    assert any("above the measured gantry profile" in f.message
               for f in res["gantry-fit"].findings)


def test_gantry_fit_blank_from_placement(
        example_registry, synthetic_library):
    # Blank east edge at 215 (stock 10 from the header): over the
    # blank's height the allowed east limit is 210.
    res = run("clean.nc", example_registry, synthetic_library,
              blank_north=150.0, blank_east=215.0)
    assert res["gantry-fit"].status == "FAIL"


# ------------------------------------------------------- spindle box
def test_spindle_box_setter_intersection_fails(
        example_registry, synthetic_library):
    res = run("bad_spindle_box.nc", example_registry, synthetic_library)
    assert res["spindle-box"].status == "FAIL"
    assert any("spindle box bottom" in f.message
               for f in res["spindle-box"].findings
               if f.severity == "FAIL")


def test_spindle_box_unverified_without_stickout(
        example_registry, synthetic_library):
    # Tool #4 has no recorded stickout; even the flute-length lower
    # bound on the box bottom (13 mm) is below the setter top (15).
    res = run("unverified_tool.nc", example_registry, synthetic_library)
    assert res["spindle-box"].status == "WARN"
    assert any("unverified" in f.message
               for f in res["spindle-box"].findings)
    assert not failures(res)


def test_spindle_box_clearance_proven_by_flute_bound(
        example_registry, synthetic_library):
    # Same tool, shallower work: the flute-length lower bound on the
    # box bottom (18 mm) already clears the setter top (15 mm).
    res = run("bound_clear.nc", example_registry, synthetic_library)
    assert res["spindle-box"].status == "PASS"
    assert not failures(res)


def test_spindle_box_gantry_band_fail_when_overlapping(
        example_registry, synthetic_library):
    # Variant registry whose beam face is only 30 mm north of the
    # axis, so the 100 mm box (half-depth 50) DOES overlap the gantry
    # band in Y: now the profile constrains the box, and clean.nc's
    # box span over its height band exceeds the opening near the top.
    reg = replace(example_registry, axis_south_of_beam=30.0)
    res = run("clean.nc", reg, synthetic_library)
    assert res["spindle-box"].status == "FAIL"
    assert any("gantry" in f.message and "height band" in f.message
               for f in res["spindle-box"].findings
               if f.severity == "FAIL")
