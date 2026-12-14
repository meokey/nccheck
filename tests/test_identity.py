"""Machine identity binding tests: the registry configs bind their
parameters to a machine identity (brand / model / variant, plus a
unit slot and parameter source on private registries); reports
surface that identity; and a checked file that declares a
different machine gets a WARN naming both sides -- at the
granularity the file's format can actually state (real Studio
headers and .mks projects both name a Z1 Pro exactly like a Z1,
so an unstatable variant is never a mismatch).
"""

import json
from pathlib import Path

import pytest

from nccheck import cli
from nccheck.checks import check_machine_identity, run_checks, Options
from nccheck.library import Library, discover_library
from nccheck.mks import load_project, run_project_checks
from nccheck.parser import (declared_machine_mks, declared_machine_nc,
                            parse_program)
from nccheck.registry import Registry

TOOL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = TOOL_DIR.parents[1]
FIXTURES = Path(__file__).parent / "fixtures"


def _config_with_machine(tmp_path, machine):
    """The example registry JSON with its machine block replaced
    (or removed when machine is None)."""
    data = json.loads((TOOL_DIR / "config" / "machine.example.json")
                      .read_text(encoding="utf-8"))
    if machine is None:
        data.pop("machine", None)
    else:
        data["machine"] = machine
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return Registry.load(path)


def _prog(header_machine: str, reg) -> object:
    text = (";@MKR|BEGIN\n"
            f";@MKR|MACHINE|{header_machine}\n"
            ";@MKR|END\nG21\nG0 X10 Y10\n")
    return parse_program(text, reg.g54_offset,
                         reg.plate_top_machine_z)


def _identity_result(prog, reg):
    results = {r.check_id: r for r in run_checks(
        prog, reg, None, Options())}
    return results["machine-identity"]


# ------------------------------------------------------------ loading

def test_shipped_configs_carry_identity(example_registry,
                                        private_registry):
    ex = example_registry.identity
    assert (ex.brand, ex.model, ex.parameter_source) == \
        ("Example", "Z1", "example")
    assert ex.known
    pr = private_registry.identity
    assert (pr.brand, pr.model, pr.variant) == ("Makera", "Z1", "Pro")
    assert pr.parameter_source == "measured"
    assert pr.unit is None  # the slot ships empty
    assert pr.label() == "Makera Z1 Pro"


def test_config_without_identity_block_loads_unknown(tmp_path):
    reg = _config_with_machine(tmp_path, None)
    assert not reg.identity.known
    assert reg.identity.label() == "unknown"
    # The legacy free-text name still loads untouched.
    assert reg.name.startswith("EXAMPLE")


def test_identity_never_invented_from_machine_name(tmp_path):
    data = json.loads((TOOL_DIR / "config" / "machine.example.json")
                      .read_text(encoding="utf-8"))
    data.pop("machine", None)
    data["machine_name"] = "Makera Z1 Pro (measured unit)"
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    reg = Registry.load(path)
    assert not reg.identity.known


# ------------------------------------------------------- declared side

def test_declared_nc_real_style_header():
    # What a real Z1 Pro Studio export actually writes.
    d = declared_machine_nc("Z1", "Makera Z1")
    assert (d.brand, d.model) == ("Makera", "Z1")
    assert d.variant is None and not d.variant_known


def test_declared_nc_free_text_name_declares_no_brand():
    d = declared_machine_nc("Z1", "Example Machine")
    assert d.brand is None and d.model == "Z1"


def test_declared_nc_explicit_variant():
    d = declared_machine_nc("Z1", "Makera Z1 Pro")
    assert d.variant == "Pro" and d.variant_known


def test_declared_mks_cannot_state_variant():
    d = declared_machine_mks("Makera Z1")
    assert (d.brand, d.model) == ("Makera", "Z1")
    assert d.variant is None and not d.variant_known


# ------------------------------------------------------------- checks

def test_nc_matching_machine_no_alarm(private_registry):
    prog = _prog("id=Z1|name=Makera Z1", private_registry)
    res = _identity_result(prog, private_registry)
    assert res.status == "PASS"
    assert res.data["mismatches"] == []
    # The registry is for the Pro variant; the file format cannot
    # state a variant, so that goes on record as an INFO, not a
    # mismatch.
    assert any("variant" in f.message for f in res.findings
               if f.severity == "INFO")


