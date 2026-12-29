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

# --- G/M code coverage -------------------------------------------------
# Every code a file can carry falls in exactly one class:
# modeled (the parser applies its semantics), whitelisted
# (documented semantics, no effect on any check verdict), or
# unmodeled (reported loudly, aggregated by code). A code earns
# a whitelist place only when its semantics are documented and
# side-effect-free for checking purposes; everything else warns
# until modeled or whitelisted. The tables were seeded from a
# scan of every G/M code occurring in the golden corpus and the
# staged community samples, so real Studio output stays quiet
# while genuinely unknown codes surface.
#
# Modeled G: G0/G1 motion, G2/G3 arcs, G17 XY plane (the plane
# arc sampling assumes; G18/G19 stay unmodeled), G20/G21 units,
# G28/G30 return home (position unknown afterwards), G38.2
# probe, G53 machine coordinates, G54 the plate frame Studio
# output already uses, G90/G91 distance mode, G94 feed per
# minute (G95 feed per revolution changes F semantics and
# stays unmodeled).
MODELED_G = frozenset({
    0.0, 1.0, 2.0, 3.0, 17.0, 20.0, 21.0, 28.0, 30.0, 38.2,
    53.0, 54.0, 90.0, 91.0, 94.0})
# Whitelisted G: G4 dwell, G40 cutter-compensation cancel,
# G49 tool-length-offset cancel, G80 canned-cycle cancel --
# cancels of features whose enabling codes (G41/G42, G43/G44,
# G81-G89) are themselves unmodeled and warn.
WHITELIST_G = frozenset({4.0, 40.0, 49.0, 80.0})
# Work-coordinate switches away from G54 and offset-setting
# codes: known codes whose origin the checker does not apply.
# They warn as unmodeled and mark later position verdicts
# uncertain.
WCS_SWITCH_G = frozenset({55.0, 56.0, 57.0, 58.0, 59.0})
OFFSET_G = frozenset({10.0, 92.0, 92.1, 92.2, 92.3})
# Modeled M: M2/M30 program end, M3/M4 spindle start, M5 stop,
# M6 tool change, M117/M118 message display, M321/M322 laser
# mode enter/exit.
MODELED_M = frozenset({
    2.0, 3.0, 4.0, 5.0, 6.0, 30.0, 117.0, 118.0, 321.0, 322.0})
# Whitelisted M: M0/M1 program/optional stop (operator pause,
# no motion), M7/M8/M9 mist/flood coolant on and coolant off
# (standard accessory outputs), M331.4/M332.4 antistatic
# ionizer on/off (accessory output toggle, as documented by
# the comment in files that use it).
WHITELIST_M = frozenset({0.0, 1.0, 7.0, 8.0, 9.0, 331.4, 332.4})
# Known-but-divergent M codes (Makera dialect observations):
# codes whose machine-side behaviour is known to diverge from
# what the file appears to ask for -- silent no-ops, a parameter
# applied to the wrong axis, override values the firmware
# clamps, an output whose label and function disagree. The
# parser records a fact per occurrence; the modal check judges
# them (gated on the registry identity, since the observations
# are dialect-specific) and suppresses the generic unmodeled
# warning for codes it handled. On any other dialect these
# codes stay unmodeled and warn as such.
DIVERGENT_M = frozenset({
    220.0, 223.0, 331.3, 332.3, 490.4, 490.5, 801.0})


def _is_divergent_m(value: float) -> bool:
    # M496 and its dotted forms carry the A/B parameters.
    return value in DIVERGENT_M or 496.0 <= value < 497.0


