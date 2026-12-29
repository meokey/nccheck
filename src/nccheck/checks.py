"""The pre-flight checks. Each returns a CheckResult whose findings
carry severities; a check's status is its worst finding (or SKIP when
its inputs are unavailable). Geometry here is deliberately elementary
(boxes, rectangles, segment distances) so the logic stays auditable.

Severity policy for the 3D forbidden-zone checks: a blade (or the
spindle assembly) physically intersecting a registered obstacle is
the accident class and is a FAIL; declared avoidance areas that add
margin beyond the physical obstacle keep the softer rapid=WARN
treatment they had in the 2.5D version of the setter check.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .datapack import DataPack
from .i18n import t
from .library import Library
from .parser import Program, Segment
from .registry import Registry
from .supplement import NON_ROTATING_KINDS, TOOL_KINDS, OalEntry
from .validate import require_finite

EPS = 0.01  # boundary tolerance (mm): measurement/rounding noise
MAX_LISTED = 3  # individual findings listed per violation class


@dataclass
class Finding:
    severity: str  # 'FAIL' | 'WARN' | 'INFO'
    message: str
    line: int | None = None


@dataclass
class CheckResult:
    check_id: str
    title: str
    status: str = "PASS"  # PASS | WARN | FAIL | SKIP
    findings: list[Finding] = field(default_factory=list)
    # Optional machine-readable detail, carried into JSON reports.
    data: dict | None = None

    def add(self, severity: str, message: str, line: int | None = None):
        self.findings.append(Finding(severity, message, line))
        rank = {"INFO": 0, "WARN": 1, "FAIL": 2}
        if severity not in rank:
            return
        if self.status == "SKIP":
            if severity in ("WARN", "FAIL"):
                self.status = severity
        elif rank[severity] > rank.get(self.status, 0):
            self.status = severity


@dataclass
class Obstacle:
    """A declared per-job obstacle: an axis-aligned footprint in plate
    coordinates plus the height of its top above the plate top.
    Coordinates may be negative (an obstacle can overhang the
    plate edge) and a top at or below the plate is reported by
    the gantry check, but every value must be finite: a NaN
    footprint would intersect nothing and pass silently.
    Footprint interval order is validated where the user
    declares it (the CLI), since the gantry check also builds
    the blank itself as an obstacle from edge coordinates."""
    name: str
    xmin: float
    ymin: float
    xmax: float
    ymax: float
    top: float

    def __post_init__(self):
        for field_name in ("xmin", "ymin", "xmax", "ymax", "top"):
            setattr(self, field_name, require_finite(
                f"obstacle {self.name!r} {field_name}",
                getattr(self, field_name)))


@dataclass
class Options:
    stock_thickness: float | None = None
    stock_source: str = "not provided"
    skin_allowance: float | None = None
    setter_margin: float | None = None
    blank_north: float | None = None
    blank_east: float | None = None
    blank_south: float | None = None
    blank_west: float | None = None
    blank_polygon: list[list[float]] | None = None
    min_tool_y: float | None = None
    obstacles: list[Obstacle] | None = None
    gantry_margin: float | None = None
    # Per-tool overall lengths from the OAL supplement (the user's
    # declaration that the collar formula applies to those tools).
    tool_oal: dict[int, OalEntry] | None = None
    # Arc radius-consistency tolerance override (mm); None uses
    # the registry's defaults.arc_radius_tolerance_mm.
    arc_radius_tolerance: float | None = None
    # Cutting-parameter declarations (user-declared data tier):
    # material name, nominal chip load fz (mm/tooth) and flute
    # count. The file header may declare the material name; it
    # carries no chipload or flute count, so those two only ever
    # come from the user. Undeclared = the coefficient checks
    # skip loudly, never guess a material or a chipload.
    material: str | None = None
    chipload_mm: float | None = None
    flutes: int | None = None
    # Optional private data pack (user-owned constants). Flags
    # above override pack values; absent pack = previous
    # behaviour exactly.
    datapack: DataPack | None = None

    def __post_init__(self):
        """Finite/range gate for job options, whichever surface
        built them (CLI flags, project placement, library use):
        stock thickness must be > 0, allowances and margins
        >= 0, and coordinate-like values (blank edges, minimum
        tool Y, polygon points) finite -- negative coordinates
        are legitimate, NaN is not. Violations raise ValueError
        naming the option; the CLI exits 2 on them."""
        def check(name, minimum=None, exclusive=False):
            value = getattr(self, name)
            if value is not None:
                setattr(self, name, require_finite(
                    name, value, minimum=minimum,
                    exclusive=exclusive))

        check("stock_thickness", minimum=0.0, exclusive=True)
        check("skin_allowance", minimum=0.0)
        check("setter_margin", minimum=0.0)
        check("gantry_margin", minimum=0.0)
        check("arc_radius_tolerance", minimum=0.0)
        check("chipload_mm", minimum=0.0, exclusive=True)
        if self.flutes is not None and (
                not isinstance(self.flutes, int)
                or isinstance(self.flutes, bool)
                or self.flutes < 1):
            raise ValueError(
                f"flutes must be a positive integer, "
                f"got {self.flutes!r}")
        check("blank_north")
        check("blank_east")
        check("blank_south")
        check("blank_west")
        check("min_tool_y")
        if self.blank_east is not None and \
                self.blank_west is not None and \
                self.blank_west > self.blank_east:
            raise ValueError(
                f"blank_west ({self.blank_west:g}) must be <= "
                f"blank_east ({self.blank_east:g})")
        if self.blank_north is not None and \
                self.blank_south is not None and \
                self.blank_south > self.blank_north:
            raise ValueError(
                f"blank_south ({self.blank_south:g}) must be <= "
                f"blank_north ({self.blank_north:g})")
        if self.blank_polygon is not None:
            points = []
            for i, point in enumerate(self.blank_polygon):
                try:
                    x_raw, y_raw = point
                except (TypeError, ValueError):
                    raise ValueError(
                        f"blank_polygon[{i}] must be an [x, y] "
                        f"pair, got {point!r}") from None
                points.append([
                    require_finite(f"blank_polygon[{i}][0]", x_raw),
                    require_finite(f"blank_polygon[{i}][1]", y_raw)])
            if points and len(points) < 3:
                raise ValueError(
                    f"blank_polygon needs at least 3 points, got "
                    f"{len(points)}")
            self.blank_polygon = points or None


@dataclass
class ToolInfo:
    number: int
    diameter: float | None
    verified: bool
    # Recorded tip-to-collet-face distance and flute length; either may
    # be None when no source records it (a stored 0 means "unset").
    stickout: float | None = None
    flute_length: float | None = None
    # Provenance of the tier-1 stickout ("library database" / "file
    # header" / "project file"), and the tier-2 formula estimate
    # with its provenance.
    # The three stickout tiers, highest first: a recorded value
    # (tier 1), the collar formula estimate (tier 2), and the
    # flute-length lower bound used inside the spindle-box check
    # (tier 3).
    stickout_source: str | None = None
    formula_stickout: float | None = None
    formula_detail: str | None = None
    # Display identity resolved header-first, library as fallback;
    # sources are "file header" / "library database" / None.
    name: str | None = None
    tool_type: str | None = None
    diameter_source: str | None = None
    name_source: str | None = None
    type_source: str | None = None


# ---------------------------------------------------------------- tools
def _apply_formula_tier(info: ToolInfo, reg: Registry,
                        opts: Options, res: CheckResult) -> None:
    """Tier 2 of the stickout data chain: the collar formula estimate,
    stickout = overall length - collar tail.

    Applies only when no recorded (tier-1) value exists, the tool is
    declared in the OAL supplement (the user's statement that the
    tool carries a collar fitted at the installer's default), and
    the registry carries the collar-tail data. An estimate that is
    not greater than the flute length contradicts the recorded
    geometry (the flute must clear the collet), so it is rejected
    with a warning instead of being used.
    """
    if info.stickout is not None:
        return
    if reg.collar_tail is None or \
            reg.stickout_estimate_tolerance is None or \
            not opts.tool_oal:
        return
    entry = opts.tool_oal.get(info.number)
    if entry is None or entry.oal_mm is None:
        # No entry, or a kind-only entry (an attachment declared
        # without an overall length): the formula tier does not
        # apply.
        return
    est = entry.oal_mm - reg.collar_tail
    if info.flute_length is not None and est <= info.flute_length:
        res.add("WARN", t("formula.inconsistent_flute",
                          num=info.number, est=f"{est:.2f}",
                          entry=entry.describe(),
                          tail=f"{reg.collar_tail:.2f}",
                          flute=f"{info.flute_length:.2f}"))
        return
    if est <= 0:
        res.add("WARN", t("formula.not_positive",
                          num=info.number, est=f"{est:.2f}",
                          entry=entry.describe(),
                          tail=f"{reg.collar_tail:.2f}"))
        return
    info.formula_stickout = est
    info.formula_detail = t("formula.detail",
                            entry=entry.describe(),
                            tail=f"{reg.collar_tail:.2f}", name=reg.name)


def resolve_tools(prog: Program, lib: Library | None, reg: Registry,
                  opts: Options) -> tuple[dict[int, ToolInfo],
                                           CheckResult]:
    """Cross-check header tool data against the library database.

    The library is authoritative for geometry; the file header is the
    cross-check. Returns per-tool effective diameters and the findings
    for check (d). Stickout resolution follows the tier order: a
    recorded library value (the user's measured value for that tool),
    then a recorded header value, then the collar formula estimate.
    """
    tol = reg.diameter_tolerance
    res = CheckResult("tool-data", t("title.tool_data"))
    infos: dict[int, ToolInfo] = {}
    numbers = sorted(set(prog.tools) | set(prog.tools_used))
    if not numbers:
        res.status = "SKIP"
        res.add("INFO", t("tools.none"))
        return infos, res
    for num in numbers:
        header = prog.tools.get(num)
        rec = None
        if lib is not None:
            # The Studio library UUID recorded by the source (project
            # files carry it) is the preferred join key; the tool
            # number and then the name are the fallbacks.
            if header is not None and header.tool_id:
                rec = lib.tool_by_uuid(header.tool_id)
            if rec is None:
                rec = lib.tool_by_number(num)
            if rec is None and header is not None and header.name:
                rec = lib.tool_by_name(header.name)
        def _identity(info, rec):
            # Header states identity; the library fills gaps so a
            # bare T-number still resolves diameter/name/type.
            if header is not None and header.name:
                info.name, info.name_source = header.name, "file header"
            elif rec is not None and rec.name:
                info.name = rec.name
                info.name_source = "library database"
            if header is not None and header.tool_type:
                info.tool_type = header.tool_type
                info.type_source = "file header"
            if info.diameter is not None:
                info.diameter_source = (
                    "library database" if rec is not None
                    and rec.cutting_diameter is not None
                    and info.diameter == rec.cutting_diameter
                    else "file header")
            return info
        h_stick = header.stickout if header else None
        h_stick_src = (header.stickout_source or "file header") \
            if h_stick else None
        h_flute = header.flute_length if header and \
            header.flute_length else None
        if lib is None:
            res.add("WARN", t("tools.no_db", num=num))
            info = ToolInfo(num, header.diameter if header else None,
                            False, h_stick, h_flute, h_stick_src)
            _apply_formula_tier(info, reg, opts, res)
            infos[num] = _identity(info, None)
            continue
        if rec is None:
            res.add("WARN", t("tools.not_found", num=num))
            info = ToolInfo(num, header.diameter if header else None,
                            False, h_stick, h_flute, h_stick_src)
            _apply_formula_tier(info, reg, opts, res)
            infos[num] = _identity(info, None)
            continue
        verified = True
        if header is not None and header.name and rec.name != header.name:
            res.add("FAIL", t("tools.name_mismatch", num=num,
                              header=header.name, lib=rec.name))
            verified = False
        if (header is not None and header.diameter is not None
                and rec.cutting_diameter is not None
                and abs(header.diameter - rec.cutting_diameter) > tol):
            res.add("FAIL", t("tools.dia_mismatch", num=num,
                              header=header.diameter,
                              lib=rec.cutting_diameter, name=rec.name))
            verified = False
        if rec.stickout is not None:
            stick, stick_src = rec.stickout, "library database"
        elif h_stick is not None:
            stick, stick_src = h_stick, h_stick_src
        else:
            stick, stick_src = None, None
        # Library diameter wins; header diameter fills a library
        # gap instead of reading unknown.
        dia = rec.cutting_diameter
        if dia is None and header is not None:
            dia = header.diameter
        info = ToolInfo(num, dia, verified,
                        stick, rec.flute_length or h_flute, stick_src)
        _apply_formula_tier(info, reg, opts, res)
        infos[num] = _identity(info, rec)
    if res.status == "PASS" and not res.findings:
        res.add("INFO", t("tools.all_verified"))
    return infos, res


# -------------------------------------------------------------- geometry
def _point_seg_dist(px, py, ax, ay, bx, by) -> float:
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _segs_cross(ax, ay, bx, by, cx, cy, dx, dy) -> bool:
    def orient(ox, oy, px, py, qx, qy):
        v = (px - ox) * (qy - oy) - (py - oy) * (qx - ox)
        return 0 if v == 0 else (1 if v > 0 else -1)
    return (orient(ax, ay, bx, by, cx, cy) * orient(ax, ay, bx, by, dx, dy) < 0
            and orient(cx, cy, dx, dy, ax, ay)
            * orient(cx, cy, dx, dy, bx, by) < 0)


def _seg_seg_dist(ax, ay, bx, by, cx, cy, dx, dy) -> float:
    if _segs_cross(ax, ay, bx, by, cx, cy, dx, dy):
        return 0.0
    return min(
        _point_seg_dist(ax, ay, cx, cy, dx, dy),
        _point_seg_dist(bx, by, cx, cy, dx, dy),
        _point_seg_dist(cx, cy, ax, ay, bx, by),
        _point_seg_dist(dx, dy, ax, ay, bx, by))


def _seg_rect_dist_xy(ax, ay, bx, by, rect) -> float:
    xmin, ymin, xmax, ymax = rect
    if (xmin <= ax <= xmax and ymin <= ay <= ymax) or \
       (xmin <= bx <= xmax and ymin <= by <= ymax):
        return 0.0
    edges = [(xmin, ymin, xmax, ymin), (xmax, ymin, xmax, ymax),
             (xmax, ymax, xmin, ymax), (xmin, ymax, xmin, ymin)]
    return min(_seg_seg_dist(ax, ay, bx, by, *e) for e in edges)


def _seg_rect_dist(s: Segment, rect) -> float:
    return _seg_rect_dist_xy(s.x0, s.y0, s.x1, s.y1, rect)


def _endpoint_heights(s: Segment, stock_thickness):
    """(h_start, h_end) tool-tip heights above the plate top, or None
    when neither endpoint height is known. A single known endpoint
    height stands in for both (see Segment.plate_height_range)."""
    h0 = s._endpoint_height(s.z0, s.zh0, stock_thickness)
    h1 = s._endpoint_height(s.z1, s.zh1, stock_thickness)
    if h0 is None and h1 is None:
        return None
    if h0 is None:
        h0 = h1
    if h1 is None:
        h1 = h0
    return h0, h1


def _low_portion(s: Segment, stock_thickness, limit: float):
    """The XY portion of a segment over which the tool tip is below
    `limit` (height above the plate top), as (ax, ay, bx, by); None
    when the tip never gets that low or its height is unknown. Tool
    height varies linearly along a move, so the low portion is a
    sub-segment. For the first move of a file the start point is a
    parser artefact: only the (known) end point is evaluated."""
    if not s.position_known:
        return None
    eh = _endpoint_heights(s, stock_thickness)
    if eh is None:
        return None
    h0, h1 = eh
    if not s.start_known:
        return (s.x1, s.y1, s.x1, s.y1) if h1 < limit else None
    if h0 >= limit and h1 >= limit:
        return None
    if h0 < limit and h1 < limit:
        return (s.x0, s.y0, s.x1, s.y1)
    t = (limit - h0) / (h1 - h0)
    mx = s.x0 + t * (s.x1 - s.x0)
    my = s.y0 + t * (s.y1 - s.y0)
    if h0 < limit:
        return (s.x0, s.y0, mx, my)
    return (mx, my, s.x1, s.y1)


def _summarise(res: CheckResult, severity: str, items: list[Finding],
               label: str):
    for f in items[:MAX_LISTED]:
        res.add(severity, f.message, f.line)
    if len(items) > MAX_LISTED:
        res.add(severity, t("summary.more",
                            extra=len(items) - MAX_LISTED, label=label,
                            total=len(items)))


# ---------------------------------------------------------------- checks
def check_travel_box(prog: Program, reg: Registry,
                     tools: dict[int, ToolInfo],
                     max_tool_diameter: float | None = None
                     ) -> CheckResult:
    res = CheckResult("travel-box", t("title.travel_box"))
    if not prog.segments:
        res.status = "SKIP"
        res.add("INFO", t("travel.no_motion"))
        return res
    xmin, xmax = reg.box_x
    ymin, ymax = reg.box_y
    sev = "FAIL" if prog.frame_verified else "WARN"
    outside: list[Finding] = []
    overhang: list[Finding] = []
    unknown_segs: list[tuple[int, float]] = []  # (line, clearance)
    judged = 0
    for s in prog.segments:
        if not s.position_known:
            # Unanchored incremental motion: coordinates are a
            # fake-seed artefact, never judged against the box.
            continue
        judged += 1
        points = [(s.x1, s.y1)]
        if s.start_known:
            points.insert(0, (s.x0, s.y0))
        for (x, y) in points:
            if x < xmin - EPS or x > xmax + EPS or \
               y < ymin - EPS or y > ymax + EPS:
                outside.append(Finding(
                    sev, t("travel.outside", x=f"{x:.2f}", y=f"{y:.2f}",
                           xmin=xmin, xmax=xmax, ymin=ymin, ymax=ymax),
                    s.line))
                break
        if prog.frame_verified and s.kind in ("feed", "rapid"):
            info = tools.get(s.tool) if s.tool is not None else None
            r = (info.diameter / 2.0) if info and info.diameter else 0.0
            if r <= 0:
                # Unknown diameter: never a silent radius-zero
                # pass. Record clearance to the nearest box edge;
                # a stated library bound may still prove the disc
                # cannot reach an edge (below).
                clear = min(min(x - xmin, xmax - x, y - ymin,
                                ymax - y) for (x, y) in points)
                unknown_segs.append((s.line, clear))
            if r > 0:
                for (x, y) in points:
                    if (xmin <= x <= xmax and ymin <= y <= ymax) and (
                            x - r < xmin - EPS or x + r > xmax + EPS
                            or y - r < ymin - EPS or y + r > ymax + EPS):
                        overhang.append(Finding(
                            "WARN", t("travel.disc_overhang",
                                      r=f"{r:.2f}"), s.line))
                        break
    if judged == 0:
        res.status = "SKIP"
        res.add("INFO", t("travel.no_known_position"))
        return res
    if not prog.frame_verified:
        res.add("WARN", t("travel.unverified_frame"))
    if unknown_segs:
        lines = ", ".join(str(n) for n, _ in unknown_segs[:5])
        min_clear = min(c for _, c in unknown_segs)
        if (max_tool_diameter is not None
                and min_clear > max_tool_diameter / 2.0):
            # Bounded unknown: even the largest tool in the
            # library cannot reach an edge from here. The bound
            # and its source are stated, not assumed.
            res.add("INFO", t(
                "travel.unknown_radius_bounded",
                count=len(unknown_segs), lines=lines,
                clear=f"{min_clear:.1f}",
                bound=f"{max_tool_diameter:.2f}"),
                unknown_segs[0][0])
        else:
            res.add("WARN", t("travel.unknown_radius",
                              count=len(unknown_segs), lines=lines),
                    unknown_segs[0][0])
    _summarise(res, sev, outside, t("label.out_of_box"))
    _summarise(res, "WARN", overhang, t("label.disc_overhang"))
    return res


def check_setter_zone(prog: Program, reg: Registry,
                      tools: dict[int, ToolInfo],
                      opts: Options) -> CheckResult:
    """3D blade forbidden zone around the tool setter.

    The blade's swept volume is the tool disc swept along each move,
    over the move's own height range: only the portion of a move that
    is actually below the setter top (plus margin) can intersect.
    Two nested volumes are tested on that low portion:

    - the setter column itself (a cylinder; the stepped column —
      root diameter larger than the top disc — is modelled by its
      bounding radius over the full height, which is conservative).
      Intersection is a physical collision: FAIL for feed and rapid
      moves alike.
    - the declared avoidance square around it (which already carries
      design margin): feed moves entering it are FAIL, rapid moves
      WARN, as in the 2.5D version of this check.
    """
    res = CheckResult("setter-zone", t("title.setter_zone"))
    margin = reg.setter_margin if opts.setter_margin is None \
        else opts.setter_margin
    limit = reg.setter_top_height + margin
    column: list[Finding] = []
    feed_hits: list[Finding] = []
    rapid_hits: list[Finding] = []
    any_height = False
    unknown_lines: list[int] = []
    for s in prog.segments:
        if s.kind not in ("feed", "rapid"):
            continue
        eh = _endpoint_heights(s, opts.stock_thickness)
        if eh is None:
            continue
        any_height = True
        portion = _low_portion(s, opts.stock_thickness, limit)
        if portion is None:
            continue
        ax, ay, bx, by = portion
        info = tools.get(s.tool) if s.tool is not None else None
        r = (info.diameter / 2.0) if info and info.diameter else 0.0
        if r <= 0:
            unknown_lines.append(s.line)
        lo, hi = min(eh), max(eh)
        span = t("setter.span", lo=f"{lo:.2f}", hi=f"{hi:.2f}")
        if reg.setter_centre is not None and \
                reg.setter_column_radius is not None:
            cx, cy = reg.setter_centre
            if _point_seg_dist(cx, cy, ax, ay, bx, by) \
                    < r + reg.setter_column_radius - EPS:
                column.append(Finding(
                    "FAIL",
                    t("setter.column_hit",
                      kind=t("word.cutting" if s.kind == 'feed'
                             else "word.rapid"),
                      cx=f"{cx:.2f}", cy=f"{cy:.2f}",
                      radius=f"{reg.setter_column_radius:.2f}",
                      span=span),
                    s.line))
                continue
        if _seg_rect_dist_xy(ax, ay, bx, by, reg.setter_zone) \
                < r + margin - EPS:
            msg = t("setter.zone_hit",
                    kind=t("word.cutting" if s.kind == 'feed'
                           else "word.rapid"),
                    span=span, top=reg.setter_top_height, margin=margin)
            (feed_hits if s.kind == "feed" else rapid_hits).append(
                Finding("FAIL" if s.kind == "feed" else "WARN", msg, s.line))
    if not any_height:
        res.status = "SKIP"
        res.add("INFO", t("setter.no_height"))
        return res
    if unknown_lines:
        res.add("WARN", t("setter.unknown_radius",
                          count=len(unknown_lines),
                          lines=", ".join(
                              str(n) for n in unknown_lines[:5])),
                unknown_lines[0])
    _summarise(res, "FAIL", column, t("label.setter_column"))
    _summarise(res, "FAIL", feed_hits, t("label.zone_intrusions"))
    _summarise(res, "WARN", rapid_hits, t("label.rapid_zone"))
    return res


def check_z_floor(prog: Program, reg: Registry,
                  opts: Options) -> CheckResult:
    res = CheckResult("z-floor", t("title.z_floor"))
    if opts.stock_thickness is None:
        res.status = "SKIP"
        res.add("INFO", t("zfloor.no_stock"))
        return res
    deepest = prog.deepest_feed_z()
    if deepest is None:
        res.status = "SKIP"
        res.add("INFO", t("zfloor.no_cut"))
        return res
    skin = reg.skin_allowance if opts.skin_allowance is None \
        else opts.skin_allowance
    zmin, line = deepest
    remaining = opts.stock_thickness + zmin
    if remaining < -skin - EPS:
        res.add("FAIL", t("zfloor.fail", z=f"{zmin:.2f}",
                          depth=f"{-remaining:.2f}", skin=skin), line)
    elif remaining < skin - EPS:
        res.add("WARN", t("zfloor.warn", z=f"{zmin:.2f}",
                          remaining=f"{remaining:.2f}", skin=skin), line)
    else:
        res.add("INFO", t("zfloor.info", z=f"{zmin:.2f}",
                          remaining=f"{remaining:.2f}"), line)
    return res


def _motion_feed_max(prog: Program) -> tuple[float, int] | None:
    """Highest effective (modal) feed on an actual feed/probe move.

    F words on non-motion lines (tool-change macros and the like)
    set the modal value but move nothing; judging them against the
    caps would report macro semantics this checker does not model.
    Only segments count. Synthesised project programs carry the
    operation feed on every segment, so they judge the same way.
    """
    best = None
    for s in prog.segments:
        # Laser-mode travel is not router-head motion; the feed
        # caps do not apply to it.
        if s.laser_mode:
            continue
        if s.kind in ("feed", "probe") and s.feed is not None:
            if best is None or s.feed > best[0]:
                best = (s.feed, s.line)
    return best


def _check_speed_caps(prog: Program, reg: Registry,
                      res: CheckResult) -> None:
    """Spindle/feed caps by data tier. Severity follows the tier:
    over a vendor-published cap is a WARN (execution may still
    follow the file); over the firmware clamp point is a strong
    WARN (execution provably diverges — the firmware silently
    clamps); over a lower unit-declared cap is a WARN citing that
    cap. Nothing here FAILs: these are specification divergences,
    not collisions."""
    if prog.max_spindle:
        rpm, line = prog.max_spindle
        pub = reg.spindle_rpm_published
        if reg.spindle_rpm_max is None and pub is None:
            # No confirmed cap declared: say so out loud instead
            # of silently passing the programmed speed.
            res.add("INFO", t("modal.spindle_cap_unknown",
                              rpm=f"{rpm:.0f}"), line)
        elif pub is not None and rpm > pub + EPS:
            res.add("WARN", t("modal.spindle_published",
                              rpm=f"{rpm:.0f}", cap=f"{pub:.0f}"), line)
        elif reg.spindle_rpm_max is not None and \
                rpm > reg.spindle_rpm_max + EPS:
            key = "modal.spindle_cap" if pub is not None \
                else "modal.spindle"
            res.add("WARN", t(key, rpm=f"{rpm:.0f}",
                              cap=f"{reg.spindle_rpm_max:.0f}"), line)
    motion = _motion_feed_max(prog)
    if motion:
        feed, line = motion
        clamp = reg.feed_firmware_clamp
        pub = reg.feed_max_published
        if reg.feed_max is None and pub is None and clamp is None:
            res.add("INFO", t("modal.feed_cap_unknown",
                              feed=f"{feed:.0f}"), line)
        elif clamp is not None and feed > clamp + EPS:
            res.add("WARN", t("modal.feed_clamp",
                              feed=f"{feed:.0f}",
                              clamp=f"{clamp:.0f}"), line)
        elif pub is not None and feed > pub + EPS:
            res.add("WARN", t("modal.feed_published",
                              feed=f"{feed:.0f}", cap=f"{pub:.0f}"),
                    line)
        elif reg.feed_max is not None and feed > reg.feed_max + EPS:
            key = "modal.feed_cap" if pub is not None else "modal.feed"
            res.add("WARN", t(key, feed=f"{feed:.0f}",
                              cap=f"{reg.feed_max:.0f}"), line)
    # Per-axis component speeds, only when the plugin declares
    # per-axis limits. No declaration = not checked, said out loud
    # (unless the file has no router motion at all, e.g. a pure
    # laser file, where the skip would be noise).
    if not reg.axis_feed_max:
        if any(s.kind in ("feed", "probe") and not s.laser_mode
               for s in prog.segments):
            res.add("INFO", t("modal.axis_skip"))
        return
    worst: dict[str, tuple[float, int]] = {}
    for s in prog.segments:
        if s.laser_mode:
            continue
        if s.kind not in ("feed", "probe") or s.feed is None:
            continue
        dz = (s.z1 - s.z0) if (s.z0 is not None
                               and s.z1 is not None) else 0.0
        length = math.sqrt((s.x1 - s.x0) ** 2 + (s.y1 - s.y0) ** 2
                           + dz ** 2)
        if length <= 0:
            continue
        for axis, delta in (("x", s.x1 - s.x0), ("y", s.y1 - s.y0),
                            ("z", dz)):
            limit = reg.axis_feed_max.get(axis)
            if limit is None:
                continue
            comp = s.feed * abs(delta) / length
            if comp > limit + EPS and (
                    axis not in worst or comp > worst[axis][0]):
                worst[axis] = (comp, s.line)
    for axis in sorted(worst):
        comp, line = worst[axis]
        res.add("WARN", t("modal.axis_feed", axis=axis.upper(),
                          comp=f"{comp:.0f}",
                          cap=f"{reg.axis_feed_max[axis]:.0f}"), line)


def _material_scan(prog: Program) -> tuple[list[Segment],
                                            list[Segment]]:
    """One floor-map pass returning (material plunges, feed
    segments cutting new material).

    New material means ending below the stock top (program
    Z < 0) and below the deepest floor previously reached at
    that XY. Approach and re-entry moves (ending at/above the
    stock top, or at a floor a previous pass already cut) cut
    nothing new. A material plunge is the Z-only downward
    special case (with a minimum Z travel, so micro Z steps
    inside 3D contouring paths are not plunges). Laser-mode
    segments neither cut nor update the floor map.
    """
    floor_at: dict[tuple[float, float], float] = {}
    plunges: list[Segment] = []
    new_material: list[Segment] = []
    for s in prog.segments:
        if s.laser_mode or s.kind != "feed" or s.z1 is None:
            continue
        key0 = (round(s.x0, 3), round(s.y0, 3))
        key1 = (round(s.x1, 3), round(s.y1, 3))
        if s.z1 < -EPS:
            prior = max(floor_at.get(key0, 0.0),
                        floor_at.get(key1, 0.0))
            if s.z1 < prior - EPS:
                new_material.append(s)
                if (s.z0 is not None and s.feed is not None
                        and abs(s.x1 - s.x0) < 1e-9
                        and abs(s.y1 - s.y0) < 1e-9
                        and s.z1 < s.z0 - 0.5):
                    plunges.append(s)
        if s.z1 < 0.0:
            for key in (key0, key1):
                if s.z1 < floor_at.get(key, 0.0):
                    floor_at[key] = s.z1
    return plunges, new_material


def _check_plunge_scan(prog: Program, reg: Registry,
                       res: CheckResult,
                       plunges: list[Segment]) -> None:
    """Modal-F contamination on material plunges (relative check,
    runs regardless of machine data).

    CAM output is known to stuff a generic fast F into Z moves.
    Most such moves are approaches or re-entries that end at or
    above the stock top, or exactly at the floor a previous pass
    already cut — fast, but cutting nothing. The hazardous case is
    a Z-only downward feed move that cuts *new* material (ends
    below the stock top and below the deepest floor previously
    reached at that XY) at a feed far above the tool's own plunge
    preset. The preset is read from the file itself: the lowest
    material-plunge feed that tool uses anywhere in the program.
    A plunge is reported when its feed exceeds that preset by the
    configured ratio (and a small absolute margin, so tiny presets
    do not make noise), or exceeds an absolute ceiling when one is
    configured. Retracts and XY moves are never reported.
    """
    if not plunges:
        return
    by_tool: dict[int | None, list[Segment]] = {}
    for s in plunges:
        by_tool.setdefault(s.tool, []).append(s)
    for tool in sorted(by_tool, key=lambda v: (v is None, v)):
        segs = by_tool[tool]
        preset = min(s.feed for s in segs)
        bad = [s for s in segs
               if (s.feed > preset * reg.plunge_feed_ratio
                   and s.feed > preset + 50.0)
               or (reg.plunge_feed_warn is not None
                   and s.feed > reg.plunge_feed_warn + EPS)]
        if bad:
            worst = max(bad, key=lambda s: s.feed)
            res.add("WARN", t("modal.plunge_contamination",
                              tool=tool if tool is not None else "?",
                              feed=f"{worst.feed:.0f}",
                              preset=f"{preset:.0f}",
                              count=len(bad)), worst.line)
        elif len({s.feed for s in segs}) == 1 and \
                reg.plunge_feed_warn is None:
            # Uniform plunge feed: no in-file reference exists to
            # judge contamination against. Say so; do not guess.
            res.add("INFO", t("modal.plunge_no_reference",
                              tool=tool if tool is not None else "?",
                              feed=f"{preset:.0f}"), segs[0].line)


def _check_probe_scan(prog: Program, reg: Registry,
                      res: CheckResult) -> None:
    """Raw probing moves at abnormally high feed.

    The built-in probing routines approach at fixed internal
    rates (slow, then fast), but a raw G38.2 written into a
    program is not clamped to those rates: the controller runs
    whatever F the line carries, and the deceleration overshoot
    after trigger is borne by the stylus -- worst in XY (side)
    probing, where the load is lateral. So: any probe move
    above the fast rate earns a strong WARN naming the missing
    clamp, and an XY probe above the slow rate warns at the
    lower ceiling. Z-only probing between the rates stays
    unflagged. Rates are config policy (defaults); undeclared
    rates fall back to 90/300 and the message says so."""
    probes = [s for s in prog.segments
              if s.kind == "probe" and not s.laser_mode
              and s.feed is not None]
    source = "" if reg.probe_rates_declared \
        else t("modal.probe_rates_fallback")
    fast = [s for s in probes
            if s.feed > reg.probe_feed_warn + EPS]
    if fast:
        worst = max(fast, key=lambda s: s.feed)
        res.add("WARN", t("modal.probe_feed",
                          feed=f"{worst.feed:.0f}",
                          cap=f"{reg.probe_feed_warn:.0f}",
                          count=len(fast), source=source),
                worst.line)

    def _is_xy(s) -> bool:
        if not s.has_xy:
            return False
        if not s.start_known or not s.position_known:
            return True
        return abs(s.x1 - s.x0) > EPS or abs(s.y1 - s.y0) > EPS

    side = [s for s in probes if _is_xy(s)
            and reg.probe_feed_slow_warn + EPS < s.feed
            <= reg.probe_feed_warn + EPS]
    if side:
        worst = max(side, key=lambda s: s.feed)
        res.add("WARN", t("modal.probe_feed_xy",
                          feed=f"{worst.feed:.0f}",
                          cap=f"{reg.probe_feed_slow_warn:.0f}",
                          count=len(side), source=source),
                worst.line)


# Ramp feed derating by ramp angle (degrees -> fraction of the
# normal cutting feed). Third-party reference coefficients
# (plunge/ramp guidance literature), used as a WARN band only --
# never vendor data, never a FAIL. Surface speed guidance that
# rides with them: straight plunge at 50-70% of slotting surface
# speed, ramp over 5 degrees at half surface speed.
_RAMP_DERATE = ((2.5, 1.00), (5.0, 0.75), (15.0, 0.50),
                (30.0, 0.25), (45.0, 0.05))


def _ramp_factor(angle_deg: float) -> float:
    for limit, factor in _RAMP_DERATE:
        if angle_deg <= limit:
            return factor
    return 0.05


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def _infer_stepover(prog: Program, tool: int | None,
                    diameter: float) -> float | None:
    """Radial engagement proxy: the stepover between parallel
    raster passes, inferred from the toolpath itself.

    Long straight XY cutting segments at one Z are grouped by
    direction; the median gap between neighbouring pass offsets
    in the largest group is the stepover. Anything that is not a
    recognisable raster (contours, adaptive clearing, 3D paths)
    returns None -- unknown engagement is stated, not guessed.
    shortcut: raster-only inference, upgrade if a general
    engagement model is ever modelled.
    """
    groups: dict[tuple, list[tuple[float, float, float]]] = {}
    for s in prog.segments:
        if s.laser_mode or s.kind != "feed" or s.tool != tool:
            continue
        if s.z0 is None or s.z1 is None or s.z1 >= -EPS:
            continue
        if abs(s.z1 - s.z0) > EPS:
            continue
        dx, dy = s.x1 - s.x0, s.y1 - s.y0
        length = math.hypot(dx, dy)
        if length < max(10.0, 2.0 * diameter):
            continue
        angle = math.atan2(dy, dx) % math.pi
        bucket = round(angle / math.radians(5.0))
        key = (round(s.z1, 2), bucket)
        # Offset of the pass line along the group normal, and its
        # projection interval along the direction, so only passes
        # that actually run beside each other count as neighbours.
        ux, uy = math.cos(angle), math.sin(angle)
        mx, my = (s.x0 + s.x1) / 2.0, (s.y0 + s.y1) / 2.0
        offset = -uy * mx + ux * my
        p0 = ux * s.x0 + uy * s.y0
        p1 = ux * s.x1 + uy * s.y1
        groups.setdefault(key, []).append(
            (offset, min(p0, p1), max(p0, p1)))
    best: float | None = None
    best_count = 0
    for passes in groups.values():
        if len(passes) < 3:
            continue
        passes.sort()
        gaps = []
        for (o0, a0, b0), (o1, a1, b1) in zip(passes, passes[1:]):
            gap = o1 - o0
            if gap <= 0.05:
                continue
            if min(b0, b1) - max(a0, a1) <= 0:
                continue  # no overlap: not neighbouring passes
            gaps.append(gap)
        if len(gaps) < 2:
            continue
        stepover = _median(gaps)
        # A raster has near-uniform gaps; a wide spread means the
        # grouping caught unrelated contours, not passes.
        if stepover is None or max(gaps) > 2.0 * stepover:
            continue
        if len(passes) > best_count:
            best, best_count = stepover, len(passes)
    return best


def _tool_diameter(prog: Program, tool: int | None):
    header = prog.tools.get(tool) if tool is not None else None
    return header.diameter if header else None


def _xy_cutting(prog: Program, tool: int | None) -> list[Segment]:
    """Flat XY cutting segments for one tool (below stock top)."""
    return [s for s in prog.segments
            if not s.laser_mode and s.kind == "feed"
            and s.tool == tool and s.feed is not None
            and s.z0 is not None and s.z1 is not None
            and s.z1 < -EPS and abs(s.z1 - s.z0) <= EPS
            and math.hypot(s.x1 - s.x0, s.y1 - s.y0) >= 5.0]


def _depth_per_pass(segs: list[Segment]) -> float | None:
    """Axial depth of one pass: the median step between distinct
    cutting Z levels, or the full depth when there is one level.
    A layered job judged at full depth would overstate section
    and power by the layer count."""
    levels = sorted({round(s.z1, 3) for s in segs if s.z1 < -EPS})
    if not levels:
        return None
    if len(levels) == 1:
        return abs(levels[0])
    steps = [b - a for a, b in zip(levels, levels[1:]) if b > a]
    return _median(steps) if steps else abs(levels[0])


def check_cutting_params(prog: Program, reg: Registry,
                         opts: Options | None) -> CheckResult:
    """Cutting-parameter coefficient checks (WARN/INFO only).

    Plunge/ramp feed derating and chip thinning, judged against
    user-declared chipload/flutes/material (the file header may
    declare the material name; it carries no chipload). With a
    private data pack, the declared material also resolves to
    pack constants: chipload lookup by material and diameter
    (a --chipload flag still wins), an fz sanity band, a
    section-budget/stickout judgement, and a conditional power
    estimate. Pack values are the user's own reference band --
    findings name the source tier and are WARN at most, never
    vendor data, never FAIL. Undeclared inputs skip loudly
    (INFO); this check never invents a material, a chipload,
    or an engagement.
    """
    res = CheckResult("cutting-params", t("title.cutting"))
    opts = opts or Options()
    material = opts.material or prog.material_name
    pack = opts.datapack
    pack_mat = pack.material_for(material) if pack else None
    data: dict = {"material": material,
                  "chipload_mm": opts.chipload_mm,
                  "flutes": opts.flutes}
    if pack is not None:
        data["datapack"] = {
            "material_key": pack_mat.key if pack_mat else None,
            "source_tier": pack_mat.source_tier if pack_mat
            else None}
    res.data = data
    if not prog.has_modal_stream:
        res.add("INFO", t("cutting.skip_project"))
        return res
    if pack is not None and material and pack_mat is None:
        res.add("INFO", t("cutting.pack_no_material",
                          material=material))
    elif pack_mat is not None:
        res.add("INFO", t("cutting.pack_used",
                          material=pack_mat.key,
                          tier=pack_mat.source_tier))

    def chipload_ref(tool: int | None):
        """(reference fz mm/tooth, from_pack) for one tool:
        the --chipload flag wins; else the pack lookup by
        material and diameter; else (None, False)."""
        if opts.chipload_mm is not None:
            return opts.chipload_mm, False
        if pack is not None and pack_mat is not None:
            ref = pack.chipload_ref(
                pack_mat, _tool_diameter(prog, tool))
            if ref is not None:
                return ref, True
        return None, False

    plunges, new_material = _material_scan(prog)

    # --- straight plunge coefficient ---------------------------
    # Reference plunge feed = chipload x rpm (normal feed divided
    # by flute count); surface speed guidance 50-70% of slotting.
    if plunges:
        worst: dict[int | None, tuple[float, Segment, float,
                                      bool]] = {}
        any_reference = False
        for s in plunges:
            ref_fz, from_pack = chipload_ref(s.tool)
            if ref_fz is None or not s.spindle_rpm:
                continue
            any_reference = True
            reference = ref_fz * s.spindle_rpm
            ratio = s.feed / reference if reference > 0 else 0.0
            if ratio > 1.5 and (s.tool not in worst
                                or ratio > worst[s.tool][0]):
                worst[s.tool] = (ratio, s, reference, from_pack)
        if not any_reference:
            res.add("INFO", t("cutting.plunge_skip",
                              count=len(plunges)))
        for tool in sorted(worst, key=lambda v: (v is None, v)):
            ratio, s, reference, from_pack = worst[tool]
            key = "cutting.plunge_coeff_pack" if from_pack \
                else "cutting.plunge_coeff"
            res.add("WARN", t(
                key, tool=tool if tool is not None else "?",
                feed=f"{s.feed:.0f}",
                reference=f"{reference:.0f}",
                ratio=f"{ratio:.1f}",
                material=pack_mat.key if pack_mat else material,
                tier=pack_mat.source_tier if pack_mat else ""),
                s.line)

    # --- ramp derating ------------------------------------------
    # Normal-feed reference: chipload x flutes x rpm when both
    # are known (flag or pack chipload, declared flutes), else
    # the tool's own median XY cutting feed (relative, in-file).
    # One reference per tool, never both -- no double derating.
    # Ramp bands come from the pack when it declares them.
    ramp_bands = pack.ramp_bands if pack and pack.ramp_bands \
        else _RAMP_DERATE

    def ramp_factor(angle_deg: float) -> float:
        for limit, factor in ramp_bands:
            if angle_deg <= limit:
                return factor
        return ramp_bands[-1][1]

    ramps = []
    for s in new_material:
        if s.z0 is None or s.feed is None:
            continue
        xy = math.hypot(s.x1 - s.x0, s.y1 - s.y0)
        dz = s.z0 - s.z1
        if xy < 1.0 or dz < 0.5:
            continue
        angle = math.degrees(math.atan2(dz, xy))
        if angle >= 1.0:
            ramps.append((angle, s))
    if ramps:
        worst_ramp: dict[int | None, tuple[float, float, Segment,
                                           float]] = {}
        no_reference = False
        for angle, s in ramps:
            ref_fz, _ = chipload_ref(s.tool)
            if ref_fz is not None and opts.flutes \
                    and s.spindle_rpm:
                reference = ref_fz * opts.flutes * s.spindle_rpm
            else:
                reference = _median(
                    [x.feed for x in _xy_cutting(prog, s.tool)])
            if not reference:
                no_reference = True
                continue
            allowed = ramp_factor(angle) * reference
            ratio = s.feed / allowed if allowed > 0 else 0.0
            if ratio > 1.25 and (s.tool not in worst_ramp
                                 or ratio > worst_ramp[s.tool][0]):
                worst_ramp[s.tool] = (ratio, angle, s, allowed)
        for tool in sorted(worst_ramp, key=lambda v: (v is None, v)):
            ratio, angle, s, allowed = worst_ramp[tool]
            res.add("WARN", t(
                "cutting.ramp_warn",
                tool=tool if tool is not None else "?",
                angle=f"{angle:.0f}", feed=f"{s.feed:.0f}",
                allowed=f"{allowed:.0f}",
                factor=f"{ramp_factor(angle) * 100:.0f}"), s.line)
        if no_reference and not worst_ramp:
            res.add("INFO", t("cutting.ramp_skip",
                              count=len(ramps)))

    # --- per-tool XY judgements ----------------------------------
    # Chip thinning (geometric), plus the pack-driven fz sanity
    # band, section budget / stickout, and power estimate. The
    # inferred stepover is shared: engagement unknown means the
    # engagement-dependent judgements state their skip.
    chip_rows = []
    power_rows = []
    any_xy_cutting = False
    for tool in sorted({s.tool for s in prog.segments
                        if s.tool is not None}):
        segs = _xy_cutting(prog, tool)
        if not segs:
            continue
        any_xy_cutting = True
        diameter = _tool_diameter(prog, tool)
        if not diameter:
            res.add("INFO", t("cutting.chip_no_diameter", tool=tool))
            continue
        ae = _infer_stepover(prog, tool, diameter)
        median_feed = _median([s.feed for s in segs])
        median_rpm = _median([s.spindle_rpm for s in segs
                              if s.spindle_rpm])
        ap = _depth_per_pass(segs)

        # fz sanity band (pack reference vs programmed fz)
        ref_fz, from_pack = chipload_ref(tool)
        if pack_mat is not None and ref_fz is not None:
            if opts.flutes and median_feed and median_rpm:
                fz_actual = median_feed / (median_rpm * opts.flutes)
                ratio = fz_actual / ref_fz
                data.setdefault("fz_band", []).append({
                    "tool": tool,
                    "fz_actual_mm": round(fz_actual, 4),
                    "fz_reference_mm": round(ref_fz, 4),
                    "ratio": round(ratio, 2)})
                # Low side only warns when the reference feed
                # is reachable: on a feed-capped desktop machine
                # soft-material reference fz often implies a feed
                # the machine cannot run, and warning about an
                # unreachable band is noise, not risk.
                ref_feed = ref_fz * opts.flutes * median_rpm
                capped = ratio < 0.5 and reg.feed_max \
                    and ref_feed > reg.feed_max
                if capped:
                    res.add("INFO", t(
                        "cutting.fz_band_capped", tool=tool,
                        fz=f"{fz_actual * 1000:.0f}",
                        reference=f"{ref_fz * 1000:.0f}",
                        ref_feed=f"{ref_feed:.0f}",
                        cap=f"{reg.feed_max:.0f}",
                        material=pack_mat.key))
                elif ratio > 2.0 or ratio < 0.5:
                    res.add("WARN", t(
                        "cutting.fz_band", tool=tool,
                        fz=f"{fz_actual * 1000:.0f}",
                        reference=f"{ref_fz * 1000:.0f}",
                        ratio=f"{ratio:.1f}",
                        material=pack_mat.key,
                        tier=pack_mat.source_tier))
            elif not opts.flutes:
                res.add("INFO", t("cutting.fz_skip_flutes",
                                  tool=tool))

        # stickout flexure (pack threshold; header stickout only,
        # 0 means unset)
        header = prog.tools.get(tool)
        stickout = header.stickout if header else None
        if pack is not None and pack.stickout_warn_ratio \
                and stickout and stickout > 0:
            ratio = stickout / diameter
            if ratio > pack.stickout_warn_ratio:
                res.add("WARN", t(
                    "cutting.stickout_warn", tool=tool,
                    stickout=f"{stickout:.0f}",
                    diameter=f"{diameter:.2f}",
                    ratio=f"{ratio:.0f}"))

        if ae is None:
            res.add("INFO", t("cutting.chip_unknown", tool=tool))
            if pack_mat is not None and pack_mat.kc_j_mm3 \
                    and pack.spindle_power_w:
                res.add("INFO", t("cutting.power_skip", tool=tool))
            continue

        # section budget: actual ap x ae vs ideal section
        if pack is not None and pack.section_side_doc_x_d \
                and pack.section_side_woc_x_d and ap:
            ideal = (pack.section_side_doc_x_d
                     * pack.section_side_woc_x_d
                     * diameter * diameter)
            section = ap * min(ae, diameter)
            ratio = section / ideal if ideal > 0 else 0.0
            data.setdefault("section_budget", []).append({
                "tool": tool, "ap_mm": round(ap, 3),
                "ae_mm": round(ae, 3),
                "section_mm2": round(section, 2),
                "ideal_mm2": round(ideal, 2),
                "ratio": round(ratio, 2)})
            if ratio > 1.5:
                res.add("WARN", t(
                    "cutting.section_warn", tool=tool,
                    ap=f"{ap:.1f}", ae=f"{ae:.1f}",
                    section=f"{section:.0f}",
                    ideal=f"{ideal:.0f}",
                    ratio=f"{ratio:.1f}"))

        # conditional power estimate: kc x MRR, formula shown;
        # only with pack material kc + declared spindle power
        # and inferred engagement (unknown ae skips above).
        if pack_mat is not None and pack_mat.kc_j_mm3 \
                and pack.spindle_power_w and ap and median_feed:
            mrr = min(ae, diameter) * ap * median_feed  # mm3/min
            power_w = pack_mat.kc_j_mm3 * mrr / 60.0
            power_rows.append({
                "tool": tool, "mrr_mm3_min": round(mrr),
                "kc_j_mm3": pack_mat.kc_j_mm3,
                "power_w": round(power_w, 1),
                "spindle_power_w": pack.spindle_power_w})
            key = "cutting.power_warn" \
                if power_w > pack.spindle_power_w \
                else "cutting.power_info"
            res.add("WARN" if key == "cutting.power_warn"
                    else "INFO", t(
                        key, tool=tool,
                        power=f"{power_w:.0f}",
                        limit=f"{pack.spindle_power_w:.0f}",
                        kc=f"{pack_mat.kc_j_mm3:g}",
                        mrr=f"{mrr:.0f}",
                        material=pack_mat.key,
                        tier=pack_mat.source_tier))

        # chip thinning (geometric compensation factor)
        if ae >= diameter:
            res.add("INFO", t("cutting.chip_full", tool=tool,
                              ae=f"{ae:.2f}",
                              diameter=f"{diameter:.2f}"))
            continue
        ratio_d_ae = diameter / ae
        factor = 0.5 * ratio_d_ae / math.sqrt(ratio_d_ae - 1.0)
        chip_rows.append({
            "tool": tool, "diameter_mm": diameter,
            "stepover_mm": round(ae, 3),
            "engagement_pct": round(100.0 * ae / diameter, 1),
            "compensation_factor": round(factor, 3),
            "effective_fz_pct": round(100.0 / factor, 1)})
        if factor < 1.10:
            continue
        key = "cutting.chip_warn" if (factor >= 1.25 and material) \
            else "cutting.chip_info"
        res.add("WARN" if key == "cutting.chip_warn" else "INFO", t(
            key, tool=tool, ae=f"{ae:.2f}",
            diameter=f"{diameter:.2f}",
            pct=f"{100.0 * ae / diameter:.0f}",
            effective=f"{100.0 / factor:.0f}",
            factor=f"{factor:.2f}"))
    if chip_rows:
        data["chip_thinning"] = chip_rows
    if power_rows:
        data["power_estimate"] = power_rows
    if not plunges and not ramps and not any_xy_cutting:
        res.add("INFO", t("cutting.not_applicable"))
    return res


def _tool_kind(tool: int | None,
               opts: Options | None) -> tuple[str | None, str | None]:
    """Declared kind of a tool from the supplement.

    Returns (kind, unknown_raw). kind is one of TOOL_KINDS, or
    None when the kind is not declared either way (no supplement
    entry for the tool, or no supplement at all) -- unknown, not
    'cutter'. An entry without a kind field declares a cutter
    (the historical supplement content). An unrecognised kind
    string returns (None, raw): unknown, reported by the caller,
    never silently read as a cutter.
    """
    if tool is None or opts is None or not opts.tool_oal:
        return None, None
    entry = opts.tool_oal.get(tool)
    if entry is None:
        return None, None
    if entry.kind is None:
        return "cutter", None
    kind = entry.kind.strip().lower()
    if kind in TOOL_KINDS:
        return kind, None
    return None, entry.kind




def _check_spindle_state(prog: Program, reg: Registry,
                         opts: Options | None,
                         res: CheckResult,
                         new_material: list[Segment]) -> None:
    """Spindle-rotation appropriateness (relative/state checks).

    Rotation is M3/M4 state outside laser mode; inside laser
    mode (M321..M322) the same state is laser output and is
    judged by the laser rules instead. Tool kind is
    user-declared supplement data, so a non-rotating attachment
    commanded to rotate is a FAIL (full strength for that
    machine, and a safety finding, not a specification
    divergence). Where kind data does not exist the checks that
    need it degrade to the unknown-kind reading and say so;
    nothing is invented for machine models whose vendors have
    published no attachment data.
    """
    events = prog.modal_events
    starts = [e for e in events if e["kind"] == "spindle_start"]
    changes = [e for e in events if e["kind"] == "tool_change"]
    # One pass for the segment-state tallies (count + first line
    # per class); corpus files run to hundreds of thousands of
    # segments, so no per-class segment lists are built.
    rotating_count = 0
    rotating_by_tool: dict[int, list] = {}
    rapid_on = [0, None]
    probe_spinning = [0, None]
    for s in prog.segments:
        if s.laser_mode:
            if s.kind == "rapid" and s.spindle_on:
                rapid_on[0] += 1
                if rapid_on[1] is None:
                    rapid_on[1] = s.line
            continue
        if s.spindle_on:
            rotating_count += 1
            if s.tool is not None:
                tally = rotating_by_tool.setdefault(s.tool, [0, s.line])
                tally[0] += 1
            if s.kind == "probe":
                probe_spinning[0] += 1
                if probe_spinning[1] is None:
                    probe_spinning[1] = s.line

    # Unknown kind strings: loud INFO, treated as unknown.
    seen_tools = {n for n in prog.tools_used}
    # Segment tools are a subset of tools_used (the parser only
    # activates a tool at M6), so no segment scan is needed here.
    seen_tools |= {e["tool"] for e in events if e.get("tool") is not None}
    for num in sorted(seen_tools):
        _, unknown = _tool_kind(num, opts)
        if unknown is not None:
            res.add("INFO", t("modal.kind_unknown", num=num,
                              kind=unknown))

    # Non-rotating attachment commanded to rotate (FAIL), and a
    # laser attachment rotated without laser mode declared
    # (WARN). Judged on state, not only on the M3 word: a tool
    # changed in while the spindle was already turning is the
    # same hazard with no second M3.
    for num in sorted(seen_tools):
        kind, _ = _tool_kind(num, opts)
        if kind not in NON_ROTATING_KINDS and kind != "laser":
            continue
        cmd = [e for e in starts
               if e["tool"] == num and not e["laser_mode"]]
        # Changed in while the spindle was already turning: the
        # attachment is rotating from the change on, even if no
        # motion segment follows.
        cmd += [e for e in changes
                if e["tool"] == num and e["spindle_on"]
                and not e["laser_mode"]]
        tally = rotating_by_tool.get(num)
        if not cmd and not tally:
            continue
        count = len(cmd) if cmd else tally[0]
        line = cmd[0]["line"] if cmd else tally[1]
        if kind in NON_ROTATING_KINDS:
            res.add("FAIL", t("modal.nonrotating_spin", num=num,
                              kind=kind, count=count), line)
        else:
            res.add("WARN", t("modal.laser_kind_no_mode", num=num,
                              count=count), line)

    # Laser-mode rules. In laser mode M3 S<0-1> is the power
    # fraction and M5 is laser off.
    power_bad = [(e["line"], e["rpm"]) for e in starts
                 if e["laser_mode"] and e.get("rpm") is not None
                 and e["rpm"] > 1.0 + EPS]
    power_bad += [(e["line"], e["rpm"]) for e in events
                  if e["kind"] == "s_word" and e["laser_mode"]
                  and e["spindle_on"] and e["rpm"] > 1.0 + EPS]
    if power_bad:
        line, rpm = max(power_bad, key=lambda v: v[1])
        res.add("WARN", t("modal.laser_power_range",
                          rpm=f"{rpm:g}", count=len(power_bad)), line)
    if rapid_on[0]:
        res.add("WARN", t("modal.laser_rapid_on",
                          count=rapid_on[0]), rapid_on[1])
    laser_changes = [e for e in changes if e["laser_mode"]]
    if laser_changes:
        res.add("WARN", t("modal.laser_tool_change",
                          count=len(laser_changes)),
                laser_changes[0]["line"])

    # Probe move with the spindle turning: the probe cycle is
    # judged on state, independent of tool kind (on this machine
    # family the setter probes the cutter tip itself, which must
    # not be turning either).
    if probe_spinning[0]:
        res.add("WARN", t("modal.probe_spinning",
                          count=probe_spinning[0]), probe_spinning[1])

    # Cutting new material with the spindle off. Non-rotating
    # kinds and the laser kind are exempt (they work unrotated);
    # cutter and unknown kinds are judged.
    cut_off = []
    for s in new_material:
        if s.spindle_on:
            continue
        kind, _ = _tool_kind(s.tool, opts)
        if kind in NON_ROTATING_KINDS or kind == "laser":
            continue
        cut_off.append(s)
    if cut_off:
        res.add("WARN", t("modal.cut_spindle_off",
                          count=len(cut_off)), cut_off[0].line)

    # Tool change while the spindle is turning.
    change_spinning = [e for e in changes
                       if e["spindle_on"] and not e["laser_mode"]]
    if change_spinning:
        res.add("WARN", t("modal.tool_change_spinning",
                          count=len(change_spinning)),
                change_spinning[0]["line"])

    # Program end with output still on. M2/M30 events are judged
    # where they occur; the end-of-file state is judged when the
    # file has no program-end word at all (judging both would
    # double-report the same state).
    end_events = [e for e in events if e["kind"] == "program_end"]
    if end_events:
        for e in end_events:
            if e["laser_mode"] and e["spindle_on"]:
                res.add("WARN", t("modal.laser_left_on"), e["line"])
            elif e["spindle_on"]:
                res.add("WARN", t("modal.spindle_left_on"), e["line"])
    elif prog.end_spindle_on and prog.end_laser_mode:
        res.add("WARN", t("modal.laser_left_on"))
    elif prog.end_spindle_on:
        res.add("WARN", t("modal.spindle_left_on"))
    if prog.end_laser_mode:
        res.add("WARN", t("modal.laser_mode_unclosed"))

    # No tool declaration anywhere. A pre-installed tool is a
    # legitimate workflow, but then nothing in the file states
    # which tool the checks should assume -- identity-dependent
    # checks degrade, and the report must say so instead of
    # passing silently. A pure laser-mode file declares its
    # attachment class by entering laser mode; a file that never
    # rotates or cuts risks nothing either way. Both are INFO.
    if not prog.saw_tool_declaration:
        rotates = rotating_count > 0 or any(
            not e["laser_mode"] for e in starts)
        if rotates or new_material:
            res.add(reg.no_tool_declaration_severity,
                    t("modal.no_tool_decl"))
        elif prog.laser_mode:
            res.add("INFO", t("modal.no_tool_decl_laser"))
        else:
            res.add("INFO", t("modal.no_tool_decl_info"))


def _check_line_hygiene(prog: Program, reg: Registry,
                        res: CheckResult) -> None:
    """Line-length ceiling and console-only directives.

    The controller's play queue holds a fixed-size line buffer:
    a compacted line (comments/whitespace stripped) longer than
    the declared ceiling is silently truncated on the
    controller, or the mainboard stops the job when feeding it
    -- either way execution diverges from the file, so this is
    a strong WARN at the firmware-extracted tier. The ceiling
    is config-declared (private/unit layer); without a
    declaration the check skips loudly rather than guessing a
    number. Console-only directives ($-commands, realtime
    characters) need no machine data to judge: a played file
    should not contain them, and the controller runs played
    lines through the console path, so their in-file behaviour
    is undefined at best."""
    if prog.compact_line_lengths:
        limit = reg.line_length_max
        if limit is None:
            res.add("INFO", t("modal.line_length_skip"))
        else:
            over = [(ln, n) for ln, n in prog.compact_line_lengths
                    if n > limit]
            if over:
                worst_line, worst_len = max(over,
                                            key=lambda e: e[1])
                res.add("WARN",
                        t("modal.line_too_long", count=len(over),
                          length=worst_len, limit=limit),
                        worst_line)
    if prog.console_directives:
        labels: list[str] = []
        for _ln, label in prog.console_directives:
            if label not in labels:
                labels.append(label)
        res.add("WARN",
                t("modal.console_directive",
                  count=len(prog.console_directives),
                  directives=", ".join(labels[:5])),
                prog.console_directives[0][0])


_CAM_VERSION_RE = re.compile(r"^\d+(\.\d+)*$")


def _check_header_honesty(prog: Program, res: CheckResult) -> None:
    """Declared-vs-actual header consistency, INFO/hint level.

    The MAXFEEDRATE header stays a hint only -- its semantics
    are not established, so it never caps anything -- but when
    the body's commanded feeds diverge materially from it, that
    divergence is stated with both numbers. A Studio-style
    header with a missing/zero time estimate or a missing or
    unparseable CAM version is a provenance signal (hand-edited
    file, third-party post, truncated export): stated as INFO,
    and the writer is treated as unknown rather than assumed
    current. Files without a header get none of this: there is
    no declaration to be inconsistent with.
    """
    if not prog.has_header:
        return
    declared = prog.declared_max_feed_rate
    if declared is not None and prog.max_feed is not None:
        actual, line = prog.max_feed
        # Material divergence: commanded feed above the declared
        # value (beyond 1% rounding), or far below it (under a
        # quarter -- the declared value then describes some
        # other job or preset entirely).
        if actual > declared * 1.01 or actual < declared * 0.25:
            res.add("INFO",
                    t("modal.header_feed_hint",
                      declared=f"{declared:g}",
                      actual=f"{actual:g}"),
                    line)
    if not prog.time_seen or not prog.time_estimate_seconds:
        res.add("INFO", t("modal.header_time_missing"))
    if not prog.cam_seen or not prog.cam_version \
            or not _CAM_VERSION_RE.match(prog.cam_version):
        res.add("INFO", t("modal.header_cam_unknown",
                          version=prog.cam_version or "-"))


# Known-but-divergent codes, judged only on the dialect they
# were observed on (registry brand Makera). Values are the
# applied override ranges in percent.
_DIVERGENT_NOOP = frozenset({331.3, 332.3, 490.4, 490.5})
_DIVERGENT_OVERRIDE = {220.0: (10, 200), 223.0: (50, 200)}


def _check_divergent_codes(prog: Program, reg: Registry,
                           res: CheckResult) -> set[str]:
    """Known codes whose execution diverges from the file.

    A subclass of the unmodeled-code warning for codes the
    checker understands but the machine does not honour as
    written: silent no-ops, a parameter applied to the wrong
    axis, override values silently clamped, an output whose
    label and function disagree. Returns the code labels this
    check handled, so the generic unmodeled warning does not
    repeat them. Off-dialect (registry identity is not the
    observed one) nothing is handled and the codes warn as
    plain unmodeled, exactly as before.
    """
    if (reg.identity.brand or "").lower() != "makera":
        # Override codes modelled through a registry dialect
        # declaration are handled even off the observed brand;
        # the clamp ranges themselves stay an observed-dialect
        # judgement and are not asserted elsewhere.
        if reg.override_codes is True:
            return {f["code"] for f in prog.divergent_facts
                    if f["value"] in _DIVERGENT_OVERRIDE}
        return set()
    handled: set[str] = set()
    noop: dict[str, dict] = {}
    m801: dict | None = None
    for fact in prog.divergent_facts:
        value, code, line = fact["value"], fact["code"], fact["line"]
        handled.add(code)
        if value in _DIVERGENT_NOOP:
            entry = noop.setdefault(
                code, {"count": 0, "first_line": line})
            entry["count"] += 1
        elif 496.0 <= value < 497.0:
            a, b = fact["a"], fact["b"]
            if a is not None and b is not None and a != b:
                res.add("WARN",
                        t("modal.divergent_m496", code=code,
                          a=f"{a:g}", b=f"{b:g}"),
                        line)
        elif value in _DIVERGENT_OVERRIDE:
            lo, hi = _DIVERGENT_OVERRIDE[value]
            s = fact["s"]
            if s is not None and not lo <= s <= hi:
                res.add("WARN",
                        t("modal.divergent_override", code=code,
                          value=f"{s:g}", lo=lo, hi=hi),
                        line)
        elif value == 801.0:
            if m801 is None:
                m801 = {"count": 0, "first_line": line}
            m801["count"] += 1
    for code in sorted(noop, key=lambda c: noop[c]["first_line"]):
        entry = noop[code]
        res.add("WARN",
                t("modal.divergent_noop", code=code,
                  count=entry["count"]),
                entry["first_line"])
    if m801 is not None:
        res.add("WARN",
                t("modal.divergent_m801", code="M801",
                  count=m801["count"]),
                m801["first_line"])
    return handled


def _check_unmodeled_codes(prog: Program, res: CheckResult,
                           handled: set[str] | None = None) -> None:
    """Unknown G/M codes warn loudly, aggregated by code.

    The parser classifies every code as modeled, whitelisted
    harmless, or unmodeled; this surfaces the third class. A
    coordinate-system-changing code additionally marks every
    later position-dependent verdict uncertain: the geometry
    checks judged later lines under an origin assumption the
    file has moved away from, and the report must not present
    those verdicts as clean.
    """
    codes = sorted(
        ((label, entry) for label, entry
         in prog.unmodeled_codes.items()
         if label not in (handled or set())),
        key=lambda kv: kv[1]["first_line"])
    for label, entry in codes[:12]:
        res.add("WARN",
                t("modal.unmodeled_code", code=label,
                  count=entry["count"]),
                entry["first_line"])
    if len(codes) > 12:
        res.add("WARN",
                t("modal.unmodeled_more", extra=len(codes) - 12,
                  total=len(codes)))
    if prog.coordinate_uncertain_from is not None:
        res.add("WARN",
                t("modal.coordinate_uncertain"),
                prog.coordinate_uncertain_from)
    if prog.first_move_without_motion_word is not None:
        res.add("INFO", t("modal.move_no_motion_word"),
                prog.first_move_without_motion_word)


def _check_arcs(prog: Program, reg: Registry,
                opts: Options | None, res: CheckResult) -> None:
    """Arc geometry validation.

    I/J arcs whose end radius differs from the start radius
    beyond tolerance warn with both radii: controllers error,
    spiral, or clamp on radius mismatch, so the sampled path
    would silently diverge from execution. Arcs with no
    determinable centre (no I/J, no usable R, degenerate zero
    radius) warn that only the chord was checked and the bulge
    is unbounded -- never a quiet note.
    """
    tol = (opts.arc_radius_tolerance
           if opts is not None
           and opts.arc_radius_tolerance is not None
           else reg.arc_radius_tolerance)
    mismatched = [f for f in prog.arc_facts
                  if f["kind"] == "ij"
                  and abs(f["r_end"] - f["r_start"]) > tol]
    for fact in mismatched[:MAX_LISTED]:
        res.add("WARN",
                t("modal.arc_radius_mismatch",
                  r_start=f"{fact['r_start']:.3f}",
                  r_end=f"{fact['r_end']:.3f}",
                  tol=f"{tol:g}"),
                fact["line"])
    if len(mismatched) > MAX_LISTED:
        res.add("WARN",
                t("summary.more",
                  extra=len(mismatched) - MAX_LISTED,
                  label=t("label.arc_mismatch"),
                  total=len(mismatched)))
    chord_only = [f for f in prog.arc_facts
                  if f["kind"] in ("centreless", "degenerate",
                                   "r_impossible")]
    if chord_only:
        res.add("WARN",
                t("modal.arc_chord_only", count=len(chord_only)),
                chord_only[0]["line"])


def _check_wcs_inventory(prog: Program, reg: Registry,
                         res: CheckResult) -> dict | None:
    """Work-coordinate-system inventory.

    Lists every WCS the file explicitly switches to, how often,
    and whether its origin is declared in the file. G54 is the
    plate frame Studio output already uses; its origin is not
    declared in the file and is stated as such. A G10-declared
    origin outside the registered reachable box warns. Switches
    to G55-G59 without a declared origin already warn through
    the unmodeled-code path; the inventory is the one place
    that answers "which systems does this file use".
    """
    if not prog.wcs_uses:
        return None
    inventory = {}
    for number in sorted(prog.wcs_uses):
        use = prog.wcs_uses[number]
        origin = prog.wcs_declared_origins.get(number)
        inventory[f"G{number}"] = {
            "count": use["count"],
            "first_line": use["first_line"],
            "declared_origin": origin,
        }
        if origin is not None:
            res.add("INFO",
                    t("modal.wcs_declared", code=f"G{number}",
                      count=use["count"],
                      x=origin["X"], y=origin["Y"], z=origin["Z"]),
                    use["first_line"])
            ox, oy = origin["X"], origin["Y"]
            if ox is not None and oy is not None and not (
                    reg.box_x[0] <= ox <= reg.box_x[1]
                    and reg.box_y[0] <= oy <= reg.box_y[1]):
                res.add("WARN",
                        t("modal.wcs_origin_outside",
                          code=f"G{number}", x=ox, y=oy),
                        use["first_line"])
        else:
            res.add("INFO",
                    t("modal.wcs_undeclared", code=f"G{number}",
                      count=use["count"]),
                    use["first_line"])
    return inventory


def _applied_override(code: float, pct: float) -> float:
    """Override percent the machine actually applies: values
    outside the dialect's range are silently clamped (the clamp
    itself warns through the divergent-code check)."""
    lo, hi = _DIVERGENT_OVERRIDE[code]
    return min(max(pct, lo), hi)


def _check_overrides(prog: Program, reg: Registry,
                     res: CheckResult) -> None:
    """Feed/spindle overrides (M220/M223) against the modal caps.

    Commanded S/F alone do not bound execution once an override
    applies: a file exactly at the spindle cap overspeeds under
    a >100% spindle override, and effective feed can exceed the
    feed cap (or collapse into rubbing under a low override).
    Judged only where the registry declares M220/M223 override
    semantics; undeclared machines keep the loud unmodeled /
    divergent warning and no effective-value verdict is faked."""
    if reg.override_codes is not True:
        return
    # Effective spindle: worst segment rpm x applied override.
    worst = None  # (effective, commanded, pct, line)
    for s in prog.segments:
        if s.laser_mode or not s.spindle_on \
                or s.spindle_rpm is None \
                or s.spindle_override is None:
            continue
        pct = _applied_override(223.0, s.spindle_override)
        if pct <= 100.0:
            continue
        eff = s.spindle_rpm * pct / 100.0
        if worst is None or eff > worst[0]:
            worst = (eff, s.spindle_rpm, pct, s.line)
    if worst is not None:
        eff, cmd, pct, line = worst
        cap = reg.spindle_rpm_published or reg.spindle_rpm_max
        if cap is not None and eff > cap + EPS:
            res.add("WARN", t("modal.override_spindle",
                              rpm=f"{cmd:.0f}", pct=f"{pct:.0f}",
                              eff=f"{eff:.0f}", cap=f"{cap:.0f}"),
                    line)
    # Effective feed on feed/probe moves.
    worst = None
    for s in prog.segments:
        if s.laser_mode or s.kind not in ("feed", "probe") \
                or s.feed is None or s.feed_override is None:
            continue
        pct = _applied_override(220.0, s.feed_override)
        if pct <= 100.0:
            continue
        eff = s.feed * pct / 100.0
        if worst is None or eff > worst[0]:
            worst = (eff, s.feed, pct, s.line)
    if worst is not None:
        eff, cmd, pct, line = worst
        cap = reg.feed_firmware_clamp or reg.feed_max_published \
            or reg.feed_max
        if cap is not None and eff > cap + EPS:
            res.add("WARN", t("modal.override_feed",
                              feed=f"{cmd:.0f}", pct=f"{pct:.0f}",
                              eff=f"{eff:.0f}", cap=f"{cap:.0f}"),
                    line)
    # Low feed override sustained over cutting moves: rubbing.
    low = [s for s in prog.segments
           if not s.laser_mode and s.kind == "feed"
           and s.feed_override is not None
           and _applied_override(220.0, s.feed_override)
           <= reg.override_low_warn_pct + EPS
           and s.z1 is not None and s.z1 < -EPS]
    if low:
        worst_low = min(
            low, key=lambda s: _applied_override(
                220.0, s.feed_override))
        res.add("WARN", t(
            "modal.override_low",
            pct=f"{_applied_override(220.0, worst_low.feed_override):.0f}",
            threshold=f"{reg.override_low_warn_pct:.0f}",
            count=len(low)), worst_low.line)
    # Override left non-100% at program end persists onwards.
    left = []
    if prog.end_feed_override is not None:
        pct = _applied_override(220.0, prog.end_feed_override)
        if pct != 100.0:
            left.append(f"M220 {pct:.0f}%")
    if prog.end_spindle_override is not None:
        pct = _applied_override(223.0, prog.end_spindle_override)
        if pct != 100.0:
            left.append(f"M223 {pct:.0f}%")
    if left:
        res.add("INFO", t("modal.override_left",
                          overrides=", ".join(left)))


def _check_modal_state_facts(prog: Program, reg: Registry,
                             res: CheckResult) -> None:
    """Residual modal state and dialect state traps: a program
    ending in G91, unanchored incremental motion, same-tool M6,
    and G10-with-Z tool-length reference resets. Dialect
    behaviours judge only as declared in the registry; an
    undeclared behaviour reads unknown, never assumed."""
    if prog.ends_in_g91_line is not None:
        res.add("WARN", t("modal.ends_in_g91"),
                prog.ends_in_g91_line)
    if prog.unanchored_g91_line is not None:
        res.add("WARN", t("modal.unanchored_g91"),
                prog.unanchored_g91_line)
    for fact in prog.same_tool_m6:
        if reg.same_tool_m6 == "remeasure":
            continue
        if fact["provable"]:
            key = "modal.same_tool_m6" \
                if reg.same_tool_m6 == "skip" \
                else "modal.same_tool_m6_unknown"
            res.add("WARN", t(key, tool=fact["tool"]),
                    fact["line"])
        else:
            key = "modal.first_m6" \
                if reg.same_tool_m6 == "skip" \
                else "modal.first_m6_unknown"
            res.add("INFO", t(key, tool=fact["tool"]),
                    fact["line"])
    if prog.g10_z_lines:
        if reg.g10_z_resets_tl0 is True:
            res.add("WARN", t("modal.g10_z_tl0",
                              count=len(prog.g10_z_lines)),
                    prog.g10_z_lines[0])
        elif reg.g10_z_resets_tl0 is None:
            res.add("INFO", t("modal.g10_z_tl0_unknown",
                              count=len(prog.g10_z_lines)),
                    prog.g10_z_lines[0])


def check_modal(prog: Program, reg: Registry,
                opts: Options | None = None) -> CheckResult:
    res = CheckResult("modal", t("title.modal"))
    handled: set[str] = set()
    if prog.saw_g20:
        res.add("FAIL", t("modal.g20"))
    elif not prog.saw_g21 and (prog.unit_header or "").lower() != "mm":
        res.add("WARN", t("modal.no_mm"))
    if prog.laser_mode:
        res.add("INFO", t("modal.laser"))
    if not prog.has_modal_stream:
        # Synthesised project program: segments carry operation
        # parameters, not programmed modal words. The speed caps
        # still judge those parameters; the feed scan and the
        # spindle-state checks have no modal stream to judge and
        # skip loudly, never on synthesised state.
        _check_speed_caps(prog, reg, res)
        res.add("INFO", t("modal.feedscan_skip_project"))
        res.add("INFO", t("modal.spindle_skip_project"))
        res.add("INFO", t("modal.line_skip_project"))
        if not prog.tools_used and not prog.tools and prog.segments:
            # The operation declares no tool identity at all:
            # the one no-declaration case a project file can
            # genuinely have.
            res.add(reg.no_tool_declaration_severity,
                    t("modal.no_tool_decl_project"))
    else:
        _check_speed_caps(prog, reg, res)
        _check_line_hygiene(prog, reg, res)
        _check_header_honesty(prog, res)
        handled = _check_divergent_codes(prog, reg, res)
        _check_unmodeled_codes(prog, res, handled)
        _check_arcs(prog, reg, opts, res)
        plunges, new_material = _material_scan(prog)
        _check_plunge_scan(prog, reg, res, plunges)
        _check_probe_scan(prog, reg, res)
        _check_overrides(prog, reg, res)
        _check_modal_state_facts(prog, reg, res)
        _check_spindle_state(prog, reg, opts, res, new_material)
    # Config sanity: sentinel-magnitude placeholder values in
    # the registry config warn on every report until replaced
    # with real data or removed.
    for path in reg.load_warnings[:MAX_LISTED]:
        res.add("WARN", t("modal.config_sentinel", path=path))
    if len(reg.load_warnings) > MAX_LISTED:
        res.add("WARN",
                t("summary.more",
                  extra=len(reg.load_warnings) - MAX_LISTED,
                  label=t("label.config_sentinel"),
                  total=len(reg.load_warnings)))
    data: dict = {}
    if prog.tool_changes:
        # Recorded only: tool-change macro semantics are not
        # modelled, so the modal feed in effect at a change is
        # reported as data, never as a finding.
        data["tool_changes"] = prog.tool_changes
    if prog.has_modal_stream:
        inventory = _check_wcs_inventory(prog, reg, res)
        if inventory is not None:
            data["wcs"] = inventory
        unmodeled = {label: dict(entry)
                     for label, entry
                     in prog.unmodeled_codes.items()
                     if label not in handled}
        if unmodeled:
            data["unmodeled_codes"] = unmodeled
        if handled and prog.divergent_facts:
            data["divergent_codes"] = prog.divergent_facts
        if prog.coordinate_uncertain_from is not None:
            data["coordinate_uncertain_from"] = \
                prog.coordinate_uncertain_from
        if prog.ends_in_g91_line is not None:
            data["ends_in_g91_line"] = prog.ends_in_g91_line
        if prog.unanchored_g91_line is not None:
            data["unanchored_g91_line"] = \
                prog.unanchored_g91_line
        if prog.same_tool_m6:
            data["same_tool_m6"] = prog.same_tool_m6
        if prog.g10_z_lines:
            data["g10_z_lines"] = prog.g10_z_lines
        if prog.end_feed_override is not None \
                or prog.end_spindle_override is not None:
            data["end_overrides"] = {
                "feed_pct": prog.end_feed_override,
                "spindle_pct": prog.end_spindle_override}
    if data:
        res.data = data
    # Findings in file line order (unlined summaries last), so the
    # detail reads top-to-bottom through the program.
    res.findings.sort(key=lambda f: (f.line is None, f.line or 0))
    return res


_SIDES = ("north", "east", "south", "west")


def _side_list(sides: list[str]) -> str:
    return "/".join(t(f"walls.side.{s}") for s in sides) \
        if sides else t("report.none")


def _polygon_north_at(poly: list[list[float]], x: float) -> float | None:
    best = None
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if x1 == x2:
            if x == x1:
                best = max(best or y1, y1, y2)
            continue
        if min(x1, x2) - 1e-9 <= x <= max(x1, x2) + 1e-9:
            t = (x - x1) / (x2 - x1)
            y = y1 + t * (y2 - y1)
            best = y if best is None else max(best, y)
    return best


def check_north_overhang(prog: Program, reg: Registry,
                         opts: Options) -> CheckResult:
    """Blank edges vs enclosure walls, all four sides.

    Desktop machines generally have walls on every side; a side
    is judged only when its overhang limit is registered in the
    machine config. An unregistered side (or a side whose blank
    edge was not declared) is explicitly unknown -- the check
    then reads SKIP, never an assumed-clear PASS. The check id
    stays "north-overhang" for JSON compatibility; the title
    names all four sides. North keeps its wire-band sub-limit.
    Overhang per side = how far the blank edge extends beyond
    the job's extreme tool position toward that side."""
    res = CheckResult("north-overhang", t("title.north"))
    bounds = prog.tool_centre_bounds()
    # Blank edges by side (plate frame); None = not declared.
    edges: dict[str, float | None] = {
        "north": opts.blank_north, "east": opts.blank_east,
        "south": opts.blank_south, "west": opts.blank_west}
    north_samples: list[tuple[float, float]] = []
    if opts.blank_polygon:
        xs = [q[0] for q in opts.blank_polygon]
        ys = [q[1] for q in opts.blank_polygon]
        edges = {"north": max(ys), "east": max(xs),
                 "south": min(ys), "west": min(xs)}
        sample_xs = sorted(set(xs))
        if min(xs) < reg.wire_band_x_min < max(xs):
            sample_xs.append(reg.wire_band_x_min)
        for x in sample_xs:
            y = _polygon_north_at(opts.blank_polygon, x)
            if y is not None:
                north_samples.append((x, y))
    elif opts.blank_north is not None:
        east = opts.blank_east if opts.blank_east is not None \
            else reg.box_x[1]
        north_samples.append((east, opts.blank_north))
        if east >= reg.wire_band_x_min:
            north_samples.append(
                (reg.wire_band_x_min, opts.blank_north))
    if all(v is None for v in edges.values()):
        res.status = "SKIP"
        res.add("INFO", t("walls.no_blank"))
        res.add("INFO", t("walls.unregistered",
                          sides=_side_list(
                              [s for s in _SIDES
                               if s not in reg.walls])))
        res.data = {"walls": {s: {"status": "unknown",
                                  "limit_mm": (reg.walls[s]["limit"]
                                               if s in reg.walls
                                               else None)}
                              for s in _SIDES}}
        return res
    if bounds is None:
        res.status = "SKIP"
        res.add("INFO", t("north.no_motion"))
        return res
    min_x, min_y, max_x, max_y = bounds
    if opts.min_tool_y is not None:
        min_y = opts.min_tool_y
    # Overhang toward each side, from the extreme tool position.
    overhang = {
        "north": (max(y for _, y in north_samples) - min_y
                  if north_samples else None),
        "east": (edges["east"] - min_x
                 if edges["east"] is not None else None),
        "south": (max_y - edges["south"]
                  if edges["south"] is not None else None),
        "west": (max_x - edges["west"]
                 if edges["west"] is not None else None),
    }
    data: dict[str, dict] = {}
    unknown: list[str] = []
    for side in _SIDES:
        wall = reg.walls.get(side)
        over = overhang[side]
        entry = {"status": "unknown", "overhang_mm": (
                     round(over, 2) if over is not None else None),
                 "limit_mm": wall["limit"] if wall else None,
                 "provenance": wall.get("provenance") if wall
                 else None}
        data[side] = entry
        if wall is None or over is None:
            unknown.append(side)
            continue
        limit = wall["limit"]
        if side == "north":
            band = [y - min_y for x, y in north_samples
                    if x >= reg.wire_band_x_min - EPS]
            over_band = max(band) if band else None
            if over_band is not None and \
                    over_band > reg.wire_band_D + EPS:
                entry["status"] = "FAIL"
                res.add("FAIL", t(
                    "north.wire_fail",
                    xmin=f"{reg.wire_band_x_min:.0f}",
                    over=f"{over_band:.2f}", miny=f"{min_y:.2f}",
                    limit=reg.wire_band_D))
        if over > limit + EPS:
            entry["status"] = "FAIL"
            if side == "north":
                res.add("FAIL", t("north.wall_fail",
                                  over=f"{over:.2f}",
                                  miny=f"{min_y:.2f}", limit=limit))
            else:
                res.add("FAIL", t("walls.wall_fail",
                                  side=t(f"walls.side.{side}"),
                                  over=f"{over:.2f}", limit=limit))
        elif entry["status"] != "FAIL":
            if over > limit - reg.north_warn_band:
                entry["status"] = "WARN"
                res.add("WARN", t("walls.warn",
                                  side=t(f"walls.side.{side}"),
                                  over=f"{over:.2f}",
                                  band=f"{reg.north_warn_band:.0f}",
                                  limit=f"{limit:.1f}"))
            else:
                entry["status"] = "PASS"
                res.add("INFO", t("walls.info",
                                  side=t(f"walls.side.{side}"),
                                  over=f"{over:.2f}",
                                  limit=f"{limit:.1f}"))
    if unknown:
        res.add("INFO", t("walls.unknown",
                          sides=_side_list(unknown)))
        if res.status == "PASS":
            # Unknown sides are not assumed clear: the area
            # belongs on the conclusion's not-checked surface.
            res.status = "SKIP"
    res.data = {"walls": data}
    return res

def check_gantry_fit(prog: Program, reg: Registry,
                     opts: Options) -> CheckResult:
    """Declared obstacles (blank, fixtures) vs the gantry profile.

    The opening narrows with height, so an obstacle fits only if its
    X span fits the narrowest clear width over its whole height range
    [0, top]. Obstacle tops above the measured profile are reported
    as unverified for the part above the data.
    """
    res = CheckResult("gantry-fit", t("title.gantry_fit"))
    obstacles: list[Obstacle] = list(opts.obstacles or [])
    if opts.stock_thickness is not None:
        if opts.blank_polygon:
            xs = [p[0] for p in opts.blank_polygon]
            ys = [p[1] for p in opts.blank_polygon]
            obstacles.append(Obstacle(
                t("name.blank_polygon"), min(xs), min(ys), max(xs),
                max(ys), opts.stock_thickness))
        elif opts.blank_north is not None:
            east = opts.blank_east if opts.blank_east is not None \
                else reg.box_x[1]
            obstacles.append(Obstacle(
                t("name.blank"),
                opts.blank_west if opts.blank_west is not None
                else 0.0,
                opts.blank_south if opts.blank_south is not None
                else 0.0, east,
                opts.blank_north, opts.stock_thickness))
    if not obstacles:
        res.status = "SKIP"
        res.add("INFO", t("gantry.no_obstacles"))
        return res
    if not reg.profile_points or reg.profile_centre_x is None:
        res.status = "SKIP"
        res.add("INFO", t("gantry.no_profile"))
        return res
    margin = reg.gantry_margin if opts.gantry_margin is None \
        else opts.gantry_margin
    centre = reg.profile_centre_x
    top_z = reg.profile_top_z
    for ob in obstacles:
        if ob.top <= 0:
            res.add("INFO", t("gantry.top_zero", name=ob.name,
                              top=ob.top))
            continue
        w = reg.profile_min_width(0.0, ob.top)
        lo = centre - w / 2.0 + margin
        hi = centre + w / 2.0 - margin
        if ob.xmin < lo - EPS or ob.xmax > hi + EPS:
            res.add("FAIL", t("gantry.fail", name=ob.name,
                              xmin=f"{ob.xmin:.2f}", xmax=f"{ob.xmax:.2f}",
                              top=f"{ob.top:.2f}", w=f"{w:.2f}",
                              lo=f"{lo:.2f}", hi=f"{hi:.2f}"))
        else:
            if reg.profile_east_warn_x is not None and \
                    ob.xmax > reg.profile_east_warn_x + EPS:
                res.add("WARN", t("gantry.east_warn", name=ob.name,
                                  xmax=f"{ob.xmax:.2f}",
                                  line=f"{reg.profile_east_warn_x:.2f}",
                                  hi=f"{hi:.2f}"))
            else:
                res.add("INFO", t("gantry.fits", name=ob.name,
                                  xmin=f"{ob.xmin:.2f}",
                                  xmax=f"{ob.xmax:.2f}",
                                  lo=f"{lo:.2f}", hi=f"{hi:.2f}"))
        if top_z is not None and ob.top > top_z + EPS:
            res.add("WARN", t("gantry.above_profile", name=ob.name,
                              top=f"{ob.top:.2f}", topz=f"{top_z:.2f}"))
    return res


def check_zone_overlap(prog: Program, reg: Registry,
                       opts: Options) -> CheckResult:
    """Layer separation: declared per-job obstacles (project level)
    vs the machine-level forbidden zones (derived at registry load).

    Per-job obstacles arrive only through the job options — they are
    never read from the machine registry — and the machine zones are
    never read from the job. A declared obstacle whose footprint
    intersects the tool-setter avoidance zone means the job itself
    places something inside a machine forbidden zone: WARN (the
    placement needs a human decision; it is not by itself proof of a
    collision, so it does not fail the job here).
    """
    res = CheckResult("zone-overlap", t("title.zone_overlap"))
    obstacles = list(opts.obstacles or [])
    if not obstacles:
        res.status = "SKIP"
        res.add("INFO", t("overlap.no_obstacles"))
        return res
    zx0, zy0, zx1, zy1 = reg.setter_zone
    hits = 0
    for ob in obstacles:
        if ob.xmin < zx1 and ob.xmax > zx0 and \
                ob.ymin < zy1 and ob.ymax > zy0:
            hits += 1
            res.add("WARN", t("overlap.hit", name=ob.name,
                              xmin=f"{ob.xmin:.2f}", ymin=f"{ob.ymin:.2f}",
                              xmax=f"{ob.xmax:.2f}", ymax=f"{ob.ymax:.2f}",
                              zx0=f"{zx0:.2f}", zy0=f"{zy0:.2f}",
                              zx1=f"{zx1:.2f}", zy1=f"{zy1:.2f}"))
    if not hits:
        res.add("INFO", t("overlap.clear", count=len(obstacles)))
    return res


def check_spindle_box(prog: Program, reg: Registry,
                      tools: dict[int, ToolInfo],
                      opts: Options) -> CheckResult:
    """Spindle-assembly sweep: the rigid box (footprint x by y, height
    H) whose bottom face is the collet lower edge — i.e. the tool tip
    plus the tool's stickout.

    - vs the tool setter: when the box bottom can come below the
      setter top while the box footprint overlaps the setter zone,
      that is a physical collision: FAIL.
    - vs the gantry profile: the box hangs south of the beam face.
      Whether the opening can constrain it at all is determined from
      the registered station geometry (box north edge vs the beam
      face); when the two never overlap in Y the determination and
      the regions that remain unchecked are reported as INFO. When
      they do overlap, the box's X span is checked against the
      profile over the box's height band (FAIL).

    Stickout data chain — three tiers, highest first:

    1. A recorded stickout (the library database value is by
       definition the user's measured value for that tool; a file
       header value is the fallback recorded source). The box bottom
       is exact and verdicts are exact.
    2. The collar formula estimate: stickout = overall length -
       collar tail, for tools declared in the OAL supplement. The
       collar tail is approximate (the vendor documents it as
       "about" the registered value), so every verdict is made
       against the tolerance band registered with it: clearance is
       proven only when it holds at the tolerance end nearest the
       obstacle (bottom - tolerance >= limit), a collision is a
       FAIL only when it holds at the tolerance end nearest safety
       (bottom + tolerance < limit), and anything in between is a
       WARN 'estimate, within tolerance of the limit' — an estimate
       never silently passes and never hard-fails inside its own
       uncertainty. The same three-way rule is applied to the
       gantry band, widening the evaluated height band by the
       tolerance on both ends.
    3. The flute-length lower bound: the flute must clear the
       collet, so it bounds the stickout (and thus the box bottom)
       from below. Clearance is then either proven (the bound
       already clears) or reported WARN 'unverified' — never
       silently passed and never failed on a bound.

    Every tool's determination states its tier and provenance.
    """
    res = CheckResult("spindle-box", t("title.spindle_box"))
    if reg.spindle_box is None:
        res.status = "SKIP"
        res.add("INFO", t("spindle.no_dims"))
        return res
    size_x, size_y, box_h = reg.spindle_box
    hx, hy = size_x / 2.0, size_y / 2.0
    margin = reg.setter_margin if opts.setter_margin is None \
        else opts.setter_margin
    limit = reg.setter_top_height + margin
    sev = "FAIL" if prog.frame_verified else "WARN"
    tol = reg.stickout_estimate_tolerance

    motion: dict[int, list[Segment]] = {}
    unattributed_lines: list[int] = []
    for s in prog.segments:
        if s.kind in ("feed", "rapid"):
            if s.tool is not None:
                motion.setdefault(s.tool, []).append(s)
            else:
                unattributed_lines.append(s.line)
    unattributed = len(unattributed_lines)
    if not motion:
        if unattributed:
            # Motion exists but no tool number anywhere: the
            # sweep is unverified, not inapplicable.
            res.add("WARN", t("spindle.unattributed",
                              count=unattributed,
                              lines=", ".join(str(n) for n in
                                              unattributed_lines[:5])),
                    unattributed_lines[0])
            res.data = {"stickout_sources": {},
                        "unattributed_segments": unattributed}
            return res
        res.status = "SKIP"
        res.add("INFO", t("spindle.no_motion"))
        return res
    if unattributed:
        # Segments before the first tool change are normal in
        # real CAM output; with attributed motion present they
        # are counted at INFO. Only a file with no tool number
        # at all (handled above) earns the WARN.
        res.add("INFO", t("spindle.unattributed",
                          count=unattributed,
                          lines=", ".join(str(n) for n in
                                          unattributed_lines[:5])),
                unattributed_lines[0])

    # One-time determination: can the gantry opening constrain the box?
    overlap = None
    if reg.axis_south_of_beam is not None:
        overlap = hy >= reg.axis_south_of_beam - EPS
        if not overlap:
            res.add("INFO", t("spindle.south_info",
                              clear=f"{reg.axis_south_of_beam - hy:.2f}",
                              top=reg.profile_top_z))
    else:
        res.add("INFO", t("spindle.no_station"))

    zx0, zy0, zx1, zy1 = reg.setter_zone
    provenance: dict[str, dict] = {}

    def over_zone_low(s: Segment, tip_limit: float) -> bool:
        """Box footprint overlaps the setter zone over the
        portion of the move where the tool tip is below
        `tip_limit` -- coupling the low point to the footprint
        at that height, as the setter-zone check does. Using
        the whole segment's footprint with its lowest point
        false-fails a descent that only gets low away from the
        zone."""
        portion = _low_portion(s, opts.stock_thickness, tip_limit)
        if portion is None:
            return False
        ax, ay, bx, by = portion
        return min(ax, bx) - hx < zx1 and \
            max(ax, bx) + hx > zx0 and \
            min(ay, by) - hy < zy1 and \
            max(ay, by) + hy > zy0

    for num in sorted(motion):
        info = tools.get(num)
        stick = info.stickout if info else None
        formula = info.formula_stickout if info else None
        flute = info.flute_length if info else None
        segs = motion[num]

        # Per-segment geometry, computed once for every tier.
        geom = []
        for s in segs:
            eh = _endpoint_heights(s, opts.stock_thickness)
            if eh is None:
                continue
            h_lo, h_hi = min(eh), max(eh)
            pts = [(s.x1, s.y1)]
            if s.start_known:
                pts.append((s.x0, s.y0))
            fx0 = min(p[0] for p in pts) - hx
            fx1 = max(p[0] for p in pts) + hx
            fy0 = min(p[1] for p in pts) - hy
            fy1 = max(p[1] for p in pts) + hy
            over_zone = fx0 < zx1 and fx1 > zx0 and \
                fy0 < zy1 and fy1 > zy0
            geom.append((s, h_lo, h_hi, fx0, fx1, over_zone))

        if stick is not None:
            if info and info.stickout_source == "library database":
                tier = "measured-library"
            elif info and info.stickout_source == "project file":
                tier = "recorded-project"
            else:
                tier = "recorded-header"
            provenance[str(num)] = {
                "tier": tier, "stickout_mm": stick,
                "detail": t("spindle.detail_recorded",
                            source=info.stickout_source if info
                            else 'unknown source')}
            res.add("INFO", t("spindle.tier1_info", num=num,
                              stick=f"{stick:.2f}",
                              source=info.stickout_source if info
                              else 'unknown source',
                              extra=t("spindle.tier1_measured_note")
                              if tier == 'measured-library' else ""))
            setter_hits: list[Finding] = []
            band_hits: list[Finding] = []
            for (s, h_lo, h_hi, fx0, fx1, over_zone) in geom:
                bottom = h_lo + stick
                if bottom < limit and \
                        over_zone_low(s, limit - stick):
                    setter_hits.append(Finding(
                        sev, t("spindle.setter_hit",
                               bottom=f"{bottom:.2f}", num=num,
                               stick=f"{stick:.2f}",
                               top=reg.setter_top_height), s.line))
                if overlap:
                    band_lo = max(bottom, 0.0)
                    band_hi = min(h_hi + stick + box_h,
                                  reg.profile_top_z or 0.0)
                    if band_lo <= band_hi and \
                            reg.profile_centre_x is not None:
                        w = reg.profile_min_width(band_lo, band_hi)
                        if w is not None:
                            gm = reg.gantry_margin \
                                if opts.gantry_margin is None \
                                else opts.gantry_margin
                            lo = reg.profile_centre_x - w / 2.0 + gm
                            hi_ = reg.profile_centre_x + w / 2.0 - gm
                            if fx0 < lo - EPS or fx1 > hi_ + EPS:
                                band_hits.append(Finding(
                                    sev, t("spindle.band_hit",
                                           fx0=f"{fx0:.2f}",
                                           fx1=f"{fx1:.2f}",
                                           lo=f"{band_lo:.2f}",
                                           hi=f"{band_hi:.2f}",
                                           alo=f"{lo:.2f}",
                                           ahi=f"{hi_:.2f}"), s.line))
            _summarise(res, sev, setter_hits, t("label.spindle_setter"))
            _summarise(res, sev, band_hits, t("label.spindle_gantry"))
            continue

        if formula is not None and tol is not None:
            provenance[str(num)] = {
                "tier": "formula-estimate", "stickout_mm": formula,
                "detail": info.formula_detail if info else "",
                "tolerance_mm": tol}
            res.add("INFO", t("spindle.tier2_info", num=num,
                              formula=f"{formula:.2f}",
                              detail=info.formula_detail if info else "",
                              tol=f"{tol:.2f}"))
            certain: list[Finding] = []
            band_certain: list[Finding] = []
            near: list[tuple[float, Finding]] = []
            band_near = False
            for (s, h_lo, h_hi, fx0, fx1, over_zone) in geom:
                bottom = h_lo + formula
                if over_zone_low(s, limit - formula + tol):
                    if bottom + tol < limit and \
                            over_zone_low(s,
                                          limit - formula - tol):
                        certain.append(Finding(
                            sev, t("spindle.setter_certain",
                                   bottom=f"{bottom:.2f}", num=num,
                                   formula=f"{formula:.2f}",
                                   top=reg.setter_top_height,
                                   tol=f"{tol:.2f}"), s.line))
                    elif bottom - tol < limit:
                        near.append((bottom, Finding(
                            "WARN", t("spindle.setter_near",
                                      bottom=f"{bottom:.2f}",
                                      limit=f"{limit:.2f}",
                                      top=reg.setter_top_height,
                                      margin=margin, tol=f"{tol:.2f}",
                                      num=num), s.line)))
                if overlap and reg.profile_centre_x is not None:
                    band_lo = max(h_lo + formula - tol, 0.0)
                    band_hi = min(h_hi + formula + tol + box_h,
                                  reg.profile_top_z or 0.0)
                    if band_lo <= band_hi:
                        gm = reg.gantry_margin \
                            if opts.gantry_margin is None \
                            else opts.gantry_margin
                        w_min = reg.profile_min_width(band_lo, band_hi)
                        cand = [band_lo, band_hi] + [
                            z for z, _ in reg.profile_points
                            if band_lo < z < band_hi]
                        widths = [reg.profile_width_at(z) for z in cand]
                        widths = [w for w in widths if w is not None]
                        w_max = max(widths) if widths else None
                        if w_min is not None and w_max is not None:
                            lo = reg.profile_centre_x - w_min / 2.0 + gm
                            hi_ = reg.profile_centre_x + w_min / 2.0 - gm
                            if fx0 >= lo - EPS and fx1 <= hi_ + EPS:
                                pass  # fits even the widened band
                            elif fx0 < reg.profile_centre_x \
                                    - w_max / 2.0 + gm - EPS or \
                                    fx1 > reg.profile_centre_x \
                                    + w_max / 2.0 - gm + EPS:
                                band_certain.append(Finding(
                                    sev, t("spindle.band_certain",
                                           fx0=f"{fx0:.2f}",
                                           fx1=f"{fx1:.2f}", num=num,
                                           formula=f"{formula:.2f}",
                                           lo=f"{band_lo:.2f}",
                                           hi=f"{band_hi:.2f}",
                                           alo=f"{reg.profile_centre_x - w_max / 2.0 + gm:.2f}",
                                           ahi=f"{reg.profile_centre_x + w_max / 2.0 - gm:.2f}"),
                                    s.line))
                            else:
                                band_near = True
            _summarise(res, sev, certain,
                       t("label.spindle_setter_certain"))
            _summarise(res, sev, band_certain,
                       t("label.spindle_gantry_certain"))
            if near:
                near.sort(key=lambda t: t[0])
                res.add("WARN", near[0][1].message, near[0][1].line)
                if len(near) > 1:
                    res.add("WARN", t("spindle.more_near",
                                      extra=len(near) - 1))
            if band_near:
                res.add("WARN", t("spindle.band_near", num=num))
            continue

        if flute is None:
            provenance[str(num)] = {
                "tier": "none", "stickout_mm": None,
                "detail": t("spindle.detail_none")}
            res.add("WARN", t("spindle.no_data", num=num))
            continue

        # Tier 3: flute-length lower bound on the box bottom.
        provenance[str(num)] = {
            "tier": "flute-lower-bound", "stickout_mm": None,
            "detail": t("spindle.detail_bound", flute=f"{flute:.2f}")}
        worst_bound: float | None = None
        any_zone = False
        for (s, h_lo, h_hi, fx0, fx1, over_zone) in geom:
            if over_zone:
                any_zone = True
                bound = h_lo + flute
                if bound < limit - EPS and \
                        over_zone_low(s, limit - flute) and \
                        (worst_bound is None or bound < worst_bound):
                    worst_bound = bound
        if not any_zone:
            res.add("INFO", t("spindle.never_overlaps", num=num))
        elif worst_bound is not None:
            res.add("WARN", t("spindle.bound_warn", num=num,
                              bound=f"{worst_bound:.2f}",
                              top=reg.setter_top_height))
        else:
            res.add("INFO", t("spindle.bound_proven", num=num,
                              flute=f"{flute:.2f}"))
        if overlap:
            # The flute bound says nothing about the box top,
            # so the gantry band is undetermined at this tier:
            # say so instead of letting bound_proven read as a
            # whole-check pass.
            res.add("WARN", t("spindle.gantry_unverified_tier3",
                              num=num))
    res.data = {"stickout_sources": provenance,
                "unattributed_segments": unattributed}
    return res




def check_machine_identity(declared, reg: Registry) -> CheckResult:
    """The checked file's declared machine vs the registry's
    identity: parameters are bound to a machine, so a file made for
    a different machine must not silently be judged by them.

    Comparison is at the granularity the file actually supports.
    Brand and model compare when both sides state them. A variant
    compares only when the declaration explicitly carries a variant
    marker: real Studio headers name a Z1 Pro job exactly like a
    Z1, so a missing marker is not a declaration of the base
    variant (when the registry names a variant the file cannot
    state, an INFO records that the variant went uncompared).
    Mismatches are WARN, never FAIL: the file may still be checked,
    but the user must see that the parameters may belong to another
    machine.
    """
    res = CheckResult("machine-identity", t("title.machine_identity"))
    ident = reg.identity
    res.data = {
        "registry_identity": ident.as_dict(),
        "declared": (
            {"brand": declared.brand, "model": declared.model,
             "variant": declared.variant, "label": declared.label}
            if declared is not None else None),
        "mismatches": [],
    }
    if declared is None:
        res.status = "SKIP"
        res.add("INFO", t("identity.not_declared"))
        return res
    if not ident.known:
        res.status = "SKIP"
        res.add("INFO", t("identity.registry_unknown",
                          declared=declared.label or "?"))
        return res

    def _differs(a: str | None, b: str | None) -> bool:
        return bool(a and b and a.strip().lower() != b.strip().lower())

    mismatches = []
    if _differs(declared.brand, ident.brand):
        mismatches.append("brand")
    if _differs(declared.model, ident.model):
        mismatches.append("model")
    if declared.variant_known and \
            (declared.variant or "").lower() != \
            (ident.variant or "").lower():
        mismatches.append("variant")
    res.data["mismatches"] = mismatches
    if mismatches:
        res.add("WARN", t("identity.mismatch",
                          declared=declared.label or "?",
                          registry=ident.label(),
                          fields=", ".join(mismatches)))
    else:
        res.add("INFO", t("identity.match",
                          declared=declared.label or "?",
                          registry=ident.label()))
    if ident.variant and not declared.variant_known:
        res.add("INFO", t("identity.variant_unverifiable",
                          variant=ident.variant))
    return res


def run_checks(prog: Program, reg: Registry, lib: Library | None,
               opts: Options) -> list[CheckResult]:
    return run_checks_detailed(prog, reg, lib, opts)[0]


def run_checks_detailed(prog: Program, reg: Registry,
                        lib: Library | None, opts: Options):
    """(results, resolved tools) -- the setup sheet reuses the
    same tool resolution the checks judged with."""
    tools, tool_result = resolve_tools(prog, lib, reg, opts)
    max_dia = lib.max_cutting_diameter() if lib is not None else None
    return ([
        check_machine_identity(prog.machine, reg),
        check_travel_box(prog, reg, tools, max_dia),
        check_setter_zone(prog, reg, tools, opts),
        check_z_floor(prog, reg, opts),
        tool_result,
        check_modal(prog, reg, opts),
        check_cutting_params(prog, reg, opts),
        check_north_overhang(prog, reg, opts),
        check_gantry_fit(prog, reg, opts),
        check_zone_overlap(prog, reg, opts),
        check_spindle_box(prog, reg, tools, opts),
    ], tools)
