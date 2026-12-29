"""Machine registry: measured envelope / obstacle data, kept in a JSON
config file so the checking engine itself contains no machine data.

Layering rule: the config carries RAW machine data only (measured
values and policy inputs). Forbidden zones are derived from that raw
data at load time — a stored zone literal is never a source of truth,
so editing the raw data automatically moves the zones.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .validate import loads_json, require_finite, require_interval

# Tolerance (mm) when validating a legacy stored setter zone_rect
# against the derived zone: recorded rectangles were rounded to
# whole millimetres, so small rounding differences are accepted.
_ZONE_RECT_TOL = 0.1

# Sentinel-magnitude threshold for config sanity warnings.
# Desktop-CNC config values are millimetres, rpm, or mm/min;
# legitimate magnitudes stay well under 100,000 (the largest
# registered values are parked-zone placeholders around 10,000).
# A numeric leaf at or beyond 1,000,000 is placeholder-scale --
# a stand-in for "unknown" that must not flow into checks as if
# it were machine data.
SENTINEL_MAGNITUDE = 1_000_000.0


def sentinel_warnings(data, path: str = "") -> list[str]:
    """Dotted paths of numeric leaves at sentinel magnitude.

    Walks a parsed config mapping recursively. Booleans are not
    numbers here. The caller surfaces each hit as a load-time
    WARN naming the key; values are reported, never rewritten.
    """
    hits: list[str] = []
    if isinstance(data, dict):
        for key, value in data.items():
            hits.extend(sentinel_warnings(
                value, f"{path}.{key}" if path else str(key)))
    elif isinstance(data, (list, tuple)):
        for i, value in enumerate(data):
            hits.extend(sentinel_warnings(value, f"{path}[{i}]"))
    elif isinstance(data, (int, float)) \
            and not isinstance(data, bool) \
            and abs(data) >= SENTINEL_MAGNITUDE:
        hits.append(path or "(root)")
    return hits


def _zone_rect(legacy) -> tuple[float, float, float, float]:
    """A stored setter zone_rect as (xmin, ymin, xmax, ymax),
    each side a finite, non-inverted interval."""
    try:
        xmin, ymin, xmax, ymax = legacy
    except (TypeError, ValueError):
        raise ValueError(
            f"setter.zone_rect must be [xmin, ymin, xmax, ymax], "
            f"got {legacy!r}") from None
    x0, x1 = require_interval("setter.zone_rect x", (xmin, xmax))
    y0, y1 = require_interval("setter.zone_rect y", (ymin, ymax))
    return x0, y0, x1, y1


def _setter_zone(st: dict) -> tuple[float, float, float, float]:
    """Derive the tool-setter avoidance zone (xmin, ymin, xmax, ymax)
    from the raw setter data: centre ± zone_half_size.

    A legacy ``zone_rect`` is never trusted as-is: when the raw inputs
    are present it is validated against the derived zone and a
    mismatch is a load error (fail closed — the two records disagree
    about where the machine's forbidden zone is). Only when centre or
    zone_half_size is missing does zone_rect serve as a fallback, with
    the derivation unavailable.
    """
    centre = st.get("centre")
    half = st.get("zone_half_size")
    legacy = st.get("zone_rect")
    if centre is not None and half is not None:
        cx = require_finite("setter.centre[0]", centre[0])
        cy = require_finite("setter.centre[1]", centre[1])
        h = require_finite("setter.zone_half_size", half, minimum=0.0)
        derived = (cx - h, cy - h, cx + h, cy + h)
        if legacy is not None:
            stored = _zone_rect(legacy)
            if len(stored) != 4 or any(
                    abs(a - b) > _ZONE_RECT_TOL
                    for a, b in zip(derived, stored)):
                raise ValueError(
                    f"setter zone_rect {stored} is inconsistent with "
                    f"the zone derived from centre ({cx}, {cy}) ± "
                    f"zone_half_size {h} = {derived}: remove zone_rect "
                    f"or correct it — zones are derived from the raw "
                    f"setter data, never stored")
        return derived
    if legacy is not None:
        return _zone_rect(legacy)
    raise ValueError(
        "setter config must provide centre and zone_half_size (the "
        "avoidance zone is derived from them); a legacy zone_rect is "
        "accepted only as a fallback when one of them is missing")


@dataclass
class MachineIdentity:
    """The machine a registry's parameters belong to.

    Parameters are meaningless without the machine they were taken
    from: a fallback registry carries one named model's published
    values under that model's identity, and a private registry
    carries one specific unit's measured values under its identity
    (with a free-text ``unit`` slot for a nickname or serial and a
    ``parameter_source`` such as 'measured' or 'vendor-published').
    Every field may be None: a config without an identity block
    loads with an unknown identity, reported as such -- an identity
    is never invented from the free-text registry name.
    """

    brand: str | None = None
    model: str | None = None
    variant: str | None = None
    unit: str | None = None
    parameter_source: str | None = None
    # Vendor's official website (model layer): a courtesy link so
    # users can reach the source of the published values. Listing
    # a vendor here is thanks, not endorsement (see --list-supported).
    vendor_url: str | None = None

    @property
    def known(self) -> bool:
        return bool(self.brand or self.model)

    def label(self) -> str:
        parts = [p for p in (self.brand, self.model, self.variant) if p]
        return " ".join(parts) if parts else "unknown"

    def as_dict(self) -> dict:
        return {"brand": self.brand, "model": self.model,
                "variant": self.variant, "unit": self.unit,
                "parameter_source": self.parameter_source,
                "vendor_url": self.vendor_url}


def _clean_text(value) -> str | None:
    return value.strip() if isinstance(value, str) and \
        value.strip() else None


def identity_from_block(block: dict | None) -> MachineIdentity:
    """Build a MachineIdentity from a config's ``machine`` block.
    Missing block / blank fields -> unknown identity (never
    invented from free text elsewhere in the file)."""
    block = block or {}
    return MachineIdentity(
        brand=_clean_text(block.get("brand")),
        model=_clean_text(block.get("model")),
        variant=_clean_text(block.get("variant")),
        unit=_clean_text(block.get("unit")),
        parameter_source=_clean_text(block.get("parameter_source")),
        vendor_url=_clean_text(block.get("vendor_url")))


@dataclass
class PluginChain:
    """Provenance of a registry resolved from plugin files.

    A unit plugin (one physical machine) may inherit a model
    plugin (one machine model) -- ``binding`` records how the two
    were bound: 'inherited' (a base model plugin was resolved,
    by explicit ``extends`` or by declared-identity match),
    'standalone' (the unit declared a model for which no model
    plugin exists and loaded from its own content alone), or
    'model' (a model plugin loaded with no unit layer). A plain
    pre-plugin registry file has no chain (None).
    """

    unit_id: str | None = None
    unit_path: Path | None = None
    model_id: str | None = None
    model_path: Path | None = None
    binding: str = "plain"
    declared_model: str | None = None
    unit_overrides: tuple[str, ...] = ()

    def describe(self) -> str:
        if self.unit_id and self.model_id:
            return f"unit: {self.unit_id} -> model: {self.model_id}"
        if self.unit_id:
            return f"unit: {self.unit_id} (standalone)"
        if self.model_id:
            return f"model: {self.model_id}"
        return "plain registry file"

    def as_dict(self) -> dict:
        return {
            "unit": ({"id": self.unit_id,
                      "path": str(self.unit_path)}
                     if self.unit_id else None),
            "model": ({"id": self.model_id,
                       "path": str(self.model_path)}
                      if self.model_id else None),
            "binding": self.binding,
            "declared_model": self.declared_model,
            "unit_overrides": list(self.unit_overrides),
        }


@dataclass
class Tl0Anchor:
    """One-tool anchor tying the run-log TL0 scale to physical
    stickout: the anchored tool was measured once (tip to collet
    lower edge) while its TL0 was known, so every other tool's
    stickout follows as ``tl0 + offset`` with
    ``offset = stickout_mm - tl0``. TL0 differences between tools
    are exact (same setter, same spindle datum); only this single
    constant carries measurement error."""

    tool_number: int
    tl0: float
    stickout_mm: float
    # Datum shifts (re-anchoring) segment the TL0 scale by date:
    # valid_from is the first date this anchor applies to (None =
    # applies to all dates); history holds superseded anchors,
    # each with its own valid_from, for auditing older runlogs.
    valid_from: str | None = None
    history: tuple["Tl0Anchor", ...] = ()

    @property
    def offset(self) -> float:
        return self.stickout_mm - self.tl0

    def for_date(self, date: str | None) -> "Tl0Anchor":
        """Anchor in force on `date` (ISO); undated readings and
        dates before every recorded anchor use the current one."""
        if not date:
            return self
        candidates = [a for a in (*self.history, self)
                      if a.valid_from and a.valid_from <= date]
        if not candidates:
            return self
        return max(candidates, key=lambda a: a.valid_from)


def _tl0_anchor(ta: dict) -> Tl0Anchor:
    return Tl0Anchor(
        tool_number=int(require_finite(
            "tl0_anchor.tool_number", ta["tool_number"], minimum=0.0)),
        tl0=require_finite("tl0_anchor.tl0", ta["tl0"]),
        stickout_mm=require_finite(
            "tl0_anchor.stickout_mm", ta["stickout_mm"],
            minimum=0.0, exclusive=True),
        valid_from=ta.get("valid_from"),
        history=tuple(_tl0_anchor(h) for h in ta.get("history", [])))


@dataclass
class Registry:
    name: str
    box_x: tuple[float, float]
    box_y: tuple[float, float]
    north_D: float
    wire_band_x_min: float
    wire_band_D: float
    setter_zone: tuple[float, float, float, float]  # xmin, ymin, xmax, ymax
    setter_top_height: float
    g54_offset: tuple[float, float]  # plate = machine + offset (X, Y)
    plate_top_machine_z: float
    skin_allowance: float
    setter_margin: float
    diameter_tolerance: float
    north_warn_band: float
    stock_thickness_tolerance: float
    # Effective speed caps ("limits" keys spindle_rpm_max /
    # feed_max, falling back to the *_published figures). Either
    # may be None: a model whose vendor publishes no confirmed cap
    # declares none, and the modal check then reports the cap as
    # unknown (loud INFO skip) instead of inventing a number or
    # crashing the load. A unit layer may declare its own cap.
    spindle_rpm_max: float | None = None
    feed_max: float | None = None
    # Speed-limit data tiers (optional "limits" keys). The published
    # figures are the vendor's stated caps (model layer); the plain
    # *_max values are the effective caps for this registry, which a
    # unit layer may set lower (a user-declared cap). Exceeding a
    # published cap and exceeding a unit cap are different findings,
    # so both are carried. feed_firmware_clamp is the axis velocity
    # at which the firmware silently clamps programmed feed (a
    # firmware-extracted, private-layer value): above it, execution
    # provably diverges from the file. axis_feed_max carries
    # per-axis feed limits only when a plugin actually declares
    # them; absent means the per-axis check does not run.
    spindle_rpm_published: float | None = None
    feed_max_published: float | None = None
    feed_firmware_clamp: float | None = None
    axis_feed_max: dict[str, float] | None = None
    # Compacted line-length ceiling in bytes ("limits" key
    # line_length_max): the controller's play queue holds a
    # fixed-size line buffer (firmware-extracted, private-layer
    # value), so a longer compacted line is silently truncated
    # on the controller or stops the job at the mainboard.
    # Absent means the line-length check does not run.
    line_length_max: int | None = None
    # Feed-scan policy thresholds ("defaults" keys): checker policy,
    # not machine data. plunge_feed_ratio is how far above a tool's
    # own in-file plunge preset a material plunge's feed must be
    # before it reads as modal-F contamination; plunge_feed_warn is
    # an optional absolute plunge-feed ceiling (unset by default);
    # probe_feed_warn is the probe-feed ceiling.
    plunge_feed_ratio: float = 2.0
    plunge_feed_warn: float | None = None
    probe_feed_warn: float = 300.0
    # Slow probe-approach ceiling for XY (side) probing, where
    # the stylus takes the trigger load laterally: the built-in
    # probing routines approach slowly (default 90 mm/min) and
    # fast (probe_feed_warn, default 300), but a raw G38.2 in a
    # program is not clamped to either rate. probe_rates_declared
    # records whether the config stated these rates itself; when
    # it did not, findings name the fallback as such.
    probe_feed_slow_warn: float = 90.0
    probe_rates_declared: bool = False
    # Feed override at or below this percent, sustained over
    # cutting moves, warns for rubbing (chip load collapses
    # while the cutter keeps turning in material).
    override_low_warn_pct: float = 50.0
    # Dialect declarations ("dialect" section): machine-family
    # behaviours the checker must not assume for an undeclared
    # machine. same_tool_m6: 'skip' (a same-tool M6 is silently
    # skipped, no re-measurement), 'remeasure', or None (unknown,
    # stated loudly). override_codes: True when M220/M223 are
    # feed/spindle override percents on this dialect.
    # g10_z_resets_tl0: True when any G10 carrying Z re-bases the
    # tool-length reference. None = undeclared = unknown.
    same_tool_m6: str | None = None
    override_codes: bool | None = None
    g10_z_resets_tl0: bool | None = None
    # Severity of the no-tool-declaration finding ("defaults" key
    # no_tool_declaration_severity: "warn" default, or "info" to
    # downgrade). A file with no T/M6 anywhere may legitimately
    # rely on a pre-installed tool, but its identity is then
    # unverifiable; users whose workflow always pre-installs may
    # downgrade the reminder to INFO.
    no_tool_declaration_severity: str = "WARN"
    # Arc radius-consistency tolerance (mm, "defaults" key
    # arc_radius_tolerance_mm): how far an I/J arc's end radius
    # may differ from its start radius before it warns. CAM
    # output rounds coordinates to ~0.01 mm, so radius noise
    # from rounding stays under ~0.02 mm; 0.1 mm leaves margin
    # for coarser posts while still catching hand edits and
    # unit mix-ups, which diverge by far more.
    arc_radius_tolerance: float = 0.1
    # Dotted config paths whose values are sentinel-magnitude
    # placeholders (see sentinel_warnings). from_data refuses
    # such configs outright; this field remains as a defence
    # for registries constructed programmatically, surfaced as
    # WARN findings by the modal check.
    load_warnings: list[str] = field(default_factory=list)
    # 3D data (all optional in the JSON; checks degrade when absent)
    setter_centre: tuple[float, float] | None = None
    setter_column_radius: float | None = None
    profile_points: tuple[tuple[float, float], ...] = ()  # (z, width)
    profile_centre_x: float | None = None
    profile_east_warn_x: float | None = None
    gantry_margin: float = 0.0
    spindle_box: tuple[float, float, float] | None = None  # x, y, height
    # Gantry station geometry, for the spindle-box determination:
    # distance from the tool axis to the beam's south face, and the
    # beam band's Y depth. The box hangs south of that face.
    axis_south_of_beam: float | None = None
    beam_band_depth: float | None = None
    # Stickout formula data (optional "stickout" section): the collar
    # tail length left above the bit collar by the collar installer,
    # and the tolerance band applied to formula estimates. Both are
    # None when the config carries no such section — the engine has
    # no built-in value for either, so the formula tier then stays
    # disabled rather than silently assuming a number.
    collar_tail: float | None = None
    stickout_estimate_tolerance: float | None = None
    # Machine identity block (optional "machine" section): which
    # machine the parameters in this registry belong to. Absent ->
    # unknown identity, never guessed.
    identity: MachineIdentity = field(default_factory=MachineIdentity)
    # Run-log audit data (optional "tl0_anchor" and "runlog_audit"
    # sections): the one-tool TL0->stickout anchor (None until a
    # physical calibration is recorded) and the audit thresholds.
    tl0_anchor: Tl0Anchor | None = None
    audit_tl0_drift_mm: float = 0.05
    audit_box_margin_mm: float = 0.0
    # Plugin provenance (set by the plugin resolver in plugins.py;
    # None / unset for a plain single-file registry).
    plugin_chain: PluginChain | None = None
    source_path: Path | None = None
    # Enclosure walls per side ("walls" section; north is fed by
    # the legacy north_wall section): side -> {"limit": max blank
    # overhang mm, "provenance": str|None}. A side absent here is
    # unregistered -- explicitly unknown, never assumed clear:
    # desktop machines generally have walls on every side, and
    # only registered data may judge one.
    walls: dict = field(default_factory=dict)
    # Registered modal defaults ("modal_defaults" section): the
    # machine's power-on plane / coolant system, shown in the
    # modal readout labelled as registered defaults when the file
    # never sets them. Absent = unknown, never guessed.
    modal_default_plane: str | None = None
    modal_default_coolant: str | None = None
    # Registered rapid rate ("limits.rapid_rate_mm_min"): the rate
    # G0 moves run at, for the setup-sheet time estimate. Absent
    # = rapid time unknown, not estimated from a feed cap.
    rapid_rate_mm_min: float | None = None

    def profile_width_at(self, z: float) -> float | None:
        """Clear width of the gantry opening at height z (piecewise
        linear over the registered points); None outside the data."""
        pts = self.profile_points
        if not pts or z < pts[0][0] or z > pts[-1][0]:
            return None
        for (z0, w0), (z1, w1) in zip(pts, pts[1:]):
            if z0 <= z <= z1:
                if z1 == z0:
                    return w1
                return w0 + (w1 - w0) * (z - z0) / (z1 - z0)
        return pts[-1][1]

    def profile_min_width(self, z_lo: float, z_hi: float) -> float | None:
        """Narrowest clear width over [z_lo, z_hi] (clamped to the
        registered height range); None when no data overlaps."""
        pts = self.profile_points
        if not pts:
            return None
        lo = max(z_lo, pts[0][0])
        hi = min(z_hi, pts[-1][0])
        if lo > hi:
            return None
        cand = [lo, hi] + [z for z, _ in pts if lo < z < hi]
        return min(self.profile_width_at(z) for z in cand)

    @property
    def profile_top_z(self) -> float | None:
        return self.profile_points[-1][0] if self.profile_points else None

    @classmethod
    def from_data(cls, data: dict) -> "Registry":
        """Build a registry from an already-parsed config mapping
        (a plain registry file's content, or a plugin chain merged
        by the resolver in plugins.py).

        Every numeric value passes the finite/range gate
        (validate.require_finite): a NaN, a negative margin, an
        inverted box, or unsorted profile points are load errors
        naming the parameter, because each would otherwise
        silently falsify the comparisons that judge a program.
        Coordinate-like values (frame offsets, centres, warn
        lines) need only be finite -- negative coordinates are
        legitimate. A sentinel-magnitude placeholder (>= 1e6,
        a stand-in for "unknown") anywhere in the config is
        likewise a load error naming its path: it must not
        flow into checks as if it were a measured value."""
        sentinels = sentinel_warnings(data)
        if sentinels:
            raise ValueError(
                "sentinel-magnitude placeholder value(s) at "
                + ", ".join(sentinels)
                + "; replace with a measured value or omit the "
                  "field (unknown values are declared by "
                  "absence, never by a placeholder number)")
        d = data.get("defaults", {})
        nw = data["north_wall"]
        st = data["setter"]
        fr = data["frames"]
        lim = data.get("limits", {})
        if not isinstance(lim, dict):
            raise ValueError(
                "limits section must be a JSON object of cap "
                "values (spindle_rpm_max / feed_max and their "
                "*_published forms); omit a cap the vendor does "
                "not publish instead of guessing one")

        def num(name, value, minimum=None, exclusive=False):
            return require_finite(name, value, minimum=minimum,
                                  exclusive=exclusive)

        def opt(section, key, name, minimum=None, exclusive=False):
            """Optional numeric config value; None when absent."""
            if key not in section or section[key] is None:
                return None
            return num(name, section[key], minimum, exclusive)

        def _cap(*keys: str) -> float | None:
            """First declared cap among keys; None when the config
            declares none (unknown cap, reported as such by the
            modal check). A declared cap must be a finite number
            > 0: a NaN or negative cap would silently disable or
            invert the speed check."""
            for key in keys:
                if key in lim and lim[key] is not None:
                    return num(f"limits.{key}", lim[key],
                               minimum=0.0, exclusive=True)
            return None

        def _profile_points(raw):
            pts = []
            for i, pair in enumerate(raw or []):
                name = f"gantry_profile.points_z_width[{i}]"
                try:
                    z_raw, w_raw = pair
                except (TypeError, ValueError):
                    raise ValueError(
                        f"{name} must be a [z, width] pair, got "
                        f"{pair!r}") from None
                z = num(f"{name}[0] (z)", z_raw)
                w = num(f"{name}[1] (width)", w_raw, minimum=0.0)
                if pts and z <= pts[-1][0]:
                    raise ValueError(
                        f"gantry_profile.points_z_width must be "
                        f"sorted by strictly increasing z; "
                        f"{name} has z={z:g} after z={pts[-1][0]:g}")
                pts.append((z, w))
            return tuple(pts)

        def _line_length_max():
            if "line_length_max" not in lim:
                return None
            value = num("limits.line_length_max",
                        lim["line_length_max"],
                        minimum=0.0, exclusive=True)
            if value != int(value):
                raise ValueError(
                    f"limits.line_length_max must be a whole "
                    f"number of bytes, got {value:g}")
            return int(value)

        def _walls():
            raw = data.get("walls", {})
            if not isinstance(raw, dict):
                raise ValueError(
                    "walls section must be a JSON object keyed by "
                    "side (north/east/south/west)")
            out = {"north": {
                "limit": num("north_wall.D", nw["D"], minimum=0.0),
                "provenance": _clean_text(nw.get("provenance"))}}
            for side, entry in raw.items():
                if side.startswith("_"):
                    continue
                if side not in ("north", "east", "south", "west"):
                    raise ValueError(
                        f"walls.{side}: unknown side (expected "
                        "north/east/south/west)")
                if not isinstance(entry, dict) or \
                        entry.get("limit") is None:
                    raise ValueError(
                        f"walls.{side} must be an object with a "
                        "'limit' (max blank overhang in mm); omit "
                        "the side entirely when it is unregistered")
                out[side] = {
                    "limit": num(f"walls.{side}.limit",
                                 entry["limit"], minimum=0.0),
                    "provenance": _clean_text(
                        entry.get("provenance"))}
            return out

        def _modal_defaults():
            raw = data.get("modal_defaults", {})
            if not isinstance(raw, dict):
                raise ValueError(
                    "modal_defaults section must be a JSON object")
            plane = _clean_text(raw.get("plane"))
            if plane is not None and plane not in ("G17", "G18", "G19"):
                raise ValueError(
                    f"modal_defaults.plane must be G17/G18/G19, "
                    f"got {plane!r}")
            coolant = _clean_text(raw.get("coolant"))
            if coolant is not None and coolant not in (
                    "air", "mist", "flood", "none"):
                raise ValueError(
                    f"modal_defaults.coolant must be "
                    f"air/mist/flood/none, got {coolant!r}")
            return plane, coolant

        def _dialect():
            raw = data.get("dialect", {})
            if not isinstance(raw, dict):
                raise ValueError(
                    "dialect section must be a JSON object")
            same_tool = _clean_text(raw.get("same_tool_m6"))
            if same_tool is not None and same_tool not in (
                    "skip", "remeasure"):
                raise ValueError(
                    "dialect.same_tool_m6 must be 'skip' or "
                    f"'remeasure', got {same_tool!r}; omit it "
                    "when the behaviour is unknown")
            out = {"same_tool_m6": same_tool}
            for key in ("override_codes", "g10_z_resets_tl0"):
                value = raw.get(key)
                if value is not None and not isinstance(value, bool):
                    raise ValueError(
                        f"dialect.{key} must be true or false, "
                        f"got {value!r}; omit it when unknown")
                out[key] = value
            return out

        gp = data.get("gantry_profile", {})
        sb = data.get("spindle_box", {})
        gs = data.get("gantry_station", {})
        so = data.get("stickout", {})
        mi = data.get("machine", {})
        ra = data.get("runlog_audit", {})
        ta = data.get("tl0_anchor")
        box = data["reachable_box_plate"]
        offset = fr["g54_offset_plate_minus_machine"]

        return cls(
            name=data.get("machine_name", "(unnamed)"),
            identity=identity_from_block(mi),
            box_x=require_interval("reachable_box_plate.x",
                                   box["x"]),
            box_y=require_interval("reachable_box_plate.y",
                                   box["y"]),
            north_D=num("north_wall.D", nw["D"], minimum=0.0),
            wire_band_x_min=num("north_wall.wire_band.x_min",
                                nw["wire_band"]["x_min"]),
            wire_band_D=num("north_wall.wire_band.D",
                            nw["wire_band"]["D"], minimum=0.0),
            setter_zone=_setter_zone(st),
            setter_top_height=num("setter.top_height",
                                  st["top_height"], minimum=0.0),
            g54_offset=(
                num("frames.g54_offset_plate_minus_machine[0]",
                    offset[0]),
                num("frames.g54_offset_plate_minus_machine[1]",
                    offset[1])),
            plate_top_machine_z=num("frames.plate_top_machine_z",
                                    fr["plate_top_machine_z"]),
            spindle_rpm_max=_cap("spindle_rpm_max",
                                 "spindle_rpm_max_published"),
            feed_max=_cap("feed_max", "feed_max_published"),
            spindle_rpm_published=_cap("spindle_rpm_max_published"),
            feed_max_published=_cap("feed_max_published"),
            feed_firmware_clamp=_cap("feed_firmware_clamp"),
            axis_feed_max={
                str(k).lower(): num(
                    f"limits.axis_feed_max.{k}", v,
                    minimum=0.0, exclusive=True)
                for k, v in lim["axis_feed_max"].items()}
            if isinstance(lim.get("axis_feed_max"), dict) else None,
            line_length_max=_line_length_max(),
            plunge_feed_ratio=num(
                "defaults.plunge_feed_ratio",
                d.get("plunge_feed_ratio", 2.0),
                minimum=0.0, exclusive=True),
            plunge_feed_warn=opt(d, "plunge_feed_warn",
                                 "defaults.plunge_feed_warn",
                                 minimum=0.0),
            probe_feed_warn=num(
                "defaults.probe_feed_warn",
                d.get("probe_feed_warn", 300.0), minimum=0.0),
            probe_feed_slow_warn=num(
                "defaults.probe_feed_slow_warn",
                d.get("probe_feed_slow_warn", 90.0), minimum=0.0),
            probe_rates_declared=(
                "probe_feed_warn" in d
                or "probe_feed_slow_warn" in d),
            override_low_warn_pct=num(
                "defaults.override_low_warn_pct",
                d.get("override_low_warn_pct", 50.0),
                minimum=0.0, exclusive=True),
            same_tool_m6=_dialect()["same_tool_m6"],
            override_codes=_dialect()["override_codes"],
            g10_z_resets_tl0=_dialect()["g10_z_resets_tl0"],
            no_tool_declaration_severity=(
                "INFO" if str(d.get(
                    "no_tool_declaration_severity", "warn")
                ).strip().lower() == "info" else "WARN"),
            arc_radius_tolerance=num(
                "defaults.arc_radius_tolerance_mm",
                d.get("arc_radius_tolerance_mm", 0.1), minimum=0.0),
            load_warnings=sentinel_warnings(data),
            skin_allowance=num("defaults.skin_allowance",
                               d.get("skin_allowance", 0.3),
                               minimum=0.0),
            setter_margin=num("defaults.setter_margin",
                              d.get("setter_margin", 0.0),
                              minimum=0.0),
            diameter_tolerance=num(
                "defaults.diameter_tolerance",
                d.get("diameter_tolerance", 0.02), minimum=0.0),
            north_warn_band=num("defaults.north_warn_band",
                                d.get("north_warn_band", 5.0),
                                minimum=0.0),
            stock_thickness_tolerance=num(
                "defaults.stock_thickness_tolerance",
                d.get("stock_thickness_tolerance", 0.05),
                minimum=0.0),
            setter_centre=(
                num("setter.centre[0]", st["centre"][0]),
                num("setter.centre[1]", st["centre"][1]))
            if "centre" in st else None,
            setter_column_radius=opt(
                st, "column_radius", "setter.column_radius",
                minimum=0.0),
            profile_points=_profile_points(
                gp.get("points_z_width", [])),
            profile_centre_x=opt(gp, "axis_centre_x",
                                 "gantry_profile.axis_centre_x"),
            profile_east_warn_x=opt(
                gp, "east_warn_line_x",
                "gantry_profile.east_warn_line_x"),
            gantry_margin=num("defaults.gantry_margin",
                              d.get("gantry_margin", 0.0),
                              minimum=0.0),
            spindle_box=(
                num("spindle_box.x", sb["x"],
                    minimum=0.0, exclusive=True),
                num("spindle_box.y", sb["y"],
                    minimum=0.0, exclusive=True),
                num("spindle_box.height", sb["height"],
                    minimum=0.0, exclusive=True)) if sb else None,
            axis_south_of_beam=opt(
                gs, "axis_south_of_beam_face",
                "gantry_station.axis_south_of_beam_face",
                minimum=0.0),
            beam_band_depth=opt(gs, "beam_band_depth",
                                "gantry_station.beam_band_depth",
                                minimum=0.0),
            collar_tail=opt(so, "collar_tail_mm",
                            "stickout.collar_tail_mm", minimum=0.0),
            stickout_estimate_tolerance=opt(
                so, "estimate_tolerance_mm",
                "stickout.estimate_tolerance_mm", minimum=0.0),
            tl0_anchor=_tl0_anchor(ta) if ta else None,
            audit_tl0_drift_mm=num(
                "runlog_audit.tl0_drift_warn_mm",
                ra.get("tl0_drift_warn_mm", 0.05), minimum=0.0),
            audit_box_margin_mm=num(
                "runlog_audit.box_margin_mm",
                ra.get("box_margin_mm", 0.0), minimum=0.0),
            walls=_walls(),
            modal_default_plane=_modal_defaults()[0],
            modal_default_coolant=_modal_defaults()[1],
            rapid_rate_mm_min=_cap("rapid_rate_mm_min"),
        )

    @classmethod
    def load(cls, path: str | Path) -> "Registry":
        """Load a plain single-file registry (the pre-plugin
        format; plugin files go through plugins.resolve_registry,
        which merges layers and then calls from_data)."""
        data = loads_json(
            Path(path).read_text(encoding="utf-8-sig"))
        reg = cls.from_data(data)
        reg.source_path = Path(path)
        return reg
