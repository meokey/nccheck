"""Safety-input validation regressions.

Three silent-pass classes, all with synthetic inputs:

- M117/M118 message text and console $-directive lines were
  word-parsed, so coordinate-shaped payload moved the modal
  position/feed/pending tool later lines are judged against;
  a G28/G30 intermediate point was recorded in the modal motion
  mode instead of as the rapid traverse it is.
- Non-finite / negative / inverted safety inputs (CLI floats,
  registry values, OAL supplement, header stock) were accepted
  and falsified downstream comparisons into silent passes.
  They are now load-time errors naming the parameter (CLI exit
  2); coordinate-like values may still be negative.
- .mks partial geometry (missing nodes), non-finite binary
  vertices, and duplicate scene UUIDs passed silently; they now
  warn, with the dropped-vertex count reported.
"""

import copy
import io
import json
import struct
import zipfile
from pathlib import Path

import pytest

from nccheck.checks import Obstacle, Options
from nccheck.cli import main as cli_main
from nccheck.mks import load_project, run_project_checks
from nccheck.parser import parse_program
from nccheck.registry import Registry
from nccheck.supplement import load_oal_supplement

TOOL_DIR = Path(__file__).resolve().parents[1]
EXAMPLE_MODEL = TOOL_DIR / "config" / "models" / "example-z1.json"


def _parse(text):
    return parse_program(text, (0.0, 0.0), 0.0)


# ------------------------------------------------- message/console lines

def test_message_line_words_do_not_pollute_modal_state():
    prog = _parse(
        "G90 G21\n"
        "T3\n"
        "G1 X10 Y10 F500\n"
        "M117 X200 Y200 T9 F9999 S99999\n"
        "M118 move to X0 Y0 then M6\n"
        "M6\n"
        "G1 Y20\n")
    assert [(s.line, s.x1, s.y1) for s in prog.segments] == [
        (3, 10.0, 10.0), (7, 10.0, 20.0)]
    assert prog.max_feed == (500.0, 3)
    assert prog.max_spindle is None
    # The T9 in the message never became the pending tool.
    assert prog.tools_used == [3]
    assert [e["line"] for e in prog.modal_events
            if e["kind"] == "message"] == [4, 5]


def test_console_directive_line_words_do_not_pollute():
    prog = _parse(
        "G90 G21\n"
        "G1 X10 Y10 F500\n"
        "$J=G91 X50 F9999\n"
        "G1 Y20\n")
    assert [(s.line, s.x1, s.y1) for s in prog.segments] == [
        (2, 10.0, 10.0), (4, 10.0, 20.0)]
    assert prog.max_feed == (500.0, 2)
    # Still recorded for the line-hygiene warning.
    assert prog.console_directives == [(3, "$J=G91")]


def test_g28_intermediate_point_is_rapid():
    prog = _parse(
        "G90 G21\n"
        "G1 X10 Y10 Z-1 F500\n"
        "G28 X50 Y50\n"
        "G2 X60 Y60 I5 J0\n"   # arc mode in effect...
        "G30 X20 Y20\n"        # ...but the intermediate is rapid
        "G0 X10 Y10\n")
    kinds = {s.line: s.kind for s in prog.segments}
    assert kinds[3] == "rapid"
    assert kinds[5] == "rapid"


# ------------------------------------------------------- header stock

@pytest.mark.parametrize("height", ["nan", "inf", "-5", "0", "abc"])
def test_header_stock_unusable_height_is_named_error(height):
    prog = _parse(
        f";@MKR|STOCK|length=100|width=100|height={height}\n"
        "G1 X10 Y10 Z-50 F500\n")
    assert prog.stock is None
    assert prog.header_stock_error is not None
    assert "STOCK height" in prog.header_stock_error


