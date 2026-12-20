"""Setup sheet + active modal readout (expert layer).

Known-data case: header stock/tool/origin and explicit modal
codes render with values. Unknown-data case: nothing is
invented -- unstated stock, tool diameter/type, WCS, units,
plane, and coolant read unknown, and rapid time stays None
(no rapid rate is registered)."""

import json

import pytest

from nccheck import cli, i18n
from nccheck.parser import parse_program
from nccheck.report import (build_setup_sheet, render_modal_readout,
                            render_setup_sheet)

KNOWN = """;@MKR|BEGIN
;@MKR|SCHEMA|v=1.0.0
;@MKR|MACHINE|id=Z1|name=Example Machine
;@MKR|STOCK|id=cuboid|length=100|width=80|height=10
;@MKR|UNIT|value=mm
;@MKR|ORIGIN|type_name=front_left|x=0|y=0|z=10
;@MKR|TIME|seconds=754
;@MKR|TOOL|number=3|name=TestTool_4.0|type=Flat End|diameter=4|flutelength=12
;@MKR|END
G90 G21 G17 G54
T3 M6
G0 X10 Y10
S8000 M3 M8
G0 Z5
G1 Z-2 F300
G1 X60 Y10 F1000
G0 Z5
M9
M5
T5 M6
G91
G1 X5 F500
M30
"""

UNKNOWN = """G1 X10 Y10 F600
G1 X20 Y10
"""


@pytest.fixture(autouse=True)
def restore_locale():
    yield
    i18n.set_locale("en")


def _sheet(text):
    prog = parse_program(text, (0.0, 0.0), 0.0)
    return prog, build_setup_sheet(
        prog, file_name="job.nc", machine_name="Example",
        stock_thickness=None, stock_source="not provided")


def test_setup_sheet_known_data():
    _prog, sheet = _sheet(KNOWN)
    assert sheet["stock"]["length_mm"] == 100
    assert sheet["wcs_used"] == ["G54"]
    assert sheet["units_final"] == "mm"
    assert sheet["origin"]["type_name"] == "front_left"
    assert sheet["declared_time_seconds"] == 754
    assert sheet["travel_mm"]["x"] == [10, 65]
    t3 = sheet["tools"][0]
    assert (t3["tool"], t3["type"], t3["diameter_mm"]) == \
        (3, "Flat End", 4)
    assert t3["max_depth_mm"] == 2
    assert t3["feed_time_complete"] is True
    assert t3["feed_time_min_estimate"] > 0
    assert t3["rapid_time_min"] is None
    text = "\n".join(render_setup_sheet(sheet))
    assert "100 x 80 x 10" in text
    assert "Flat End" in text


def test_setup_sheet_unknown_data_stays_unknown():
    _prog, sheet = _sheet(UNKNOWN)
    assert sheet["stock"]["length_mm"] is None
    assert sheet["origin"] is None
    assert sheet["wcs_used"] == []
    row = sheet["tools"][0]
    assert row["tool"] is None
    assert row["diameter_mm"] is None and row["type"] is None
    assert row["max_depth_mm"] is None
    # First move's start is an artefact: time is partial, said so.
    assert row["feed_time_complete"] is False
    text = "\n".join(render_setup_sheet(sheet))
    assert "unknown" in text
    assert "[partial" in text


def test_modal_snapshots_tool_change_and_eof():
    prog, _sheet_data = _sheet(KNOWN)
    snaps = prog.modal_snapshots
    assert [s["kind"] for s in snaps] == [
        "tool_change", "tool_change", "end_of_file"]
    first, _second, last = snaps
    assert (first["tool"], first["distance_mode"], first["wcs"],
            first["units"], first["plane"]) == \
        (3, "G90", "G54", "mm", "G17")
    assert first["coolant"] is None  # M8 comes after the change
    assert (last["tool"], last["distance_mode"],
            last["spindle_on"], last["coolant"]) == \
        (5, "G91", False, "off")
    assert last["spindle_rpm"] == 8000
    assert last["spindle_dir"] == "M3"
    text = "\n".join(render_modal_readout(snaps))
    assert "F500" in text.splitlines()[-1]  # feed at EOF
    assert "S8000" in text


def test_modal_unknown_state_not_defaulted():
    prog, _sheet_data = _sheet(UNKNOWN)
    (snap,) = prog.modal_snapshots
    assert snap["kind"] == "end_of_file"
    assert snap["wcs"] is None and snap["units"] is None
    assert snap["plane"] is None and snap["coolant"] is None
    assert "WCS unknown" in "\n".join(render_modal_readout([snap]))


def test_cli_text_and_json_carry_sections(tmp_path, capsys):
    from pathlib import Path
    job = tmp_path / "job.nc"
    job.write_text(KNOWN, encoding="utf-8")
    empty_db = tmp_path / "empty-library.db"
    empty_db.touch()  # valid empty database, no tool tables
    config = Path(__file__).resolve().parents[1] / \
        "config" / "machine.example.json"
    args = [str(job), "--machine", str(config),
            "--db", str(empty_db)]
    rc = cli.main(args)
    out = capsys.readouterr().out
    assert "Setup sheet:" in out
    assert "Active modal codes:" in out
    assert rc in (0, 1)  # sections never change the verdict path
    cli.main([*args, "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["setup_sheet"]["tools"][0]["tool"] == 3
    assert payload["modal_readout"][-1]["kind"] == "end_of_file"


def test_sections_render_in_chinese():
    i18n.set_locale("zh")
    prog, sheet = _sheet(KNOWN)
    text = "\n".join(render_setup_sheet(sheet)
                     + render_modal_readout(prog.modal_snapshots))
    assert "加工单：" in text
    assert "当前模态码：" in text
    assert "setup." not in text and "modal." not in text
