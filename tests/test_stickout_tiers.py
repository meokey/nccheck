"""Stickout three-tier tests: recorded library value (tier 1) >
collar formula estimate (tier 2) > flute-length lower bound
(tier 3).

Example-registry numbers: setter top 15 mm, margin 0 (limit 15),
spindle box 100x100, collar tail 12.0 mm, estimate tolerance
1.0 mm. Tool #4 in the synthetic library has NO recorded stickout
and an 8 mm flute; unverified_tool.nc puts its tip 5 mm above the
plate at the low point of a move whose box footprint overlaps the
setter zone, so the nominal box bottom is 5 + stickout.
"""

import json
from dataclasses import replace
from pathlib import Path

from nccheck.checks import Options, run_checks
from nccheck.parser import parse_program
from nccheck.registry import Registry
from nccheck.supplement import OalEntry, load_oal_supplement

TOOL_DIR = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
EXAMPLE = TOOL_DIR / "config" / "machine.example.json"


def run(fixture, registry, lib, **opt_kwargs):
    prog = parse_program((FIXTURES / fixture).read_text(),
                         registry.g54_offset, registry.plate_top_machine_z)
    ts = opt_kwargs.pop("stock_thickness", None)
    if ts is None and prog.stock:
        ts = prog.stock["height"]
    opts = Options(stock_thickness=ts, **opt_kwargs)
    results = {r.check_id: r for r in run_checks(prog, registry, lib, opts)}
    return results


def spindle(results):
    return results["spindle-box"]


def sources(results):
    return results["spindle-box"].data["stickout_sources"]


# ------------------------------------------------------------- tier 1
def test_library_value_beats_formula(example_registry, synthetic_library):
    # Formula would give 52 - 12 = 40 mm (box bottom 34, clear);
    # the recorded 20 mm (bottom 14 < 15) must win and still FAIL.
    res = run("bad_spindle_box.nc", example_registry, synthetic_library,
              tool_oal={3: OalEntry(52.0, "test source")})
    assert spindle(res).status == "FAIL"
    assert sources(res)["3"]["tier"] == "measured-library"
    assert sources(res)["3"]["stickout_mm"] == 20.0
    assert any("tier 1" in f.message for f in spindle(res).findings)


# ------------------------------------------------------------- tier 2
def test_formula_proven_clear(example_registry, synthetic_library):
    # Estimate 32 - 12 = 20 mm: nominal bottom 25, minus tolerance
    # 24 >= limit 15 -> clearance proven, no WARN.
    res = run("unverified_tool.nc", example_registry, synthetic_library,
              tool_oal={4: OalEntry(32.0, "test source")})
    assert spindle(res).status == "PASS"
    assert sources(res)["4"]["tier"] == "formula-estimate"
    assert sources(res)["4"]["stickout_mm"] == 20.0
    assert not [f for f in spindle(res).findings
                if f.severity in ("WARN", "FAIL")]


def test_formula_within_tolerance_warns(
        example_registry, synthetic_library):
    # Estimate 22 - 12 = 10 mm: nominal bottom exactly at the limit
    # (15) -> inside the tolerance band -> WARN, never a clean pass
    # and never a FAIL.
    res = run("unverified_tool.nc", example_registry, synthetic_library,
              tool_oal={4: OalEntry(22.0, "test source")})
    assert spindle(res).status == "WARN"
    assert any("within tolerance" in f.message
               for f in spindle(res).findings)
    assert not [f for f in spindle(res).findings
                if f.severity == "FAIL"]


def test_formula_certain_collision_fails(
        example_registry, synthetic_library):
    # Estimate 20.5 - 12 = 8.5 mm: bottom 13.5; even the tolerance
    # end nearest safety (14.5) is below the limit -> FAIL allowed.
    res = run("unverified_tool.nc", example_registry, synthetic_library,
              tool_oal={4: OalEntry(20.5, "test source")})
    assert spindle(res).status == "FAIL"
    assert any("tolerance end nearest safety" in f.message
               for f in spindle(res).findings
               if f.severity == "FAIL")


def test_formula_boundary_clear(example_registry, synthetic_library):
    # Estimate 23 - 12 = 11 mm: bottom 16; bottom - tolerance = 15
    # reaches the limit exactly -> proven clear.
    res = run("unverified_tool.nc", example_registry, synthetic_library,
              tool_oal={4: OalEntry(23.0, "test source")})
    assert spindle(res).status == "PASS"