def test_header_stock_valid_and_partial():
    prog = _parse(";@MKR|STOCK|length=100|width=100|height=12.5\n"
                  "G1 X10 Y10 F500\n")
    assert prog.stock == {"length": 100.0, "width": 100.0,
                          "height": 12.5}
    assert prog.header_stock_error is None
    # An absent dimension stays absent (not an error).
    prog = _parse(";@MKR|STOCK|height=12.5\nG1 X10 Y10 F500\n")
    assert prog.stock["height"] == 12.5
    assert prog.header_stock_error is None


def test_header_tool_nonfinite_dimensions_read_as_absent():
    prog = _parse(
        ";@MKR|TOOL|number=3|name=T|diameter=nan|flutelength=inf\n"
        "T3 M6\nG1 X10 Y10 F500\n")
    assert prog.tools[3].diameter is None
    assert prog.tools[3].flute_length is None


# ------------------------------------------------------------- registry

def _example_data():
    return json.loads(EXAMPLE_MODEL.read_text(encoding="utf-8"))


@pytest.mark.parametrize("mutate, name", [
    (lambda d: d["reachable_box_plate"].__setitem__("x", [200, 0]),
     "reachable_box_plate.x"),
    (lambda d: d["defaults"].__setitem__("skin_allowance", -1),
     "defaults.skin_allowance"),
    (lambda d: d["defaults"].__setitem__("setter_margin", -5),
     "defaults.setter_margin"),
    (lambda d: d["defaults"].__setitem__("gantry_margin", -1),
     "defaults.gantry_margin"),
    (lambda d: d["gantry_profile"].__setitem__(
        "points_z_width", [[10, 200], [0, 200]]),
     "points_z_width"),
    (lambda d: d["gantry_profile"].__setitem__(
        "points_z_width", [[0, -200], [10, 200]]),
     "points_z_width"),
    (lambda d: d["limits"].__setitem__("feed_max", -1),
     "limits.feed_max"),
    (lambda d: d["limits"].__setitem__("feed_max", float("nan")),
     "limits.feed_max"),
    (lambda d: d["setter"].__setitem__("zone_half_size", -10),
     "setter.zone_half_size"),
    (lambda d: d.__setitem__(
        "setter", {"top_height": 15,
                   "zone_rect": [200, 200, 180, 180]}),
     "setter.zone_rect"),
    (lambda d: d["north_wall"].__setitem__("D", -1), "north_wall.D"),
    (lambda d: d["spindle_box"].__setitem__("height", 0),
     "spindle_box.height"),
])
def test_registry_invalid_values_named(mutate, name):
    data = copy.deepcopy(_example_data())
    mutate(data)
    with pytest.raises(ValueError, match=name.replace(".", r"\.")):
        Registry.from_data(data)


def test_registry_legitimate_negatives_load():
    data = copy.deepcopy(_example_data())
    # Coordinate-like values may be negative: frame offsets, the
    # plate-top machine Z, a reachable box reaching west/south
    # of the plate origin.
    data["reachable_box_plate"]["x"] = [-10.0, 200.0]
    data["frames"]["g54_offset_plate_minus_machine"] = [-200.0, 200.0]
    assert data["frames"]["plate_top_machine_z"] < 0
    reg = Registry.from_data(data)
    assert reg.box_x == (-10.0, 200.0)


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity",
                                     "1e999"])
def test_registry_json_nonfinite_literals_refused(tmp_path, literal):
    raw = EXAMPLE_MODEL.read_text(encoding="utf-8").replace(
        '"feed_max":2000', f'"feed_max": {literal}')
    path = tmp_path / "reg.json"
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError, match="non-finite"):
        Registry.load(path)


# ----------------------------------------------------------- supplement

@pytest.mark.parametrize("body", [
    '{"tools": {"7": {"oal_mm": NaN}}}',
    '{"tools": {"7": {"oal_mm": Infinity}}}',
    '{"tools": {"7": {"oal_mm": 1e999}}}',
    '{"tools": {"7": {"oal_mm": -3}}}',
    '{"tools": {"7": 0}}',
])
def test_supplement_invalid_oal_refused(tmp_path, body):
    path = tmp_path / "oal.json"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(ValueError):
        load_oal_supplement(path)


