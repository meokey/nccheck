"""Expert-layer report sections: setup sheet and active modal
codes readout.

Positioning: the default report stays plain-language for
novices; these sections are the layer experienced users check
(「新手看得懂，资深查得清」). Everything here is read from data
the parser and checks already computed -- no geometry is
recomputed a second way, and a value no source states is
reported as unknown, never invented or defaulted.
"""

from __future__ import annotations

import math

from .i18n import t
from .parser import Program


def _seg_distance(s) -> tuple[float, bool]:
    """(distance mm, complete) for one segment. Z contributes
    only when both endpoint program-Z values are known; a
    segment whose start point is an artefact (first move, or
    after a return home) has no trustworthy length at all."""
    if not s.start_known:
        return 0.0, False
    dx, dy = s.x1 - s.x0, s.y1 - s.y0
    if s.z0 is not None and s.z1 is not None:
        return math.sqrt(dx * dx + dy * dy + (s.z1 - s.z0) ** 2), True
    return math.hypot(dx, dy), dx == 0 and dy == 0


def _tool_row(prog: Program, number: int | None,
              info=None, rapid_rate: float | None = None) -> dict:
    header = prog.tools.get(number) if number is not None else None
    segs = [s for s in prog.segments if s.tool == number]
    lowest_z = None
    feed_dist = rapid_dist = feed_minutes = 0.0
    time_complete = True
    for s in segs:
        dist, complete = _seg_distance(s)
        if s.kind == "rapid":
            rapid_dist += dist
            continue
        feed_dist += dist
        for z in (s.z0, s.z1):
            if z is not None and (lowest_z is None or z < lowest_z):
                lowest_z = z
        if complete and s.feed is not None and s.feed > 0:
            feed_minutes += dist / s.feed
        elif dist > 0 or not complete:
            # A feed move whose length or rate is unknown makes
            # the per-tool time a partial sum, said out loud.
            time_complete = False
    lines = sorted({s.line for s in segs})
    return {
        "tool": number,
        "lines": lines,
        # Resolved identity (header first, library fills gaps)
        # when the caller ran the checks; header-only otherwise.
        "name": (info.name if info is not None
                 else header.name if header else None),
        "name_source": info.name_source if info is not None else (
            "file header" if header and header.name else None),
        "type": (info.tool_type if info is not None
                 else header.tool_type if header else None),
        "type_source": info.type_source if info is not None else (
            "file header" if header and header.tool_type else None),
        "diameter_mm": (info.diameter if info is not None
                        else header.diameter if header else None),
        "diameter_source": (info.diameter_source
                            if info is not None else (
                                "file header" if header
                                and header.diameter else None)),
        "segments": len(segs),
        "lowest_z_mm": lowest_z,
        "max_depth_mm": (max(0.0, -lowest_z)
                         if lowest_z is not None else None),
        "feed_distance_mm": round(feed_dist, 1),
        "rapid_distance_mm": round(rapid_dist, 1),
        # Feed-move time at the programmed rates, plus rapid
        # time at the registered rapid rate when the machine
        # config declares one; without a registered rate rapid
        # time stays unknown, never estimated from a feed cap.
        # No acceleration or tool-change model either way.
        "feed_time_min_estimate": round(feed_minutes, 2),
        "feed_time_complete": time_complete,
        "rapid_time_min": (round(rapid_dist / rapid_rate, 2)
                           if rapid_rate else None),
        "total_time_min_estimate": (
            round(feed_minutes + rapid_dist / rapid_rate, 2)
            if rapid_rate else None),
    }


def build_setup_sheet(prog: Program, *, file_name: str,
                      machine_name: str,
                      stock_thickness: float | None,
                      stock_source: str,
                      declared_material: str | None = None,
                      tools: dict | None = None,
                      rapid_rate: float | None = None) -> dict:
    """The setup sheet as data (JSON report) -- rendering to
    text is render_setup_sheet below. Unknown stays None."""
    bounds = prog.tool_centre_bounds()
    zs = [z for s in prog.segments for z in (s.z0, s.z1)
          if z is not None]
    numbers = sorted(set(prog.tools) | set(prog.tools_used)
                     | {s.tool for s in prog.segments
                        if s.tool is not None})
    rows = [_tool_row(prog, n, (tools or {}).get(n), rapid_rate)
            for n in numbers]
    if any(s.tool is None for s in prog.segments):
        rows.append(_tool_row(prog, None, None, rapid_rate))
    last = prog.modal_snapshots[-1] if prog.modal_snapshots else {}
    return {
        "file": file_name,
        "machine": machine_name,
        "declared_machine": (prog.machine.label
                             if prog.machine else None),
        # Declared material wins and says so; a header "none"
        # is the CAM writing no material, i.e. undeclared.
        "material": (declared_material
                     or (prog.material_name
                         if (prog.material_name or "").strip().lower()
                         not in ("", "none") else None)),
        "material_source": ("declared" if declared_material else
                            "file header" if (prog.material_name or "")
                            .strip().lower() not in ("", "none")
                            else None),
        "stock": {
            "length_mm": prog.stock.get("length") if prog.stock else None,
            "width_mm": prog.stock.get("width") if prog.stock else None,
            "height_mm": prog.stock.get("height") if prog.stock else None,
            "thickness_mm": stock_thickness,
            "thickness_source": stock_source,
        },
        "wcs_used": [f"G{n}" for n in sorted(prog.wcs_uses)],
        "wcs_final": last.get("wcs"),
        "units_header": prog.unit_header,
        "units_final": last.get("units"),
        "origin": prog.declared_origin,
        "travel_mm": {
            "x": [bounds[0], bounds[2]] if bounds else None,
            "y": [bounds[1], bounds[3]] if bounds else None,
            "z_program": [min(zs), max(zs)] if zs else None,
        },
        "declared_time_seconds": prog.time_estimate_seconds,
        "rapid_rate_mm_min": rapid_rate,
        "tools": rows,
    }