def _code_label(letter: str, value: float) -> str:
    """'G54' / 'M332.4' style label for a G/M code value."""
    if value == int(value):
        return f"{letter}{int(value)}"
    return f"{letter}{value:g}"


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
    # False when the segment's absolute position is unknown: an
    # incremental (G91) move before any absolute move anchored the
    # head. Its coordinates accumulate from a fake (0, 0) seed, so
    # geometry checks must not judge them; relative facts (feed,
    # Z deltas) still hold.
    position_known: bool = True
    # True when the move's line carried an X or Y word (side
    # probing detection when the start point is unknown and the
    # XY delta cannot be read off the segment).
    has_xy: bool = False
    # Feed/spindle override percent in effect for this segment,
    # as set by M220/M223 earlier in the file; None when the file
    # never set one (machine state, not assumed to be 100%).
    feed_override: float | None = None
    spindle_override: float | None = None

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
            _parse_header_line(stripped, prog, before_motion=True)
            continue
        # A header block after program code has started is not
        # the file's declaration header; it must not drive
        # plugin selection (or frame verification) retroactively.
        code = _strip_paren_comments(raw).split(";", 1)[0].strip()
        if code and not code.startswith("%"):
            break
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
    # Declared tool kind from the header 'type' word (e.g.
    # 'Flat End'); None when the header does not state it.
    tool_type: str | None = None