def test_supplement_valid_entries_load(tmp_path):
    path = tmp_path / "oal.json"
    path.write_text(
        '{"tools": {"7": {"oal_mm": 45.0}, "8": 63.5,'
        ' "9": {"kind": "probe"}}}', encoding="utf-8")
    entries = load_oal_supplement(path)
    assert entries[7].oal_mm == 45.0
    assert entries[8].oal_mm == 63.5
    assert entries[9].oal_mm is None


# ------------------------------------------------------- options/obstacle

@pytest.mark.parametrize("kwargs", [
    {"stock_thickness": float("nan")},
    {"stock_thickness": -5.0},
    {"stock_thickness": 0.0},
    {"skin_allowance": -0.1},
    {"setter_margin": float("inf")},
    {"gantry_margin": -1.0},
    {"blank_north": float("nan")},
    {"blank_west": 50.0, "blank_east": 10.0},
    {"blank_polygon": [[0, 0], [10, float("nan")], [10, 10]]},
    {"blank_polygon": [[0, 0], [10, 10]]},
])
def test_options_invalid_values_named(kwargs):
    with pytest.raises(ValueError):
        Options(**kwargs)


def test_options_legitimate_negatives_ok():
    opts = Options(stock_thickness=10.0, blank_west=-20.0,
                   blank_east=100.0, blank_north=-5.0,
                   min_tool_y=-5.0)
    assert opts.blank_west == -20.0
    # Obstacle coordinates may overhang the plate edge.
    ob = Obstacle("clamp", -20.0, -5.0, 100.0, 50.0, 25.0)
    assert ob.xmin == -20.0
    with pytest.raises(ValueError, match="xmin"):
        Obstacle("clamp", float("nan"), 0.0, 100.0, 50.0, 25.0)


# ------------------------------------------------------------------ CLI

def _nc(tmp_path, body="G90 G21\nT1 M6\nM3 S1000\n"
                       "G1 X10 Y10 Z-50 F500\nM5\n"):
    path = tmp_path / "job.nc"
    path.write_text(body, encoding="utf-8")
    return path


def _cli_args(tmp_path, nc, *extra):
    empty_oal = tmp_path / "oal.json"
    if not empty_oal.exists():
        empty_oal.write_text('{"tools": {}}', encoding="utf-8")
    # An explicitly named --db must exist (a missing one is a
    # CLI error, never a silently absent library); an empty
    # file is a valid empty database with no tool tables.
    empty_db = tmp_path / "empty-library.db"
    if not empty_db.exists():
        empty_db.touch()
    return [str(nc), "--machine", str(EXAMPLE_MODEL),
            "--db", str(empty_db),
            "--tool-oal-json", str(empty_oal), *extra]


@pytest.mark.parametrize("extra, flag", [
    (["--stock-thickness", "nan"], "--stock-thickness"),
    (["--stock-thickness", "inf"], "--stock-thickness"),
    (["--stock-thickness", "-5"], "--stock-thickness"),
    (["--stock-thickness", "10", "--skin", "-100"], "--skin"),
    (["--stock-thickness", "10", "--margin", "-100"], "--margin"),
    (["--gantry-margin", "-1"], "--gantry-margin"),
    (["--blank-north", "nan"], "--blank-north"),
    (["--obstacle", "clamp:50,0,10,50,25"], "obstacle"),
    (["--obstacle", "clamp:0,0,10,50,nan"], "obstacle"),
])
def test_cli_invalid_float_inputs_exit_2(tmp_path, capsys, extra,
                                         flag):
    with pytest.raises(SystemExit) as excinfo:
        cli_main(_cli_args(tmp_path, _nc(tmp_path), *extra))
    assert excinfo.value.code == 2
    assert flag in capsys.readouterr().err


def test_cli_deep_cut_still_fails_with_valid_stock(tmp_path):
    # The valid counterpart: stock 10, cut to Z-50 is a FAIL (1),
    # where NaN stock previously read as a silent PASS (0).
    rc = cli_main(_cli_args(tmp_path, _nc(tmp_path),
                            "--stock-thickness", "10"))
    assert rc == 1


