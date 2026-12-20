"""Output-experience batch: relative paths, colour, severity
sort, material/tool provenance, bounded unknown diameter."""

import re
from pathlib import Path

from nccheck import cli, i18n
from nccheck.checks import (CheckResult, Finding, ToolInfo,
                            check_travel_box, resolve_tools, Options)
from nccheck.parser import parse_program
from nccheck.report import build_setup_sheet, render_setup_sheet

HEADER = """;@MKR|BEGIN
;@MKR|MACHINE|id=Z1|name=Example Machine
;@MKR|STOCK|id=cuboid|length=100|width=100|height=10|material=none
;@MKR|TOOL|number=3|name=TestTool_4.0|type=Flat End|diameter=4
;@MKR|END
G21 G90
T3 M6
G1 X50 Y50 Z-1 F600
M30
"""


def test_display_path_relative_and_far(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.display_path(tmp_path / "a" / "job.nc") == \
        str(Path("a") / "job.nc")
    sibling = tmp_path.parent / "sib" / "job.nc"
    assert cli.display_path(sibling).startswith("..")
    far = Path("/etc/hostname")
    assert cli.display_path(far) == str(far)
    assert cli.display_path("rel/job.nc") == "rel/job.nc"


def test_color_always_and_never(tmp_path, capsys, monkeypatch):
    job = tmp_path / "job.nc"
    job.write_text(HEADER, encoding="utf-8")
    config = Path(__file__).resolve().parents[1] / \
        "config" / "machine.example.json"
    empty = tmp_path / "empty.db"
    empty.touch()
    base = [str(job), "--machine", str(config), "--db", str(empty)]
    monkeypatch.delenv("NO_COLOR", raising=False)
    cli.main([*base, "--color", "always"])
    out = capsys.readouterr().out
    assert "\x1b[" in out
    plain = re.sub(r"\x1b\[[0-9;]*m", "", out)
    assert "Expert data:" in plain
    cli.main([*base, "--color", "never"])
    assert "\x1b[" not in capsys.readouterr().out
    # Piped (not a tty) auto stays plain.
    cli.main(base)
    assert "\x1b[" not in capsys.readouterr().out
    monkeypatch.setenv("NO_COLOR", "1")
    cli.main([*base, "--color", "always"])
    assert "\x1b[" not in capsys.readouterr().out


def test_detail_sorted_by_severity(capsys):
    def res(cid, status):
        r = CheckResult(cid, cid)
        r.status = status
        r.findings = [Finding("INFO", "later", 9),
                      Finding("INFO", "earlier", 2)]
        return r
    cli._COLOR = False
    cli._print_results([res("p", "PASS"), res("s", "SKIP"),
                        res("w", "WARN"), res("f", "FAIL")])
    out = capsys.readouterr().out
    order = [out.index(f"[{s}") for s in
             ("FAIL", "WARN", "SKIP", "PASS")]
    assert order == sorted(order)
    assert out.index("earlier") < out.index("later")


def test_declared_material_and_none_header():
    i18n.set_locale("en")
    prog = parse_program(HEADER, (0.0, 0.0), 0.0)
    sheet = build_setup_sheet(
        prog, file_name="job.nc", machine_name="M",
        stock_thickness=10.0, stock_source="header",
        declared_material="wood")
    assert sheet["material"] == "wood"
    assert sheet["material_source"] == "declared"
    assert "wood (declared)" in "\n".join(render_setup_sheet(sheet))
    sheet2 = build_setup_sheet(
        prog, file_name="job.nc", machine_name="M",
        stock_thickness=10.0, stock_source="header")
    assert sheet2["material"] is None  # header "none" = undeclared


def test_tool_resolution_provenance(synthetic_library,
                                    example_registry):
    # Header names the tool but states no diameter/type.
    text = HEADER.replace("|type=Flat End|diameter=4", "")
    prog = parse_program(text, (0.0, 0.0), 0.0)
    tools, _ = resolve_tools(prog, synthetic_library,
                             example_registry, Options())
    info = tools[3]
    assert info.diameter == 4.0
    assert info.diameter_source == "library database"
    assert info.name_source == "file header"
    sheet = build_setup_sheet(
        prog, file_name="job.nc", machine_name="M",
        stock_thickness=10.0, stock_source="header", tools=tools)
    row = sheet["tools"][0]
    assert row["diameter_mm"] == 4.0
    assert row["diameter_source"] == "library database"
    assert "4 (tool library)" in "\n".join(render_setup_sheet(sheet))


def test_bounded_unknown_diameter(example_registry):
    # No-tool move far from every edge: bound proves clearance.
    text = "G21 G90\nG1 X100 Y100 Z5 F600\nM30\n"
    prog = parse_program(text, (0.0, 0.0), 0.0)
    prog.frame_override = True
    res = check_travel_box(prog, example_registry, {}, 25.4)
    assert res.status == "PASS"
    assert any("25.40" in f.message and f.line == 2
               for f in res.findings)
    # No bound data: WARN as before, line named.
    res = check_travel_box(prog, example_registry, {}, None)
    assert res.status == "WARN"
    assert any(f.line == 2 for f in res.findings)
    # Near an edge the bound cannot clear it: WARN.
    prog2 = parse_program("G21 G90\nG1 X2 Y100 Z5 F600\nM30\n",
                          (0.0, 0.0), 0.0)
    prog2.frame_override = True
    res = check_travel_box(prog2, example_registry, {}, 25.4)
    assert res.status == "WARN"


def test_max_cutting_diameter(synthetic_library):
    assert synthetic_library.max_cutting_diameter() == 4.0
