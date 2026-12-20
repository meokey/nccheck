"""Private data pack + public template.

The pack is the user's own constants layer: absent = previous
behaviour, malformed = loud error, flags override pack values,
and its constants must never reach the public projection.
"""
import importlib.util
import json
from pathlib import Path

import pytest

from nccheck.checks import Options, check_cutting_params
from nccheck.cli import main
from nccheck.datapack import DataPackError, load_datapack
from nccheck.parser import parse_program
from nccheck.registry import Registry

TOOL_DIR = Path(__file__).resolve().parents[1]

HEADER = """;@MKR|BEGIN
;@MKR|SCHEMA|v=1.0.0
;@MKR|MACHINE|id=Z1|name=Example Machine
;@MKR|STOCK|id=cuboid|length=200|width=200|height=10
;@MKR|UNIT|value=mm
;@MKR|TOOL|number=3|name=T_6|type=Flat End|diameter=6|tipdiameter=6|flutelength=12
;@MKR|END
G90 G21
T3 M6
S10000 M3
"""

PACK = {
    "schema": 1,
    "machine": {"spindle_power_w": 100},
    "materials": {
        "testalloy": {
            "aliases": ["test alloy"],
            "kc_j_mm3": 0.71,
            "ipt_ref_mm": 0.09,
            "source_tier": "third-party-reference",
            "provenance": "test fixture",
        },
    },
    "chipload_curve": {
        "ref_diameter_mm": 12.7,
        "points_mm": [[3.175, 0.016], [12.7, 0.072]],
    },
    "derating": {
        "section_budget": {"side_doc_x_d": 1.75,
                           "side_woc_x_d": 0.3},
        "stickout_warn_ratio": 10.0,
    },
}


def _prog(body: str):
    return parse_program(HEADER + body, (0.0, 0.0), 0.0)


def _reg():
    return Registry(name="test", box_x=(0, 300), box_y=(0, 300),
                    north_D=10000.0, wire_band_x_min=10000.0,
                    wire_band_D=10000.0,
                    setter_zone=(1000, 1000, 1010, 1010),
                    setter_top_height=0.0, g54_offset=(0.0, 0.0),
                    plate_top_machine_z=0.0, skin_allowance=0.3,
                    setter_margin=0.0, diameter_tolerance=0.02,
                    north_warn_band=5.0,
                    stock_thickness_tolerance=0.05)


def _pack(tmp_path, data=None):
    path = tmp_path / "datapack.private.json"
    path.write_text(json.dumps(data or PACK), encoding="utf-8")
    return load_datapack(path)


def _raster(stepover, feed=1000, depth=1.0, passes=6):
    lines = ["G0 X10 Y10 Z5", f"G1 Z-{depth:g} F200"]
    y = 10.0
    for i in range(passes):
        x_end = 110 if i % 2 == 0 else 10
        lines.append(f"G1 X{x_end} Y{y:g} F{feed}")
        y += stepover
        lines.append(f"G1 X{x_end} Y{y:g}")
    lines += ["G0 Z5", "M5"]
    return "\n".join(lines) + "\n"


def test_loader_present_absent_malformed(tmp_path):
    pack = _pack(tmp_path)
    assert pack.spindle_power_w == 100
    assert pack.material_for("Test Alloy 6061").key == "testalloy"
    assert pack.material_for("unknownium") is None
    # chipload lookup scales by the curve: 0.09 x interp(6)/0.072
    mat = pack.materials["testalloy"]
    assert pack.chipload_ref(mat, 12.7) == pytest.approx(0.09)
    assert 0 < pack.chipload_ref(mat, 6.0) < 0.09
    # absent file: loud, naming the path
    with pytest.raises(DataPackError, match="cannot read"):
        load_datapack(tmp_path / "nope.json")
    # malformed variants: bad JSON, unknown section, unknown
    # material field, non-finite, out-of-range, unsorted curve
    bad = tmp_path / "bad.json"
    for text in ("{not json",
                 json.dumps({"bogus_section": {}}),
                 json.dumps({"materials": {"x": {"bogus": 1}}}),
                 '{"machine": {"spindle_power_w": NaN}}',
                 json.dumps({"materials": {
                     "x": {"kc_j_mm3": -1}}}),
                 json.dumps({"materials": {
                     "x": {"kc_j_mm3": 999}}}),
                 json.dumps({"chipload_curve": {
                     "ref_diameter_mm": 12.7,
                     "points_mm": [[12.7, 0.07], [3.0, 0.02]]}})):
        bad.write_text(text, encoding="utf-8")
        with pytest.raises(DataPackError):
            load_datapack(bad)


def test_template_validates_and_is_illustrative():
    template = TOOL_DIR / "config" / "datapack.template.json"
    pack = load_datapack(template)
    assert pack.materials  # example entry present
    text = template.read_text(encoding="utf-8")
    assert "ILLUSTRATIVE" in text
    # the private pack, when present in the dev tree, also loads
    private = TOOL_DIR / "config" / "datapack.private.json"
    if private.is_file():
        assert load_datapack(private).materials