def test_cli_legitimate_negative_coordinates_run(tmp_path):
    rc = cli_main(_cli_args(
        tmp_path, _nc(tmp_path, "G90 G21\nG1 X10 Y10 F500\n"),
        "--stock-thickness", "10", "--blank-west", "-20",
        "--blank-east", "100", "--blank-north", "150",
        "--min-tool-y", "-5"))
    assert rc in (0, 1)


def test_cli_header_stock_nan_exit_2(tmp_path, capsys):
    nc = _nc(tmp_path, ";@MKR|STOCK|length=100|width=100|height=nan\n"
                       "G1 X10 Y10 Z-50 F500\n")
    rc = cli_main(_cli_args(tmp_path, nc))
    assert rc == 2
    assert "STOCK height" in capsys.readouterr().err


def test_cli_supplement_nan_exit_2(tmp_path, capsys):
    bad = tmp_path / "bad-oal.json"
    bad.write_text('{"tools": {"7": {"oal_mm": NaN}}}',
                   encoding="utf-8")
    args = _cli_args(tmp_path, _nc(tmp_path))
    args[args.index("--tool-oal-json") + 1] = str(bad)
    with pytest.raises(SystemExit) as excinfo:
        cli_main(args)
    assert excinfo.value.code == 2
    assert "non-finite" in capsys.readouterr().err


def test_cli_polygon_nan_literal_exit_2(tmp_path, capsys):
    poly = tmp_path / "poly.json"
    poly.write_text("[[0, 0], [100, 0], [100, NaN]]",
                    encoding="utf-8")
    with pytest.raises(SystemExit) as excinfo:
        cli_main(_cli_args(tmp_path, _nc(tmp_path),
                           "--blank-polygon", str(poly)))
    assert excinfo.value.code == 2
    assert "--blank-polygon" in capsys.readouterr().err


def test_cli_registry_nan_literal_exit_2(tmp_path, capsys):
    raw = EXAMPLE_MODEL.read_text(encoding="utf-8").replace(
        '"feed_max":2000', '"feed_max": NaN')
    reg = tmp_path / "reg.json"
    reg.write_text(raw, encoding="utf-8")
    args = _cli_args(tmp_path, _nc(tmp_path))
    args[args.index("--machine") + 1] = str(reg)
    rc = cli_main(args)
    assert rc == 2
    assert "non-finite" in capsys.readouterr().err


# ------------------------------------------------------------------ .mks

def _s(text):
    raw = text.encode("utf-8")
    return struct.pack("<I", len(raw)) + raw


def _blob(data):
    return struct.pack("<I", len(data)) + data


_IDENTITY = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]


def _node(name, uuid, node_type, children=(), positions=b""):
    out = _s(name) + _s(uuid) + struct.pack("<16f", *_IDENTITY)
    out += struct.pack("<III", 1 if positions else 0,
                       len(children), node_type)
    out += struct.pack("<B", 1) + struct.pack("<i", 0)
    out += struct.pack("<B", 0) + struct.pack("<ii", 0, 0)
    out += struct.pack("<I", 0)
    if positions:
        out += struct.pack("<I", 1) + _blob(positions)
        out += _blob(b"") + _blob(b"") + _blob(b"") + _blob(b"")
        if node_type == 4:
            out += _s("OtherGeometry")
        out += struct.pack("<B", 0) + _blob(b"") + _s("mat")
        out += struct.pack("<3f", 0, 0, 0)
        out += struct.pack("<3f", 0, 0, 0)
        out += struct.pack("<I", 0)
    for child in children:
        out += child
    return out


def _verts(points):
    return b"".join(struct.pack("<3f", *p) for p in points)