def test_nc_mismatched_model_warns(private_registry):
    prog = _prog("id=Z9|name=Makera Z9", private_registry)
    res = _identity_result(prog, private_registry)
    assert res.status == "WARN"
    assert res.data["mismatches"] == ["model"]
    msg = res.findings[0].message
    assert "Makera Z9" in msg and "Makera Z1 Pro" in msg


def test_nc_mismatched_brand_warns(private_registry):
    prog = _prog("id=Z1|name=OtherBrand Z1", private_registry)
    res = _identity_result(prog, private_registry)
    assert res.status == "WARN"
    assert res.data["mismatches"] == ["brand"]


def test_nc_variant_mismatch_warns_when_declared(tmp_path):
    reg = _config_with_machine(tmp_path, {
        "brand": "Makera", "model": "Z1",
        "parameter_source": "vendor-published"})
    prog = _prog("id=Z1|name=Makera Z1 Pro", reg)
    res = check_machine_identity(prog.machine, reg)
    assert res.status == "WARN"
    assert res.data["mismatches"] == ["variant"]


def test_nc_no_declaration_no_alarm(private_registry):
    prog = parse_program("G21\nG0 X10 Y10\n",
                         private_registry.g54_offset,
                         private_registry.plate_top_machine_z)
    assert prog.machine is None
    res = _identity_result(prog, private_registry)
    assert res.status == "SKIP"


def test_declared_vs_unknown_registry_is_skip(tmp_path):
    reg = _config_with_machine(tmp_path, None)
    prog = _prog("id=Z1|name=Makera Z1", reg)
    res = check_machine_identity(prog.machine, reg)
    assert res.status == "SKIP"


# ------------------------------------------------------------ reports

def test_header_prints_identity(capsys):
    private = TOOL_DIR / "config" / "z1pro-registry.private.json"
    if not private.is_file():
        pytest.skip("private machine registry not present")
    cli.main([str(FIXTURES / "clean.nc"), "--config", str(private)])
    out = capsys.readouterr().out
    assert "machine identity" in out
    assert "Makera Z1 Pro" in out
    assert "measured on this unit" in out


def test_json_report_carries_identity(capsys):
    private = TOOL_DIR / "config" / "z1pro-registry.private.json"
    if not private.is_file():
        pytest.skip("private machine registry not present")
    cli.main([str(FIXTURES / "clean.nc"), "--config", str(private),
              "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["machine_identity"] == {
        "brand": "Makera", "model": "Z1", "variant": "Pro",
        "unit": None, "parameter_source": "measured",
        "vendor_url": None}
    checks = {c["id"]: c for c in payload["checks"]}
    assert "machine-identity" in checks


# ---------------------------------------------------------------- mks

@pytest.fixture(scope="module")
def library():
    source = discover_library(None, REPO_ROOT)
    if source is None:
        pytest.skip("tool library database not found")
    lib = Library(source)
    yield lib
    lib.close()


def _find_mks(name_part: str) -> Path:
    for p in sorted(REPO_ROOT.rglob("*.mks")):
        if name_part in p.name and TOOL_DIR not in p.parents:
            return p
    pytest.skip(f"corpus file *{name_part}* not present")


def test_mks_z1_declaration_vs_z1pro_config_no_false_alarm(
        private_registry, library):
    project = load_project(_find_mks("pins"))
    assert project.machine_identity is not None
    assert (project.machine_identity.brand,
            project.machine_identity.model) == ("Makera", "Z1")
    per_op, _c = run_project_checks(project, private_registry,
                                    library, Options(), None)
    for _op, results, _verdict in per_op:
        by_id = {r.check_id: r for r in results}
        res = by_id["machine-identity"]
        assert res.status == "PASS", (
            f"identity check on a Z1-declared project against the "
            f"Z1 Pro registry: {res.status} "
            f"{[f.message for f in res.findings]}")
        assert res.data["mismatches"] == []
