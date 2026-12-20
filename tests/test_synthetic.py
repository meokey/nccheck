"""Synthetic tests: a clean control file must pass, and one violating
file per check must be caught. All machine data comes from the example
registry (placeholder values); the tool database is synthetic.
"""

from pathlib import Path

from nccheck.checks import Options, run_checks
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


def test_clean_control(example_registry, synthetic_library):
    res = run("clean.nc", example_registry, synthetic_library)
    for check_id, r in res.items():
        assert r.status in ("PASS", "SKIP"), (check_id, r.status,
                                              r.findings)


def test_travel_box_violation(example_registry, synthetic_library):
    res = run("bad_box.nc", example_registry, synthetic_library)
    assert res["travel-box"].status == "FAIL"
    assert any(f.line for f in res["travel-box"].findings
               if f.severity == "FAIL")


def test_setter_zone_violation(example_registry, synthetic_library):
    res = run("bad_setter.nc", example_registry, synthetic_library)
    assert res["setter-zone"].status == "FAIL"


def test_z_floor_violation(example_registry, synthetic_library):
    res = run("bad_floor.nc", example_registry, synthetic_library)
    assert res["z-floor"].status == "FAIL"


def test_modal_rpm_violation(example_registry, synthetic_library):
    # Over-cap spindle is a warning, not a FAIL (data-tier severity:
    # a specification divergence, not a collision).
    res = run("bad_modal_rpm.nc", example_registry, synthetic_library)
    assert res["modal"].status == "WARN"


def test_modal_feed_violation(example_registry, synthetic_library):
    res = run("bad_modal_feed.nc", example_registry, synthetic_library)
    assert res["modal"].status == "WARN"


def test_tool_diameter_mismatch(example_registry, synthetic_library):
    res = run("bad_tool.nc", example_registry, synthetic_library)
    assert res["tool-data"].status == "FAIL"


def test_tool_data_unverified_without_database(example_registry):
    res = run("clean.nc", example_registry, None)
    assert res["tool-data"].status == "WARN"


def test_north_overhang_violation(example_registry, synthetic_library):
    # clean.nc reaches min tool Y = 10; a blank north edge at 215 gives
    # an overhang of 205 > D (200) and > wire-band D (195).
    res = run("clean.nc", example_registry, synthetic_library,
              blank_north=215.0, blank_east=190.0)
    assert res["north-overhang"].status == "FAIL"


def test_north_overhang_pass(example_registry, synthetic_library):
    # North (and the example's registered east) are within
    # limits, but south/west walls are unregistered in the
    # example config: unknown sides read SKIP, never PASS.
    res = run("clean.nc", example_registry, synthetic_library,
              blank_north=150.0, blank_east=100.0)
    walls = res["north-overhang"]
    assert walls.status == "SKIP"
    assert walls.data["walls"]["north"]["status"] == "PASS"
    assert walls.data["walls"]["east"]["status"] == "PASS"
    assert walls.data["walls"]["south"]["status"] == "unknown"
    assert walls.data["walls"]["west"]["status"] == "unknown"


def test_north_overhang_polygon(example_registry, synthetic_library):
    poly = [[0.0, 0.0], [190.0, 0.0], [190.0, 218.0], [0.0, 218.0]]
    res = run("clean.nc", example_registry, synthetic_library,
              blank_polygon=poly)
    assert res["north-overhang"].status == "FAIL"