def _fmt(value, digits: int = 2) -> str:
    if value is None:
        return t("cli.value.unknown")
    if not isinstance(value, float):
        return str(value)
    text = f"{value:.{digits}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _range(pair) -> str:
    if not pair:
        return t("cli.value.unknown")
    return f"{_fmt(pair[0])}..{_fmt(pair[1])}"


def _source_suffix(source) -> str:
    if source == "file header":
        return f" ({t('setup.source_header')})"
    if source == "library database":
        return f" ({t('setup.source_library')})"
    return ""


def render_setup_sheet(sheet: dict,
                       file_display: str | None = None) -> list[str]:
    stock = sheet["stock"]
    dims = " x ".join(_fmt(stock[k]) for k in
                      ("length_mm", "width_mm", "height_mm"))
    wcs = ", ".join(sheet["wcs_used"]) or t("setup.wcs_none")
    origin = sheet["origin"]
    if origin:
        origin_text = ", ".join(
            f"{k}={v}" for k, v in origin.items()) or \
            t("cli.value.unknown")
    else:
        origin_text = t("cli.value.unknown")
    lines = [
        t("setup.header"),
        t("setup.file", file=file_display or sheet["file"],
          machine=sheet["machine"],
          declared=sheet["declared_machine"]
          or t("cli.value.unknown")),
        t("setup.stock", dims=dims,
          material=(
              t("setup.material_declared",
                material=sheet["material"])
              if sheet.get("material_source") == "declared"
              else t("setup.material_header",
                     material=sheet["material"])
              if sheet.get("material_source") == "file header"
              else sheet["material"] or t("cli.value.unknown")),
          thickness=_fmt(stock["thickness_mm"]),
          source=stock["thickness_source"]),
        t("setup.wcs_units", wcs=wcs,
          units=sheet["units_final"] or sheet["units_header"]
          or t("cli.value.unknown"),
          origin=origin_text),
        t("setup.travel", x=_range(sheet["travel_mm"]["x"]),
          y=_range(sheet["travel_mm"]["y"]),
          z=_range(sheet["travel_mm"]["z_program"])),
    ]
    if sheet["declared_time_seconds"] is not None:
        lines.append(t("setup.declared_time",
                       seconds=_fmt(sheet["declared_time_seconds"], 0)))
    lines.append(t("setup.tools_header"))
    for row in sheet["tools"]:
        if row["tool"] is not None:
            tool_label = f"T{row['tool']}"
        elif row.get("lines"):
            tool_label = t("setup.tool_none_lines", lines=", ".join(
                str(n) for n in row["lines"][:5]))
        else:
            tool_label = t("setup.tool_none")
        rapid = sheet.get("rapid_rate_mm_min")
        lines.append(t(
            "setup.tool_row_rapid" if rapid else "setup.tool_row",
            tool=tool_label,
            name=(row["name"] or t("cli.value.unknown"))
            + _source_suffix(row.get("name_source")),
            type=(row["type"] or t("cli.value.unknown"))
            + _source_suffix(row.get("type_source")),
            diameter=_fmt(row["diameter_mm"])
            + _source_suffix(row.get("diameter_source")),
            depth=_fmt(row["max_depth_mm"]),
            lowest_z=_fmt(row["lowest_z_mm"]),
            feed_dist=_fmt(row["feed_distance_mm"], 0),
            rapid_dist=_fmt(row["rapid_distance_mm"], 0),
            minutes=_fmt(row["total_time_min_estimate"]
                         if rapid else
                         row["feed_time_min_estimate"]),
            partial="" if row["feed_time_complete"]
            else t("setup.time_partial")))
    if sheet.get("rapid_rate_mm_min"):
        lines.append(t("setup.estimate_note_rapid",
                       rate=_fmt(sheet["rapid_rate_mm_min"], 0)))
    else:
        lines.append(t("setup.estimate_note"))
    lines.append(t("setup.method_note"))
    return lines


