"""Machine registry: measured envelope / obstacle data, kept in a JSON
config file so the checking engine itself contains no machine data.

Layering rule: the config carries RAW machine data only (measured
values and policy inputs). Forbidden zones are derived from that raw
data at load time — a stored zone literal is never a source of truth,
so editing the raw data automatically moves the zones.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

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
        cx, cy = (float(v) for v in centre)
        h = float(half)
        derived = (cx - h, cy - h, cx + h, cy + h)
        if legacy is not None:
            stored = tuple(float(v) for v in legacy)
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
        return tuple(float(v) for v in legacy)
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

    @property
    def offset(self) -> float:
        return self.stickout_mm - self.tl0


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
    # placeholders (see sentinel_warnings); surfaced as WARN
    # findings by the modal check so they ride every report.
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
        by the resolver in plugins.py)."""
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

        def _cap(*keys: str) -> float | None:
            """First declared cap among keys; None when the config
            declares none (unknown cap, reported as such by the
            modal check). A declared non-numeric value is a clear
            load error naming the key, never a bare KeyError."""
            for key in keys:
                if key in lim and lim[key] is not None:
                    try:
                        return float(lim[key])
                    except (TypeError, ValueError):
                        raise ValueError(
                            f"limits.{key} must be a number, got "
                            f"{lim[key]!r}") from None
            return None
        gp = data.get("gantry_profile", {})
        sb = data.get("spindle_box", {})
        gs = data.get("gantry_station", {})
        so = data.get("stickout", {})
        mi = data.get("machine", {})
        ra = data.get("runlog_audit", {})
        ta = data.get("tl0_anchor")

        return cls(
            name=data.get("machine_name", "(unnamed)"),
            identity=identity_from_block(mi),
            box_x=tuple(data["reachable_box_plate"]["x"]),
            box_y=tuple(data["reachable_box_plate"]["y"]),
            north_D=float(nw["D"]),
            wire_band_x_min=float(nw["wire_band"]["x_min"]),
            wire_band_D=float(nw["wire_band"]["D"]),
            setter_zone=_setter_zone(st),
            setter_top_height=float(st["top_height"]),
            g54_offset=tuple(
                float(v) for v in fr["g54_offset_plate_minus_machine"]),
            plate_top_machine_z=float(fr["plate_top_machine_z"]),
            spindle_rpm_max=_cap("spindle_rpm_max",
                                 "spindle_rpm_max_published"),
            feed_max=_cap("feed_max", "feed_max_published"),
            spindle_rpm_published=_cap("spindle_rpm_max_published"),
            feed_max_published=_cap("feed_max_published"),
            feed_firmware_clamp=_cap("feed_firmware_clamp"),
            axis_feed_max={str(k).lower(): float(v)
                           for k, v in lim["axis_feed_max"].items()}
            if isinstance(lim.get("axis_feed_max"), dict) else None,
            line_length_max=int(lim["line_length_max"])
            if "line_length_max" in lim else None,
            plunge_feed_ratio=float(d.get("plunge_feed_ratio", 2.0)),
            plunge_feed_warn=float(d["plunge_feed_warn"])
            if "plunge_feed_warn" in d else None,
            probe_feed_warn=float(d.get("probe_feed_warn", 300.0)),
            no_tool_declaration_severity=(
                "INFO" if str(d.get(
                    "no_tool_declaration_severity", "warn")
                ).strip().lower() == "info" else "WARN"),
            arc_radius_tolerance=float(
                d.get("arc_radius_tolerance_mm", 0.1)),
            load_warnings=sentinel_warnings(data),
            skin_allowance=float(d.get("skin_allowance", 0.3)),
            setter_margin=float(d.get("setter_margin", 0.0)),
            diameter_tolerance=float(d.get("diameter_tolerance", 0.02)),
            north_warn_band=float(d.get("north_warn_band", 5.0)),
            stock_thickness_tolerance=float(
                d.get("stock_thickness_tolerance", 0.05)),
            setter_centre=tuple(float(v) for v in st["centre"])
            if "centre" in st else None,
            setter_column_radius=float(st["column_radius"])
            if "column_radius" in st else None,
            profile_points=tuple(
                (float(z), float(w))
                for z, w in gp.get("points_z_width", [])),
            profile_centre_x=float(gp["axis_centre_x"])
            if "axis_centre_x" in gp else None,
            profile_east_warn_x=float(gp["east_warn_line_x"])
            if "east_warn_line_x" in gp else None,
            gantry_margin=float(d.get("gantry_margin", 0.0)),
            spindle_box=(float(sb["x"]), float(sb["y"]),
                         float(sb["height"])) if sb else None,
            axis_south_of_beam=float(gs["axis_south_of_beam_face"])
            if "axis_south_of_beam_face" in gs else None,
            beam_band_depth=float(gs["beam_band_depth"])
            if "beam_band_depth" in gs else None,
            collar_tail=float(so["collar_tail_mm"])
            if "collar_tail_mm" in so else None,
            stickout_estimate_tolerance=float(
                so["estimate_tolerance_mm"])
            if "estimate_tolerance_mm" in so else None,
            tl0_anchor=Tl0Anchor(
                tool_number=int(ta["tool_number"]),
                tl0=float(ta["tl0"]),
                stickout_mm=float(ta["stickout_mm"])) if ta else None,
            audit_tl0_drift_mm=float(ra.get("tl0_drift_warn_mm", 0.05)),
            audit_box_margin_mm=float(ra.get("box_margin_mm", 0.0)),
        )

    @classmethod
    def load(cls, path: str | Path) -> "Registry":
        """Load a plain single-file registry (the pre-plugin
        format; plugin files go through plugins.resolve_registry,
        which merges layers and then calls from_data)."""
        data = json.loads(
            Path(path).read_text(encoding="utf-8-sig"))
        reg = cls.from_data(data)
        reg.source_path = Path(path)
        return reg
