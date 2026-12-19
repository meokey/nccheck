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
    blank_west: float = 0.0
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
        check("blank_north")
        check("blank_east")
        check("blank_west")
        check("min_tool_y")
        if self.blank_east is not None and \
                self.blank_west > self.blank_east:
            raise ValueError(
                f"blank_west ({self.blank_west:g}) must be <= "
                f"blank_east ({self.blank_east:g})")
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
            infos[num] = info
            continue
        if rec is None:
            res.add("WARN", t("tools.not_found", num=num))
            info = ToolInfo(num, header.diameter if header else None,
                            False, h_stick, h_flute, h_stick_src)
            _apply_formula_tier(info, reg, opts, res)
            infos[num] = info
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
        info = ToolInfo(num, rec.cutting_diameter, verified,
                        stick, rec.flute_length or h_flute, stick_src)
        _apply_formula_tier(info, reg, opts, res)
        infos[num] = info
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
                     tools: dict[int, ToolInfo]) -> CheckResult:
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
    unknown_radius = 0
    for s in prog.segments:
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
                # Unknown diameter: the disc overhang is
                # unverified for this move, never a silent
                # radius-zero pass.
                unknown_radius += 1
            if r > 0:
                for (x, y) in points:
                    if (xmin <= x <= xmax and ymin <= y <= ymax) and (
                            x - r < xmin - EPS or x + r > xmax + EPS
                            or y - r < ymin - EPS or y + r > ymax + EPS):
                        overhang.append(Finding(
                            "WARN", t("travel.disc_overhang",
                                      r=f"{r:.2f}"), s.line))
                        break
    if not prog.frame_verified:
        res.add("WARN", t("travel.unverified_frame"))
    if unknown_radius:
        res.add("WARN", t("travel.unknown_radius",
                          count=unknown_radius))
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
    unknown_radius = 0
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
            unknown_radius += 1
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
    if unknown_radius:
        res.add("WARN", t("setter.unknown_radius",
                          count=unknown_radius))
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
    """Probe moves at abnormally high feed (relative/policy check).
    A probe that arrives at cutting-feed speed can overshoot or
    break the stylus; the ceiling is checker policy in config."""
    bad = [s for s in prog.segments
           if s.kind == "probe" and not s.laser_mode
           and s.feed is not None
           and s.feed > reg.probe_feed_warn + EPS]
    if bad:
        worst = max(bad, key=lambda s: s.feed)
        res.add("WARN", t("modal.probe_feed",
                          feed=f"{worst.feed:.0f}",
                          cap=f"{reg.probe_feed_warn:.0f}",
                          count=len(bad)), worst.line)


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
    if data:
        res.data = data
    return res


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
    res = CheckResult("north-overhang", t("title.north"))
    samples: list[tuple[float, float]] = []  # (x, north edge y)
    if opts.blank_polygon:
        xs = sorted({p[0] for p in opts.blank_polygon})
        if min(xs) < reg.wire_band_x_min < max(xs):
            xs.append(reg.wire_band_x_min)
        for x in xs:
            y = _polygon_north_at(opts.blank_polygon, x)
            if y is not None:
                samples.append((x, y))
    elif opts.blank_north is not None:
        east = opts.blank_east if opts.blank_east is not None \
            else reg.box_x[1]
        samples.append((east, opts.blank_north))
        if east >= reg.wire_band_x_min:
            samples.append((reg.wire_band_x_min, opts.blank_north))
    else:
        res.status = "SKIP"
        res.add("INFO", t("north.no_blank"))
        return res
    min_y = opts.min_tool_y if opts.min_tool_y is not None \
        else prog.min_tool_y()
    if min_y is None:
        res.status = "SKIP"
        res.add("INFO", t("north.no_motion"))
        return res
    over_all = max(y - min_y for _, y in samples)
    band = [y - min_y for x, y in samples if x >= reg.wire_band_x_min - EPS]
    over_band = max(band) if band else None
    if over_band is not None and over_band > reg.wire_band_D + EPS:
        res.add("FAIL", t("north.wire_fail",
                          xmin=f"{reg.wire_band_x_min:.0f}",
                          over=f"{over_band:.2f}", miny=f"{min_y:.2f}",
                          limit=reg.wire_band_D))
    if over_all > reg.north_D + EPS:
        res.add("FAIL", t("north.wall_fail", over=f"{over_all:.2f}",
                          miny=f"{min_y:.2f}", limit=reg.north_D))
    if res.status != "FAIL":
        worst = max(v for v in (over_all, over_band or 0.0))
        limit = reg.wire_band_D if over_band is not None and \
            over_band >= over_all else reg.north_D
        if worst > limit - reg.north_warn_band:
            res.add("WARN", t("north.warn", over=f"{worst:.2f}",
                              band=f"{reg.north_warn_band:.0f}",
                              limit=f"{limit:.1f}"))
        else:
            res.add("INFO", t("north.info", over=f"{worst:.2f}",
                              limit=f"{limit:.1f}",
                              miny=f"{min_y:.2f}"))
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
                t("name.blank"), opts.blank_west, 0.0, east,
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
    unattributed = 0
    for s in prog.segments:
        if s.kind in ("feed", "rapid"):
            if s.tool is not None:
                motion.setdefault(s.tool, []).append(s)
            else:
                unattributed += 1
    if not motion:
        if unattributed:
            # Motion exists but no tool number anywhere: the
            # sweep is unverified, not inapplicable.
            res.add("WARN", t("spindle.unattributed",
                              count=unattributed))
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
                          count=unattributed))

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
    tools, tool_result = resolve_tools(prog, lib, reg, opts)
    return [
        check_machine_identity(prog.machine, reg),
        check_travel_box(prog, reg, tools),
        check_setter_zone(prog, reg, tools, opts),
        check_z_floor(prog, reg, opts),
        tool_result,
        check_modal(prog, reg, opts),
        check_north_overhang(prog, reg, opts),
        check_gantry_fit(prog, reg, opts),
        check_zone_overlap(prog, reg, opts),
        check_spindle_box(prog, reg, tools, opts),
    ]
