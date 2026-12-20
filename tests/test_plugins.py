"""Plugin-config tests (v0.3.3): model plugins (one file per
machine model) and unit plugins (one file per physical machine,
extending a model plugin or standing alone).

Pinned behaviours:
- inheritance resolution: the unit layer deep-merges over the
  model layer per top-level section, unit keys win within a
  section;
- binding: an explicit ``extends`` wins; without one, the base
  is bound by the unit's declared model identity; no matching
  model plugin is a normal state -- a complete unit then loads
  standalone, an incomplete one fails closed naming the file and
  the missing sections;
- a unit plugin MUST declare brand + model (fail closed);
- selection order: explicit id/path > declared-identity
  auto-match > the single discovered unit; ambiguity is a clean
  error, never a silent pick;
- a plain pre-plugin registry file still loads exactly as before;
- the shipped unit plugin (when a private one is present)
  resolves field-for-field equal to the legacy private registry
  it replaces; no private values are spelled out in this file,
  so the same tests project to the public copy unchanged.
"""

import dataclasses
import json
from pathlib import Path

import pytest

from nccheck import cli
from nccheck.parser import declared_machine_nc
from nccheck.plugins import (PluginError, load_config_path,
                             resolve_registry)
from nccheck.registry import Registry

TOOL_DIR = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
EXAMPLE = TOOL_DIR / "config" / "machine.example.json"
PRIVATE = TOOL_DIR / "config" / "z1pro-registry.private.json"
UNITS_DIR = TOOL_DIR / "config" / "units"


def _shipped_unit_id() -> str:
    """The single shipped unit plugin's id, whatever it is named
    (a private unit in the dev tree, the example unit in the
    public copy)."""
    units = sorted(UNITS_DIR.glob("*.json"))
    assert len(units) == 1, [u.name for u in units]
    return units[0].stem


@pytest.fixture(autouse=True)
def _no_env_units_dir(monkeypatch):
    monkeypatch.delenv("NCCHECK_UNITS_DIR", raising=False)


def _example_data() -> dict:
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def _write(directory: Path, name: str, data: dict) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _model_data(brand="Acme", model="X1") -> dict:
    data = _example_data()
    data["machine"] = {"brand": brand, "model": model,
                       "parameter_source": "vendor-published"}
    data["machine_name"] = f"{brand} {model} (model plugin)"
    data["setter"] = dict(data["setter"], centre=[100.0, 100.0])
    return data


def _layout(tmp_path, model_data=None, unit_data=None,
            model_name="acme-x1.json", unit_name="unit-one.json"):
    """A tmp models/ + units/ layout; returns (models, units)."""
    models = tmp_path / "models"
    units = tmp_path / "units"
    if model_data is not None:
        _write(models, model_name, model_data)
    if unit_data is not None:
        _write(units, unit_name, unit_data)
    return models, units


# ------------------------------------------------- shipped migration

def test_shipped_unit_resolves_equal_to_legacy_private():
    if not PRIVATE.is_file():
        pytest.skip("private machine registry not present")
    reg = resolve_registry(_shipped_unit_id())
    old = Registry.load(PRIVATE)
    for f in dataclasses.fields(Registry):
        if f.name in ("plugin_chain", "source_path",
                      "modal_default_plane",
                      "modal_default_coolant",
                      "rapid_rate_mm_min"):
            # Model-layer registrations the legacy private
            # registry predates (like vendor_url below).
            continue
        if f.name == "identity":
            # vendor_url is model-layer courtesy data the legacy
            # private registry predates; every other identity
            # field must match exactly.
            a, b = reg.identity.as_dict(), old.identity.as_dict()
            assert a.pop("vendor_url")
            b.pop("vendor_url")
            assert a == b
            continue
        assert getattr(reg, f.name) == getattr(old, f.name), f.name
    # The TL0 anchor survives the plugin merge intact (values are
    # read from the private registry, never spelled out here).
    assert reg.tl0_anchor is not None
    assert reg.tl0_anchor == old.tl0_anchor


def test_shipped_unit_chain_provenance():
    unit_id = _shipped_unit_id()
    reg = resolve_registry(unit_id)
    chain = reg.plugin_chain
    assert chain.unit_id == unit_id
    assert chain.model_id == "makera-z1pro"
    assert chain.binding == "inherited"
    assert chain.declared_model == "Makera Z1 Pro"
    # Overrides are exactly the sections the unit file declares
    # (minus identity/comment plumbing); inherited sections must
    # NOT be listed.
    unit_data = json.loads(
        (UNITS_DIR / f"{unit_id}.json").read_text(encoding="utf-8"))
    declared = {k for k in unit_data
                if k not in ("_comment", "extends")}
    assert set(chain.unit_overrides) == declared
    for section in ("defaults", "gantry_station",
                    "spindle_box", "runlog_audit"):
        if section not in declared:
            assert section not in chain.unit_overrides
    assert chain.unit_path.name == f"{unit_id}.json"
    assert chain.model_path.name == "makera-z1pro.json"