@dataclass
class Program:
    segments: list[Segment] = field(default_factory=list)
    tools: dict[int, ToolHeader] = field(default_factory=dict)
    stock: dict[str, float] | None = None  # length/width/height from header
    # Named error when a STOCK header declares a dimension that is
    # present but unusable (unparseable, non-finite, or <= 0): the
    # stock is then dropped (stock is None) so no check consumes
    # it, and the CLI refuses the file (exit 2) naming the
    # parameter -- a NaN height would otherwise falsify every
    # height comparison into a silent pass.
    header_stock_error: str | None = None
    machine: DeclaredMachine | None = None  # MACHINE header line
    material_name: str | None = None
    unit_header: str | None = None
    has_header: bool = False
    # Substantive header block kinds (MACHINE / TOOL / STOCK /
    # CAM / UNIT / SCHEMA) seen before the first motion
    # segment. Frame verification rests on these, never on any
    # single header line anywhere in the file: a lone or
    # trailing block (a TIME estimate at end of file, a forged
    # line) must not upgrade travel/spindle severity from
    # WARN to FAIL.
    header_blocks_before_motion: set[str] = field(
        default_factory=set)
    # MAXFEEDRATE header value: the file's own declared feed
    # ceiling, recorded as a hint only. Its exact meaning (a
    # file-level cap vs an echo of the CAM library's per-model
    # value) is not established, so no check consumes it yet;
    # the published/configured ceilings stay authoritative.
    declared_max_feed_rate: float | None = None
    # CAM writer identity from the CAM header block (id/name/v
    # words). cam_seen records the block's presence even when its
    # version word is missing or unparseable, so the header-honesty
    # check can tell "no header at all" from "header present but
    # writer unknown". cam_version is the raw version string.
    cam_seen: bool = False
    cam_name: str | None = None
    cam_version: str | None = None
    # Estimated machining time from the TIME header block
    # (seconds word). time_seen likewise records presence;
    # time_estimate_seconds is None when the word is missing or
    # unparseable.
    time_seen: bool = False
    time_estimate_seconds: float | None = None
    # Declared job origin from the ORIGIN header block, raw
    # key/value words (id/type_name/x/y/z). This is the CAM job
    # origin, not a work-coordinate-system origin; recorded for
    # the report, never used to shift coordinates.
    declared_origin: dict[str, str] | None = None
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
    # 'program_end', 'message'), line, and the state in effect
    # (tool, spindle_on, laser_mode, rpm where relevant). A
    # 'message' event records an M117/M118 line, whose text is
    # never word-parsed.
    modal_events: list[dict] = field(default_factory=list)
    # State at end of file (after the last line).
    end_spindle_on: bool = False
    end_laser_mode: bool = False
    # Active-modal snapshots for the expert-layer readout: one
    # dict per tool change plus one at end of file, each holding
    # only state the parser actually tracks (distance mode,
    # motion mode, WCS/units/plane codes seen, feed, spindle
    # state/direction/rpm, laser mode, coolant, current tool).
    # A state the file never set is None (unknown), never a
    # guessed power-on default.
    modal_snapshots: list[dict] = field(default_factory=list)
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
    # G/M codes outside the modeled table and the known-harmless
    # whitelist, aggregated by code label: label -> {count,
    # first_line}. The checker either models a code, explicitly
    # whitelists it as harmless, or says out loud that it saw
    # something it does not understand -- silently ignoring an
    # unmodeled code would let downstream verdicts rest on a
    # false premise (a coordinate switch or a self-motion macro
    # changes what every later line means).
    unmodeled_codes: dict[str, dict] = field(default_factory=dict)
    # Known-but-divergent code occurrences (see DIVERGENT_M):
    # dicts with code label, line, and the parameter words the
    # divergence judgement needs (S for overrides, A/B for
    # M496). Recorded for every dialect; judged only where the
    # registry identity matches the dialect observed.
    divergent_facts: list[dict] = field(default_factory=list)
    # First line carrying a coordinate-system-changing code the
    # checker does not apply (G55-G59 switch, G92/G10 offset):
    # position-dependent verdicts from there on rest on an origin
    # assumption the file has moved away from, and are reported
    # as uncertain rather than clean.
    coordinate_uncertain_from: int | None = None
    # Work-coordinate-system inventory: WCS number (54-59) ->
    # {count, first_line} for every explicit G54-G59 switch.
    # G54 is the frame Studio output is already in; the others
    # switch to origins the file does not declare to the checker.
    wcs_uses: dict[int, dict] = field(default_factory=dict)
    # Origins declared in-file via G10 L2/L20 P<n> X/Y/Z words:
    # WCS number -> {x, y, z} with None for undeclared axes.
    # Recorded for the inventory; the checker does not apply
    # them (the switch itself is reported as uncertain above).
    wcs_declared_origins: dict[int, dict] = field(
        default_factory=dict)
    # Arc geometry facts for the arc check: dicts with kind
    # ('ij' centre-offset arc with r_start/r_end, 'r' radius-form
    # arc resolved to a centre, 'centreless' no I/J and no R,
    # 'degenerate' zero start radius, 'r_impossible' radius too
    # small for the chord or a full-circle R arc) and line.
    arc_facts: list[dict] = field(default_factory=list)
    # Line of the first coordinate move that arrives before any
    # motion word (G0/G1/G2/G3/G38.2): the parser reads it as
    # rapid by modal default, which the file never stated.
    first_move_without_motion_word: int | None = None
    # Explicit frame assertion for synthesised programs (project-file
    # adapter): None keeps the header-based behaviour.
    frame_override: bool | None = None
    # Line where G91 was last set when the program ends (M2/M30
    # or EOF) still in incremental mode; None when G90 is in
    # effect at the end. Residual G91 is a hazard for whatever
    # runs next if modal state persists across programs.
    ends_in_g91_line: int | None = None
    # First line that moved incrementally (G91) before any
    # absolute XY move anchored the head: positions before the
    # anchor are unknown, never seeded at a fake (0, 0).
    unanchored_g91_line: int | None = None
    # Same-tool M6 facts: dicts {line, tool, provable}. Provable
    # means an earlier M6 in this file already selected the same
    # tool; the first M6 of a file may or may not match whatever
    # is loaded (machine state), so it is not provable.
    same_tool_m6: list[dict] = field(default_factory=list)
    # Lines carrying G10 with a Z word (tool-length reference
    # reset on dialects that declare it; see registry dialect).
    g10_z_lines: list[int] = field(default_factory=list)
    # Override percents in effect at end of file, as set by
    # M220/M223 in the file; None when never set.
    end_feed_override: float | None = None
    end_spindle_override: float | None = None

    @property
    def frame_verified(self) -> bool:
        """Studio CAM files use plate coordinates directly, but
        only a substantive header before the first move proves
        the file is one: at least two substantive blocks, one
        of them MACHINE, TOOL, or STOCK, all before any motion
        segment."""
        if self.frame_override is not None:
            return self.frame_override
        blocks = self.header_blocks_before_motion
        return len(blocks) >= 2 and bool(
            blocks & {"MACHINE", "TOOL", "STOCK"})

    def tool_centre_bounds(self) -> tuple[float, float, float, float] | None:
        xs: list[float] = []
        ys: list[float] = []
        for s in self.segments:
            if not s.position_known:
                continue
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


