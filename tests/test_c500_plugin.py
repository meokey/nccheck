"""NestWorks C500 model plugin tests.

The plugin carries only vendor-published values (official
product page, fetched 2026-12-04); everything here is synthetic
-- the NC programs are hand-written strings, no downloaded or
real job files. Pinned behaviours:

- the plugin loads as a model layer under the NestWorks C500
  identity, with the published envelope (240 x 210 mm, the
  no-ATC configuration) and limits (18,000 RPM / 5,000 mm/min);
- a file declaring the machine auto-selects the plugin;
- in-envelope motion passes the travel check, out-of-travel
  motion FAILs it (frame-verified synthetic header), while a
  headerless file gets the engine's honest WARN degradation;
- spindle / feed above the published caps WARN in the modal
  check (data-tier severity: specification divergence, not FAIL);
- unpublished data stays absent: no spindle-box dimensions, no
  gantry profile, no setter column -- the dependent checks SKIP,
  and the parked setter zone can never fire;
- a unit plugin can narrow the box for an ATC configuration
  (the documented way to model the reduced work areas).
"""

import json
from pathlib import Path

import pytest

from nccheck import cli
from nccheck.checks import Obstacle, Options, run_checks
from nccheck.parser import declared_machine_nc, parse_program
from nccheck.plugins import MODELS_DIR, resolve_registry

TOOL_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _no_env_units_dir(monkeypatch):
    monkeypatch.delenv("NCCHECK_UNITS_DIR", raising=False)


@pytest.fixture(scope="module")
def c500():
    return resolve_registry("nestworks-c500")


def _run(text, reg, **opt_kwargs):
    prog = parse_program(text, reg.g54_offset,
                         reg.plate_top_machine_z)
    results = run_checks(prog, reg, None, Options(**opt_kwargs))
    return {r.check_id: r for r in results}


HEADER = (
    ";@MKR|BEGIN\n"
    ";@MKR|SCHEMA|v=1.0.0\n"
    ";@MKR|MACHINE|id=C500|name=NestWorks C500\n"
    ";@MKR|UNIT|value=mm\n"
    ";@MKR|TOOL|number=3|name=T|diameter=4|tipdiameter=4|flutelength=12\n"
    ";@MKR|END\n"
)

IN_BOX = HEADER + (
    "G90 G21\n"
    "T3 M6\n"
    "G0 X10 Y10\n"
    "S12000 M3\n"
    "G0 Z5\n"
    "G1 Z-2 F300\n"
    "G1 X200 Y10 F1500\n"
    "G1 X200 Y180\n"
    "G1 X10 Y180\n"
    "G1 X10 Y10\n"
    "G0 Z5\n"
    "M5\n"
)

OUT_BOX = HEADER + (
    "G90 G21\n"
    "G0 X10 Y10\n"
    "S12000 M3\n"
    "G1 X300 Y10 F1500\n"
    "M5\n"
)

PLAIN_IN_BOX = (
    "G90 G21\n"
    "G0 X10 Y10\n"
    "S12000 M3\n"
    "G1 X200 Y180 F1500\n"
    "M5\n"
)

PLAIN_OUT_BOX = (
    "G90 G21\n"
    "G0 X10 Y10\n"
    "S12000 M3\n"
    "G1 X260 Y10 F1500\n"
    "M5\n"
)


# ------------------------------------------------------------ loading

def test_plugin_loads_with_vendor_values(c500):
    chain = c500.plugin_chain
    assert chain.binding == "model"
    assert chain.model_id == "nestworks-c500"
    ident = c500.identity
    assert (ident.brand, ident.model, ident.variant) == \
        ("NestWorks", "C500", None)
    assert ident.parameter_source == "vendor-published"
    # Published working area without ATC: 240 x 210 mm.
    assert c500.box_x == (0.0, 240.0)
    assert c500.box_y == (0.0, 210.0)
    # Published limits: 18,000 RPM spindle max, 5,000 mm/min
    # max travel speed.
    assert c500.spindle_rpm_max == 18000
    assert c500.feed_max == 5000


def test_unpublished_data_stays_absent(c500):
    # No published spindle-assembly dimensions or gantry
    # profile: the sections are absent, not invented.
    assert c500.spindle_box is None
    assert c500.profile_points == ()
    # No published setter position: no column geometry, and the
    # parked avoidance zone sits entirely outside the work area
    # so it can never be entered.
    assert c500.setter_column_radius is None
    zx0, zy0, zx1, zy1 = c500.setter_zone
    assert zx0 > c500.box_x[1] and zy0 > c500.box_y[1]
    # No collar system is documented for this machine: the
    # stickout formula tier stays disabled.
    assert c500.collar_tail is None


def test_declared_identity_auto_matches_model():
    declared = declared_machine_nc("C500", "NestWorks C500")
    reg = resolve_registry(None, declared=declared)
    assert reg.plugin_chain.model_id == "nestworks-c500"
    assert reg.identity.brand == "NestWorks"


def test_other_machine_declaration_does_not_match():
    declared = declared_machine_nc("Z1", "Makera Z1")
    reg = resolve_registry(None, declared=declared)
    assert reg.identity.brand == "Makera"


# ------------------------------------------------------------- travel

def test_in_envelope_passes(c500):
    res = _run(IN_BOX, c500)
    assert res["travel-box"].status == "PASS"
    assert res["machine-identity"].status == "PASS"
    assert res["modal"].status == "PASS"


