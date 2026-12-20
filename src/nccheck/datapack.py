"""Private data pack: user-owned cutting-data constants.

A data pack is a JSON file the user keeps locally (by default
``config/datapack.private.json``, a name the public projection
excludes) holding material constants, derating coefficients,
machine declarations and presets that the cutting-parameter
checks judge against. It is the user's own data layer: values
may come from their measurements, their CAM presets, or
reference material they choose to record, each section carrying
its provenance and source tier. Nothing in a pack is vendor
data unless its tier says so, and findings driven by a pack are
WARN at most and name the reference band.

Absent pack = the checks behave exactly as before (undeclared
inputs skip loudly). A malformed pack is a loud load error
naming the file and field -- never silently ignored, because a
typo'd constant that quietly disables a check is worse than no
pack at all. CLI flags (--chipload/--material/--flutes) always
override pack values.

The public template (config/datapack.template.json) documents
the schema; docs/datapack.md explains every field.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .validate import loads_json, require_finite

SCHEMA_VERSION = 1
DEFAULT_PACK_NAME = "datapack.private.json"

_TOP_KEYS = {"_comment", "schema", "machine", "materials",
             "chipload_curve", "derating", "presets"}
_MATERIAL_KEYS = {"_comment", "aliases", "kc_j_mm3",
                  "kp_hp_per_in3_min", "hardness_hb",
                  "sfm_hss_baseline", "ipt_ref_mm",
                  "fz_pct_diameter", "source_tier", "provenance"}
# Numeric material fields: name -> (minimum, exclusive, maximum)
_MATERIAL_NUMBERS = {
    "kc_j_mm3": (0.0, True, 20.0),
    "kp_hp_per_in3_min": (0.0, True, 20.0),
    "hardness_hb": (0.0, False, 2000.0),
    "sfm_hss_baseline": (0.0, True, 20000.0),
    "ipt_ref_mm": (0.0, True, 5.0),
    "fz_pct_diameter": (0.0, True, 10.0),
}


class DataPackError(ValueError):
    """A malformed data pack; the message names file and field."""


@dataclass
class Material:
    key: str
    aliases: tuple[str, ...] = ()
    kc_j_mm3: float | None = None
    kp_hp_per_in3_min: float | None = None
    hardness_hb: float | None = None
    sfm_hss_baseline: float | None = None
    ipt_ref_mm: float | None = None
    fz_pct_diameter: float | None = None
    source_tier: str = "user-declared"
    provenance: str = ""


@dataclass
class DataPack:
    path: Path | None = None
    spindle_power_w: float | None = None
    materials: dict[str, Material] = field(default_factory=dict)
    # (diameter_mm, chipload_mm) anchor points, ascending.
    chipload_points: tuple[tuple[float, float], ...] = ()
    chipload_ref_diameter_mm: float | None = None
    ramp_bands: tuple[tuple[float, float], ...] = ()
    slot_factor: float | None = None
    section_side_doc_x_d: float | None = None
    section_side_woc_x_d: float | None = None
    stickout_warn_ratio: float | None = None
    presets: dict = field(default_factory=dict)

    # ------------------------------------------------------ lookup
    def material_for(self, name: str | None) -> Material | None:
        """Match a declared material name against pack keys and
        aliases. Normalised containment, longest alias wins, so
        'Aluminum 6061-T6' finds the 6061 entry rather than a
        generic aluminium one. No match = None (unknown material
        is stated by the caller, never approximated)."""
        if not name:
            return None
        norm = _normalise(name)
        if not norm:
            return None
        best: tuple[int, Material] | None = None
        for mat in self.materials.values():
            for alias in (mat.key, *mat.aliases):
                a = _normalise(alias)
                if a and (a == norm or a in norm or norm in a):
                    if best is None or len(a) > best[0]:
                        best = (len(a), mat)
        return best[1] if best else None

    def chipload_ref(self, material: Material,
                     diameter_mm: float | None) -> float | None:
        """Reference chipload fz (mm/tooth) for a material at a
        tool diameter: the material's reference ipt scaled by
        the chipload-vs-diameter curve, normalised at the curve's
        reference diameter. Falls back to the fz-as-%-of-diameter
        anchor when no curve/ipt pair exists. None when the pack
        cannot say -- the caller skips loudly."""
        if not diameter_mm or diameter_mm <= 0:
            return None
        if material.ipt_ref_mm is not None and \
                self.chipload_points and \
                self.chipload_ref_diameter_mm:
            here = _interp(self.chipload_points, diameter_mm)
            ref = _interp(self.chipload_points,
                          self.chipload_ref_diameter_mm)
            if here and ref:
                return material.ipt_ref_mm * here / ref
        if material.fz_pct_diameter is not None:
            return diameter_mm * material.fz_pct_diameter / 100.0
        return None


def _normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _interp(points: tuple[tuple[float, float], ...],
            x: float) -> float | None:
    if not points:
        return None
    if x <= points[0][0]:
        return points[0][1]
    if x >= points[-1][0]:
        return points[-1][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x0 <= x <= x1:
            if x1 == x0:
                return y0
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return None


# ------------------------------------------------------------ loading

def _fail(path: Path, field_name: str, problem: str):
    raise DataPackError(f"data pack {path}: {field_name} {problem}")


def _number(path: Path, field_name: str, value,
            minimum: float, exclusive: bool,
            maximum: float) -> float:
    try:
        v = require_finite(field_name, value, minimum=minimum,
                           exclusive=exclusive)
    except ValueError as exc:
        raise DataPackError(f"data pack {path}: {exc}") from None
    if v > maximum:
        _fail(path, field_name,
              f"must be <= {maximum:g}, got {v:g} "
              f"(outside the plausible range for this field; "
              f"check the unit)")
    return v


def _section(path: Path, data: dict, name: str) -> dict:
    raw = data.get(name, {})
    if not isinstance(raw, dict):
        _fail(path, name, "must be a JSON object")
    return raw


def load_datapack(path: str | Path) -> DataPack:
    """Load and validate a data pack. Every numeric field passes
    the finite/range gate; unknown keys are errors (a typo must
    not silently disable a section)."""
    path = Path(path)
    try:
        data = loads_json(path.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise DataPackError(
            f"data pack {path}: cannot read file ({exc})") from None
    except ValueError as exc:
        raise DataPackError(
            f"data pack {path}: invalid JSON ({exc})") from None
    if not isinstance(data, dict):
        _fail(path, "top level", "must be a JSON object")
    unknown = sorted(set(data) - _TOP_KEYS)
    if unknown:
        _fail(path, ", ".join(unknown),
              "is not a known data-pack section (known: "
              + ", ".join(sorted(_TOP_KEYS - {"_comment"})) + ")")
    if data.get("schema", SCHEMA_VERSION) != SCHEMA_VERSION:
        _fail(path, "schema",
              f"must be {SCHEMA_VERSION}, got {data.get('schema')!r}")

    pack = DataPack(path=path)

    machine = _section(path, data, "machine")
    if "spindle_power_w" in machine:
        pack.spindle_power_w = _number(
            path, "machine.spindle_power_w",
            machine["spindle_power_w"], 0.0, True, 100000.0)

    materials = _section(path, data, "materials")
    for key, raw in materials.items():
        if key.startswith("_"):
            continue
        if not isinstance(raw, dict):
            _fail(path, f"materials.{key}", "must be a JSON object")
        unknown = sorted(set(raw) - _MATERIAL_KEYS)
        if unknown:
            _fail(path, f"materials.{key}." + ", ".join(unknown),
                  "is not a known material field")
        mat = Material(key=key)
        aliases = raw.get("aliases", [])
        if not isinstance(aliases, list) or \
                not all(isinstance(a, str) for a in aliases):
            _fail(path, f"materials.{key}.aliases",
                  "must be a list of strings")
        mat.aliases = tuple(aliases)
        for fname, (lo, excl, hi) in _MATERIAL_NUMBERS.items():
            if fname in raw:
                setattr(mat, fname, _number(
                    path, f"materials.{key}.{fname}",
                    raw[fname], lo, excl, hi))
        mat.source_tier = str(raw.get("source_tier",
                                      "user-declared"))
        mat.provenance = str(raw.get("provenance", ""))
        pack.materials[key] = mat

    curve = _section(path, data, "chipload_curve")
    if curve:
        if "ref_diameter_mm" in curve:
            pack.chipload_ref_diameter_mm = _number(
                path, "chipload_curve.ref_diameter_mm",
                curve["ref_diameter_mm"], 0.0, True, 1000.0)
        points = curve.get("points_mm", [])
        if not isinstance(points, list):
            _fail(path, "chipload_curve.points_mm",
                  "must be a list of [diameter_mm, chipload_mm]")
        parsed = []
        for i, point in enumerate(points):
            try:
                d_raw, c_raw = point
            except (TypeError, ValueError):
                _fail(path, f"chipload_curve.points_mm[{i}]",
                      "must be [diameter_mm, chipload_mm]")
            parsed.append((
                _number(path, f"chipload_curve.points_mm[{i}][0]",
                        d_raw, 0.0, True, 1000.0),
                _number(path, f"chipload_curve.points_mm[{i}][1]",
                        c_raw, 0.0, True, 5.0)))
        if parsed != sorted(parsed):
            _fail(path, "chipload_curve.points_mm",
                  "must be sorted by diameter ascending")
        pack.chipload_points = tuple(parsed)

    derating = _section(path, data, "derating")
    bands = derating.get("ramp_bands_deg_factor", [])
    if not isinstance(bands, list):
        _fail(path, "derating.ramp_bands_deg_factor",
              "must be a list of [max_angle_deg, factor]")
    parsed_bands = []
    for i, band in enumerate(bands):
        try:
            a_raw, f_raw = band
        except (TypeError, ValueError):
            _fail(path, f"derating.ramp_bands_deg_factor[{i}]",
                  "must be [max_angle_deg, factor]")
        parsed_bands.append((
            _number(path, f"derating.ramp_bands_deg_factor[{i}][0]",
                    a_raw, 0.0, True, 90.0),
            _number(path, f"derating.ramp_bands_deg_factor[{i}][1]",
                    f_raw, 0.0, True, 1.0)))
    if parsed_bands != sorted(parsed_bands):
        _fail(path, "derating.ramp_bands_deg_factor",
              "must be sorted by angle ascending")
    pack.ramp_bands = tuple(parsed_bands)
    if "slot_factor" in derating:
        pack.slot_factor = _number(
            path, "derating.slot_factor", derating["slot_factor"],
            0.0, True, 1.0)
    section = derating.get("section_budget", {})
    if not isinstance(section, dict):
        _fail(path, "derating.section_budget",
              "must be a JSON object")
    if "side_doc_x_d" in section:
        pack.section_side_doc_x_d = _number(
            path, "derating.section_budget.side_doc_x_d",
            section["side_doc_x_d"], 0.0, True, 20.0)
    if "side_woc_x_d" in section:
        pack.section_side_woc_x_d = _number(
            path, "derating.section_budget.side_woc_x_d",
            section["side_woc_x_d"], 0.0, True, 5.0)
    if "stickout_warn_ratio" in derating:
        pack.stickout_warn_ratio = _number(
            path, "derating.stickout_warn_ratio",
            derating["stickout_warn_ratio"], 0.0, True, 100.0)

    presets = _section(path, data, "presets")
    pack.presets = {k: v for k, v in presets.items()
                    if not k.startswith("_")}
    return pack