def test_shipped_model_plugin_loads_as_model_layer():
    reg = resolve_registry("makera-z1pro")
    assert reg.plugin_chain.binding == "model"
    assert reg.plugin_chain.unit_id is None
    ident = reg.identity
    assert (ident.brand, ident.model, ident.variant) == \
        ("Makera", "Z1", "Pro")
    assert ident.parameter_source == "vendor-published"
    # Nominal model-layer values (per-unit data overrides these).
    assert reg.box_x == (0.0, 200.0)
    assert reg.collar_tail == 12.0


def test_example_model_plugin_loads():
    reg = resolve_registry("example-z1")
    assert reg.plugin_chain.binding == "model"
    assert (reg.identity.brand, reg.identity.model,
            reg.identity.parameter_source) == ("Example", "Z1",
                                               "example")


def test_default_selection_is_the_single_shipped_unit():
    reg = resolve_registry(None)
    assert reg.plugin_chain.unit_id == _shipped_unit_id()


def test_declared_identity_auto_matches_shipped_unit():
    declared = declared_machine_nc("Z1", "Makera Z1")
    reg = resolve_registry(None, declared=declared)
    assert reg.plugin_chain.unit_id == _shipped_unit_id()
    assert reg.plugin_chain.binding == "inherited"


def test_plain_legacy_file_loads_without_chain():
    reg = load_config_path(EXAMPLE)
    assert reg.plugin_chain is None
    assert reg.identity.brand == "Example"
    reg2 = resolve_registry(str(EXAMPLE))
    assert reg2.plugin_chain is None


# ------------------------------------------------------ inheritance

def test_unit_inherits_and_overrides_per_section(tmp_path):
    unit = {"extends": "acme-x1",
            "machine": {"brand": "Acme", "model": "X1",
                        "parameter_source": "measured"},
            "setter": {"centre": [150.0, 150.0]}}
    models, units = _layout(tmp_path, _model_data(), unit)
    reg = resolve_registry("unit-one", units_dir=units,
                           models_dir=models)
    chain = reg.plugin_chain
    assert chain.binding == "inherited" and chain.model_id == "acme-x1"
    # Unit key wins inside the section; sibling keys are inherited.
    assert reg.setter_centre == (150.0, 150.0)
    assert reg.setter_top_height == 15.0  # from the model layer
    assert reg.setter_zone == (140.0, 140.0, 160.0, 160.0)
    # Untouched sections come from the model layer wholesale.
    assert reg.box_x == (0.0, 200.0)
    # Identity: the unit layer's source wins over the model's.
    assert reg.identity.parameter_source == "measured"
    assert chain.unit_overrides == ("machine", "setter")


def test_identity_binding_without_extends(tmp_path):
    unit = {"machine": {"brand": "Acme", "model": "X1",
                        "parameter_source": "measured"},
            "setter": {"centre": [150.0, 150.0]}}
    models, units = _layout(tmp_path, _model_data(), unit)
    reg = resolve_registry("unit-one", units_dir=units,
                           models_dir=models)
    assert reg.plugin_chain.binding == "inherited"
    assert reg.plugin_chain.model_id == "acme-x1"
    assert reg.setter_centre == (150.0, 150.0)


def test_dangling_extends_fails_closed(tmp_path):
    unit = {"extends": "acme-missing",
            "machine": {"brand": "Acme", "model": "X1",
                        "parameter_source": "measured"}}
    models, units = _layout(tmp_path, _model_data(), unit)
    with pytest.raises(PluginError) as excinfo:
        resolve_registry("unit-one", units_dir=units,
                         models_dir=models)
    msg = str(excinfo.value)
    assert "unit-one.json" in msg and "acme-missing" in msg


def test_extends_identity_contradiction_fails_closed(tmp_path):
    unit = {"extends": "other-y2",
            "machine": {"brand": "Acme", "model": "X1",
                        "parameter_source": "measured"}}
    models, units = _layout(
        tmp_path, _model_data("Other", "Y2"), unit,
        model_name="other-y2.json")
    with pytest.raises(PluginError) as excinfo:
        resolve_registry("unit-one", units_dir=units,
                         models_dir=models)
    assert "unit-one.json" in str(excinfo.value)


def test_unit_missing_brand_or_model_fails_closed(tmp_path):
    for machine in ({"model": "X1"}, {"brand": "Acme"}, {}):
        unit = {"extends": "acme-x1", "machine": machine}
        models, units = _layout(tmp_path, _model_data(), unit)
        with pytest.raises(PluginError) as excinfo:
            resolve_registry("unit-one", units_dir=units,
                             models_dir=models)
        assert "unit-one.json" in str(excinfo.value)


def test_model_plugin_missing_identity_fails_closed(tmp_path):
    data = _model_data()
    data.pop("machine")
    models, units = _layout(tmp_path, data, None)
    with pytest.raises(PluginError) as excinfo:
        resolve_registry("acme-x1", units_dir=units,
                         models_dir=models)
    assert "acme-x1.json" in str(excinfo.value)


