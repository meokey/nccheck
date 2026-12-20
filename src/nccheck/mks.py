"""Makera Studio project files (.mks / .prj) as checker input.

A .mks file is a ZIP container:

- ``makera``      -- an empty marker entry;
- ``makera.prj``  -- the project JSON: machine block, stock block and
  the setup list (``project.lstCoordinate``) with one entry per setup;
  each setup carries its operations (``path[]``) with tool records,
  depths and the UUIDs of the computed toolpath nodes;
- ``makera.bin``  -- the binary scene graph (``scene_v3``) holding the
  computed toolpath polylines;
- ``prjImg.png``  -- an optional preview image (ignored here).

There is no NC text inside a project file. This module is a geometry
adapter: it parses the container, joins operations to their toolpath
nodes by UUID, synthesises a per-operation segment stream in the
workpiece frame (origin at the stock top surface's lower-left corner,
Z <= 0 cutting) and feeds the existing checks with it.

Format references (both MIT-licensed; the parsing logic was ported
from them): id3vi5er/makera-mks (``scripts/mks.py`` and
``reference/FORMAT.md``) for the binary node grammar, and
peterb154/makera-studio-tools (``project.py``) for the project JSON
field map.

Trust rules: the project file's machine block is untrusted -- a real
file claims a 1200 mm/min feed cap while its own tool runs at
2000 mm/min -- so registry limits always govern and the machine block
can only produce discrepancy notes. Some numeric fields in the JSON
hold uninitialised-memory garbage (a step-over of 4.54e-312 mm was
observed), so every number read here is sanitised, and the step-over
in mm is recomputed from the percentage and the tool diameter.

Motion coverage: the stored geometry has no rapid/feed distinction
and high safe-Z traverses are not stored, so a project check covers
cutting and near-surface motion only; the exported NC program remains
the ground truth.
"""

from __future__ import annotations

import json
import math
import struct
import zipfile
from dataclasses import dataclass, field, replace
from pathlib import Path

from .checks import (CheckResult, Options, check_machine_identity,
                     check_modal, check_z_floor, resolve_tools,
                     run_checks)
from .i18n import t
from .library import Library
from .parser import (DeclaredMachine, Program, Segment, ToolHeader,
                     declared_machine_mks)
from .registry import Registry

# Operation type codes recorded by Makera Studio. Type 4 appears in
# real files but is undocumented; it degrades to a warning.
OP_TYPES = {0: "pocket", 1: "contour", 2: "drill", 7: "3D pocket",
            8: "cutout", 9: "thread"}

# Canonical report order for the per-operation check list.
_CHECK_ORDER = ["project-data", "machine-identity", "travel-box",
                "setter-zone", "z-floor", "tool-data", "modal",
                "north-overhang", "gantry-fit", "zone-overlap",
                "spindle-box", "stock-bounds"]
_PLATE_CHECKS = ["travel-box", "setter-zone", "north-overhang",
                 "gantry-fit", "zone-overlap", "spindle-box"]


class MksError(Exception):
    """A project file cannot be read or fails a format gate."""


# Resource caps for untrusted containers: a third-party .mks
# must be refused cleanly (MksError, exit 2), never exhaust
# memory or the Python recursion limit. The caps sit far above
# real Studio output (project JSON is kilobytes-to-megabytes;
# the binary scene of a dense 3D job is the only large entry).
MAX_PRJ_BYTES = 64 * 1024 * 1024
MAX_BIN_BYTES = 512 * 1024 * 1024
MAX_ZIP_ENTRIES = 1024
MAX_SCENE_DEPTH = 128
MAX_SCENE_NODES = 1_000_000


# ---------------------------------------------------------------------------
# Sanitising helpers
# ---------------------------------------------------------------------------