def test_out_of_travel_fails(c500):
    res = _run(OUT_BOX, c500)
    assert res["travel-box"].status == "FAIL"
    assert any(f.severity == "FAIL"
               for f in res["travel-box"].findings)


def test_headerless_out_of_travel_is_warn_not_fail(c500):
    # A plain G-code file (no frame-verifying header) still gets
    # its out-of-envelope motion reported -- at WARN, the
    # engine's designed degradation for an unverified frame.
    res = _run(PLAIN_OUT_BOX, c500)
    assert res["travel-box"].status == "WARN"
    assert any(f.severity == "WARN"
               for f in res["travel-box"].findings)
    res_in = _run(PLAIN_IN_BOX, c500)
    assert not any(f.severity == "FAIL"
                   for f in res_in["travel-box"].findings)


# -------------------------------------------------------------- modal

def test_spindle_above_published_max_warns(c500):
    res = _run("G90 G21\nS19000 M3\nG1 X100 Y100 F1000\nM5\n",
               c500)
    assert res["modal"].status == "WARN"


def test_spindle_at_published_max_passes(c500):
    res = _run("G90 G21\nT3 M6\nS18000 M3\nG1 X100 Y100 F1000\nM5\n",
               c500)
    assert res["modal"].status == "PASS"


def test_feed_above_published_max_warns(c500):
    res = _run("G90 G21\nS12000 M3\nG1 X100 Y100 F6000\nM5\n",
               c500)
    assert res["modal"].status == "WARN"
    res_ok = _run("G90 G21\nT3 M6\nS12000 M3\nG1 X100 Y100 F2000\nM5\n",
                  c500)
    assert res_ok["modal"].status == "PASS"


# ------------------------------------------------- honest degradation

def test_dependent_checks_skip_without_data(c500):
    obstacle = Obstacle("clamp", 10.0, 10.0, 30.0, 30.0, 5.0)
    res = _run(PLAIN_IN_BOX, c500, obstacles=[obstacle])
    assert res["gantry-fit"].status == "SKIP"   # no profile data
    assert res["spindle-box"].status == "SKIP"  # no box dimensions


def test_parked_setter_zone_never_fires(c500):
    # A through-cut sweeping the whole work area at setter-top
    # height or below: the parked zone is unreachable, so the
    # setter check passes and no declared obstacle can overlap
    # the zone either.
    program = HEADER + (
        "G90 G21\n"
        "T3 M6\n"
        "G0 X5 Y5\n"
        "G1 Z-12 F200\n"
        "G1 X235 Y5 F800\n"
        "G1 X235 Y205\n"
        "G1 X5 Y205\n"
        "G1 X5 Y5\n"
    )
    obstacle = Obstacle("clamp", 10.0, 10.0, 30.0, 30.0, 5.0)
    res = _run(program, c500, stock_thickness=10.0,
               obstacles=[obstacle])
    assert res["setter-zone"].status == "PASS"
    assert res["zone-overlap"].status == "PASS"


# ------------------------------------------------------- ATC narrowing

def test_unit_plugin_narrows_box_for_atc(tmp_path):
    units = tmp_path / "units"
    units.mkdir()
    unit = {
        "extends": "nestworks-c500",
        "machine": {"brand": "NestWorks", "model": "C500",
                    "parameter_source": "measured",
                    "unit": "x-atc test unit"},
        "machine_name": "NestWorks C500 with X-ATC (test unit)",
        # X-ATC configuration: published area 190 x 210 mm.
        "reachable_box_plate": {"x": [0.0, 190.0]},
    }
    (units / "c500-xatc.json").write_text(
        json.dumps(unit), encoding="utf-8")
    reg = resolve_registry("c500-xatc", units_dir=units,
                           models_dir=MODELS_DIR)
    chain = reg.plugin_chain
    assert chain.binding == "inherited"
    assert chain.model_id == "nestworks-c500"
    assert reg.box_x == (0.0, 190.0)
    assert reg.box_y == (0.0, 210.0)  # inherited from the model
    assert reg.spindle_rpm_max == 18000


# ----------------------------------------------------------------- CLI

def test_cli_auto_selects_plugin_and_passes(tmp_path, capsys):
    path = tmp_path / "job.nc"
    path.write_text(IN_BOX, encoding="utf-8")
    empty_db = tmp_path / "empty.db"
    empty_db.touch()
    rc = cli.main([str(path), "--format", "json",
                   "--db", str(empty_db)])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    # Empty library: the tool is unverified (WARN) and
    # some checks SKIP; the verdict says WARN, never a
    # bare PASS.
    assert payload["verdict"] == "WARN"
    assert payload["plugins"]["model"]["id"] == "nestworks-c500"
    assert payload["machine_identity"]["brand"] == "NestWorks"
    checks = {c["id"]: c for c in payload["checks"]}
    assert checks["travel-box"]["status"] == "PASS"


def test_cli_out_of_travel_fails(tmp_path, capsys):
    path = tmp_path / "job.nc"
    path.write_text(OUT_BOX, encoding="utf-8")
    rc = cli.main([str(path), "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert payload["verdict"] == "FAIL"
    checks = {c["id"]: c for c in payload["checks"]}
    assert checks["travel-box"]["status"] == "FAIL"
