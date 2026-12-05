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
from dataclasses import dataclass, field

from .i18n import t
from .library import Library
from .parser import Program, Segment
from .registry import Registry
from .supplement import OalEntry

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
    coordinates plus the height of its top above the plate top."""
    name: str
    xmin: float
    ymin: float
    xmax: float
    ymax: float
    top: float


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
    if entry is None:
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


def check_modal(prog: Program, reg: Registry) -> CheckResult:
    res = CheckResult("modal", t("title.modal"))
    if prog.saw_g20:
        res.add("FAIL", t("modal.g20"))
    elif not prog.saw_g21 and (prog.unit_header or "").lower() != "mm":
        res.add("WARN", t("modal.no_mm"))
    if prog.laser_mode:
        res.add("INFO", t("modal.laser"))
        return res
    if prog.max_spindle and prog.max_spindle[0] > reg.spindle_rpm_max + EPS:
        res.add("FAIL", t("modal.spindle",
                          rpm=f"{prog.max_spindle[0]:.0f}",
                          cap=f"{reg.spindle_rpm_max:.0f}"),
                prog.max_spindle[1])
    if prog.max_feed and prog.max_feed[0] > reg.feed_max + EPS:
        res.add("FAIL", t("modal.feed", feed=f"{prog.max_feed[0]:.0f}",
                          cap=f"{reg.feed_max:.0f}"), prog.max_feed[1])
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
    for s in prog.segments:
        if s.kind in ("feed", "rapid") and s.tool is not None:
            motion.setdefault(s.tool, []).append(s)
    if not motion:
        res.status = "SKIP"
        res.add("INFO", t("spindle.no_motion"))
        return res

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
                if over_zone and bottom < limit:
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
                if over_zone:
                    if bottom + tol < limit:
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
    res.data = {"stickout_sources": provenance}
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
        check_modal(prog, reg),
        check_north_overhang(prog, reg, opts),
        check_gantry_fit(prog, reg, opts),
        check_zone_overlap(prog, reg, opts),
        check_spindle_box(prog, reg, tools, opts),
    ]
