"""ToolDance X1 model plugin tests.

The plugin carries only vendor-published values (official
product page, fetched 2026-12-14); everything here is synthetic
-- the NC programs are hand-written strings, no downloaded or
real job files. Pinned behaviours:

- the plugin loads as a model layer under the ToolDance X1
  identity, with the published usable envelope with ATC
  (400 x 265 mm) and spindle cap (24,000 RPM);
- no confirmed vendor-published feed cap exists, so feed_max
  stays absent (unknown): the modal check reports the feed cap
  as unknown at INFO instead of passing silently or crashing
  the load;
- a file declaring the machine auto-selects the plugin;
- in-envelope motion passes the travel check, out-of-travel
  motion FAILs it (frame-verified synthetic header), while a
  headerless file gets the engine's honest WARN degradation;
- spindle above the published cap WARNs in the modal check
  (data-tier severity: specification divergence, not FAIL);
- unpublished data stays absent: no spindle-box dimensions, no
  gantry profile, no setter column -- the dependent checks SKIP,
  and the parked setter zone can never fire.
"""

import json

import pytest

from nccheck import cli
from nccheck.checks import Obstacle, Options, run_checks
from nccheck.parser import declared_machine_nc, parse_program
from nccheck.plugins import resolve_registry


@pytest.fixture(autouse=True)
def _no_env_units_dir(monkeypatch):
    monkeypatch.delenv("NCCHECK_UNITS_DIR", raising=False)


@pytest.fixture(scope="module")
def x1():
    return resolve_registry("tooldance-x1")


def _run(text, reg, **opt_kwargs):
    prog = parse_program(text, reg.g54_offset,
                         reg.plate_top_machine_z)
    results = run_checks(prog, reg, None, Options(**opt_kwargs))
    return {r.check_id: r for r in results}


HEADER = (
    ";@MKR|BEGIN\n"
    ";@MKR|SCHEMA|v=1.0.0\n"
    ";@MKR|MACHINE|id=X1|name=ToolDance X1\n"
    ";@MKR|UNIT|value=mm\n"
    ";@MKR|TOOL|number=3|name=T|diameter=4|tipdiameter=4|flutelength=12\n"
    ";@MKR|END\n"
)

IN_BOX = HEADER + (
    "G90 G21\n"
    "T3 M6\n"
    "G0 X10 Y10\n"
    "S18000 M3\n"
    "G0 Z5\n"
    "G1 Z-2 F300\n"
    "G1 X380 Y10 F1500\n"
    "G1 X380 Y240\n"
    "G1 X10 Y240\n"
    "G1 X10 Y10\n"
    "G0 Z5\n"
    "M5\n"
)

OUT_BOX = HEADER + (
    "G90 G21\n"
    "G0 X10 Y10\n"
    "S18000 M3\n"
    "G1 X450 Y10 F1500\n"
    "M5\n"
)

PLAIN_OUT_BOX = (
    "G90 G21\n"
    "G0 X10 Y10\n"
    "S18000 M3\n"
    "G1 X420 Y10 F1500\n"
    "M5\n"
)


# ------------------------------------------------------------ loading

def test_plugin_loads_with_vendor_values(x1):
    chain = x1.plugin_chain
    assert chain.binding == "model"
    assert chain.model_id == "tooldance-x1"
    ident = x1.identity
    assert (ident.brand, ident.model, ident.variant) == \
        ("ToolDance", "X1", None)
    assert ident.parameter_source == "vendor-published"
    assert ident.vendor_url == "https://tooldance.ai/"
    # Published usable envelope with ATC: 400 x 265 mm. The
    # without-ATC figure (435) is metadata only and must not
    # widen the box.
    assert x1.box_x == (0.0, 400.0)
    assert x1.box_y == (0.0, 265.0)
    # Published spindle cap: 24,000 RPM.
    assert x1.spindle_rpm_max == 24000
    assert x1.spindle_rpm_published == 24000


def test_feed_cap_absent_not_invented(x1):
    # No confirmed vendor-published feed cap: absent (unknown),
    # never a third-party figure promoted to data.
    assert x1.feed_max is None
    assert x1.feed_max_published is None
    assert x1.feed_firmware_clamp is None


