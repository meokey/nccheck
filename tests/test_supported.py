"""Supported-model listing and unknown-cap behaviour tests.

Pinned behaviours:

- ``--list-supported`` lists only real (vendor-published) model
  plugins, grouped by vendor with the vendor website, and always
  carries the thanks-not-endorsement disclaimer; the fictional
  example plugin never appears;
- every shipped real model plugin carries a structured
  ``machine.vendor_url`` and its top ``_comment`` repeats the
  same URL (drift gate between the two);
- the generated supported-models section in
  ``docs/configuration.md`` matches the plugin metadata
  byte-for-byte (CI drift gate; regenerate with
  ``tools/gen_supported.py``);
- a registry declaring no spindle/feed caps loads cleanly (no
  bare KeyError) and the modal check reports each cap as
  unknown at INFO; a declared non-numeric cap is a clear load
  error naming the key.
"""

import json
from pathlib import Path

import pytest

from nccheck import cli
from nccheck.checks import Options, run_checks
from nccheck.parser import parse_program
from nccheck.plugins import MODELS_DIR
from nccheck.registry import Registry
from nccheck.supported import (BEGIN_MARKER, END_MARKER,
                               generated_section, list_supported)

TOOL_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _no_env_units_dir(monkeypatch):
    monkeypatch.delenv("NCCHECK_UNITS_DIR", raising=False)
    from nccheck import i18n
    i18n.set_locale("en")
    yield
    i18n.set_locale("en")


# ------------------------------------------------------------- listing

def test_list_supported_real_models_only():
    entries = list_supported()
    ids = [e.plugin_id for e in entries]
    assert "makera-z1pro" in ids
    assert "nestworks-c500" in ids
    assert "tooldance-x1" in ids
    assert "example-z1" not in ids
    for e in entries:
        assert e.vendor_url and e.vendor_url.startswith("https://")


def test_cli_list_supported_text(capsys):
    rc = cli.main(["--list-supported"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "Makera" in out and "https://www.makera.com/" in out
    assert "NestWorks" in out and "https://shop.nestworks.ai/" in out
    assert "ToolDance" in out and "https://tooldance.ai/" in out
    assert "example" not in out.lower()
    # Fixed disclaimer: thanks, not endorsement.
    assert "not an endorsement" in out


def test_cli_list_supported_json(capsys):
    rc = cli.main(["--list-supported", "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    brands = {e["brand"] for e in payload["supported"]}
    assert brands == {"Makera", "NestWorks", "ToolDance"}
    assert "endorsement" in payload["disclaimer"]


def test_cli_list_supported_zh(capsys):
    rc = cli.main(["--lang", "zh", "--list-supported"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "支持的机型" in out
    assert "不等于厂商背书" in out


# ------------------------------------------------------- vendor_url pin

def test_vendor_url_matches_top_comment():
    for path in sorted(MODELS_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        machine = data.get("machine", {})
        if machine.get("parameter_source") != "vendor-published":
            continue
        url = machine.get("vendor_url")
        assert url, f"{path.name}: real model plugin lacks vendor_url"
        assert url in data.get("_comment", ""), (
            f"{path.name}: top _comment does not repeat vendor_url")


# ------------------------------------------------------------ docs drift

def test_docs_supported_section_matches_metadata():
    text = (TOOL_DIR / "docs" / "configuration.md").read_text(
        encoding="utf-8")
    assert BEGIN_MARKER in text and END_MARKER in text, (
        "docs/configuration.md lacks the generated "
        "supported-models section")
    section = text[text.index(BEGIN_MARKER):
                   text.index(END_MARKER) + len(END_MARKER)]
    assert section == generated_section(list_supported()), (
        "docs supported-models section drifted from plugin "
        "metadata; run tools/gen_supported.py")


# --------------------------------------------------------- unknown caps

def _registry_data(limits):
    return {
        "machine_name": "Synthetic no-caps machine",
        "machine": {"brand": "Synthetic", "model": "NC1",
                    "parameter_source": "vendor-published"},
        "reachable_box_plate": {"x": [0.0, 300.0],
                                "y": [0.0, 300.0]},
        "north_wall": {"D": 10000.0,
                       "wire_band": {"D": 10000.0,
                                     "x_min": 10000.0}},
        "setter": {"centre": [1000.0, 1000.0], "top_height": 0.0,
                   "zone_half_size": 10.0},
        "frames": {"g54_offset_plate_minus_machine": [0.0, 0.0],
                   "plate_top_machine_z": 0.0},
        "limits": limits,
        "defaults": {},
    }


def test_no_caps_loads_and_reports_unknown():
    reg = Registry.from_data(_registry_data({}))
    assert reg.spindle_rpm_max is None
    assert reg.feed_max is None
    prog = parse_program(
        "G90 G21\nT3 M6\nS20000 M3\nG1 X100 Y100 F4000\nM5\n",
        reg.g54_offset, reg.plate_top_machine_z)
    results = {r.check_id: r
               for r in run_checks(prog, reg, None, Options())}
    infos = [f.message for f in results["modal"].findings
             if f.severity == "INFO"]
    assert any("spindle" in m and "unknown" in m for m in infos)
    assert any("feed" in m and "unknown" in m for m in infos)
    assert not any(f.severity in ("WARN", "FAIL")
                   for f in results["modal"].findings)


def test_missing_limits_section_loads():
    data = _registry_data({})
    del data["limits"]
    reg = Registry.from_data(data)
    assert reg.spindle_rpm_max is None
    assert reg.feed_max is None


def test_non_numeric_cap_is_clear_load_error():
    with pytest.raises(ValueError, match="limits.feed_max"):
        Registry.from_data(_registry_data({"feed_max": "fast"}))
