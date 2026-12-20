"""Batch 2: four-side walls, conclusion colour, modal registered
defaults, rapid-rate estimate, issues footer."""

import copy
import json
import re
from pathlib import Path

import pytest

from nccheck import cli, i18n
from nccheck.checks import Options, check_north_overhang
from nccheck.parser import parse_program
from nccheck.registry import Registry
from nccheck.report import (build_setup_sheet, render_modal_readout,
                            render_setup_sheet)

TOOL_DIR = Path(__file__).resolve().parents[1]

JOB = """;@MKR|BEGIN
;@MKR|MACHINE|id=Z1|name=Example Machine
;@MKR|STOCK|id=cuboid|length=100|width=100|height=10
;@MKR|TOOL|number=3|name=TestTool_4.0|type=Flat End|diameter=4
;@MKR|END
G90 G21
T3 M6
G0 X10 Y10
S8000 M3
G1 X60 Y50 Z-1 F600
M5
M30
"""


@pytest.fixture(autouse=True)
def restore_locale():
    yield
    i18n.set_locale("en")


def _registry(**overrides):
    data = json.loads((TOOL_DIR / "config" /
                       "machine.example.json").read_text())
    data = copy.deepcopy(data)
    for key, value in overrides.items():
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
    return Registry.from_data(data)


def _walls(reg, **opts):
    prog = parse_program(JOB, reg.g54_offset,
                         reg.plate_top_machine_z)
    return check_north_overhang(prog, reg, Options(**opts))


def test_registered_east_wall_fail_and_warn():
    # Example config registers east limit 210; tool min X = 10.
    res = _walls(_registry(), blank_east=230.0)
    assert res.status == "FAIL"
    assert res.data["walls"]["east"]["status"] == "FAIL"
    res = _walls(_registry(), blank_east=216.0)
    assert res.status == "WARN"  # overhang 206, within 5 of 210


def test_unregistered_sides_unknown_never_pass():
    reg = _registry(walls=None)  # north only, from north_wall
    res = _walls(reg, blank_north=100.0, blank_east=100.0,
                 blank_south=0.0, blank_west=0.0)
    assert res.status == "SKIP"
    assert res.data["walls"]["north"]["status"] == "PASS"
    for side in ("east", "south", "west"):
        assert res.data["walls"][side]["status"] == "unknown"
        assert res.data["walls"][side]["limit_mm"] is None
    assert any("unknown" in f.message for f in res.findings)


def test_polygon_placement_all_sides():
    walls = {side: {"limit": 500.0, "provenance": "test"}
             for side in ("east", "south", "west")}
    reg = _registry(walls=walls)
    poly = [[0.0, 0.0], [100.0, 0.0], [100.0, 100.0], [0.0, 100.0]]
    res = _walls(reg, blank_polygon=poly)
    assert res.status == "PASS"
    assert all(res.data["walls"][s]["status"] == "PASS"
               for s in ("north", "east", "south", "west"))


def test_no_placement_skip_lists_unregistered():
    res = _walls(_registry(walls=None))
    assert res.status == "SKIP"
    assert any("east" in f.message for f in res.findings)


def test_wall_config_validation():
    with pytest.raises(ValueError, match="walls.east"):
        _registry(walls={"east": {"provenance": "x"}})
    with pytest.raises(ValueError, match="unknown side"):
        _registry(walls={"up": {"limit": 1.0}})
    with pytest.raises(ValueError, match="modal_defaults.plane"):
        _registry(modal_defaults={"plane": "G20"})
    with pytest.raises(ValueError, match="modal_defaults.coolant"):
        _registry(modal_defaults={"coolant": "steam"})


def test_modal_registered_defaults_and_retained_rpm():
    i18n.set_locale("zh")
    prog = parse_program(JOB, (200.0, 200.0), -80.0)
    lines = render_modal_readout(
        prog.modal_snapshots, header_frame=prog.frame_verified,
        default_plane="G17", default_coolant="air")
    assert "文件头/板架坐标系（无 G54 字）" in lines[1]
    assert "G17（登记默认）" in lines[1]
    assert "coolant 风冷（机器登记）" in lines[1]
    assert "主轴关 S未知" in lines[1]  # F/S unset at tool change
    assert "主轴关（S8000 保留）" in lines[2]
    # No registered defaults: unknowns stay unknown.
    bare = render_modal_readout(prog.modal_snapshots)
    assert "WCS 未知" in bare[1]
    assert "plane 未知" in bare[1]
    assert "coolant 未知" in bare[1]


def test_rapid_rate_estimate_and_unknown():
    prog = parse_program(JOB, (200.0, 200.0), -80.0)
    sheet = build_setup_sheet(
        prog, file_name="job.nc", machine_name="m",
        stock_thickness=10.0, stock_source="test",
        rapid_rate=2000.0)
    row = sheet["tools"][0]
    assert row["rapid_time_min"] is not None
    assert row["total_time_min_estimate"] >= \
        row["feed_time_min_estimate"]
    text = "\n".join(render_setup_sheet(sheet))
    assert "registered rapid rate 2000" in text
    sheet = build_setup_sheet(
        prog, file_name="job.nc", machine_name="m",
        stock_thickness=10.0, stock_source="test")
    assert sheet["tools"][0]["rapid_time_min"] is None
    assert "no rapid rate is registered" in \
        "\n".join(render_setup_sheet(sheet))


def test_conclusion_colour_counts_and_dim_notes(tmp_path, capsys,
                                                monkeypatch):
    job = tmp_path / "job.nc"
    job.write_text(JOB, encoding="utf-8")
    config = TOOL_DIR / "config" / "machine.example.json"
    empty = tmp_path / "empty.db"
    empty.touch()
    monkeypatch.delenv("NO_COLOR", raising=False)
    cli.main([str(job), "--machine", str(config),
              "--db", str(empty), "--color", "always",
              "--blank-south", "0"])
    out = capsys.readouterr().out
    verdict_line = [ln for ln in out.splitlines()
                    if "verdict" in ln][0]
    # Verdict word bold+coloured; nonzero counts coloured.
    assert re.search(r"\x1b\[1;3\dm(SKIP|WARN|FAIL|PASS)\x1b\[0m",
                     verdict_line)
    assert "\x1b[1;2;36m" in verdict_line  # skip count dim-cyan
    assert "\x1b[1;32m" in verdict_line    # clean count green
    # Estimate/method notes and footer dim.
    assert "\x1b[2m  note:" in out
    assert "\x1b[2m  method:" in out
    assert "https://github.com/meokey/nccheck/issues" in out
    # JSON carries issues_url, no colour codes.
    cli.main([str(job), "--machine", str(config),
              "--db", str(empty), "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["issues_url"].endswith("/issues")
    assert payload["checks"][7]["data"]["walls"]["north"][
        "limit_mm"] == 200.0
