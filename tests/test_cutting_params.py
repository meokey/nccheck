"""Cutting-parameter coefficients + conclusion-first report.

Declared chipload/flutes/material drive WARN-band judgements;
undeclared inputs skip loudly (INFO) and never invent data.
"""
import json
import math

from nccheck.checks import Options, check_cutting_params
from nccheck.cli import main
from nccheck.parser import parse_program
from nccheck.registry import Registry
from nccheck.report import build_conclusion, render_conclusion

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


def _findings(res, severity=None):
    return [f for f in res.findings
            if severity is None or f.severity == severity]


def test_plunge_coefficient_warn_and_skip():
    body = "G0 X10 Y10 Z5\nG1 Z-2 F900\nG1 X60 Y10 F1000\nG0 Z5\nM5\n"
    # reference = 0.03 x 10000 = F300; F900 is 3x -> WARN
    res = check_cutting_params(
        _prog(body), _reg(), Options(chipload_mm=0.03, flutes=2))
    assert res.status == "WARN"
    assert any("3.0x" in f.message for f in _findings(res, "WARN"))
    # undeclared chipload: loud INFO skip, no WARN, status PASS
    res = check_cutting_params(_prog(body), _reg(), Options())
    assert res.status == "PASS"
    assert any("skipped" in f.message for f in _findings(res, "INFO"))
    # within band: F400 vs reference F300 is under 1.5x
    ok = body.replace("F900", "F400")
    res = check_cutting_params(
        _prog(ok), _reg(), Options(chipload_mm=0.03, flutes=2))
    assert not _findings(res, "WARN")


def test_ramp_derating_by_angle():
    # 10-degree ramp: dz 3.53 over xy 20; derate 50% of normal
    # F1000 -> allowed F500; F900 warns, F400 does not.
    body = ("G0 X10 Y10 Z0\nG1 X30 Y10 Z-3.53 F900\n"
            "G1 X80 Y10 F1000\nG1 X80 Y60\nG1 X10 Y60\nG0 Z5\nM5\n")
    res = check_cutting_params(_prog(body), _reg(), Options())
    warns = _findings(res, "WARN")
    assert any("ramp" in f.message and "50%" in f.message
               for f in warns)
    ok = body.replace("F900", "F400")
    res = check_cutting_params(_prog(ok), _reg(), Options())
    assert not any("ramp" in f.message
                   for f in _findings(res, "WARN"))


def _raster(stepover: float, passes: int = 6) -> str:
    lines = ["G0 X10 Y10 Z5", "G1 Z-1 F200"]
    y = 10.0
    for i in range(passes):
        x_end = 110 if i % 2 == 0 else 10
        lines.append(f"G1 X{x_end} Y{y:g} F1000")
        y += stepover
        lines.append(f"G1 X{x_end} Y{y:g}")
    lines += ["G0 Z5", "M5"]
    return "\n".join(lines) + "\n"


def test_chip_thinning_warn_info_and_full():
    # D6, stepover 0.6 = 10% engagement: factor
    # 0.5*10/sqrt(9) = 1.667 -> WARN when material declared
    res = check_cutting_params(
        _prog(_raster(0.6)), _reg(),
        Options(material="6061", chipload_mm=0.03, flutes=2))
    warns = [f for f in _findings(res, "WARN")
             if "thins the chip" in f.message]
    assert warns and "x1.67" in warns[0].message
    row = res.data["chip_thinning"][0]
    assert row["compensation_factor"] == 1.667
    assert row["effective_fz_pct"] == 60.0
    # material undeclared (header carries none): INFO only
    res = check_cutting_params(_prog(_raster(0.6)), _reg(),
                               Options())
    assert res.status == "PASS"
    assert any("compensation factor x1.67" in f.message
               for f in _findings(res, "INFO"))
    # stepover >= diameter: full engagement, no judgement
    res = check_cutting_params(
        _prog(_raster(7.0)), _reg(), Options(material="6061"))
    assert any("full engagement" in f.message
               for f in _findings(res, "INFO"))
    assert not res.data.get("chip_thinning")
    # 50% engagement: factor 1.0, silent
    res = check_cutting_params(
        _prog(_raster(3.0)), _reg(), Options(material="6061"))
    assert not any("chip" in f.message.lower()
                   and f.severity == "WARN"
                   for f in res.findings)


def test_chip_thinning_unknown_engagement_stated():
    body = "G0 X10 Y10 Z5\nG1 Z-1 F200\nG1 X60 Y10 F1000\nG0 Z5\nM5\n"
    res = check_cutting_params(_prog(body), _reg(),
                               Options(material="6061"))
    assert any("could not be inferred" in f.message
               for f in _findings(res, "INFO"))
    assert res.status == "PASS"


def test_options_validation():
    for kwargs in ({"chipload_mm": 0}, {"chipload_mm": -1},
                   {"flutes": 0}, {"flutes": 1.5}):
        try:
            Options(**kwargs)
        except ValueError:
            continue
        raise AssertionError(f"Options{kwargs} accepted")


def test_conclusion_grouping_and_wording():
    class R:
        def __init__(self, cid, title, status):
            self.check_id, self.title, self.status = cid, title, status
    results = [R("a", "Area A", "PASS"), R("b", "Area B", "WARN"),
               R("c", "Area C", "SKIP"), R("d", "Area D", "FAIL")]
    concl = build_conclusion(results, "FAIL")
    assert concl["counts"] == {"FAIL": 1, "WARN": 1,
                                "SKIP": 1, "PASS": 1}
    assert concl["risk"] == ["Area B", "Area D"]
    assert concl["not_checked"] == ["Area C"]
    text = "\n".join(render_conclusion(concl))
    assert "Risk to review: Area B; Area D" in text
    assert "not a guarantee" in text
    assert "safe" not in text.split("not a guarantee")[0].lower() \
        or "safe to run" in text


def test_cli_conclusion_first_order(tmp_path, capsys):
    nc = tmp_path / "job.nc"
    nc.write_text(HEADER + "G0 X10 Y10 Z5\nG1 Z-2 F300\n"
                  "G1 X60 Y10 F1000\nG0 Z5\nM5\n")
    main([str(nc), "--machine", "example-z1"])
    out = capsys.readouterr().out
    assert out.index("Conclusion:") < out.index("Details:") \
        < out.index("Expert data") < out.index("verdict:")
    assert "Risk to review:" in out
    main([str(nc), "--machine", "example-z1",
          "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["conclusion"]["verdict"] == payload["verdict"]
    assert payload["conclusion"]["total"] == len(payload["checks"])
    assert "setup_sheet" in payload and "modal_readout" in payload