def _num(value, default=None):
    """Return value as a finite float, else default. Project JSON can
    hold uninitialised-memory garbage (denormals, NaN, absurd
    magnitudes); anything not finite or beyond 1e6 in magnitude is
    treated as absent."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    v = float(value)
    if not math.isfinite(v) or abs(v) > 1e6:
        return default
    return v


def _pos(value):
    """A strictly positive sanitised number, else None."""
    v = _num(value)
    return v if v is not None and v > 0 else None


# ---------------------------------------------------------------------------
# Binary scene graph (makera.bin, "scene_v3")
# ---------------------------------------------------------------------------

class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.off = 0
        self.nodes = 0

    def _need(self, n: int):
        if self.off + n > len(self.data):
            raise MksError(
                f"unexpected end of scene data at offset {self.off}")

    def u32(self) -> int:
        self._need(4)
        v = struct.unpack_from("<I", self.data, self.off)[0]
        self.off += 4
        return v

    def i32(self) -> int:
        self._need(4)
        v = struct.unpack_from("<i", self.data, self.off)[0]
        self.off += 4
        return v

    def u8(self) -> int:
        self._need(1)
        v = self.data[self.off]
        self.off += 1
        return v

    def raw(self, n: int) -> bytes:
        self._need(n)
        v = self.data[self.off:self.off + n]
        self.off += n
        return v

    def blob(self) -> bytes:
        return self.raw(self.u32())

    def string(self) -> str:
        raw = self.blob()
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise MksError(f"invalid UTF-8 string in scene: {exc}")

    def floats(self, n: int) -> tuple:
        self._need(4 * n)
        v = struct.unpack_from(f"<{n}f", self.data, self.off)
        self.off += 4 * n
        return v


@dataclass
class _Node:
    name: str
    uuid: str
    matrix: tuple          # 16 floats, column-major
    node_type: int
    mode: int = 0          # GL_LINES (1) / GL_TRIANGLES (4) draw mode
    positions: bytes = b""
    indices: bytes = b""
    children: list = field(default_factory=list)
    axis_items: list = field(default_factory=list)


def _read_node(r: _Reader, depth: int = 0) -> _Node:
    if depth > MAX_SCENE_DEPTH:
        raise MksError(
            f"scene graph nested deeper than {MAX_SCENE_DEPTH} "
            f"levels; refusing to recurse further")
    r.nodes += 1
    if r.nodes > MAX_SCENE_NODES:
        raise MksError(
            f"scene graph holds more than {MAX_SCENE_NODES} "
            f"nodes; refusing to parse further")
    name = r.string()
    uuid = r.string()
    matrix = r.floats(16)
    has_geometry = r.u32()
    n_children = r.u32()
    node_type = r.u32()
    n_axis = r.u32() if node_type == 8 else 0
    r.u8()                 # visible flag
    r.i32()                # i520 (uninterpreted)
    r.u8()                 # b13 (uninterpreted)
    r.i32()                # i360 (uninterpreted)
    r.i32()                # i364 (uninterpreted)
    for _ in range(r.u32()):
        r.i32()
    mode = 0
    positions = b""
    indices = b""
    if has_geometry:
        mode = r.u32()
        positions = r.blob()
        r.blob()           # normals
        r.blob()           # uvs
        r.blob()           # colours
        indices = r.blob()
        if node_type == 4:
            geo_class = r.string()
            if geo_class == "GCodeGeometry":
                r.blob()   # per-vertex extra data
        r.u8()
        r.blob()
        r.string()         # material name
        r.floats(3)
        r.floats(3)
        if r.u32() == 1:   # texture present
            r.u32()
            r.u32()
            r.u32()
            r.blob()
    node = _Node(name, uuid, matrix, node_type, mode, positions,
                 indices)
    node.children = [_read_node(r, depth + 1)
                     for _ in range(n_children)]
    node.axis_items = [_read_node(r, depth + 1)
                       for _ in range(n_axis)]
    return node


def _read_scene(data: bytes):
    """Parse a whole scene; the file must be consumed exactly --
    trailing bytes mean the grammar and the file disagree."""
    r = _Reader(data)
    version = r.string()
    if version != "scene_v3":
        raise MksError(
            f"unsupported scene version {version!r} (expected "
            "'scene_v3'); refusing to guess at the format")
    roots = [_read_node(r) for _ in range(r.u32())]
    tag = r.string()
    if tag != "group":
        raise MksError(f"scene trailer tag {tag!r} (expected 'group')")
    for _ in range(r.u32()):
        for _ in range(r.u32()):
            # Group member: an optional string key, then an index.
            # The key's presence is not flagged; mirror the reference
            # reader's heuristic re-read.
            save = r.off
            try:
                length = r.u32()
                if 0 < length < 4096 and \
                        r.off + length + 4 <= len(data):
                    r.raw(length).decode("utf-8")
                else:
                    r.off = save
            except (MksError, UnicodeDecodeError):
                r.off = save
            r.i32()
    if r.off != len(data):
        raise MksError(
            f"scene parse stopped at byte {r.off} of {len(data)}; "
            "the file does not match the scene_v3 grammar")
    return roots


_IDENTITY = (1.0, 0.0, 0.0, 0.0,
             0.0, 1.0, 0.0, 0.0,
             0.0, 0.0, 1.0, 0.0,
             0.0, 0.0, 0.0, 1.0)


def _mat_mul(a: tuple, b: tuple) -> tuple:
    """Column-major 4x4 product a @ b."""
    out = [0.0] * 16
    for col in range(4):
        for row in range(4):
            out[col * 4 + row] = sum(
                a[k * 4 + row] * b[col * 4 + k] for k in range(4))
    return tuple(out)


def _node_points(node: _Node, world: tuple):
    """World-frame vertices of one toolpath node, in stored order,
    the count of non-finite vertices dropped, and a set of
    geometry-semantics problems ('index' / 'mode').

    The vertex order follows the index blob when it is a
    permutation of the stored vertices; an index blob that does
    not describe the vertices (wrong count, out-of-range entry)
    or a draw mode other than GL_LINES means the stored order
    may not be the toolpath order -- the vertices are still
    read in stored order (degraded), but the caller warns
    instead of letting possibly-misaligned geometry pass in
    silence. Binary float32 vertices are not sanitised by the
    JSON _num gate, so a NaN/Inf vertex (or a NaN node matrix)
    would otherwise reach the checks, where every comparison
    against it is false and it passes silently. A pair
    containing a non-finite vertex is dropped whole --
    dropping one vertex alone would shift every later pair out
    of alignment and invent segments the file never stored."""
    raw = node.positions
    n = len(raw) // 12
    problems: set[str] = set()
    if node.mode not in (0, 1):
        problems.add("mode")
    if n == 0:
        return [], 0, problems
    flat = struct.unpack_from(f"<{n * 3}f", raw, 0)
    pts = [(flat[i], flat[i + 1], flat[i + 2])
           for i in range(0, n * 3, 3)]
    idx_raw = node.indices
    if len(idx_raw) >= 4:
        count = len(idx_raw) // 4
        idx = struct.unpack_from(f"<{count}I", idx_raw, 0)
        if count != n or any(i >= n for i in idx):
            problems.add("index")
        elif sorted(idx) != list(range(n)):
            pts = [pts[i] for i in idx]
    if world != _IDENTITY:
        m = world
        pts = [(m[0] * x + m[4] * y + m[8] * z + m[12],
                m[1] * x + m[5] * y + m[9] * z + m[13],
                m[2] * x + m[6] * y + m[10] * z + m[14])
               for x, y, z in pts]
    kept = []
    dropped = 0
    for i in range(0, len(pts), 2):
        pair = pts[i:i + 2]
        bad = [pt for pt in pair
               if not all(math.isfinite(c) for c in pt)]
        if bad:
            dropped += len(bad)
            continue
        kept.extend(pair)
    return kept, dropped, problems


def _collect_toolpaths(root: _Node):
    """Map uuid -> (node, world matrix) for the toolpath nodes of one
    setup root. The root's own matrix is a view-centering transform
    and is NOT applied; matrices accumulate from the root's children
    and axis items down."""
    found: dict[str, tuple[_Node, tuple]] = {}

    def visit(node: _Node, parent_world: tuple):
        world = _mat_mul(parent_world, node.matrix)
        if node.node_type == 4:
            found.setdefault(node.uuid, (node, world))
        for child in node.children:
            visit(child, world)
        for item in node.axis_items:
            visit(item, world)

    for child in root.children:
        visit(child, _IDENTITY)
    for item in root.axis_items:
        visit(item, _IDENTITY)
    return found


# ---------------------------------------------------------------------------
# Project model
# ---------------------------------------------------------------------------

@dataclass
class ProjectTool:
    tool_id: str | None
    number: int | None
    name: str | None
    diameter: float | None        # cutting diameter (NOT the shank)
    handle_diameter: float | None  # the shank diameter
    tip_diameter: float | None
    flute_length: float | None
    stickout: float | None        # recorded value; None when unset
    spindle: float | None
    feed: float | None
    plunge_feed: float | None
    step_down: float | None
    step_over_mm: float | None    # recomputed from % x diameter

    def header(self) -> ToolHeader:
        return ToolHeader(
            number=self.number, name=self.name,
            diameter=self.diameter, tip_diameter=self.tip_diameter,
            handle_diameter=self.handle_diameter,
            flute_length=self.flute_length, stickout=self.stickout,
            tool_id=self.tool_id,
            stickout_source="project file" if self.stickout
            else None)


@dataclass
class Operation:
    setup_name: str
    setup_uuid: str
    setup_index: int              # 0 = first (top) setup
    name: str
    op_type: int | None
    tool: ProjectTool | None
    start_depth: float | None
    end_depth: float | None
    safe_z: float | None
    points: list = field(default_factory=list)   # workpiece frame
    n_vertices: int = 0
    zmin: float | None = None
    missing_nodes: int = 0
    total_nodes: int = 0
    # Non-finite binary vertices dropped (their pairs dropped
    # whole) and scene UUIDs that occur more than once among
    # this operation's setup/referenced nodes (first occurrence
    # wins the join; the ambiguity is reported, never silent).
    nonfinite_vertices: int = 0
    duplicate_uuids: list = field(default_factory=list)
    # Nodes whose index blob / draw mode do not describe the
    # stored vertices as GL_LINES pairs (geometry read in
    # stored order, degraded, and warned about).
    index_mismatch_nodes: int = 0
    mode_mismatch_nodes: int = 0
    notes: list = field(default_factory=list)    # (severity, catalog key, kwargs)


@dataclass
class Project:
    path: Path
    has_bin: bool
    machine_block: dict
    stock: tuple | None           # (length, width, height) mm
    stock_name: str | None
    spec_dims: tuple | None       # (length, width, height) from the spec
    setups: list                  # [(name, uuid)]
    root_count: int
    operations: list
    # Machine identity declared by the project machine block, at the
    # granularity the format supports (brand/model; never a variant).
    machine_identity: DeclaredMachine | None = None


def _parse_tool(raw: dict) -> ProjectTool:
    diameter = _pos(raw.get("diameter"))
    step_over_pct = _num(raw.get("stepOver"))
    step_over_mm = None
    if diameter and step_over_pct is not None and step_over_pct >= 0:
        step_over_mm = step_over_pct / 100.0 * diameter
    stickout = _pos(raw.get("stickoutLength"))
    number = _num(raw.get("toolNumber"))
    return ProjectTool(
        tool_id=raw.get("id") if isinstance(raw.get("id"), str)
        else None,
        number=int(number) if number is not None else None,
        name=raw.get("toolName") if isinstance(raw.get("toolName"),
                                                str) else None,
        diameter=diameter,
        handle_diameter=_pos(raw.get("handleDiameter")),
        tip_diameter=_pos(raw.get("tipDiameter")),
        flute_length=_pos(raw.get("fluteLength")),
        stickout=stickout,
        spindle=_pos(raw.get("spindleSpeed")),
        feed=_pos(raw.get("feedrate")),
        plunge_feed=_pos(raw.get("plungeFeedrate")),
        step_down=_pos(raw.get("stepDown")),
        step_over_mm=step_over_mm)


def load_project(path: Path) -> Project:
    """Read a .mks container (or a bare .prj JSON: parameters only,
    no geometry). Raises MksError on any format failure."""
    path = Path(path)
    if not path.exists():
        raise MksError(f"file not found: {path}")
    bin_data = None
    if path.suffix.lower() == ".mks":
        try:
            archive = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, OSError) as exc:
            raise MksError(f"not a readable .mks (ZIP) file: {exc}")
        infos = archive.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise MksError(
                f"the .mks container holds {len(infos)} entries "
                f"(cap {MAX_ZIP_ENTRIES}); refusing to parse it")
        by_name = {info.filename: info for info in infos}
        if "makera.prj" not in by_name:
            raise MksError("the .mks container has no makera.prj entry")

        def _read_entry(name: str, cap: int) -> bytes:
            info = by_name[name]
            if info.file_size > cap:
                raise MksError(
                    f"the .mks entry {name} is {info.file_size} "
                    f"bytes uncompressed (cap {cap}); refusing "
                    f"to read it")
            try:
                return archive.read(name)
            except (zipfile.BadZipFile, OSError, RuntimeError) \
                    as exc:
                raise MksError(
                    f"cannot read .mks entry {name}: {exc}"
                ) from None

        prj_raw = _read_entry("makera.prj", MAX_PRJ_BYTES)
        if "makera.bin" in by_name:
            bin_data = _read_entry("makera.bin", MAX_BIN_BYTES)
    else:
        if path.stat().st_size > MAX_PRJ_BYTES:
            raise MksError(
                f"project file is {path.stat().st_size} bytes "
                f"(cap {MAX_PRJ_BYTES}); refusing to read it")
        prj_raw = path.read_bytes()
    try:
        doc = json.loads(prj_raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MksError(f"project JSON does not parse: {exc}")
    proj = doc.get("project") if isinstance(doc, dict) else None
    if not isinstance(proj, dict):
        raise MksError("project JSON has no 'project' object")

    roots = _read_scene(bin_data) if bin_data is not None else []
    root_by_uuid: dict[str, _Node] = {}
    duplicate_uuids: set[str] = set()

    def index(node: _Node):
        if node.uuid in root_by_uuid:
            duplicate_uuids.add(node.uuid)
        else:
            root_by_uuid[node.uuid] = node
        for child in node.children:
            index(child)
        for item in node.axis_items:
            index(item)

    for root in roots:
        index(root)

    stock = None
    stock_info = proj.get("stStockInfo")
    if not isinstance(stock_info, dict):
        stock_info = {}
    dims = tuple(_pos(stock_info.get(k))
                 for k in ("length", "width", "height"))
    if all(d is not None for d in dims):
        stock = dims
    spec_dims = None
    stock_name = None
    # The material spec rides inside the stock block in real files;
    # a project-level block is accepted too.
    spec = stock_info.get("materialspec") or proj.get("materialspec")
    if isinstance(spec, dict):
        raw_name = spec.get("materialName") or spec.get("name")
        stock_name = raw_name if isinstance(raw_name, str) else None
        dims = tuple(_pos(spec.get(k))
                     for k in ("length", "width", "height"))
        if all(d is not None for d in dims):
            spec_dims = dims

    machine_block = {}
    machine = proj.get("machine")
    if isinstance(machine, dict):
        machine_block = {
            "name": machine.get("model") or machine.get("machineName"),
            "max_feed": _pos(machine.get("maxFeedRate")),
            "max_rpm": _pos(machine.get("maxRPM"))
            or _pos(machine.get("maxSpindleSpeed")),
        }

    setups = []
    operations = []
    lst = proj.get("lstCoordinate")
    if isinstance(lst, dict):
        keys = sorted(lst.keys(),
                      key=lambda k: int(k) if k.isdigit() else 1 << 30)
        for s_index, key in enumerate(keys):
            setup = lst[key]
            if not isinstance(setup, dict):
                continue
            s_name = setup.get("name") or f"setup {key}"
            s_uuid = setup.get("uuid") or ""
            setups.append((s_name, s_uuid))
            root = root_by_uuid.get(s_uuid)
            toolpaths = _collect_toolpaths(root) \
                if root is not None else {}
            for raw_op in setup.get("path") or []:
                if not isinstance(raw_op, dict):
                    continue
                operations.append(_parse_operation(
                    raw_op, s_name, s_uuid, s_index, toolpaths,
                    duplicate_uuids))
    return Project(path=path, has_bin=bin_data is not None,
                   machine_block=machine_block, stock=stock,
                   stock_name=stock_name, spec_dims=spec_dims,
                   setups=setups, root_count=len(roots),
                   operations=operations,
                   machine_identity=declared_machine_mks(
                       machine_block.get("name")))


def _parse_operation(raw: dict, setup_name: str, setup_uuid: str,
                     setup_index: int, toolpaths: dict,
                     duplicate_uuids: set) -> Operation:
    depth = raw.get("depth") if isinstance(raw.get("depth"), dict) \
        else {}
    safe = raw.get("safe") if isinstance(raw.get("safe"), dict) \
        else {}
    op_type = raw.get("type")
    if not isinstance(op_type, int) or isinstance(op_type, bool):
        op_type = None
    tools = raw.get("tools")
    tool = _parse_tool(tools[0]) if isinstance(tools, list) and \
        tools and isinstance(tools[0], dict) else None
    op = Operation(
        setup_name=setup_name, setup_uuid=setup_uuid,
        setup_index=setup_index,
        name=raw.get("pathName") or "(unnamed)",
        op_type=op_type, tool=tool,
        start_depth=_num(depth.get("startDepth")),
        end_depth=_num(depth.get("endDepth")),
        safe_z=_num(safe.get("safeZ")))
    if op_type is not None and op_type not in OP_TYPES:
        op.notes.append(("WARN", "mks.unknown_type",
                         {"op": op.name, "type": op_type}))
    if tool is None:
        op.notes.append(("WARN", "mks.no_tool", {"op": op.name}))
    uuid_map = raw.get("gcodemeshuuidmap")
    uuids = []
    if isinstance(uuid_map, dict):
        for value in uuid_map.values():
            if isinstance(value, list):
                uuids.extend(u for u in value if isinstance(u, str))
    op.total_nodes = len(uuids)
    op.duplicate_uuids = sorted(
        {u for u in [setup_uuid, *uuids] if u in duplicate_uuids})
    points = []
    for uuid in uuids:
        hit = toolpaths.get(uuid)
        if hit is None:
            op.missing_nodes += 1
            continue
        node, world = hit
        node_points, dropped, problems = _node_points(node, world)
        points.extend(node_points)
        op.nonfinite_vertices += dropped
        if "index" in problems:
            op.index_mismatch_nodes += 1
        if "mode" in problems:
            op.mode_mismatch_nodes += 1
    op.points = points
    op.n_vertices = len(points)
    if points:
        op.zmin = min(p[2] for p in points)
        if op.end_depth:
            if abs(op.zmin + op.end_depth) > 0.02:
                op.notes.append((
                    "WARN", "mks.zmin_mismatch",
                    {"op": op.name, "zmin": f"{op.zmin:.2f}",
                     "depth": f"{op.end_depth:.2f}",
                     "diff": f"{abs(op.zmin + op.end_depth):.2f}"}))
        elif op.zmin >= -1e-9:
            op.notes.append(("INFO", "mks.flat_geometry",
                             {"op": op.name}))
    else:
        op.notes.append(("INFO", "mks.no_geometry", {"op": op.name}))
    # Incomplete or ambiguous stored geometry warns however much
    # geometry did resolve: a partial toolpath that passes the
    # checks says nothing about the missing part, and that holds
    # with no scene at all (every link missing) exactly as with
    # a present-but-incomplete one.
    if op.missing_nodes:
        op.notes.append((
            "WARN", "mks.missing_nodes",
            {"op": op.name, "missing": op.missing_nodes,
             "total": op.total_nodes}))
    if op.nonfinite_vertices:
        op.notes.append((
            "WARN", "mks.nonfinite_vertices",
            {"op": op.name, "count": op.nonfinite_vertices}))
    if op.duplicate_uuids:
        op.notes.append((
            "WARN", "mks.duplicate_uuid",
            {"op": op.name,
             "uuids": ", ".join(op.duplicate_uuids[:3]),
             "count": len(op.duplicate_uuids)}))
    if op.index_mismatch_nodes:
        op.notes.append((
            "WARN", "mks.index_mismatch",
            {"op": op.name, "count": op.index_mismatch_nodes}))
    if op.mode_mismatch_nodes:
        op.notes.append((
            "WARN", "mks.mode_mismatch",
            {"op": op.name, "count": op.mode_mismatch_nodes}))
    return op


# ---------------------------------------------------------------------------
# Check running
# ---------------------------------------------------------------------------

def _op_program(op: Operation, stock, origin: tuple | None,
                machine: DeclaredMachine | None = None) -> Program:
    """Synthesise the per-operation program the checks consume.

    Vertices become consecutive-pair feed segments (the stored draw
    mode is GL_LINES). With a placement origin the points are
    translated into the plate frame and the frame is declared
    verified by construction; without one the program stays in the
    workpiece frame and plate-frame checks are not run on it. An
    operation without stored geometry but with a declared end depth
    gets a single declared-depth plunge segment so the Z-floor check
    can still judge the parameters."""
    tool = op.tool
    header = tool.header() if tool else None
    number = header.number if header else None
    segments = []
    pts = op.points
    ox, oy = origin if origin else (0.0, 0.0)
    for i in range(0, len(pts) - 1, 2):
        a, b = pts[i], pts[i + 1]
        segments.append(Segment(
            line=i // 2 + 1, kind="feed",
            x0=a[0] + ox, y0=a[1] + oy, x1=b[0] + ox, y1=b[1] + oy,
            z0=a[2], z1=b[2], zh0=None, zh1=None,
            tool=number,
            spindle_rpm=tool.spindle if tool else None,
            feed=tool.feed if tool else None,
            spindle_on=bool(tool and tool.spindle)))
    if not segments and op.end_depth:
        segments.append(Segment(
            line=1, kind="feed", x0=0.0, y0=0.0, x1=0.0, y1=0.0,
            z0=0.0, z1=-op.end_depth, zh0=None, zh1=None,
            tool=number,
            spindle_rpm=tool.spindle if tool else None,
            feed=tool.feed if tool else None,
            spindle_on=bool(tool and tool.spindle)))
    stock_dict = None
    if stock is not None:
        stock_dict = {"length": stock[0], "width": stock[1],
                      "height": stock[2]}
    prog = Program(
        segments=segments,
        tools={number: header} if header and number is not None
        else {},
        tools_used=[number] if number is not None else [],
        stock=stock_dict,
        machine=machine,
        unit_header="mm", saw_g21=True, has_header=False,
        max_spindle=(tool.spindle, 1)
        if tool and tool.spindle else None,
        max_feed=(tool.feed, 1) if tool and tool.feed else None)
    # Synthesised from stored geometry + operation parameters:
    # there is no programmed M-code stream, so spindle/laser
    # state checks must skip (loudly) on this program.
    prog.has_modal_stream = False
    if origin is not None:
        prog.frame_override = True
    return prog


def _skip(check_id: str, title_key: str, reason: str) -> CheckResult:
    res = CheckResult(check_id, t(title_key))
    res.status = "SKIP"
    res.add("INFO", reason)
    return res


def _stock_bounds_check(op: Operation, stock) -> CheckResult:
    res = CheckResult("stock-bounds", t("title.stock_bounds"))
    if stock is None:
        res.status = "SKIP"
        res.add("INFO", t("mks.bounds_no_stock"))
        return res
    length, width, _height = stock
    radius = (op.tool.diameter / 2.0) if op.tool and op.tool.diameter \
        else 0.0
    worst = None
    for x, y, _z in op.points:
        over = max(-x, x - length, -y, y - width)
        if worst is None or over > worst[0]:
            worst = (over, x, y)
    res.data = {"stock_length": length, "stock_width": width,
                "tool_radius": radius, "vertices": op.n_vertices}
    if worst is not None and worst[0] > radius + 1e-9:
        res.add("WARN", t("mks.bounds_hit",
                          x=f"{worst[1]:.2f}", y=f"{worst[2]:.2f}",
                          l=f"{length:.2f}", w=f"{width:.2f}",
                          r=f"{radius:.2f}"))
    else:
        res.add("INFO", t("mks.bounds_info", l=f"{length:.2f}",
                          w=f"{width:.2f}"))
    return res


def run_operation_checks(op: Operation, project: Project,
                         reg: Registry, lib: Library | None,
                         opts: Options,
                         placement: tuple | None):
    """Run the checks for one operation. Returns the ordered list of
    CheckResults. Plate-frame checks run only for the first setup and
    only with a user-supplied placement; everything else degrades to
    SKIP results with the reason recorded. The stock thickness comes
    from the project's stock block unless the caller overrode it."""
    if opts.stock_thickness is None and project.stock is not None:
        # dataclasses.replace, never a hand-copied field list:
        # a copied list silently drops every field added later
        # (arc_radius_tolerance was already missing here).
        opts = replace(
            opts, stock_thickness=project.stock[2],
            stock_source=t("cli.stock_project"))
    placed = placement is not None and op.setup_index == 0
    results: dict[str, CheckResult] = {}

    data = CheckResult("project-data", t("title.project_data"))
    data.add("INFO", t("mks.coverage_note"))
    for severity, key, kwargs in op.notes:
        data.add(severity, t(key, **kwargs))
    data.data = {
        "op_type": op.op_type,
        "op_type_name": OP_TYPES.get(op.op_type),
        "vertices": op.n_vertices,
        "toolpath_nodes": op.total_nodes,
        "missing_nodes": op.missing_nodes,
        "nonfinite_vertices": op.nonfinite_vertices,
        "duplicate_uuids": op.duplicate_uuids,
        "index_mismatch_nodes": op.index_mismatch_nodes,
        "mode_mismatch_nodes": op.mode_mismatch_nodes,
        "zmin": op.zmin,
        "end_depth": op.end_depth,
        "step_down": op.tool.step_down if op.tool else None,
        "step_over_mm": op.tool.step_over_mm if op.tool else None,
        "plunge_feed": op.tool.plunge_feed if op.tool else None,
        "safe_z": op.safe_z,
    }
    results["project-data"] = data

    if placed and op.points:
        prog = _op_program(op, project.stock, placement,
                           project.machine_identity)
        popts = replace(
            opts,
            blank_north=placement[1] + project.stock[1]
            if project.stock else opts.blank_north,
            blank_east=placement[0] + project.stock[0]
            if project.stock else opts.blank_east,
            blank_south=placement[1],
            blank_west=placement[0])
        for r in run_checks(prog, reg, lib, popts):
            results[r.check_id] = r
    else:
        if op.setup_index != 0:
            reason = t("mks.skip_flipped")
        elif placement is None:
            reason = t("mks.skip_no_placement")
        else:
            reason = t("mks.skip_no_geometry")
        title_keys = {"travel-box": "title.travel_box",
                      "setter-zone": "title.setter_zone",
                      "north-overhang": "title.north",
                      "gantry-fit": "title.gantry_fit",
                      "zone-overlap": "title.zone_overlap",
                      "spindle-box": "title.spindle_box"}
        for check_id in _PLATE_CHECKS:
            results[check_id] = _skip(check_id, title_keys[check_id],
                                      reason)
        prog = _op_program(op, project.stock, None,
                           project.machine_identity)
        results["machine-identity"] = check_machine_identity(
            project.machine_identity, reg)
        _infos, tool_result = resolve_tools(prog, lib, reg, opts)
        results["tool-data"] = tool_result
        results["z-floor"] = check_z_floor(prog, reg, opts)
        results["modal"] = check_modal(prog, reg)

    results["stock-bounds"] = _stock_bounds_check(op, project.stock) \
        if op.points else _skip("stock-bounds", "title.stock_bounds",
                                t("mks.skip_no_geometry"))
    return [results[cid] for cid in _CHECK_ORDER if cid in results]