def test_unpublished_data_stays_absent(x1):
    assert x1.spindle_box is None
    assert x1.profile_points == ()
    assert x1.setter_column_radius is None
    zx0, zy0, zx1, zy1 = x1.setter_zone
    assert zx0 > x1.box_x[1] and zy0 > x1.box_y[1]
    assert x1.collar_tail is None
    assert x1.tl0_anchor is None


def test_declared_identity_auto_matches_model():
    declared = declared_machine_nc("X1", "ToolDance X1")
    reg = resolve_registry(None, declared=declared)
    assert reg.plugin_chain.model_id == "tooldance-x1"
    assert reg.identity.brand == "ToolDance"


def test_other_machine_declaration_does_not_match():
    declared = declared_machine_nc("C500", "NestWorks C500")
    reg = resolve_registry(None, declared=declared)
    assert reg.identity.brand == "NestWorks"


# ------------------------------------------------------------- travel

def test_in_envelope_passes(x1):
    res = _run(IN_BOX, x1)
    assert res["travel-box"].status == "PASS"
    assert res["machine-identity"].status == "PASS"
    # Feed cap unknown is stated at INFO (not a silent pass);
    # nothing WARNs or FAILs.
    assert res["modal"].status == "PASS"
    assert any(f.severity == "INFO" and "unknown" in f.message
               for f in res["modal"].findings)


def test_out_of_travel_fails(x1):
    res = _run(OUT_BOX, x1)
    assert res["travel-box"].status == "FAIL"
    assert any(f.severity == "FAIL"
               for f in res["travel-box"].findings)


def test_headerless_out_of_travel_is_warn_not_fail(x1):
    res = _run(PLAIN_OUT_BOX, x1)
    assert res["travel-box"].status == "WARN"
    assert any(f.severity == "WARN"
               for f in res["travel-box"].findings)


# -------------------------------------------------------------- modal

def test_spindle_above_published_max_warns(x1):
    res = _run("G90 G21\nT3 M6\nS25000 M3\nG1 X100 Y100 F1000\nM5\n",
               x1)
    assert res["modal"].status == "WARN"


def test_spindle_at_published_max_no_warn(x1):
    res = _run("G90 G21\nT3 M6\nS24000 M3\nG1 X100 Y100 F1000\nM5\n",
               x1)
    assert not any(f.severity in ("WARN", "FAIL")
                   for f in res["modal"].findings)


def test_feed_cap_unknown_reported_not_passed(x1):
    res = _run("G90 G21\nT3 M6\nS18000 M3\nG1 X100 Y100 F9000\nM5\n",
               x1)
    infos = [f for f in res["modal"].findings
             if f.severity == "INFO"]
    assert any("unknown" in f.message for f in infos)
    assert not any(f.severity in ("WARN", "FAIL")
                   for f in res["modal"].findings)


# ------------------------------------------------- honest degradation

def test_dependent_checks_skip_without_data(x1):
    obstacle = Obstacle("clamp", 10.0, 10.0, 30.0, 30.0, 5.0)
    res = _run(IN_BOX, x1, obstacles=[obstacle])
    assert res["gantry-fit"].status == "SKIP"
    assert res["spindle-box"].status == "SKIP"


def test_parked_setter_zone_never_fires(x1):
    program = HEADER + (
        "G90 G21\n"
        "T3 M6\n"
        "G0 X5 Y5\n"
        "G1 Z-12 F200\n"
        "G1 X395 Y5 F800\n"
        "G1 X395 Y260\n"
        "G1 X5 Y260\n"
        "G1 X5 Y5\n"
    )
    obstacle = Obstacle("clamp", 10.0, 10.0, 30.0, 30.0, 5.0)
    res = _run(program, x1, stock_thickness=10.0,
               obstacles=[obstacle])
    assert res["setter-zone"].status == "PASS"
    assert res["zone-overlap"].status == "PASS"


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
    assert payload["plugins"]["model"]["id"] == "tooldance-x1"
    assert payload["machine_identity"]["brand"] == "ToolDance"
    assert payload["machine_identity"]["vendor_url"] == \
        "https://tooldance.ai/"
    checks = {c["id"]: c for c in payload["checks"]}
    assert checks["travel-box"]["status"] == "PASS"