# ------------------------------------------------------- standalone

def _standalone_unit(*drop):
    data = _example_data()
    data["machine"] = {"brand": "Acme", "model": "X9",
                       "parameter_source": "measured"}
    data["machine_name"] = "Acme X9 (standalone unit)"
    for key in drop:
        data.pop(key)
    return data


def test_unpublished_model_complete_unit_loads_standalone(tmp_path):
    models, units = _layout(tmp_path, _model_data(),
                            _standalone_unit())
    reg = resolve_registry("unit-one", units_dir=units,
                           models_dir=models)
    chain = reg.plugin_chain
    assert chain.binding == "standalone"
    assert chain.model_id is None and chain.model_path is None
    assert chain.declared_model == "Acme X9"
    assert reg.identity.brand == "Acme" and reg.identity.model == "X9"
    # Its own content governs (the example-derived values).
    assert reg.setter_centre == (190.0, 190.0)


def test_unpublished_model_incomplete_unit_fails_closed(tmp_path):
    models, units = _layout(tmp_path, _model_data(),
                            _standalone_unit("limits", "frames"))
    with pytest.raises(PluginError) as excinfo:
        resolve_registry("unit-one", units_dir=units,
                         models_dir=models)
    msg = str(excinfo.value)
    assert "unit-one.json" in msg
    assert "limits" in msg and "frames" in msg


# -------------------------------------------------------- selection

def test_ambiguity_is_a_clean_error(tmp_path):
    other = _standalone_unit()
    other["machine"] = {"brand": "Other", "model": "Y2",
                        "parameter_source": "measured"}
    models, units = _layout(tmp_path, None, _standalone_unit())
    _write(units, "unit-two.json", other)
    with pytest.raises(PluginError) as excinfo:
        resolve_registry(None, units_dir=units, models_dir=models)
    msg = str(excinfo.value)
    assert "unit-one" in msg and "unit-two" in msg


def test_declared_match_ambiguity_is_a_clean_error(tmp_path):
    models, units = _layout(tmp_path, None, _standalone_unit())
    twin = _standalone_unit()
    _write(units, "unit-two.json", twin)
    declared = declared_machine_nc("X9", "Acme X9")
    with pytest.raises(PluginError):
        resolve_registry(None, declared=declared, units_dir=units,
                         models_dir=models)


def test_unknown_selection_name_errors(tmp_path):
    with pytest.raises(PluginError):
        resolve_registry("no-such-plugin", units_dir=tmp_path,
                         models_dir=tmp_path)


def test_unit_by_direct_path_with_sibling_models(tmp_path):
    unit = {"extends": "acme-x1",
            "machine": {"brand": "Acme", "model": "X1",
                        "parameter_source": "measured"},
            "setter": {"centre": [150.0, 150.0]}}
    models, units = _layout(tmp_path, _model_data(), unit)
    reg = load_config_path(units / "unit-one.json")
    assert reg.plugin_chain.binding == "inherited"
    assert reg.setter_centre == (150.0, 150.0)


# ------------------------------------------------------------ reports

def test_cli_text_header_names_plugin_chain(capsys):
    unit_id = _shipped_unit_id()
    cli.main([str(FIXTURES / "clean.nc"), "--machine", unit_id])
    out = capsys.readouterr().out
    assert f"unit: {unit_id} -> model: makera-z1pro" in out
    assert "inherited from model plugin makera-z1pro" in out


def test_cli_json_carries_plugin_chain(capsys):
    unit_id = _shipped_unit_id()
    cli.main([str(FIXTURES / "clean.nc"), "--machine", unit_id,
              "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    plugins = payload["plugins"]
    assert plugins["binding"] == "inherited"
    assert plugins["unit"]["id"] == unit_id
    assert plugins["unit"]["path"].endswith(f"{unit_id}.json")
    assert plugins["model"]["id"] == "makera-z1pro"
    assert plugins["declared_model"] == "Makera Z1 Pro"
    assert "setter" in plugins["unit_overrides"]


def test_cli_standalone_binding_note(tmp_path, capsys):
    units = tmp_path / "units"
    path = _write(units, "acme-x9.json", _standalone_unit())
    cli.main([str(FIXTURES / "clean.nc"), "--machine", str(path)])
    out = capsys.readouterr().out
    assert "unit: acme-x9 (standalone)" in out
    assert "no public model plugin found" in out
    assert "Acme X9" in out


def test_cli_audit_header_names_plugin_chain(tmp_path, capsys):
    log = tmp_path / "runlog.md"
    log.write_text(
        "## Appendix A\n\n"
        "| Tool | Reading | Date / session |\n"
        "|---|---|---|\n"
        "| T7 W09901 TL0 | **7.2229** | 2026-11-29 R6 |\n",
        encoding="utf-8")
    unit_id = _shipped_unit_id()
    rc = cli.main(["audit", str(log), "--machine", unit_id,
                   "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["plugins"]["unit"]["id"] == unit_id
    assert payload["plugins"]["binding"] == "inherited"
    assert rc == 0