def project_notes(project: Project) -> list:
    """Project-level findings: (severity, message) pairs."""
    notes = []
    if project.stock and project.spec_dims and \
            project.stock != project.spec_dims:
        l, w, h = project.stock
        sl, sw, sh = project.spec_dims
        notes.append(("INFO", t(
            "mks.stock_spec_info", l=f"{l:.2f}", w=f"{w:.2f}",
            h=f"{h:.2f}", name=project.stock_name or "?",
            sl=f"{sl:.2f}", sw=f"{sw:.2f}", sh=f"{sh:.2f}")))
    mb = project.machine_block
    if mb.get("max_feed") or mb.get("max_rpm"):
        for op in project.operations:
            if op.tool is None:
                continue
            over_feed = mb.get("max_feed") and op.tool.feed and \
                op.tool.feed > mb["max_feed"]
            over_rpm = mb.get("max_rpm") and op.tool.spindle and \
                op.tool.spindle > mb["max_rpm"]
            if over_feed or over_rpm:
                notes.append(("INFO", t(
                    "mks.machine_block_info",
                    feed=f"{mb.get('max_feed') or 0:.0f}",
                    rpm=f"{mb.get('max_rpm') or 0:.0f}",
                    op=op.name,
                    ofeed=f"{op.tool.feed or 0:.0f}",
                    orpm=f"{op.tool.spindle or 0:.0f}")))
                break
    if project.has_bin and project.root_count != len(project.setups):
        notes.append(("INFO", t(
            "mks.extra_roots", roots=project.root_count,
            setups=len(project.setups))))
    return notes