def _parse_header_line(line: str, prog: Program,
                       before_motion: bool = False) -> None:
    if line.startswith(";"):
        line = line[1:]  # drop leading ';'
    parts = [p.strip() for p in line.split("|")]
    if len(parts) < 2 or parts[0] != "@MKR":
        return
    prog.has_header = True
    kind = parts[1]
    if before_motion and kind in ("MACHINE", "TOOL", "STOCK",
                                  "CAM", "UNIT", "SCHEMA"):
        prog.header_blocks_before_motion.add(kind)
    kv = {}
    for p in parts[2:]:
        if "=" in p:
            k, v = p.split("=", 1)
            kv[k.strip()] = v.strip()

    def f(key):
        try:
            value = float(kv[key])
        except (KeyError, ValueError):
            return None
        # A non-finite header number (height=nan, diameter=inf)
        # is not a measurement; read it as absent, never let it
        # into a comparison. STOCK dimensions are stricter (see
        # below): present-but-unusable there is a named error.
        return value if math.isfinite(value) else None

    def positive(key):
        value = f(key)
        return value if value is not None and value > 0 else None

    if kind == "TOOL":
        num = f("number")
        th = ToolHeader(
            number=int(num) if num is not None else None,
            name=kv.get("name"),
            tool_type=kv.get("type") or None,
            diameter=positive("diameter"),
            tip_diameter=positive("tipdiameter"),
            handle_diameter=positive("handlediameter"),
            flute_length=positive("flutelength"),
            stickout=positive("sticklength"),
            tool_id=kv.get("id") or None,
        )
        # A TOOL block arriving after that tool has already
        # moved must not retroactively supply its diameter or
        # stickout to the earlier segments; a block for a tool
        # not yet used (multi-tool files declare later tools
        # mid-file) is still honoured.
        if th.number is not None and \
                th.number not in prog.tools_used and not any(
                    s.tool == th.number for s in prog.segments):
            prog.tools[th.number] = th
    elif kind == "MACHINE":
        # Only the declaration header (before any motion) names
        # the machine; a late block must not rebind identity.
        if before_motion:
            prog.machine = declared_machine_nc(kv.get("id"),
                                               kv.get("name"))
    elif kind == "STOCK" and before_motion:
        stock = {}
        for dim in ("length", "width", "height"):
            if dim not in kv:
                stock[dim] = None
                continue
            value = positive(dim)
            if value is None:
                prog.header_stock_error = (
                    f"header STOCK {dim} must be a finite number "
                    f"> 0, got {kv[dim]!r}")
                prog.stock = None
                return
            stock[dim] = value
        prog.stock = stock
    elif kind == "MATERIAL":
        prog.material_name = kv.get("name3") or kv.get("name1")
    elif kind == "UNIT":
        prog.unit_header = kv.get("value")
    elif kind == "MAXFEEDRATE":
        value = f("value")
        if value is not None and value > 0:
            prog.declared_max_feed_rate = value
    elif kind == "CAM":
        prog.cam_seen = True
        prog.cam_name = kv.get("name") or kv.get("id") or None
        prog.cam_version = kv.get("v") or None
    elif kind == "TIME":
        prog.time_seen = True
        prog.time_estimate_seconds = f("seconds")
    elif kind == "ORIGIN":
        prog.declared_origin = dict(kv)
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