def test_formula_rejected_when_not_above_flute(
        example_registry, synthetic_library):
    # Estimate 19 - 12 = 7 mm <= flute 8 mm: inconsistent data; the
    # estimate is rejected in tool-data and tier 3 takes over.
    res = run("unverified_tool.nc", example_registry, synthetic_library,
              tool_oal={4: OalEntry(19.0, "test source")})
    assert any("not greater than the recorded flute length" in f.message
               for f in res["tool-data"].findings)
    assert sources(res)["4"]["tier"] == "flute-lower-bound"
    assert spindle(res).status == "WARN"  # tier-3 unverified, as before


def test_formula_band_within_tolerance_warns(
        example_registry, synthetic_library):
    # Variant registry whose beam face is 30 mm north of the axis,
    # so the box overlaps the gantry band. Tool #4 with a formula
    # estimate of 20 mm: over the tolerance-widened height band the
    # narrowest profile width (150) does not fit the box span, the
    # widest (230) does -> indeterminate -> WARN, no FAIL.
    reg = replace(example_registry, axis_south_of_beam=30.0)
    res = run("formula_band.nc", reg, synthetic_library,
              tool_oal={4: OalEntry(32.0, "test source")})
    assert spindle(res).status == "WARN"
    assert any("gantry" in f.message and "within tolerance" in f.message
               for f in spindle(res).findings)
    assert not [f for f in spindle(res).findings
                if f.severity == "FAIL"]


# ------------------------------------------- registry / config layer
def test_collar_tail_override_changes_estimate(
        tmp_path, synthetic_library):
    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    data["stickout"]["collar_tail_mm"] = 10.0
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    reg = Registry.load(path)
    assert reg.collar_tail == 10.0
    res = run("unverified_tool.nc", reg, synthetic_library,
              tool_oal={4: OalEntry(32.0, "test source")})
    assert sources(res)["4"]["stickout_mm"] == 22.0


def test_stickout_section_values_loaded(
        example_registry, private_registry):
    assert example_registry.collar_tail == 12.0
    assert example_registry.stickout_estimate_tolerance == 1.0
    assert private_registry.collar_tail == 12.0
    assert private_registry.stickout_estimate_tolerance == 1.0


def test_missing_stickout_section_disables_formula(
        tmp_path, synthetic_library):
    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    del data["stickout"]
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    reg = Registry.load(path)
    assert reg.collar_tail is None
    assert reg.stickout_estimate_tolerance is None
    res = run("unverified_tool.nc", reg, synthetic_library,
              tool_oal={4: OalEntry(32.0, "test source")})
    assert sources(res)["4"]["tier"] == "flute-lower-bound"


# ------------------------------------------------------------- tier 3
def test_no_supplement_stays_on_flute_bound(
        example_registry, synthetic_library):
    res = run("unverified_tool.nc", example_registry, synthetic_library)
    assert sources(res)["4"]["tier"] == "flute-lower-bound"
    assert spindle(res).status == "WARN"


# ---------------------------------------------------------- supplement
def test_supplement_loader(tmp_path):
    path = tmp_path / "oal.json"
    path.write_text(json.dumps({
        "_comment": "test",
        "tools": {"7": {"oal_mm": 45.0, "source": "spec sheet"},
                  "8": 63.5}}), encoding="utf-8")
    out = load_oal_supplement(path)
    assert out[7] == OalEntry(45.0, "spec sheet")
    assert out[8] == OalEntry(63.5, None)


def test_private_supplement_covers_expected_tools():
    path = TOOL_DIR / "config" / "tool-oal.private.json"
    if not path.is_file():
        return  # public copy: the private supplement is absent
    out = load_oal_supplement(path)
    # Tools 1-6 have no published overall length anywhere and must
    # stay on tier 3; tools 7-20 carry OAL entries. Kind-only
    # entries (declared attachments without an overall length) may
    # also be present; they must not carry an OAL.
    assert sorted(n for n, e in out.items()
                  if e.oal_mm is not None) == list(range(7, 21))
    assert all(e.kind for e in out.values() if e.oal_mm is None)
    # Values are read from the private file, never spelled out
    # here, so this test projects to the public copy unchanged.
    assert out[7].oal_mm and out[7].oal_mm > 0
    assert out[20].oal_mm and out[20].oal_mm > 0
