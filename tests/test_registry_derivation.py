"""Registry derivation tests: machine-level forbidden zones are
computed from the raw machine data at load time, never stored.

- moving the setter centre in a config moves the derived zone;
- a legacy stored zone_rect that disagrees with the derived zone is
  a load error (fail closed), one that agrees is accepted;
- with the raw inputs incomplete, zone_rect is the documented
  fallback;
- a declared per-job obstacle placed inside the derived setter zone
  surfaces as a WARN in the layer-overlap check.
"""

import json
from pathlib import Path

import pytest

from nccheck.checks import Obstacle, Options, run_checks
from nccheck.parser import parse_program
from nccheck.registry import Registry

TOOL_DIR = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
EXAMPLE = TOOL_DIR / "config" / "machine.example.json"
PRIVATE = TOOL_DIR / "config" / "z1pro-registry.private.json"


def _load_variant(tmp_path, mutate) -> Registry:
    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    mutate(data)
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return Registry.load(path)


def test_example_zone_is_derived_from_centre():
    reg = Registry.load(EXAMPLE)
    cx, cy = reg.setter_centre
    assert reg.setter_zone == (cx - 10.0, cy - 10.0, cx + 10.0, cy + 10.0)


def test_zone_follows_centre_change(tmp_path):
    def move(data):
        data["setter"]["centre"] = [100.0, 120.0]
    reg = _load_variant(tmp_path, move)
    assert reg.setter_zone == (90.0, 110.0, 110.0, 130.0)


def test_zone_follows_half_size_change(tmp_path):
    def shrink(data):
        data["setter"]["zone_half_size"] = 5.0
    reg = _load_variant(tmp_path, shrink)
    assert reg.setter_zone == (185.0, 185.0, 195.0, 195.0)


def test_private_zone_is_derived(private_registry):
    cx, cy = private_registry.setter_centre
    assert private_registry.setter_zone == (
        cx - 10.0, cy - 10.0, cx + 10.0, cy + 10.0)


def test_inconsistent_legacy_zone_rect_rejected(tmp_path):
    def add_stale(data):
        data["setter"]["zone_rect"] = [0.0, 0.0, 50.0, 50.0]
    with pytest.raises(ValueError, match="zone_rect"):
        _load_variant(tmp_path, add_stale)


def test_consistent_legacy_zone_rect_accepted(tmp_path):
    def add_matching(data):
        data["setter"]["zone_rect"] = [180.0, 180.0, 200.0, 200.0]
    reg = _load_variant(tmp_path, add_matching)
    # The derived value wins; the stored one was only validated.
    assert reg.setter_zone == (180.0, 180.0, 200.0, 200.0)


def test_legacy_zone_rect_fallback_without_half_size(tmp_path):
    def drop_half(data):
        del data["setter"]["zone_half_size"]
        data["setter"]["zone_rect"] = [170.0, 170.0, 210.0, 210.0]
    reg = _load_variant(tmp_path, drop_half)
    assert reg.setter_zone == (170.0, 170.0, 210.0, 210.0)


def test_missing_zone_inputs_rejected(tmp_path):
    def drop_both(data):
        del data["setter"]["zone_half_size"]
    with pytest.raises(ValueError, match="zone_half_size"):
        _load_variant(tmp_path, drop_both)


# ----------------------------------------------------- layer overlap
def _run_clean(registry, lib, obstacles):
    prog = parse_program((FIXTURES / "clean.nc").read_text(),
                         registry.g54_offset,
                         registry.plate_top_machine_z)
    ts = prog.stock["height"] if prog.stock else None
    opts = Options(stock_thickness=ts, obstacles=obstacles)
    results = {r.check_id: r
               for r in run_checks(prog, registry, lib, opts)}
    return results


def test_obstacle_inside_setter_zone_warns(
        example_registry, synthetic_library):
    ob = [Obstacle("clamp", 185.0, 185.0, 195.0, 195.0, 10.0)]
    res = _run_clean(example_registry, synthetic_library, ob)
    assert res["zone-overlap"].status == "WARN"
    assert any("tool-setter avoidance zone" in f.message
               for f in res["zone-overlap"].findings)
    assert not [f for r in res.values() for f in r.findings
                if f.severity == "FAIL"]


def test_obstacle_clear_of_setter_zone_passes(
        example_registry, synthetic_library):
    ob = [Obstacle("clamp", 0.0, 0.0, 50.0, 50.0, 10.0)]
    res = _run_clean(example_registry, synthetic_library, ob)
    assert res["zone-overlap"].status == "PASS"


def test_no_obstacles_skips_overlap_check(
        example_registry, synthetic_library):
    res = _run_clean(example_registry, synthetic_library, [])
    assert res["zone-overlap"].status == "SKIP"