def _arc_centre_from_radius(x0, y0, x1, y1, radius: float,
                            cw: bool):
    """Centre of an R-form arc, or None when no such arc exists.

    The sign convention is the usual one: positive R selects the
    minor arc (sweep <= 180 degrees), negative R the major arc.
    Of the two candidate centres on the chord's perpendicular
    bisector, the one whose sweep in the commanded direction
    matches the sign class is the centre. A radius smaller than
    half the chord, or a zero chord (full circle, which R form
    cannot express), has no centre.
    """
    dx, dy = x1 - x0, y1 - y0
    chord = math.hypot(dx, dy)
    r = abs(radius)
    if chord <= 0 or r < chord / 2.0 - 1e-9:
        return None
    h = math.sqrt(max(r * r - (chord / 2.0) ** 2, 0.0))
    mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    ux, uy = -dy / chord, dx / chord
    for sign in (1.0, -1.0):
        cx, cy = mx + sign * h * ux, my + sign * h * uy
        a0 = math.atan2(y0 - cy, x0 - cx)
        a1 = math.atan2(y1 - cy, x1 - cx)
        if cw:
            sweep = (a0 - a1) % (2 * math.pi)
        else:
            sweep = (a1 - a0) % (2 * math.pi)
        if sweep == 0:
            sweep = 2 * math.pi
        minor = sweep <= math.pi + 1e-9
        if (radius > 0) == minor:
            return cx, cy
    return None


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
    spindle_dir: int | None = None  # 3 (CW) / 4 (CCW), once set
    laser_mode_state = False
    # Modal codes the readout reports. None until the file sets
    # them: the power-on defaults are machine state the file
    # does not state, so they stay unknown, never assumed.
    wcs: int | None = None
    units: str | None = None  # 'mm' (G21) / 'inch' (G20)
    plane: int | None = None  # 17 / 18 / 19 as written
    coolant: str | None = None  # 'mist' / 'flood' / 'off'
    saw_motion_word = False
    # True after a return-home code (G28/G30): the head went to a
    # home position the checker does not model in plate
    # coordinates, so the next segment's start point is unknown
    # (its programmed endpoint is still checked).
    position_unknown = False
    home_pending = False
    # Unit scale to mm (G20 inch = 25.4, G21 = 1). Line-level
    # modal state: a G20/G21 anywhere on a line applies to that
    # whole line, whatever the word order.
    unit_scale = 1.0
    # True once an absolute XY move has anchored the head in
    # plate coordinates. Incremental motion before that has no
    # known absolute position.
    anchored = False
    last_g91_line: int | None = None
    feed_override: float | None = None
    spindle_override: float | None = None
    saw_m6 = False

    def emit(line_no, kind, nx, ny, nz, nzh, has_xy=False,
             position_known=True):
        nonlocal px, py, pz, pzh, position_unknown
        if position_unknown:
            # Start point is an artefact: collapse it onto the
            # endpoint so only the programmed arrival is judged,
            # and mark the start unknown like the file's first
            # segment.
            prog.segments.append(Segment(
                line=line_no, kind=kind, x0=nx, y0=ny, x1=nx, y1=ny,
                z0=nz, z1=nz, zh0=nzh, zh1=nzh,
                tool=tool, spindle_rpm=rpm, feed=feed,
                spindle_on=spindle_on, laser_mode=laser_mode_state,
                start_known=False, position_known=position_known,
                has_xy=has_xy, feed_override=feed_override,
                spindle_override=spindle_override))
            position_unknown = False
        elif (nx, ny, nz, nzh) != (px, py, pz, pzh):
            prog.segments.append(Segment(
                line=line_no, kind=kind, x0=px, y0=py, x1=nx, y1=ny,
                z0=pz, z1=nz, zh0=pzh, zh1=nzh,
                tool=tool, spindle_rpm=rpm, feed=feed,
                spindle_on=spindle_on, laser_mode=laser_mode_state,
                position_known=position_known, has_xy=has_xy,
                feed_override=feed_override,
                spindle_override=spindle_override))
        px, py, pz, pzh = nx, ny, nz, nzh

    def snapshot(kind: str, line_no: int) -> None:
        prog.modal_snapshots.append({
            "kind": kind, "line": line_no, "tool": tool,
            "distance_mode": "G90" if absolute else "G91",
            "motion_mode": f"G{motion_mode}",
            "wcs": f"G{wcs}" if wcs is not None else None,
            "units": units,
            "plane": f"G{plane}" if plane is not None else None,
            "feed": feed, "spindle_on": spindle_on,
            "spindle_dir": (f"M{spindle_dir}"
                            if spindle_dir is not None else None),
            "spindle_rpm": rpm, "laser_mode": laser_mode_state,
            "coolant": coolant,
        })

    in_thumbnail = False
    last_line = 0
    for line_no, raw in enumerate(text.splitlines(), start=1):
        last_line = line_no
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
            _parse_header_line(stripped, prog,
                               before_motion=not prog.segments)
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
        # Message lines (M117/M118) and console $-directive lines
        # are never word-parsed: their text is operator/console
        # payload, and coordinate-shaped words in it (an
        # "M117 X200 Y200 T9 F9999" reminder, a "$J=G91 X50"
        # jog) must not move the modal position, feed, or pending
        # tool the checks judge later lines against. The message
        # is recorded as an event; the directive was already
        # recorded above for the line-hygiene warning.
        if MESSAGE_RE.search(code_stripped):
            prog.modal_events.append(
                {"kind": "message", "line": line_no, "tool": tool,
                 "spindle_on": spindle_on,
                 "laser_mode": laser_mode_state})
            continue
        if code_stripped.startswith("$"):
            continue
        words: dict[str, list[float]] = {}
        for letter, value in WORD_RE.findall(code):
            words.setdefault(letter.upper(), []).append(float(value))
        if not words:
            continue

        gvals = words.get("G", [])
        mvals = words.get("M", [])
        # Unit mode is line-level modal state: a G20/G21 anywhere
        # on the line applies to the whole line (coordinates and
        # F alike), never depending on word position. The last
        # unit code on the line wins. Geometry and feed words are
        # normalised to mm from here on; the modal G20 FAIL is
        # judged separately and stays.
        for g in gvals:
            if g == 20.0:
                unit_scale = 25.4
            elif g == 21.0:
                unit_scale = 1.0
        if 10.0 in gvals and "Z" in words:
            prog.g10_z_lines.append(line_no)
        # Code coverage: classify every G/M code on the line.
        # Message lines (M117/M118) carry free text whose letter
        # pairs are not codes, so they are exempt. Unmodeled
        # codes aggregate by label; coordinate-system switches
        # and offset codes additionally mark later position
        # verdicts uncertain; explicit WCS switches feed the
        # inventory whatever their class.
        if not MESSAGE_RE.search(code_stripped):
            def _unmodeled(label):
                entry = prog.unmodeled_codes.setdefault(
                    label, {"count": 0, "first_line": line_no})
                entry["count"] += 1

            def _uncertain():
                if prog.coordinate_uncertain_from is None:
                    prog.coordinate_uncertain_from = line_no

            for g in gvals:
                if 54.0 <= g <= 59.0 and g == int(g):
                    use = prog.wcs_uses.setdefault(
                        int(g), {"count": 0,
                                 "first_line": line_no})
                    use["count"] += 1
                if g in MODELED_G or g in WHITELIST_G:
                    continue
                _unmodeled(_code_label("G", g))
                if g in WCS_SWITCH_G or g in OFFSET_G:
                    _uncertain()
                if g == 10.0:
                    # G10 L2/L20 P<n> X/Y/Z declares a WCS
                    # origin. Record it for the inventory; the
                    # checker does not apply it.
                    lvals = words.get("L", [])
                    pvals = words.get("P", [])
                    if (lvals and lvals[-1] in (2.0, 20.0)
                            and pvals and 1 <= pvals[-1] <= 6):
                        prog.wcs_declared_origins[int(pvals[-1]) + 53] = {
                            axis: (words[axis][-1] * unit_scale
                                   if axis in words else None)
                            for axis in ("X", "Y", "Z")}
            for mv in mvals:
                if _is_divergent_m(mv):
                    prog.divergent_facts.append({
                        "code": _code_label("M", mv),
                        "value": mv,
                        "line": line_no,
                        "s": words["S"][-1] if "S" in words else None,
                        "a": words["A"][-1] if "A" in words else None,
                        "b": words["B"][-1] if "B" in words else None,
                    })
                if mv in MODELED_M or mv in WHITELIST_M:
                    continue
                _unmodeled(_code_label("M", mv))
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
        # An S word sharing a block with an override/output code
        # (M220/M223 percent, M801 output level) is that code's
        # parameter, not a spindle speed; it must not enter the
        # modal rpm or the spindle-cap maximum. A block that
        # also starts the spindle keeps the rpm reading.
        s_is_parameter = (
            any(mv in (220.0, 223.0, 801.0) for mv in mvals)
            and not any(mv in (3.0, 4.0) for mv in mvals))
        if "S" in words and not s_is_parameter:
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
            feed = words["F"][-1] * unit_scale
            if prog.max_feed is None or feed > prog.max_feed[0]:
                prog.max_feed = (feed, line_no)
        # Override state (M220 feed / M223 spindle, S = percent).
        # Recorded for every dialect; judged only where the
        # registry declares these semantics.
        if "S" in words and 220.0 in mvals:
            feed_override = words["S"][-1]
        if "S" in words and 223.0 in mvals:
            spindle_override = words["S"][-1]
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
                if not saw_m6:
                    prog.same_tool_m6.append(
                        {"line": line_no, "tool": pending_tool,
                         "provable": False})
                elif pending_tool == tool:
                    prog.same_tool_m6.append(
                        {"line": line_no, "tool": pending_tool,
                         "provable": True})
                saw_m6 = True
                tool = pending_tool
                if tool not in prog.tools_used:
                    prog.tools_used.append(tool)
                prog.tool_changes.append(
                    {"line": line_no, "tool": tool, "feed": feed})
        if 7.0 in mvals:
            coolant = "mist"
        if 8.0 in mvals:
            coolant = "flood"
        if 9.0 in mvals:
            coolant = "off"
        if 3.0 in mvals or 4.0 in mvals:
            spindle_on = True
            spindle_dir = 4 if 4.0 in mvals else 3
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
                last_g91_line = line_no
            elif g == 21.0:
                prog.saw_g21 = True
                units = "mm"
            elif g == 20.0:
                prog.saw_g20 = True
                units = "inch"
            elif g in (17.0, 18.0, 19.0):
                plane = gi
            elif 54.0 <= g <= 59.0 and g == gi:
                wcs = gi
            elif g in (0.0, 1.0, 2.0, 3.0):
                motion_mode = gi
                saw_motion_word = True
        if is_probe:
            saw_motion_word = True
        if (2.0 in mvals or 30.0 in mvals) and not absolute \
                and prog.ends_in_g91_line is None:
            prog.ends_in_g91_line = last_g91_line or line_no
        if 28.0 in gvals or 30.0 in gvals:
            # Return home: the machine moves to a home position
            # the checker does not model. Any XYZ words on the
            # line are an intermediate point (handled below as a
            # normal move); afterwards the position is unknown
            # until the next programmed move re-establishes it.
            if any(k in words for k in ("X", "Y", "Z")):
                home_pending = True
            else:
                position_unknown = True
                anchored = False
        if 6.0 in mvals:
            # Snapshot after this line's modal words are applied,
            # so the readout shows the state the new tool starts
            # in (same-line F/S/G words included).
            snapshot("tool_change", line_no)

        if not any(k in words for k in ("X", "Y", "Z")):
            continue
        if (not saw_motion_word
                and prog.first_move_without_motion_word is None):
            prog.first_move_without_motion_word = line_no

        # Anchor bookkeeping: an absolute XY move anchors the
        # head; incremental motion before that accumulates from
        # a fake seed and its absolute position is unknown.
        has_xy = "X" in words or "Y" in words
        was_anchored = anchored
        if absolute and has_xy:
            anchored = True
            if not was_anchored and prog.segments:
                # The start point is the fake seed, not a real
                # position: only the programmed arrival is judged.
                position_unknown = True
        position_known = anchored
        if not absolute and not anchored:
            if prog.unanchored_g91_line is None:
                prog.unanchored_g91_line = line_no
            position_known = False

        # Target plate-frame X/Y. Incremental deltas are frame-independent;
        # absolute G53 words arrive in machine coordinates and convert.
        # Coordinate words are normalised to mm by the line's unit
        # scale (G20 inch x25.4) before any geometry judgement.
        def target_xy(current: float, word: str):
            if word not in words:
                return current
            v = words[word][-1] * unit_scale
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
            v = words["Z"][-1] * unit_scale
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
            emit(line_no, "probe", nx, ny, nz, nzh,
                 has_xy=has_xy, position_known=position_known)
        elif 28.0 in gvals or 30.0 in gvals:
            # The G28/G30 intermediate point is traversed at rapid
            # rate whatever the modal motion mode says; recording
            # it as a feed (or arc) segment would feed plunge and
            # spindle-off judgements a cutting move that never
            # happens.
            emit(line_no, "rapid", nx, ny, nz, nzh,
                 has_xy=has_xy, position_known=position_known)
        elif motion_mode in (2, 3):
            cw = motion_mode == 2
            if "I" in words or "J" in words:
                cx = px + (words["I"][-1] * unit_scale
                           if "I" in words else 0.0)
                cy = py + (words["J"][-1] * unit_scale
                           if "J" in words else 0.0)
                r_start = math.hypot(px - cx, py - cy)
                r_end = math.hypot(nx - cx, ny - cy)
                if r_start <= 0:
                    prog.arc_facts.append(
                        {"kind": "degenerate", "line": line_no})
                    pts = [(nx, ny)]
                else:
                    prog.arc_facts.append(
                        {"kind": "ij", "line": line_no,
                         "r_start": r_start, "r_end": r_end})
                    pts = _arc_points(px, py, nx, ny, cx, cy, cw)
            elif "R" in words:
                # Radius-form arc: resolve the centre from the
                # signed radius so the bulge is swept like any
                # other arc instead of going unchecked.
                centre = _arc_centre_from_radius(
                    px, py, nx, ny, words["R"][-1] * unit_scale, cw)
                if centre is None:
                    prog.arc_facts.append(
                        {"kind": "r_impossible", "line": line_no,
                         "radius": words["R"][-1] * unit_scale})
                    pts = [(nx, ny)]
                else:
                    prog.arc_facts.append(
                        {"kind": "r", "line": line_no})
                    pts = _arc_points(px, py, nx, ny,
                                      centre[0], centre[1], cw)
            else:
                # No centre can be determined: only the chord is
                # checked and the bulge is unbounded. Recorded
                # as a fact for a WARN, not a quiet note.
                prog.arc_facts.append(
                    {"kind": "centreless", "line": line_no})
                pts = [(nx, ny)]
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
                    laser_mode=laser_mode_state,
                    start_known=not (i == 0 and position_unknown),
                    position_known=position_known, has_xy=has_xy,
                    feed_override=feed_override,
                    spindle_override=spindle_override))
                sx, sy, sz, szh = ax_, ay_, az, azh
            position_unknown = False
            px, py, pz, pzh = nx, ny, nz, nzh
        else:
            emit(line_no, "rapid" if motion_mode == 0 else "feed",
                 nx, ny, nz, nzh,
                 has_xy=has_xy, position_known=position_known)
        if home_pending:
            home_pending = False
            position_unknown = True
            anchored = False

    prog.end_spindle_on = spindle_on
    prog.end_laser_mode = laser_mode_state
    prog.end_feed_override = feed_override
    prog.end_spindle_override = spindle_override
    if not absolute and prog.ends_in_g91_line is None:
        prog.ends_in_g91_line = last_g91_line or last_line
    snapshot("end_of_file", last_line)
    if prog.segments:
        prog.segments[0].start_known = False
    return prog