def _make_mks(path, uuids, nodes, has_bin=True):
    prj = {"project": {
        "machine": {"model": "Example Z1"},
        "stStockInfo": {"length": 100, "width": 100, "height": 10},
        "lstCoordinate": {"0": {
            "name": "setup", "uuid": "setup-uuid",
            "path": [{
                "pathName": "op1", "type": 1,
                "tools": [{"toolNumber": 1, "toolName": "T",
                           "diameter": 3.0, "fluteLength": 10,
                           "spindleSpeed": 1000, "feedrate": 500,
                           "plungeFeedrate": 100, "stepDown": 1}],
                "depth": {"startDepth": 0, "endDepth": 2},
                "safe": {"safeZ": 5},
                "gcodemeshuuidmap": {"k": uuids}}]}}}}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("makera", b"")
        z.writestr("makera.prj", json.dumps(prj))
        if has_bin:
            root = _node("root", "setup-uuid", 0, children=nodes)
            scene = (_s("scene_v3") + struct.pack("<I", 1) + root
                     + _s("group") + struct.pack("<I", 0))
            z.writestr("makera.bin", scene)
    path.write_bytes(buf.getvalue())
    return path


def _project_data(project, example_registry):
    per_op, _consistency = run_project_checks(
        project, example_registry, None, Options(), None)
    return {r.check_id: r for r in per_op[0][1]}["project-data"]


def test_mks_partial_missing_nodes_warn(tmp_path, example_registry):
    path = _make_mks(
        tmp_path / "partial.mks", ["good", "missing-uuid"],
        [_node("tp", "good", 4,
               positions=_verts([(10, 10, -2), (20, 10, -2)]))])
    project = load_project(path)
    op = project.operations[0]
    assert op.missing_nodes == 1
    assert op.n_vertices == 2  # the resolved part still checks
    data = _project_data(project, example_registry)
    assert data.status == "WARN"
    assert any("1 of 2" in f.message for f in data.findings)


def test_mks_missing_nodes_warn_without_bin(tmp_path,
                                            example_registry):
    path = _make_mks(tmp_path / "nobin.mks", ["missing-uuid"], [],
                     has_bin=False)
    project = load_project(path)
    assert project.operations[0].missing_nodes == 1
    assert _project_data(project, example_registry).status == "WARN"


def test_mks_nonfinite_vertices_dropped_and_counted(
        tmp_path, example_registry):
    path = _make_mks(
        tmp_path / "nan.mks", ["good"],
        [_node("tp", "good", 4, positions=_verts([
            (10, 10, -2), (20, 10, -2),          # kept pair
            (float("nan"), 10, -2), (30, 10, -2),  # pair dropped
            (40, 10, float("inf")), (50, 10, -2),  # pair dropped
        ]))])
    project = load_project(path)
    op = project.operations[0]
    assert op.points == [(10.0, 10.0, -2.0), (20.0, 10.0, -2.0)]
    assert op.nonfinite_vertices == 2
    data = _project_data(project, example_registry)
    assert data.status == "WARN"
    assert data.data["nonfinite_vertices"] == 2
    assert any("non-finite" in f.message for f in data.findings)


def test_mks_duplicate_uuid_reported(tmp_path, example_registry):
    path = _make_mks(
        tmp_path / "dup.mks", ["dup"],
        [_node("tp1", "dup", 4,
               positions=_verts([(10, 10, -2), (20, 10, -2)])),
         _node("tp2", "dup", 4,
               positions=_verts([(90, 90, -9), (95, 90, -9)]))])
    project = load_project(path)
    op = project.operations[0]
    assert op.duplicate_uuids == ["dup"]
    data = _project_data(project, example_registry)
    assert data.status == "WARN"
    assert any("dup" in f.message for f in data.findings)


def test_oal_entry_and_library_lengths_reject_nonfinite():
    from nccheck.library import _positive
    from nccheck.supplement import OalEntry

    with pytest.raises(ValueError, match="oal_mm"):
        OalEntry(float("nan"))
    assert _positive(float("inf")) is None
    assert _positive(float("nan")) is None
    assert _positive(12.5) == 12.5
