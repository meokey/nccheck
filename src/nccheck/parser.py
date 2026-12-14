"""Modal parser for the NC dialect produced by Makera Studio, plus the
hand-written variants used on the same machine (probe cycles, laser mode).

Supported: G0/G1 linear motion, G2/G3 arcs (sampled to short chords),
G90/G91 distance modes, G20/G21 units, G53 one-line machine coordinates,
G38.2 probe cycles, T/M6 tool changes, modal S and F words, ';' and
'(...)' comments, and the ';@MKR|...' machine-readable header block that
Studio writes at the top of its CAM output.

All positions are normalised to the machine's plate frame (origin at the
south-west corner of the base plate, X east, Y north). Work-frame XY words
are already plate coordinates for Studio CAM output. G53 words arrive in
machine coordinates and are converted with the registry's frame offset.
Z is tracked twice: as the raw program value (relative to the job's
material zero) and, where determinable, as height above the plate top.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .i18n import t

WORD_RE = re.compile(r"([A-Za-z])([+-]?(?:\d+(?:\.\d*)?|\.\d+))")
MESSAGE_RE = re.compile(r"(?<![A-Za-z])M11[78](?![\d.])",
                        re.IGNORECASE)

# Realtime console characters: status query, feed hold, resume,
# and the ^X reset / ^Y brake / ^Z keepalive control bytes.
_REALTIME_LABELS = {"?": "?", "!": "!", "~": "~",
                    "\x18": "^X", "\x19": "^Y", "\x1a": "^Z"}


def _strip_paren_comments(raw: str) -> str:
    """Remove (...) comments, nesting-aware: hand-written files
    do nest parentheses inside a comment, and a flat regex
    would leave the tail of such a comment to be parsed as
    code. An unclosed '(' comments out the rest of the line."""
    out: list[str] = []
    depth = 0
    for ch in raw:
        if ch == "(":
            depth += 1
        elif ch == ")" and depth:
            depth -= 1
        elif not depth:
            out.append(ch)
    return "".join(out)


def _console_directive_label(code: str) -> str | None:
    """Label if a comment-stripped code line is a console-only
    directive ($-command or realtime character), else None."""
    if code.startswith("$"):
        token = code.split(None, 1)[0]
        return token[:8]
    if code in _REALTIME_LABELS:
        return _REALTIME_LABELS[code]
    for ch, label in _REALTIME_LABELS.items():
        if ch in ("\x18", "\x19", "\x1a") and ch in code:
            return label
    return None

ARC_STEP_MM = 1.0
ARC_STEP_RAD = math.radians(5.0)


@dataclass
class Segment:
    """One straight move (arcs are pre-sampled into short chords)."""

    line: int
    kind: str  # 'rapid' | 'feed' | 'probe'
    x0: float
    y0: float
    x1: float
    y1: float
    z0: float | None  # program Z (material-zero relative), if known
    z1: float | None
    zh0: float | None  # height above plate top, if directly known (G53 Z)
    zh1: float | None
    tool: int | None
    spindle_rpm: float | None
    feed: float | None
    # M3/M4 state. Inside laser mode (M321..M322) the same state is
    # the laser output, not rotation: M3 S<0-1> sets the power
    # fraction and M5 turns the laser off. Rotation is therefore
    # spindle_on and not laser_mode; laser output is spindle_on
    # and laser_mode. Checks must use that reading, never the raw
    # flag alone.
    spindle_on: bool
    laser_mode: bool = False
    # False for the first segment in a file: the head's position before
    # the program starts is unknown, so that start point is an artefact
    # of the parser, not a programmed position.
    start_known: bool = True

    def _endpoint_height(self, zp, zh, stock_thickness):
        if zh is not None:
            return zh
        if zp is not None and stock_thickness is not None:
            return stock_thickness + zp
        return None

    def min_plate_height(self, stock_thickness: float | None) -> float | None:
        """Lowest tool-tip height above the plate top along this segment."""
        vals = []
        for zp, zh in ((self.z0, self.zh0), (self.z1, self.zh1)):
            h = self._endpoint_height(zp, zh, stock_thickness)
            if h is not None:
                vals.append(h)
        return min(vals) if vals else None

    def plate_height_range(self, stock_thickness: float | None):
        """(low, high) tool-tip height above the plate top over this
        segment, or None when neither endpoint height is known. When
        only one endpoint height is known it is used for both ends
        (the parser's modal Z makes this the usual case only for the
        very first move of a file)."""
        h0 = self._endpoint_height(self.z0, self.zh0, stock_thickness)
        h1 = self._endpoint_height(self.z1, self.zh1, stock_thickness)
        if h0 is None and h1 is None:
            return None
        if h0 is None:
            h0 = h1
        if h1 is None:
            h1 = h0
        return (min(h0, h1), max(h0, h1))


# Variant markers recognised in a declared machine name. "Pro" is
# the only variant Studio writes as a name token for this machine
# family; the recognised set is deliberately small so a free-text
# name is never over-parsed.
_VARIANT_TOKENS = {"pro": "Pro"}


@dataclass
class DeclaredMachine:
    """Machine identity as declared by the checked file itself.

    ``brand`` / ``model`` / ``variant`` are the comparable fields;
    any of them may be None when the file does not state it.
    ``label`` is the declared text as written, for messages.
    ``variant_known`` records whether the declaration can state a
    variant at all: real Studio headers name a Z1 Pro job
    'Makera Z1' (id 'Z1'), exactly like a plain Z1, so the absence
    of a variant marker is NOT a declaration of the base variant.
    """

    brand: str | None
    model: str | None
    variant: str | None
    label: str
    variant_known: bool = False


def _declared_variant(tokens: list[str]) -> str | None:
    for tok in tokens:
        hit = _VARIANT_TOKENS.get(tok.strip(".,").lower())
        if hit:
            return hit
    return None


def declared_machine_nc(machine_id: str | None,
                        machine_name: str | None) -> DeclaredMachine:
    """Identity declared by an NC header MACHINE line.

    The ``id`` word is the machine-readable model code ('Z1'). The
    ``name`` word is free text: a brand is read from it only when
    the name actually carries the model token ('Makera Z1' -> brand
    'Makera'); a name without it ('Example Machine') declares no
    brand and is kept as an opaque label.
    """
    mid = (machine_id or "").strip() or None
    name = (machine_name or "").strip()
    tokens = name.split()
    variant = _declared_variant(tokens)
    model = mid
    brand = None
    if name and model:
        for i, tok in enumerate(tokens):
            if tok.upper() == model.upper():
                if i > 0:
                    brand = " ".join(tokens[:i])
                break
    elif name:
        rest = [tok for tok in tokens
                if tok.lower() not in _VARIANT_TOKENS]
        if len(rest) >= 2:
            brand, model = rest[0], " ".join(rest[1:])
        elif rest:
            model = rest[0]
    return DeclaredMachine(brand=brand, model=model, variant=variant,
                           label=name or (mid or ""),
                           variant_known=variant is not None)


def scan_declared_machine(text: str) -> DeclaredMachine | None:
    """The machine identity an NC text declares, read from its
    ``;@MKR|`` header lines alone (no motion parsing). Used to
    auto-select a machine plugin before the registry -- whose
    frame offsets the full parse needs -- has been chosen."""
    prog = Program()
    for raw in text.splitlines():
        stripped = raw.strip()
        if _is_header_line(stripped):
            _parse_header_line(stripped, prog)
    return prog.machine


def declared_machine_mks(block_name: str | None) -> DeclaredMachine | None:
    """Identity declared by a project file's machine block.

    The block's model string is a full display name ('Makera Z1'):
    first token is the brand, the remainder the model. The project
    format cannot distinguish variants -- Z1 and Z1 Pro projects
    both record 'Makera Z1' -- so the variant is never declared
    here, whatever the name says.
    """
    name = (block_name or "").strip()
    if not name:
        return None
    tokens = [tok for tok in name.split()
              if tok.lower() not in _VARIANT_TOKENS]
    brand = tokens[0] if len(tokens) >= 2 else None
    model = " ".join(tokens[1:]) if len(tokens) >= 2 else (
        tokens[0] if tokens else None)
    return DeclaredMachine(brand=brand, model=model, variant=None,
                           label=name, variant_known=False)


@dataclass
class ToolHeader:
    number: int | None
    name: str | None
    diameter: float | None
    tip_diameter: float | None
    handle_diameter: float | None
    flute_length: float | None
    stickout: float | None = None  # 'sticklength' word; 0 means unset
    # Studio library UUID of the tool, when the source records one
    # (project files do; NC headers carry an empty id). Preferred
    # library join key when resolvable.
    tool_id: str | None = None
    # Provenance label for the stickout value, when a non-header
    # source supplied it (project files label theirs "project file").
    # None means the NC-header default applies.
    stickout_source: str | None = None


@dataclass
class Program:
    segments: list[Segment] = field(default_factory=list)
    tools: dict[int, ToolHeader] = field(default_factory=dict)
    stock: dict[str, float] | None = None  # length/width/height from header
    machine: DeclaredMachine | None = None  # MACHINE header line
    material_name: str | None = None
    unit_header: str | None = None
    has_header: bool = False
    # MAXFEEDRATE header value: the file's own declared feed
    # ceiling, recorded as a hint only. Its exact meaning (a
    # file-level cap vs an echo of the CAM library's per-model
    # value) is not established, so no check consumes it yet;
    # the published/configured ceilings stay authoritative.
    declared_max_feed_rate: float | None = None
    # Header blocks the parser does not interpret, recorded raw:
    # block kind -> list of key/value dicts, in file order.
    # Recording without judging keeps unknown or future header
    # content available for inspection instead of silently
    # dropping it, and attaches no semantics to it.
    header_extra: dict[str, list[dict[str, str]]] = field(
        default_factory=dict)
    # True when an embedded thumbnail block was present (its
    # content is skipped unparsed).
    has_thumbnail: bool = False
    # True when the file ever entered laser mode (M321).
    laser_mode: bool = False
    # False for synthesised project-file programs (.mks): their
    # segments carry operation parameters, not a programmed modal
    # stream, so spindle/laser state checks must skip loudly
    # rather than judge synthesised state.
    has_modal_stream: bool = True
    # True when the program contains a T word or an M6 anywhere:
    # the file declares which tool it expects to be loaded.
    saw_tool_declaration: bool = False
    # Modal events in program order, for the spindle-state checks:
    # dicts with kind ('spindle_start', 'spindle_stop',
    # 'tool_change', 'laser_enter', 'laser_exit', 's_word',
    # 'program_end'), line, and the state in effect (tool,
    # spindle_on, laser_mode, rpm where relevant).
    modal_events: list[dict] = field(default_factory=list)
    # State at end of file (after the last line).
    end_spindle_on: bool = False
    end_laser_mode: bool = False
    saw_g21: bool = False
    saw_g20: bool = False
    tools_used: list[int] = field(default_factory=list)
    max_spindle: tuple[float, int] | None = None  # (value, line)
    max_feed: tuple[float, int] | None = None
    # Tool-change events (line, tool, modal feed in effect at the
    # change). Recorded for the feed scan's report data; the macro
    # semantics behind a change are not modelled, so these are
    # never judged, only recorded.
    tool_changes: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    # Per-line compacted byte length (comments and whitespace
    # stripped), for the line-length check: the controller's play
    # queue holds a fixed-size line buffer, so an over-long line
    # is truncated or stops the job depending on the mainboard.
    # (line_no, byte_length) for every line with any code content.
    # Message lines (M117/M118) are excluded: their text payload
    # is not compacted the same way and truncation there is
    # benign. Empty for synthesised project programs.
    compact_line_lengths: list[tuple[int, int]] = field(
        default_factory=list)
    # Console-only directives found in the file: (line_no, label)
    # for $-commands ($J jog, $H home, ...) and realtime
    # characters (?, !, ~, ^X/^Y/^Z). A played file should not
    # contain these; the controller executes played lines through
    # the same console path, so e.g. $H would home mid-job.
    console_directives: list[tuple[int, str]] = field(
        default_factory=list)
    # Explicit frame assertion for synthesised programs (project-file
    # adapter): None keeps the header-based behaviour.
    frame_override: bool | None = None

    @property
    def frame_verified(self) -> bool:
        """Studio CAM files (with header) use plate coordinates directly."""
        if self.frame_override is not None:
            return self.frame_override
        return self.has_header

    def tool_centre_bounds(self) -> tuple[float, float, float, float] | None:
        xs: list[float] = []
        ys: list[float] = []
        for s in self.segments:
            if s.start_known:
                xs.append(s.x0)
                ys.append(s.y0)
            xs.append(s.x1)
            ys.append(s.y1)
        if not xs:
            return None
        return min(xs), min(ys), max(xs), max(ys)

    def min_tool_y(self) -> float | None:
        b = self.tool_centre_bounds()
        return b[1] if b else None

    def deepest_feed_z(self) -> tuple[float, int] | None:
        best = None
        for s in self.segments:
            if s.kind != "feed":
                continue
            for z in (s.z0, s.z1):
                if z is not None and (best is None or z < best[0]):
                    best = (z, s.line)
        return best


def _is_header_line(stripped: str) -> bool:
    # Canonical form is a comment (';@MKR|...'); a bare '@MKR|...'
    # line is tolerated as the same header so a writer that omits
    # the comment marker does not lose its declarations (or get
    # its header words parsed as motion).
    return stripped.startswith(";@MKR|") or stripped.startswith("@MKR|")


def _parse_header_line(line: str, prog: Program) -> None:
    if line.startswith(";"):
        line = line[1:]  # drop leading ';'
    parts = [p.strip() for p in line.split("|")]
    if len(parts) < 2 or parts[0] != "@MKR":
        return
    prog.has_header = True
    kind = parts[1]
    kv = {}
    for p in parts[2:]:
        if "=" in p:
            k, v = p.split("=", 1)
            kv[k.strip()] = v.strip()

    def f(key):
        try:
            return float(kv[key])
        except (KeyError, ValueError):
            return None

    if kind == "TOOL":
        num = f("number")
        stick = f("sticklength")
        th = ToolHeader(
            number=int(num) if num is not None else None,
            name=kv.get("name"),
            diameter=f("diameter"),
            tip_diameter=f("tipdiameter"),
            handle_diameter=f("handlediameter"),
            flute_length=f("flutelength"),
            stickout=stick if stick and stick > 0 else None,
            tool_id=kv.get("id") or None,
        )
        if th.number is not None:
            prog.tools[th.number] = th
    elif kind == "MACHINE":
        prog.machine = declared_machine_nc(kv.get("id"),
                                           kv.get("name"))
    elif kind == "STOCK":
        prog.stock = {
            "length": f("length"),
            "width": f("width"),
            "height": f("height"),
        }
    elif kind == "MATERIAL":
        prog.material_name = kv.get("name3") or kv.get("name1")
    elif kind == "UNIT":
        prog.unit_header = kv.get("value")
    elif kind == "MAXFEEDRATE":
        value = f("value")
        if value is not None and value > 0:
            prog.declared_max_feed_rate = value
    else:
        # Uninterpreted block: record raw, judge nothing.
        prog.header_extra.setdefault(kind, []).append(kv)


def _arc_points(x0, y0, x1, y1, cx, cy, cw: bool):
    """Sample an arc into chord endpoints (excluding the start point)."""
    r = math.hypot(x0 - cx, y0 - cy)
    if r <= 0:
        return [(x1, y1)]
    a0 = math.atan2(y0 - cy, x0 - cx)
    a1 = math.atan2(y1 - cy, x1 - cx)
    if cw:
        while a1 >= a0:
            a1 -= 2 * math.pi
        sweep = a0 - a1
    else:
        while a1 <= a0:
            a1 += 2 * math.pi
        sweep = a1 - a0
    if sweep <= 0:
        sweep = 2 * math.pi
    steps = max(2, int(max(sweep / ARC_STEP_RAD, sweep * r / ARC_STEP_MM)) + 1)
    pts = []
    for i in range(1, steps):
        a = a0 + (a1 - a0) * i / steps
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    pts.append((x1, y1))
    return pts


def parse_program(text: str, g54_offset: tuple[float, float],
                  plate_top_machine_z: float) -> Program:
    prog = Program()
    # Modal state. XY state is kept in plate coordinates; Z state is kept
    # both as program Z and as plate height (either may be unknown).
    px = py = 0.0
    pz: float | None = None
    pzh: float | None = None
    absolute = True
    motion_mode = 0  # 0 rapid, 1 feed, 2/3 arc
    tool: int | None = None
    pending_tool: int | None = None
    rpm: float | None = None
    feed: float | None = None
    spindle_on = False
    laser_mode_state = False

    def emit(line_no, kind, nx, ny, nz, nzh):
        nonlocal px, py, pz, pzh
        if (nx, ny, nz, nzh) != (px, py, pz, pzh):
            prog.segments.append(Segment(
                line=line_no, kind=kind, x0=px, y0=py, x1=nx, y1=ny,
                z0=pz, z1=nz, zh0=pzh, zh1=nzh,
                tool=tool, spindle_rpm=rpm, feed=feed,
                spindle_on=spindle_on, laser_mode=laser_mode_state))
        px, py, pz, pzh = nx, ny, nz, nzh

    in_thumbnail = False
    for line_no, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        # Embedded thumbnail: marker-delimited comment block whose
        # payload (base64 image data) is skipped unparsed, so it
        # can never leak into motion or line-hygiene facts.
        if in_thumbnail:
            if "thumbnail_image_end" in stripped:
                in_thumbnail = False
            continue
        if "thumbnail_image_begin" in stripped:
            in_thumbnail = True
            prog.has_thumbnail = True
            continue
        if _is_header_line(stripped):
            _parse_header_line(stripped, prog)
            continue
        if stripped.startswith("%"):
            continue
        code = _strip_paren_comments(raw)
        code = code.split(";", 1)[0]
        code_stripped = code.strip()
        if code_stripped:
            # Line hygiene facts, recorded for every code line
            # regardless of whether it carries modal words.
            if not MESSAGE_RE.search(code_stripped):
                compact = "".join(code_stripped.split())
                prog.compact_line_lengths.append(
                    (line_no,
                     len(compact.encode("utf-8", "replace"))))
            label = _console_directive_label(code_stripped)
            if label is not None:
                prog.console_directives.append((line_no, label))
        if not code_stripped:
            continue
        words: dict[str, list[float]] = {}
        for letter, value in WORD_RE.findall(code):
            words.setdefault(letter.upper(), []).append(float(value))
        if not words:
            continue

        gvals = words.get("G", [])
        mvals = words.get("M", [])
        # Within one block the execution order of M words is not
        # defined by the file; the order below takes the benign
        # reading of combined blocks (mode switch before start,
        # stop before tool change, tool change before start) so a
        # combined block is not judged on an ordering the file
        # never stated.
        if 321.0 in mvals:
            laser_mode_state = True
            prog.laser_mode = True
            prog.modal_events.append(
                {"kind": "laser_enter", "line": line_no,
                 "tool": tool, "spindle_on": spindle_on,
                 "laser_mode": True})
        if 322.0 in mvals:
            laser_mode_state = False
            prog.modal_events.append(
                {"kind": "laser_exit", "line": line_no,
                 "tool": tool, "spindle_on": spindle_on,
                 "laser_mode": False})
        if "S" in words:
            rpm = words["S"][-1]
            prog.modal_events.append(
                {"kind": "s_word", "line": line_no, "tool": tool,
                 "spindle_on": spindle_on,
                 "laser_mode": laser_mode_state, "rpm": rpm})
            # In laser mode S is a power fraction, not a spindle
            # speed; it must not enter the spindle-cap maximum.
            if not laser_mode_state and (
                    prog.max_spindle is None
                    or rpm > prog.max_spindle[0]):
                prog.max_spindle = (rpm, line_no)
        if "F" in words:
            feed = words["F"][-1]
            if prog.max_feed is None or feed > prog.max_feed[0]:
                prog.max_feed = (feed, line_no)
        if "T" in words:
            pending_tool = int(words["T"][-1])
            prog.saw_tool_declaration = True
        if 5.0 in mvals:
            spindle_on = False
            prog.modal_events.append(
                {"kind": "spindle_stop", "line": line_no,
                 "tool": tool, "spindle_on": False,
                 "laser_mode": laser_mode_state})
        if 6.0 in mvals:
            prog.saw_tool_declaration = True
            prog.modal_events.append(
                {"kind": "tool_change", "line": line_no,
                 "tool": pending_tool, "spindle_on": spindle_on,
                 "laser_mode": laser_mode_state})
            if pending_tool is not None:
                tool = pending_tool
                if tool not in prog.tools_used:
                    prog.tools_used.append(tool)
                prog.tool_changes.append(
                    {"line": line_no, "tool": tool, "feed": feed})
        if 3.0 in mvals or 4.0 in mvals:
            spindle_on = True
            prog.modal_events.append(
                {"kind": "spindle_start", "line": line_no,
                 "tool": tool, "spindle_on": True,
                 "laser_mode": laser_mode_state, "rpm": rpm})
        if 2.0 in mvals or 30.0 in mvals:
            prog.modal_events.append(
                {"kind": "program_end", "line": line_no,
                 "tool": tool, "spindle_on": spindle_on,
                 "laser_mode": laser_mode_state})

        machine_frame = 53.0 in gvals
        is_probe = 38.2 in gvals
        for g in gvals:
            gi = int(g)
            if g == 90.0:
                absolute = True
            elif g == 91.0:
                absolute = False
            elif g == 21.0:
                prog.saw_g21 = True
            elif g == 20.0:
                prog.saw_g20 = True
            elif g in (0.0, 1.0, 2.0, 3.0):
                motion_mode = gi

        if not any(k in words for k in ("X", "Y", "Z")):
            continue

        # Target plate-frame X/Y. Incremental deltas are frame-independent;
        # absolute G53 words arrive in machine coordinates and convert.
        def target_xy(current: float, word: str):
            if word not in words:
                return current
            v = words[word][-1]
            if not absolute:
                return current + v
            if machine_frame:
                return v + (g54_offset[0] if word == "X" else g54_offset[1])
            return v

        nx = target_xy(px, "X")
        ny = target_xy(py, "Y")
        # Z handled specially: track program Z and plate height separately.
        nz, nzh = pz, pzh
        if "Z" in words:
            v = words["Z"][-1]
            if machine_frame:
                nzh = v - plate_top_machine_z if absolute else (
                    pzh + v if pzh is not None else None)
                nz = None if absolute else nz
            elif absolute:
                nz, nzh = v, None
            else:
                nz = pz + v if pz is not None else None
                nzh = pzh + v if pzh is not None else None

        if is_probe:
            emit(line_no, "probe", nx, ny, nz, nzh)
        elif motion_mode in (2, 3):
            cw = motion_mode == 2
            if "I" in words or "J" in words:
                cx = px + (words["I"][-1] if "I" in words else 0.0)
                cy = py + (words["J"][-1] if "J" in words else 0.0)
                pts = _arc_points(px, py, nx, ny, cx, cy, cw)
            else:
                pts = [(nx, ny)]
                prog.notes.append(t("parser.arc_note", line=line_no))
            sx, sy, sz, szh = px, py, pz, pzh
            n = len(pts)
            for i, (ax_, ay_) in enumerate(pts):
                az = (pz + (nz - pz) * (i + 1) / n
                      if pz is not None and nz is not None else nz)
                azh = (pzh + (nzh - pzh) * (i + 1) / n
                       if pzh is not None and nzh is not None else nzh)
                prog.segments.append(Segment(
                    line=line_no, kind="feed", x0=sx, y0=sy, x1=ax_, y1=ay_,
                    z0=sz, z1=az, zh0=szh, zh1=azh, tool=tool,
                    spindle_rpm=rpm, feed=feed, spindle_on=spindle_on,
                    laser_mode=laser_mode_state))
                sx, sy, sz, szh = ax_, ay_, az, azh
            px, py, pz, pzh = nx, ny, nz, nzh
        else:
            emit(line_no, "rapid" if motion_mode == 0 else "feed",
                 nx, ny, nz, nzh)

    prog.end_spindle_on = spindle_on
    prog.end_laser_mode = laser_mode_state
    if prog.segments:
        prog.segments[0].start_known = False
    return prog