def test_pack_chipload_lookup_and_flag_override(tmp_path):
    pack = _pack(tmp_path)
    body = "G0 X10 Y10 Z5\nG1 Z-2 F900\nG1 X60 Y10 F1000\nG0 Z5\nM5\n"
    # pack ref fz at D6 is about 0.041 -> reference F410;
    # plunge F900 is over 1.5x -> WARN naming the pack band
    res = check_cutting_params(
        _prog(body), _reg(),
        Options(material="testalloy", flutes=2, datapack=pack))
    warns = [f for f in res.findings if f.severity == "WARN"]
    assert any("data-pack reference" in f.message for f in warns)
    assert res.data["datapack"]["material_key"] == "testalloy"
    # flag wins: declared chipload 0.1 -> reference F1000, no warn
    res = check_cutting_params(
        _prog(body), _reg(),
        Options(material="testalloy", flutes=2,
                chipload_mm=0.1, datapack=pack))
    assert not [f for f in res.findings
                if f.severity == "WARN"
                and "plunge" in f.message]
    # unknown material: stated, pack judgements skipped
    res = check_cutting_params(
        _prog(body), _reg(),
        Options(material="unknownium", datapack=pack))
    assert any("no entry in the data pack" in f.message
               for f in res.findings)
    # no pack: previous behaviour (loud skip, no WARN)
    res = check_cutting_params(_prog(body), _reg(), Options())
    assert res.status == "PASS"
    assert "datapack" not in res.data


def test_pack_fz_band_section_and_power(tmp_path):
    pack = _pack(tmp_path)
    # D6 raster, stepover 3 (50%), depth 4, feed 3000, 2 flutes,
    # 10000 rpm: fz = 0.15 vs pack ref ~0.041 -> 3.7x WARN;
    # section 4x3=12 vs ideal 1.75*0.3*36=18.9 -> no section
    # warn; MRR 3*4*3000=36000, power 0.69*36000/60=414W > 100
    res = check_cutting_params(
        _prog(_raster(3.0, feed=3000, depth=4.0)), _reg(),
        Options(material="testalloy", flutes=2, datapack=pack))
    msgs = [f.message for f in res.findings
            if f.severity == "WARN"]
    assert any("sanity band" in m for m in msgs), msgs
    assert any("estimated cutting power" in m
               and "exceeds" in m for m in msgs), msgs
    assert res.data["power_estimate"][0]["power_w"] > 100
    # deep + wide: depth 6, stepover 5.4 (90%): section 32.4
    # vs ideal 18.9 -> 1.7x section WARN
    res = check_cutting_params(
        _prog(_raster(5.4, feed=800, depth=6.0)), _reg(),
        Options(material="testalloy", flutes=2, datapack=pack))
    assert any("ideal" in f.message and "section" in f.message
               for f in res.findings if f.severity == "WARN")
    # gentle job: power INFO with formula, no WARN from pack
    res = check_cutting_params(
        _prog(_raster(3.0, feed=800, depth=1.0)), _reg(),
        Options(material="testalloy", flutes=2, datapack=pack))
    assert any("estimated cutting power" in f.message
               and "kc x MRR" in f.message
               for f in res.findings if f.severity == "INFO")
    # engagement unknown: power skip stated, never guessed
    body = "G0 X10 Y10 Z5\nG1 Z-1 F200\nG1 X60 Y10 F1000\nG0 Z5\nM5\n"
    res = check_cutting_params(
        _prog(body), _reg(),
        Options(material="testalloy", flutes=2, datapack=pack))
    assert any("power estimate skipped" in f.message
               for f in res.findings)


def test_cli_datapack_flag_and_none(tmp_path, capsys):
    nc = tmp_path / "job.nc"
    nc.write_text(HEADER + _raster(3.0, feed=800, depth=1.0))
    pack_path = tmp_path / "my-pack.json"
    pack_path.write_text(json.dumps(PACK), encoding="utf-8")
    main([str(nc), "--machine", "example-z1",
          "--material", "testalloy", "--flutes", "2",
          "--datapack", str(pack_path), "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["datapack"] == str(pack_path)
    cutting = next(c for c in payload["checks"]
                   if c["id"] == "cutting-params")
    assert cutting["data"]["datapack"]["material_key"] == \
        "testalloy"
    main([str(nc), "--machine", "example-z1",
          "--datapack", "none", "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["datapack"] is None
    # malformed pack: exit 2 via argparse error
    bad = tmp_path / "bad.json"
    bad.write_text("{nope", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        main([str(nc), "--machine", "example-z1",
              "--datapack", str(bad)])
    assert exc.value.code == 2


# -- projection gate --------------------------------------------------

def _project_public():
    tool = TOOL_DIR / "tools" / "project_public.py"
    if not tool.is_file():
        pytest.skip("dev-only projection tool not present")
    spec = importlib.util.spec_from_file_location(
        "project_public_dp", tool)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_projection_datapack_gate_both_ways(tmp_path):
    pp = _project_public()
    src = tmp_path / "src"
    (src / "config").mkdir(parents=True)
    (src / "config" / "datapack.private.json").write_text(
        json.dumps({"materials": {"x": {
            "kp_hp_per_in3_min": 0.654,
            "ipt_ref_mm": 0.123456}}}), encoding="utf-8")
    markers = pp.datapack_markers(src)
    assert "0.654" in markers and "0.123456" in markers
    clean = {"docs/guide.md": b"generic example 0.25 and 150\n"}
    assert pp.check_datapack_gate(clean, src) == []
    planted = {"docs/guide.md": b"copied value 0.123456 here\n"}
    problems = pp.check_datapack_gate(planted, src)
    assert len(problems) == 1 and "0.123456" in problems[0]
    # no pack in source: gate is a no-op, stated by empty markers
    assert pp.datapack_markers(tmp_path / "empty") == []