def render_modal_readout(snapshots: list[dict], *,
                         header_frame: bool = False,
                         default_plane: str | None = None,
                         default_coolant: str | None = None
                         ) -> list[str]:
    """One line per snapshot: tool changes, then end of file.

    File-set state is shown as-is. A state the file never set
    falls back only to registered machine data, labelled as
    such: the header/plate frame when a substantive CAM header
    proves it, the config's registered default plane, and the
    registered coolant system (e.g. air). Anything else reads
    unknown -- never a guessed default."""
    lines = [t("modal.header")]
    for snap in snapshots:
        unknown = t("cli.value.unknown")
        if snap["spindle_on"]:
            spindle = (f"{t('modal.spindle_on')} "
                       f"S{_fmt(snap['spindle_rpm'], 0)}"
                       + (f" {snap['spindle_dir']}"
                          if snap["spindle_dir"] else ""))
        elif snap["spindle_rpm"] is not None:
            spindle = t("modal.spindle_off_retained",
                        rpm=_fmt(snap["spindle_rpm"], 0))
        else:
            spindle = f"{t('modal.spindle_off')} S{unknown}"
        if snap["laser_mode"]:
            spindle += t("modal.laser_suffix")
        if snap["wcs"]:
            wcs = snap["wcs"]
        elif header_frame:
            wcs = t("modal.wcs_header_frame")
        else:
            wcs = f"WCS {unknown}"
        if snap["plane"]:
            plane = snap["plane"]
        elif default_plane:
            plane = t("modal.registered_default",
                      value=default_plane)
        else:
            plane = f"plane {unknown}"
        if snap["coolant"]:
            coolant = t(f"modal.coolant_{snap['coolant']}")
        elif default_coolant:
            coolant = t("modal.coolant_registered",
                        value=t(f"modal.coolant_{default_coolant}"))
        else:
            coolant = unknown
        parts = [
            snap["distance_mode"], snap["motion_mode"], wcs,
            snap["units"] or f"units {unknown}", plane,
            f"F{_fmt(snap['feed'], 0)}", spindle,
            f"coolant {coolant}",
        ]
        if snap["kind"] == "tool_change":
            head = t("modal.tool_change", line=snap["line"],
                     tool=(f"T{snap['tool']}"
                           if snap["tool"] is not None
                           else t("setup.tool_none")))
        else:
            head = t("modal.end_of_file", line=snap["line"],
                     tool=(f"T{snap['tool']}"
                           if snap["tool"] is not None
                           else t("setup.tool_none")))
        lines.append(f"  {head}: " + " | ".join(parts))
    return lines

def build_conclusion(results, verdict: str) -> dict:
    """Conclusion-first summary data: verdict, per-status counts,
    and the check areas grouped as no-issue / risk / not-checked
    so a novice sees in one glance where risk may exist. Area
    titles are the checks' own plain-language titles."""
    areas = [{"id": r.check_id, "title": r.title,
              "status": r.status} for r in results]
    counts = {status: sum(1 for a in areas
                           if a["status"] == status)
              for status in ("FAIL", "WARN", "SKIP", "PASS")}
    return {
        "verdict": verdict,
        "counts": counts,
        "total": len(areas),
        "areas": areas,
        "no_issue": [a["title"] for a in areas
                     if a["status"] == "PASS"],
        "risk": [a["title"] for a in areas
                 if a["status"] in ("WARN", "FAIL")],
        "not_checked": [a["title"] for a in areas
                        if a["status"] == "SKIP"],
    }


def render_conclusion(conclusion: dict, style=None) -> list[str]:
    """The conclusion block printed before any detail. Wording
    never equates a clean verdict with safe-to-run. ``style``
    optionally maps (kind, text) -> decorated text for terminal
    colour; kinds are the verdict/status words."""
    counts = conclusion["counts"]
    if style is None:
        style = lambda kind, text: text

    def _areas(titles: list[str]) -> str:
        return "; ".join(titles) if titles else t("report.none")

    return [
        t("report.conclusion_header"),
        t("report.verdict_counts",
          verdict=style(conclusion["verdict"],
                        conclusion["verdict"]),
          fail=style("FAIL", str(counts["FAIL"]))
          if counts["FAIL"] else counts["FAIL"],
          warn=style("WARN", str(counts["WARN"]))
          if counts["WARN"] else counts["WARN"],
          skip=style("SKIP", str(counts["SKIP"]))
          if counts["SKIP"] else counts["SKIP"],
          pass_=style("PASS", str(counts["PASS"]))
          if counts["PASS"] else counts["PASS"],
          total=conclusion["total"]),
        t("report.risk_areas",
          areas=_areas(conclusion["risk"])),
        t("report.unknown_areas",
          areas=_areas(conclusion["not_checked"])),
        t("report.ok_areas", areas=_areas(conclusion["no_issue"])),
        t("report.not_guarantee"),
    ]