def check_tool_consistency(project: Project) -> CheckResult:
    """One tool number must name one tool across all operations."""
    res = CheckResult("tool-consistency",
                      t("title.tool_consistency"))
    by_number: dict[int, dict[str, str]] = {}
    for op in project.operations:
        if op.tool is None or op.tool.number is None:
            continue
        ident = op.tool.tool_id or op.tool.name or "?"
        by_number.setdefault(op.tool.number, {})[ident] = op.name
    failed = False
    for number, idents in sorted(by_number.items()):
        if len(idents) > 1:
            failed = True
            detail = "; ".join(
                t("consistency.detail_item", op=op_name, ident=ident)
                for ident, op_name in idents.items())
            res.add("FAIL", t("consistency.fail", num=number,
                              detail=detail))
    if not failed:
        res.add("INFO", t("consistency.ok"))
    res.data = {"tool_numbers": sorted(by_number)}
    return res


def run_project_checks(project: Project, reg: Registry,
                       lib: Library | None, opts: Options,
                       placement: tuple | None):
    """Run everything: per-operation results plus the cross-operation
    consistency check. Returns (per-op list, consistency result)."""
    per_op = []
    for op in project.operations:
        results = run_operation_checks(op, project, reg, lib, opts,
                                       placement)
        verdict = "PASS"
        for r in results:
            if r.status == "FAIL":
                verdict = "FAIL"
            elif r.status == "WARN" and verdict in ("PASS", "SKIP"):
                verdict = "WARN"
            elif r.status == "SKIP" and verdict == "PASS":
                verdict = "SKIP"
        per_op.append((op, results, verdict))
    return per_op, check_tool_consistency(project)
