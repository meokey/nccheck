"""Message catalog for user-facing output.

All user-facing strings (CLI text, check titles, finding messages)
live in the catalogs below, keyed by stable message IDs, so the
output language can be switched and new locales added without
touching the checking logic.

Lookup rules:
- ``t(key, **params)`` renders the template for the active locale,
  filling ``{name}`` placeholders from ``params``.
- A key missing in the active locale falls back to the English
  (source) catalog. A key missing there too is a programming error;
  the key itself is returned so the defect is visible in output
  rather than crashing a check run (the catalog self-tests pin the
  shipped catalogs to full key parity, so this cannot happen with
  the built-in locales).
- Locale resolution order: the ``--lang`` CLI flag, then the
  ``NCCHECK_LANG`` environment variable, then the default ``en``.
  Locale names are normalised (``zh-CN`` -> ``zh``); unknown locales
  fall back to ``en``.

Boundary: this catalog covers user-facing output only. Internal
text -- exception messages for programming/config errors, developer
diagnostics, and machine-readable identifiers (check IDs, status
tokens, JSON field names, provenance identifiers such as the
stickout source labels) -- stays literal English by design. JSON
reports keep their structure and field names in every locale; only
the human-readable message strings follow the selected locale.
"""

from __future__ import annotations

import os

DEFAULT_LOCALE = "en"

_EN = {
    # ---- check titles -------------------------------------------------
    "title.travel_box": "Tool centre inside reachable box",
    "title.setter_zone": "Tool-setter forbidden zone (3D blade sweep)",
    "title.z_floor": "Z floor (no plunge-through)",
    "title.tool_data": "Tool data vs library database",
    "title.modal": "Units, feed scan and spindle/feed caps",
    "title.north": "Blank north edge vs north wall",
    "title.gantry_fit": "Declared obstacles vs gantry profile (3D)",
    "title.zone_overlap": "Declared obstacles vs machine forbidden zones",
    "title.spindle_box": "Spindle assembly sweep (3D moving obstacle)",
    "title.machine_identity": "Machine identity vs registry parameters",
    # ---- shared fragments --------------------------------------------
    "word.cutting": "cutting",
    "word.rapid": "rapid",
    "summary.more": "... and {extra} more {label} ({total} total)",
    "label.out_of_box": "out-of-box moves",
    "label.disc_overhang": "disc-overhang moves",
    "label.setter_column": "setter-column intersections",
    "label.zone_intrusions": "zone intrusions",
    "label.rapid_zone": "low rapid traverses over the zone",
    "label.spindle_setter": "spindle-box / setter intersections",
    "label.spindle_gantry": "spindle-box / gantry-profile clashes",
    "label.spindle_setter_certain":
        "spindle-box / setter collisions (certain at the estimate tolerance)",
    "label.arc_mismatch": "radius-mismatched arcs",
    "label.config_sentinel": "sentinel config values",
    "label.spindle_gantry_certain":
        "spindle-box / gantry-profile clashes (certain at the estimate tolerance)",
    "name.blank": "blank",
    "name.blank_polygon": "blank (from polygon)",
    "name.obstacle_n": "obstacle {n}",
    # ---- formula stickout tier ---------------------------------------
    "formula.inconsistent_flute":
        "T{num}: formula stickout estimate {est} mm ({entry}, collar tail "
        "{tail} mm from the machine registry) is not greater than the "
        "recorded flute length {flute} mm; the data is inconsistent and "
        "the estimate is not used",
    "formula.not_positive":
        "T{num}: formula stickout estimate {est} mm is not positive "
        "({entry}, collar tail {tail} mm from the machine registry); the "
        "estimate is not used",
    "formula.detail":
        "{entry}; collar tail {tail} mm from the machine registry '{name}'",
    "supp.oal": "overall length {oal} mm{src}",
    "supp.oal_src": " ({source})",
    "supp.kind_only": "kind={kind} declaration, no overall length{src}",
    # ---- tool data ----------------------------------------------------
    "tools.none": "no tool declared or used in this file",
    "tools.no_db":
        "T{num}: no tool database available; tool data unverified "
        "(using file header values)",
    "tools.not_found":
        "T{num}: not found in the tool library; tool data unverified",
    "tools.name_mismatch":
        "T{num}: header tool name '{header}' does not match library "
        "entry '{lib}'",
    "tools.dia_mismatch":
        "T{num}: header diameter {header} mm does not match library "
        "cutting diameter {lib} mm ({name})",
    "tools.all_verified": "all tools verified against the library",
    # ---- travel box ---------------------------------------------------
    "travel.no_motion": "no motion in file",
    "travel.outside":
        "tool centre ({x}, {y}) outside reachable box X[{xmin}, {xmax}] "
        "Y[{ymin}, {ymax}]",
    "travel.disc_overhang":
        "tool disc (r={r}) extends past the tool-centre travel box; "
        "normal for edge-flush work, but confirm the overhang region "
        "is clear",
    "travel.unverified_frame":
        "no substantive machine header before the first move: "
        "coordinate frame unverified; box results assume plate "
        "coordinates (G53 lines converted)",
    "travel.unknown_radius":
        "{count} move(s) have no known tool diameter, so the disc "
        "overhang past the travel box could not be judged for them "
        "(radius not assumed to be zero)",
    # ---- setter zone --------------------------------------------------
    "setter.span": "tool tip at {lo}..{hi} mm above the plate along this move",
    "setter.column_hit":
        "{kind} move: the blade's swept volume intersects the "
        "tool-setter column (centre {cx}, {cy}; bounding radius "
        "{radius} mm) while {span}",
    "setter.zone_hit":
        "{kind} move brings the blade into the tool-setter avoidance "
        "zone while {span} (zone top {top} mm + margin {margin} mm)",
    "setter.no_height":
        "tool-tip heights unknown (stock thickness not provided and no "
        "machine-frame Z); zone check skipped",
    "setter.unknown_radius":
        "{count} low move(s) have no known tool diameter; the blade "
        "radius was taken as zero for them, so a disc-edge "
        "intersection with the setter zone is unverified",
    # ---- Z floor ------------------------------------------------------
    "zfloor.no_stock":
        "stock thickness unknown (no --stock-thickness, no file header, "
        "no library material spec); floor check skipped",
    "zfloor.no_cut": "no cutting moves with a known Z",
    "zfloor.fail":
        "deepest cut (Z {z}) passes {depth} mm below the stock bottom; "
        "allowance is {skin} mm",
    "zfloor.warn":
        "deepest cut (Z {z}) leaves {remaining} mm under the cut, less "
        "than the standard {skin} mm skin; expect break-through into "
        "the layer below",
    "zfloor.info": "deepest cut (Z {z}) leaves {remaining} mm under the cut",
    # ---- modal --------------------------------------------------------
    "modal.g20": "file declares inch units (G20); expected mm",
    "modal.no_mm":
        "no mm declaration found (no G21, no header unit); assuming mm",
    "modal.laser":
        "laser mode (M321): spindle rpm / feed caps for the router head "
        "do not apply",
    "modal.spindle": "spindle speed {rpm} rpm exceeds the {cap} rpm cap",
    "modal.spindle_published":
        "spindle speed {rpm} rpm exceeds the vendor-published maximum "
        "{cap} rpm",
    "modal.spindle_cap":
        "spindle speed {rpm} rpm exceeds this machine's configured cap "
        "{cap} rpm (within the vendor-published maximum)",
    "modal.feed": "feed {feed} mm/min exceeds the {cap} mm/min cap",
    "modal.feed_published":
        "feed {feed} mm/min exceeds the vendor-published maximum "
        "{cap} mm/min (the vendor does not state whether that limit "
        "is per-axis or vector)",
    "modal.feed_cap":
        "feed {feed} mm/min exceeds this machine's configured cap "
        "{cap} mm/min (within the vendor-published maximum)",
    "modal.feed_clamp":
        "feed {feed} mm/min exceeds the firmware axis limit "
        "{clamp} mm/min: the firmware silently clamps it, so the "
        "machine will not execute the feed this file asks for",
    "modal.axis_feed":
        "{axis}-axis feed component {comp} mm/min exceeds the "
        "declared per-axis limit {cap} mm/min",
    "modal.axis_skip":
        "per-axis feed limits are not declared in the config; "
        "per-axis feed components were not checked",
    "modal.spindle_cap_unknown":
        "no confirmed spindle speed cap is declared for this "
        "machine; programmed {rpm} RPM was not checked against "
        "a cap (unknown, not passed)",
    "modal.feed_cap_unknown":
        "no confirmed feed cap is declared for this machine; "
        "programmed feed {feed} mm/min was not checked against "
        "a cap (unknown, not passed)",
    "modal.plunge_contamination":
        "tool {tool}: {count} plunge move(s) into material at up to "
        "F{feed}, far above this tool's own plunge preset F{preset} "
        "in this file; possible modal-F contamination (a generic "
        "fast F stuffed into Z moves)",
    "modal.plunge_no_reference":
        "tool {tool}: plunge feed is uniformly F{feed}; the file "
        "carries no second plunge feed to judge modal-F "
        "contamination against",
    "modal.probe_feed":
        "{count} probe move(s) at up to F{feed}, above the probe "
        "feed ceiling F{cap}; a probe arriving this fast can "
        "overshoot or break the stylus",
    "modal.feedscan_skip_project":
        "project-file input: segments carry operation parameters, "
        "not programmed F words; plunge/probe feed scan skipped",
    "modal.spindle_skip_project":
        "project-file input: no programmed M-code stream, so "
        "spindle/laser state (rotation, laser output, tool "
        "declaration by T/M6) was not checked",
    "modal.kind_unknown":
        "tool {num}: supplement declares unrecognised kind "
        "'{kind}'; treated as unknown kind, not as a cutter",
    "modal.nonrotating_spin":
        "tool {num} is declared kind={kind} (non-rotating "
        "attachment) but spindle rotation is commanded/active "
        "outside laser mode ({count} occurrence(s)); a rotating "
        "attachment can be destroyed or thrown",
    "modal.laser_kind_no_mode":
        "tool {num} is declared kind=laser but rotation is "
        "commanded/active without laser mode (M321) declared "
        "({count} occurrence(s)); if this is laser work, the "
        "mode declaration is missing",
    "modal.laser_power_range":
        "laser mode: {count} S value(s) up to S{rpm} exceed the "
        "0-1 power-fraction range; in laser mode S is a fraction "
        "of full power, not an rpm",
    "modal.laser_rapid_on":
        "laser output on during {count} rapid (G0) travel "
        "move(s); the beam will score a line across the work",
    "modal.laser_tool_change":
        "{count} tool change(s) inside laser mode; the firmware "
        "alarms on tool change in laser mode",
    "modal.laser_left_on":
        "program ends with the laser output still on (no M5)",
    "modal.laser_mode_unclosed":
        "laser mode (M321) is never closed by M322 before the "
        "end of the file",
    "modal.probe_spinning":
        "{count} probe move(s) with the spindle turning; a probe "
        "cycle must run with the spindle stopped",
    "modal.cut_spindle_off":
        "{count} segment(s) cut new material with the spindle "
        "off; a stopped cutter dragged through material can snap",
    "modal.tool_change_spinning":
        "{count} tool change(s) commanded while the spindle is "
        "turning (no M5 first)",
    "modal.spindle_left_on":
        "program ends with the spindle still turning (no M5)",
    "modal.no_tool_decl":
        "no tool declaration (no T/M6) anywhere in the file, yet "
        "it rotates or cuts; a pre-installed tool is legitimate, "
        "but which tool is loaded is unverifiable from the file "
        "-- a redundant tool-change command would double-check "
        "it",
    "modal.no_tool_decl_laser":
        "no tool declaration (no T/M6); laser mode (M321) "
        "declares the attachment class, so this is noted only",
    "modal.no_tool_decl_info":
        "no tool declaration (no T/M6); the file never rotates "
        "or cuts, so this is noted only",
    "modal.no_tool_decl_project":
        "project operation declares no tool identity; which tool "
        "the checks should assume is unverifiable",
    "modal.line_too_long":
        "{count} line(s) exceed the controller's line-length "
        "ceiling (longest {length} bytes compacted, ceiling "
        "{limit}): the play queue's fixed line buffer silently "
        "truncates over-long lines, or the mainboard stops the "
        "job feeding one -- execution will not match this file",
    "modal.line_length_skip":
        "no line-length ceiling declared in the config; "
        "compacted line lengths were not checked",
    "modal.line_skip_project":
        "project-file input: no programmed text lines, so "
        "line-length and console-directive checks were skipped",
    "modal.console_directive":
        "{count} console-only directive(s) in the file "
        "({directives}): $-commands and realtime characters "
        "belong on the console, not in a played program; the "
        "controller runs played lines through the console path, "
        "so their behaviour mid-job is undefined",
    "modal.header_feed_hint":
        "header declares MAXFEEDRATE {declared} mm/min but the "
        "body commands up to {actual} mm/min: the declared "
        "value is a hint only (its semantics are not "
        "established) and caps nothing, but the divergence "
        "suggests the header describes a different preset or "
        "machine than the body was written for",
    "modal.header_time_missing":
        "header carries no usable time estimate (TIME missing "
        "or zero): a provenance signal of a hand-edited file, "
        "a third-party post, or a truncated export",
    "modal.header_cam_unknown":
        "header CAM version missing or unparseable "
        "({version}): writer treated as unknown; no "
        "version-dependent behaviour is assumed",
    "modal.unmodeled_code":
        "{code} x{count}: code the checker does not model and "
        "has not whitelisted as harmless -- its machine-side "
        "effect (motion, offset, or IO) is not simulated, so "
        "verdicts that depend on it may be wrong",
    "modal.unmodeled_more":
        "... and {extra} more unmodeled code(s) ({total} total)",
    "modal.divergent_noop":
        "{code} x{count}: known code with no machine-side "
        "effect on this dialect -- the controller replies ok "
        "and changes nothing, so whatever the file (or the "
        "CAM toggle that emitted it) meant to switch stays "
        "as it was",
    "modal.divergent_m496":
        "{code} with A{a} B{b}: on this dialect the B value "
        "is applied to the A axis and B does not move, so "
        "execution diverges from the file whenever A and B "
        "differ (A=B, as Studio emits, is unaffected)",
    "modal.divergent_override":
        "{code} S{value}: override outside the range the "
        "machine applies ({lo}-{hi}%) -- the value is "
        "silently clamped, so execution runs at a different "
        "override than the file asks for (S0 does not stop "
        "the machine)",
    "modal.divergent_m801":
        "{code} x{count}: output semantics in doubt on this "
        "model -- the code labelled vacuum/dust collection "
        "in CAM drives the control-box fan here, while the "
        "dust-collection output is the external output "
        "(M851); verify which output the job intends",
    "modal.coordinate_uncertain":
        "coordinate-system-changing code the checker does not "
        "apply: position-dependent verdicts from this line on "
        "rest on an origin assumption the file has moved away "
        "from and are uncertain, not clean",
    "modal.move_no_motion_word":
        "first coordinate move arrives before any motion word "
        "(G0/G1/G2/G3): read as rapid by modal default, which "
        "the file never stated",
    "modal.arc_radius_mismatch":
        "arc end radius {r_end} mm differs from start radius "
        "{r_start} mm by more than the {tol} mm tolerance: "
        "controllers error, spiral, or clamp on radius "
        "mismatch, so execution would diverge from the "
        "sampled path",
    "modal.arc_chord_only":
        "{count} arc(s) with no determinable centre (no I/J, "
        "no usable R, or degenerate): only the chord was "
        "checked and the arc bulge is unbounded",
    "modal.wcs_declared":
        "{code} used x{count}; origin declared in file at "
        "X{x} Y{y} Z{z} (recorded, not applied)",
    "modal.wcs_undeclared":
        "{code} used x{count}; origin not declared in file",
    "modal.wcs_origin_outside":
        "{code} declared origin X{x} Y{y} lies outside the "
        "registered reachable box",
    "modal.config_sentinel":
        "config value {path} is sentinel-magnitude "
        "(placeholder-scale, >= 1,000,000): treated as "
        "suspect data, not machine data -- replace it with a "
        "real value or remove it",
    # ---- north overhang ----------------------------------------------
    "north.no_blank":
        "no blank placement given (--blank-north or --blank-polygon); "
        "north-overhang check skipped",
    "north.no_motion": "no motion in file; job table position unknown",
    "north.wire_fail":
        "in the wire band (X >= {xmin}) the blank north edge overhangs "
        "by {over} mm (north edge minus min tool Y {miny}); limit is "
        "{limit} mm (setter cable is the first contact)",
    "north.wall_fail":
        "blank north edge overhangs by {over} mm (north edge minus min "
        "tool Y {miny}); wall limit is {limit} mm",
    "north.warn":
        "north overhang {over} mm is within {band} mm of the {limit} mm "
        "limit",
    "north.info": "north overhang {over} mm vs limit {limit} mm (min tool Y {miny})",
    # ---- gantry fit ---------------------------------------------------
    "gantry.no_obstacles":
        "no declared obstacles (--obstacle / --obstacles-json) and no "
        "blank placement; gantry-fit check skipped",
    "gantry.no_profile":
        "registry carries no gantry profile; gantry-fit check skipped",
    "gantry.top_zero": "{name}: top height {top} mm; nothing above the plate to check",
    "gantry.fail":
        "{name}: X span [{xmin}, {xmax}] does not fit the gantry opening "
        "over its height (top {top} mm): the narrowest clear width in "
        "that range is {w} mm, allowing [{lo}, {hi}]",
    "gantry.east_warn":
        "{name}: east edge {xmax} passes the conservative east warning "
        "line {line} (it still fits the symmetric profile limit {hi})",
    "gantry.fits":
        "{name}: X span [{xmin}, {xmax}] fits the gantry opening over "
        "its height (allowed [{lo}, {hi}])",
    "gantry.above_profile":
        "{name}: top {top} mm is above the measured gantry profile "
        "(data ends at {topz} mm); the part above is unverified",
    # ---- zone overlap -------------------------------------------------
    "overlap.no_obstacles":
        "no declared obstacles (--obstacle / --obstacles-json); "
        "layer-overlap check skipped",
    "overlap.hit":
        "{name}: footprint [{xmin}, {ymin}] x [{xmax}, {ymax}] "
        "intersects the tool-setter avoidance zone [{zx0}, {zy0}] x "
        "[{zx1}, {zy1}] (machine-level zone derived from the registered "
        "setter data) — a per-job obstacle must not be placed inside a "
        "machine forbidden zone",
    "overlap.clear":
        "{count} declared obstacle(s) clear of the machine forbidden zones",
    # ---- spindle box --------------------------------------------------
    "spindle.no_dims":
        "registry carries no spindle-box dimensions; sweep check skipped",
    "spindle.no_motion": "no tool motion in file; nothing sweeps the spindle box",
    "spindle.south_info":
        "the spindle box runs entirely south of the gantry opening (its "
        "north edge is {clear} mm clear of the beam face), so the gantry "
        "profile does not constrain it; box heights above the profile "
        "data ({top} mm) and the housing side clearance are not checked",
    "spindle.no_station":
        "registry carries no gantry-station geometry; whether the gantry "
        "profile constrains the spindle box is undetermined and that "
        "region is not checked",
    "spindle.tier1_info":
        "T{num}: spindle-box stickout {stick} mm — tier 1, recorded "
        "value ({source}{extra})",
    "spindle.tier1_measured_note":
        "; the library value is the user-measured value for this tool",
    "spindle.detail_recorded": "recorded stickout from {source}",
    "spindle.setter_hit":
        "spindle box bottom ({bottom} mm above the plate, T{num} "
        "stickout {stick} mm) is below the tool-setter top ({top} mm) "
        "while the box footprint overlaps the setter zone",
    "spindle.band_hit":
        "spindle box X span [{fx0}, {fx1}] does not fit the gantry "
        "opening over the box height band {lo}..{hi} mm (allowed "
        "[{alo}, {ahi}])",
    "spindle.tier2_info":
        "T{num}: spindle-box stickout is an estimate, {formula} mm — "
        "tier 2, collar formula ({detail}); the registered estimate "
        "tolerance ±{tol} mm is applied to every verdict for this tool",
    "spindle.setter_certain":
        "spindle box bottom (estimated {bottom} mm above the plate, "
        "T{num} formula stickout {formula} mm) is below the tool-setter "
        "top ({top} mm) even at the tolerance end nearest safety "
        "(+{tol} mm) while the box footprint overlaps the setter zone",
    "spindle.setter_near":
        "spindle box bottom over the tool setter is an estimate, within "
        "tolerance of the limit: estimated bottom {bottom} mm vs setter "
        "limit {limit} mm (setter top {top} mm + margin {margin} mm), "
        "tolerance ±{tol} mm — record a measured stickout for T{num} to "
        "settle it",
    "spindle.more_near":
        "... and {extra} more segments where the estimated box bottom "
        "is within tolerance of the setter limit",
    "spindle.band_certain":
        "spindle box X span [{fx0}, {fx1}] (T{num}, formula stickout "
        "{formula} mm) does not fit the gantry opening at any height of "
        "the tolerance-widened box height band {lo}..{hi} mm (widest "
        "allowed [{alo}, {ahi}])",
    "spindle.band_near":
        "T{num}: spindle-box fit against the gantry profile is an "
        "estimate, within tolerance of the limit — the tolerance-widened "
        "height band neither proves the fit nor proves a clash; record "
        "a measured stickout to settle it",
    "spindle.no_data":
        "T{num}: spindle-box sweep unverified — no stickout or flute "
        "length is recorded for this tool in the library or the file "
        "header, so the box bottom height is unknown",
    "spindle.detail_none":
        "no stickout recorded, no formula data, no flute length",
    "spindle.detail_bound":
        "flute length {flute} mm as a lower bound on stickout",
    "spindle.never_overlaps":
        "T{num}: the spindle-box footprint never overlaps the "
        "tool-setter zone for this tool, so its unrecorded stickout "
        "cannot cause a setter collision (tier 3 not needed)",
    "spindle.bound_warn":
        "T{num}: spindle-box clearance over the tool setter unverified "
        "— stickout is not recorded; even the flute-length lower bound "
        "puts the box bottom at {bound} mm, below the setter top "
        "({top} mm)",
    "spindle.bound_proven":
        "T{num}: spindle-box clearance over the tool setter proven by "
        "the flute-length lower bound (tier 3: flute {flute} mm); the "
        "stickout itself is unrecorded",
    "spindle.gantry_unverified_tier3":
        "T{num}: spindle-box fit against the gantry profile is "
        "unverified — only the flute-length lower bound is known "
        "(tier 3), so the box height band cannot be determined; "
        "record a measured stickout to settle it",
    "spindle.unattributed":
        "{count} motion segment(s) carry no tool number, so the "
        "spindle-box sweep could not be judged for them",
    # ---- parser / library --------------------------------------------
    "lib.snapshot":
        "repository snapshot {name} (dated {date}; confirmed current baseline)",
    "lib.live": "live application database at {path}",
    "lib.explicit": "database given on command line: {path}",
    # ---- CLI ----------------------------------------------------------
    "cli.description":
        "Pre-flight check of an NC program against a measured machine envelope.",
    "cli.help.file": "NC file to check",
    "cli.help.config":
        "machine registry: a plugin id, a plugin file, or a plain "
        "registry JSON (legacy alias of --machine)",
    "cli.help.machine":
        "machine plugin: a plugin id (unit or model), a plugin file "
        "path, or a plain registry JSON (default: auto-match against "
        "the file's declared machine, else the single discovered "
        "unit plugin, else the shipped fallbacks)",
    "cli.help.units_dir":
        "directory holding unit plugins (default: NCCHECK_UNITS_DIR, "
        "else the shipped config/units)",
    "cli.help.db": "tool/material library database (default: auto-discovered)",
    "cli.help.stock":
        "stock thickness in mm (default: file header, then library material spec)",
    "cli.help.skin":
        "allowed plunge-through allowance in mm (default: registry value)",
    "cli.help.margin":
        "extra margin around the tool-setter zone in mm (default: registry value)",
    "cli.help.blank_north": "blank north edge, plate-frame Y",
    "cli.help.blank_east": "blank east edge, plate-frame X",
    "cli.help.blank_west": "blank west edge, plate-frame X (default 0)",
    "cli.help.blank_polygon":
        "JSON file with the blank outline as [[x, y], ...] in plate coordinates",
    "cli.help.min_tool_y":
        "job's minimum tool-centre Y (default: taken from the file)",
    "cli.help.obstacle":
        "a declared fixture/obstacle: plate-frame footprint plus its top "
        "height above the plate; repeatable",
    "cli.help.obstacles_json":
        "JSON file with a list of obstacles: [{{\"name\": ..., \"xmin\": "
        "..., \"ymin\": ..., \"xmax\": ..., \"ymax\": ..., \"top\": ...}}]",
    "cli.help.gantry_margin":
        "extra margin inside the gantry profile in mm (default: registry value)",
    "cli.help.tool_oal":
        "per-tool overall-length supplement JSON for the formula stickout "
        "tier (default: tool-oal.private.json beside the registry config, "
        "when present)",
    "cli.help.lang":
        "output language: en or zh (default: NCCHECK_LANG, else en)",
    "cli.help.list_supported":
        "list supported machine models by vendor (with vendor "
        "websites) and exit; no file is checked",
    "supported.title": "Supported machine models",
    "supported.disclaimer":
        "Vendor links are listed with thanks for the published "
        "data this checker relies on; listing is not an "
        "endorsement by, or a partnership with, any vendor.",
    "cli.help.place_x":
        "project files (.mks/.prj): plate-frame X of the stock's "
        "lower-left corner; enables the plate-frame checks (with "
        "--place-y)",
    "cli.help.place_y":
        "project files (.mks/.prj): plate-frame Y of the stock's "
        "lower-left corner; enables the plate-frame checks (with "
        "--place-x)",
    "cli.place_pair_error": "--place-x and --place-y must be given together",
    "cli.place_nc_error":
        "--place-x/--place-y apply to project files (.mks/.prj) only",
    "cli.stock_project": "project file stock block",
    "cli.line_project": "  project          : {setups} setup(s), {ops} operation(s)",
    "cli.op_header":
        "--- setup '{setup}', operation '{op}' (type {type}, tool {tool}) ---",
    "cli.cross_op_header": "--- across operations ---",
    "cli.stock_none": "not provided",
    "cli.stock_cli": "command line --stock-thickness",
    "cli.stock_header": "file header stock",
    "cli.stock_library": "library material spec '{name}' ({table})",
    "cli.stock_note":
        "command-line stock thickness {cli} mm differs from the file "
        "header ({header} mm); command line wins",
    "cli.obstacle_error": "--obstacle {raw!r}: expected XMIN,YMIN,XMAX,YMAX,TOP",
    "cli.line_machine": "  machine registry : {name} ({file})",
    "cli.line_db": "  tool/material db : {value}",
    "cli.line_oal": "  tool OAL suppl.  : {value}",
    "cli.line_stock": "  stock thickness  : {value} ({source})",
    "cli.line_frame": "  coordinate frame : {value}",
    "cli.value.not_found": "NOT FOUND",
    "cli.value.none": "none",
    "cli.value.unknown": "unknown",
    "cli.frame_plate": "plate frame (Studio CAM header)",
    "cli.frame_unverified": "unverified (no header)",
    "cli.note": "  note: {note}",
    "cli.parse_note": "  parse note: {note}",
    "cli.finding_loc": " (line {line})",
    "cli.verdict": "verdict: {verdict}",
    "cli.line_identity": "  machine identity : {identity} (parameters: {source})",
    "cli.line_plugins": "  plugins          : {chain}",
    "cli.line_binding": "  model binding    : {note}",
    "plugin.binding_inherited":
        "declared model {declared} — inherited from model plugin {model}",
    "plugin.binding_standalone":
        "declared model {declared} — no public model plugin found; "
        "standalone (no inherited layer)",
    "plugin.binding_model_only": "model plugin {model} only (no unit layer)",
    # ---- run-log audit --------------------------------------------------
    "audit.description":
        "Audit a compiled Studio MDI run log against the machine "
        "registry (TL0 series, G54 statements, PRB readings, alarm "
        "events).",
    "audit.help.file": "run log file (compiled Markdown) to audit",
    "audit.help.machine":
        "machine plugin: a plugin id, a plugin file, or a plain "
        "registry JSON (alias of --config)",
    "audit.help.tl0_out":
        "write the anchor-converted stickout evidence JSON to this path",
    "audit.line_extracted":
        "  extracted        : {tl0} TL0 reading(s) / {tools} tool(s), "
        "{g54} G54 statement(s), {prb} PRB reading(s), {alarms} alarm "
        "event(s)",
    "audit.tl0_header": "TL0 series:",
    "audit.tl0_entry": "  T{tool}: {value} mm ({when})",
    "audit.when_unknown": "date unknown",
    "audit.drift":
        "T{tool}: TL0 changed by {delta} mm across sessions "
        "({v1} mm at {w1} -> {v2} mm at {w2}), beyond the "
        "{threshold} mm threshold; the tool seating has likely changed",
    "audit.g54_mismatch":
        "logged G54 X/Y ({x}, {y}) differs from the registry G54 "
        "({rx}, {ry}); the registry may be stale - re-measure before "
        "trusting any check result",
    "audit.g54_ok":
        "all {n} logged G54 X/Y statement(s) match the registry G54",
    "audit.prb_outside":
        "PRB machine ({mx}, {my}) converts to plate ({px}, {py}), "
        "outside the reachable box X[{xmin}, {xmax}] Y[{ymin}, {ymax}] "
        "with margin {margin} mm; the registered box or G54 is "
        "falsified by this run",
    "audit.prb_ok":
        "all {n} PRB reading(s) fall inside the reachable box in "
        "plate frame",
    "audit.alarm": "alarm event{session_part}: {text}",
    "audit.undated_tl0":
        "T{tool}: {count} TL0 reading(s) carry no date; an undated "
        "reading never wins the latest-reading selection over a "
        "dated one",
    "audit.anchor_absent":
        "no tl0_anchor recorded in the registry: TL0 values are "
        "consistency-only until a one-tool anchor (tool number, its "
        "TL0, its physically measured stickout) is recorded",
    "audit.anchor_header":
        "stickout conversion (anchor T{tool}: TL0 {tl0} mm = stickout "
        "{stickout} mm; offset K = {k} mm):",
    "audit.stickout_entry":
        "  T{tool}: TL0 {tl0} mm ({when}) -> stickout {stickout} mm",
    "audit.tl0_out_written": "  stickout evidence written: {path}",
    "audit.tl0_out_no_anchor":
        "  --tl0-out ignored: no tl0_anchor in the registry, so there "
        "is no stickout conversion to write",
    # ---- machine identity ----------------------------------------------
    "identity.unknown":
        "unknown (the config declares no machine identity)",
    "identity.source.measured": "measured on this unit",
    "identity.source.vendor": "vendor-published",
    "identity.source.example": "example placeholders",
    "identity.source.unknown": "source not stated",
    "identity.not_declared":
        "the file declares no machine identity; which machine the "
        "registry parameters belong to was not verified against it",
    "identity.registry_unknown":
        "the file declares machine '{declared}', but the registry "
        "config declares no machine identity; its parameters cannot "
        "be bound to a machine",
    "identity.mismatch":
        "file declares machine '{declared}', but the registry "
        "parameters belong to '{registry}' (mismatch: {fields}); "
        "these parameters may not describe the machine this file "
        "was made for",
    "identity.match":
        "file declares machine '{declared}'; it matches the machine "
        "the registry parameters belong to ('{registry}')",
    "identity.variant_unverifiable":
        "the registry parameters are for the '{variant}' variant, "
        "but this file's format does not distinguish variants (a "
        "Z1 Pro declares the same machine name as a Z1), so the "
        "variant was not compared",
    # ---- project files (.mks / .prj) ----------------------------------
    "title.project_data": "Project data (Makera Studio project)",
    "title.stock_bounds": "Toolpath inside stock outline",
    "title.tool_consistency": "Tool-number consistency across operations",
    "mks.coverage_note":
        "project-stage check: the stored project geometry covers "
        "cutting and near-surface motion only; rapid traverses at safe "
        "height are not stored in a project file and there is no "
        "rapid/feed distinction. The exported NC program remains the "
        "ground truth",
    "mks.stock_spec_info":
        "stock block (what CAM used) is {l} x {w} x {h} mm, but the "
        "material spec '{name}' says {sl} x {sw} x {sh} mm; the stock "
        "block governs",
    "mks.machine_block_info":
        "the project's machine block claims max feed {feed} / max rpm "
        "{rpm}, but operation '{op}' runs at feed {ofeed} / rpm "
        "{orpm}; the machine block is untrusted data and never sets "
        "limits -- the machine registry governs",
    "mks.extra_roots":
        "the scene holds {roots} setup roots for {setups} project "
        "setup(s) (pages accumulate in the scene); all links were "
        "joined by UUID",
    "mks.unknown_type":
        "operation '{op}': unknown path type {type}; its parameters "
        "were checked and its geometry treated as generic cutting "
        "motion",
    "mks.no_tool":
        "operation '{op}': no tool declared (the tools list is "
        "empty); tool-dependent checks are unverified for this "
        "operation",
    "mks.no_geometry":
        "operation '{op}': no computed toolpath geometry is stored; "
        "geometry checks degrade to the declared depth parameters",
    "mks.missing_nodes":
        "operation '{op}': {missing} of {total} toolpath node links "
        "do not resolve to stored geometry; the stored geometry is "
        "incomplete and the missing part was not checked",
    "mks.nonfinite_vertices":
        "operation '{op}': {count} stored toolpath vertices are "
        "non-finite (NaN/Inf) and were dropped with their segment "
        "pairs; the stored geometry is incomplete",
    "mks.duplicate_uuid":
        "operation '{op}': {count} scene UUID(s) occur more than "
        "once ({uuids}); the first occurrence was joined, so the "
        "geometry may not be the one the operation references",
    "mks.index_mismatch":
        "operation '{op}': {count} toolpath node(s) carry an index "
        "blob that does not describe the stored vertices (count, "
        "range, or draw mode); those vertices were read in stored "
        "order, so the geometry may be misaligned",
    "mks.mode_mismatch":
        "operation '{op}': {count} toolpath node(s) declare a draw "
        "mode other than GL_LINES; the vertices were still read as "
        "consecutive line pairs, so the geometry may be misaligned",
    "mks.zmin_mismatch":
        "operation '{op}': the stored toolpath reaches Z {zmin} mm "
        "but the declared end depth is {depth} mm (difference "
        "{diff} mm); the stored geometry governs",
    "mks.flat_geometry":
        "operation '{op}': the stored geometry is flat (no cutting "
        "depth); depth checks are not applicable",
    "mks.skip_no_placement":
        "stock placement on the plate was not provided "
        "(--place-x/--place-y); plate-frame checks cannot run for "
        "project files",
    "mks.skip_flipped":
        "non-first setup (flipped side): plate-frame checks are not "
        "applicable; only parameter and stock-relative checks ran",
    "mks.skip_no_geometry":
        "no stored toolpath geometry; plate-frame checks cannot run",
    "mks.bounds_hit":
        "toolpath reaches ({x}, {y}) mm, outside the stock outline "
        "{l} x {w} mm by more than the tool radius ({r} mm)",
    "mks.bounds_no_stock":
        "stock dimensions are not recorded in the project; the "
        "stock-outline check is skipped",
    "mks.bounds_info":
        "all toolpath points lie inside the stock outline "
        "{l} x {w} mm (tool radius allowed)",
    "consistency.fail":
        "tool number T{num} is bound to different tools across "
        "operations: {detail}",
    "consistency.detail_item": "operation '{op}' uses {ident}",
    "consistency.ok":
        "tool numbers are consistent across all operations",
}

_ZH = {
    # ---- check titles -------------------------------------------------
    "title.travel_box": "刀心位于可达盒内",
    "title.setter_zone": "对刀仪禁区（3D 刀刃扫掠）",
    "title.z_floor": "Z 地板（不捅穿）",
    "title.tool_data": "刀具数据与刀库核对",
    "title.modal": "单位、F 值扫描与主轴/进给上限",
    "title.north": "坯料北缘与北墙",
    "title.gantry_fit": "声明障碍物与龙门剖面（3D）",
    "title.zone_overlap": "声明障碍物与机器禁区",
    "title.spindle_box": "主轴总成扫掠（3D 移动障碍）",
    "title.machine_identity": "机器身份与登记册参数归属",
    # ---- shared fragments --------------------------------------------
    "word.cutting": "进给",
    "word.rapid": "快移",
    "summary.more": "……另有 {extra} 处{label}（共 {total} 处）",
    "label.out_of_box": "出盒移动",
    "label.disc_overhang": "刀盘外伸移动",
    "label.setter_column": "对刀仪柱体相交",
    "label.zone_intrusions": "侵入禁区",
    "label.rapid_zone": "低空快移穿越禁区",
    "label.spindle_setter": "主轴盒/对刀仪相交",
    "label.spindle_gantry": "主轴盒/龙门剖面冲突",
    "label.spindle_setter_certain": "主轴盒/对刀仪碰撞（在估算容差下确定）",
    "label.arc_mismatch": "半径不一致圆弧",
    "label.config_sentinel": "哨兵量级 config 值",
    "label.spindle_gantry_certain": "主轴盒/龙门剖面冲突（在估算容差下确定）",
    "name.blank": "坯料",
    "name.blank_polygon": "坯料（来自多边形）",
    "name.obstacle_n": "障碍物 {n}",
    # ---- formula stickout tier ---------------------------------------
    "formula.inconsistent_flute":
        "T{num}：公式估算 stickout {est} mm（{entry}，套环尾长 {tail} mm，"
        "来自机器登记册）不大于已记录的刃长 {flute} mm；数据自相矛盾，"
        "该估算不采用",
    "formula.not_positive":
        "T{num}：公式估算 stickout {est} mm 非正数（{entry}，套环尾长 "
        "{tail} mm，来自机器登记册）；该估算不采用",
    "formula.detail": "{entry}；套环尾长 {tail} mm，来自机器登记册 '{name}'",
    "supp.oal": "总长 {oal} mm{src}",
    "supp.oal_src": "（{source}）",
    "supp.kind_only": "kind={kind} 声明，无总长{src}",
    # ---- tool data ----------------------------------------------------
    "tools.none": "本文件未声明或使用任何刀具",
    "tools.no_db": "T{num}：无可用刀具数据库；刀具数据未核实（使用文件头数值）",
    "tools.not_found": "T{num}：刀库中未找到；刀具数据未核实",
    "tools.name_mismatch": "T{num}：文件头刀名 '{header}' 与刀库条目 '{lib}' 不符",
    "tools.dia_mismatch":
        "T{num}：文件头直径 {header} mm 与刀库切削直径 {lib} mm（{name}）不符",
    "tools.all_verified": "全部刀具已与刀库核对无误",
    # ---- travel box ---------------------------------------------------
    "travel.no_motion": "文件中无运动",
    "travel.outside": "刀心（{x}, {y}）超出可达盒 X[{xmin}, {xmax}] Y[{ymin}, {ymax}]",
    "travel.disc_overhang":
        "刀盘（r={r}）伸出刀心行程盒；齐平加工时属正常，但请确认外伸区域无障碍",
    "travel.unverified_frame":
        "首个移动前无实质机器文件头：坐标系未核实；盒结果按板架坐标处理（G53 行已换算）",
    "travel.unknown_radius":
        "{count} 段移动的刀径未知，其刀盘伸出行程盒与否无法判定（半径未按零假设）",
    # ---- setter zone --------------------------------------------------
    "setter.span": "本段刀尖距板面 {lo}..{hi} mm",
    "setter.column_hit":
        "{kind}移动：刀刃扫掠体与对刀仪柱体相交（中心 {cx}, {cy}；包络半径 "
        "{radius} mm），此时{span}",
    "setter.zone_hit":
        "{kind}移动使刀刃进入对刀仪避让区，此时{span}（禁区顶 {top} mm + 余量 {margin} mm）",
    "setter.no_height": "刀尖高度未知（未提供坯厚且无机器坐标 Z）；禁区检查跳过",
    "setter.unknown_radius":
        "{count} 段低位移动的刀径未知；其刀刃半径按零计，刀盘边缘与对刀仪禁区"
        "相交与否未核实",
    # ---- Z floor ------------------------------------------------------
    "zfloor.no_stock":
        "坯厚未知（无 --stock-thickness、无文件头、无刀库材料规格）；地板检查跳过",
    "zfloor.no_cut": "无已知 Z 的切削移动",
    "zfloor.fail": "最深切削（Z {z}）穿过坯底 {depth} mm；允许量为 {skin} mm",
    "zfloor.warn":
        "最深切削（Z {z}）在切口下只剩 {remaining} mm，少于标准留皮 {skin} mm；"
        "预计会捅穿到下一层",
    "zfloor.info": "最深切削（Z {z}）在切口下留 {remaining} mm",
    # ---- modal --------------------------------------------------------
    "modal.g20": "文件声明英寸单位（G20）；应为 mm",
    "modal.no_mm": "未找到 mm 声明（无 G21、无文件头单位）；按 mm 处理",
    "modal.laser": "激光模式（M321）：铣头的主轴转速/进给上限不适用",
    "modal.spindle": "主轴转速 {rpm} rpm 超过上限 {cap} rpm",
    "modal.spindle_published":
        "主轴转速 {rpm} rpm 超过厂商公布上限 {cap} rpm",
    "modal.spindle_cap":
        "主轴转速 {rpm} rpm 超过本机配置上限 {cap} rpm"
        "（未超厂商公布上限）",
    "modal.feed": "进给 {feed} mm/min 超过上限 {cap} mm/min",
    "modal.feed_published":
        "进给 {feed} mm/min 超过厂商公布上限 {cap} mm/min"
        "（厂商未声明该上限是逐轴还是向量）",
    "modal.feed_cap":
        "进给 {feed} mm/min 超过本机配置上限 {cap} mm/min"
        "（未超厂商公布上限）",
    "modal.feed_clamp":
        "进给 {feed} mm/min 超过固件轴速限 {clamp} mm/min："
        "固件会静默钳制，机器实际执行的进给与文件要求不一致",
    "modal.axis_feed":
        "{axis} 轴进给分量 {comp} mm/min 超过声明的逐轴上限 "
        "{cap} mm/min",
    "modal.axis_skip":
        "配置未声明逐轴进给上限；逐轴进给分量未查",
    "modal.spindle_cap_unknown":
        "本机未声明已确认的主轴转速上限；编程 {rpm} RPM 未对"
        "上限检查（未知，不是通过）",
    "modal.feed_cap_unknown":
        "本机未声明已确认的进给上限；编程进给 {feed} mm/min "
        "未对上限检查（未知，不是通过）",
    "modal.plunge_contamination":
        "刀 {tool}：{count} 段下刀进料速度高达 F{feed}，远高于"
        "本文件内该刀自身的下刀预设 F{preset}；疑似模态 F 污染"
        "（通用快速 F 被塞进 Z 向移动）",
    "modal.plunge_no_reference":
        "刀 {tool}：下刀进给全程一致为 F{feed}；文件内无第二种"
        "下刀进给可作模态 F 污染的对照基准",
    "modal.probe_feed":
        "{count} 段探针移动速度高达 F{feed}，超过探针进给上限 "
        "F{cap}；探针以此速度到达可能过冲或撞断测针",
    "modal.feedscan_skip_project":
        "工程文件输入：段流携带工序参数而非编程 F 字；"
        "下刀/探针 F 扫描跳过",
    "modal.spindle_skip_project":
        "工程文件输入：无编程 M 码流，主轴/激光状态（转动、"
        "激光输出、T/M6 刀具声明）未查",
    "modal.kind_unknown":
        "刀 {num}：补充文件声明了无法识别的 kind「{kind}」；"
        "按未知类别处理，不按刀具读",
    "modal.nonrotating_spin":
        "刀 {num} 声明为 kind={kind}（非旋转附件），却在激光"
        "模式外被命令/处于主轴转动状态（{count} 处）；附件转"
        "起来可能损坏或飞出",
    "modal.laser_kind_no_mode":
        "刀 {num} 声明为 kind=laser，却在未声明激光模式"
        "（M321）的情况下被命令/处于转动状态（{count} 处）；"
        "若这是激光作业，缺了模式声明",
    "modal.laser_power_range":
        "激光模式：{count} 个 S 值高达 S{rpm}，超出 0–1 功率"
        "分数范围；激光模式下 S 是满功率的分数，不是转速",
    "modal.laser_rapid_on":
        "激光输出开着时有 {count} 段快速（G0）移动；光束会在"
        "工件上划出一道线",
    "modal.laser_tool_change":
        "激光模式内有 {count} 次换刀；固件在激光模式下换刀"
        "会报警",
    "modal.laser_left_on":
        "程序结束时激光输出仍开着（无 M5）",
    "modal.laser_mode_unclosed":
        "激光模式（M321）在文件结束前从未被 M322 关闭",
    "modal.probe_spinning":
        "{count} 段探针移动时主轴在转；探针循环必须在主轴"
        "停转时运行",
    "modal.cut_spindle_off":
        "{count} 段在主轴停转时切入新料；停转的刀具被拖过"
        "材料可能断刀",
    "modal.tool_change_spinning":
        "{count} 次换刀在主轴转动时被命令（未先 M5）",
    "modal.spindle_left_on":
        "程序结束时主轴仍在转（无 M5）",
    "modal.no_tool_decl":
        "全文件无刀具声明（无 T/M6），却有转动或切削；预装"
        "刀具是合法工作流，但装的是哪把刀从文件里不可验——"
        "加一条冗余换刀指令可作双重核对",
    "modal.no_tool_decl_laser":
        "无刀具声明（无 T/M6）；激光模式（M321）已声明附件"
        "类别，仅作记录",
    "modal.no_tool_decl_info":
        "无刀具声明（无 T/M6）；文件从不转动也不切削，仅作"
        "记录",
    "modal.no_tool_decl_project":
        "工程工序未声明刀具身份；检查应假设哪把刀不可验",
    "modal.line_too_long":
        "{count} 行超过控制器的行长上限（压缩后最长 {length} "
        "字节，上限 {limit}）：播放队列的定长行缓冲会静默截断"
        "超长行，或主板供数时直接停 job——执行结果将与本文件"
        "不一致",
    "modal.line_length_skip":
        "config 未声明行长上限；压缩后行长未检查",
    "modal.line_skip_project":
        "工程文件输入：无程序文本行，行长与控制台指令检查跳过",
    "modal.console_directive":
        "文件中含 {count} 条控制台专属指令（{directives}）："
        "$ 命令与实时字符属于控制台、不属于播放程序；控制器"
        "经控制台路径执行播放行，其在 job 中途的行为未定义",
    "modal.header_feed_hint":
        "表头声明 MAXFEEDRATE {declared} mm/min，但正文命令"
        "最高 {actual} mm/min：声明值仅作 hint（语义未证、"
        "不作上限），但背离提示表头与正文可能来自不同预设"
        "或机型",
    "modal.header_time_missing":
        "表头无可用时间估计（TIME 缺失或为零）：手改文件、"
        "第三方后处理或截断导出的出处信号",
    "modal.header_cam_unknown":
        "表头 CAM 版本缺失或不可解析（{version}）：写入方"
        "按未知处理，不假设任何版本相关行为",
    "modal.unmodeled_code":
        "{code} x{count}：检查器未建模、也未列入已知无害"
        "白名单的码——其机器侧效应（运动/偏移/IO）未被"
        "模拟，依赖它的结论可能错误",
    "modal.unmodeled_more":
        "……另有 {extra} 个未建模码（共 {total} 个）",
    "modal.divergent_noop":
        "{code} x{count}：已知码，但在本方言下机器侧无动作"
        "——控制器回 ok 且什么都不改，文件（或发出它的 CAM"
        "开关）想切换的状态保持原样",
    "modal.divergent_m496":
        "{code} 带 A{a} B{b}：在本方言下 B 值被施加到 A 轴、"
        "B 轴不动，A 与 B 不同时执行即偏离文件（Studio 发的"
        " A=B 不受影响）",
    "modal.divergent_override":
        "{code} S{value}：倍率超出机器实际应用范围"
        "（{lo}–{hi}%）——数值被静默钳制，实际倍率与文件"
        "所求不同（S0 不会停机）",
    "modal.divergent_m801":
        "{code} x{count}：本机型输出语义存疑——CAM 标为"
        "集尘/真空的码在此驱动控制盒风扇，集尘输出本身是"
        "外部输出（M851）；请确认 job 想要的到底是哪一路",
    "modal.coordinate_uncertain":
        "检查器不应用的坐标系变更码：自此行起的位置相关"
        "结论建立在文件已偏离的原点假设上，不确定、非干净"
        "通过",
    "modal.move_no_motion_word":
        "首个坐标移动出现在任何运动词（G0/G1/G2/G3）之前："
        "按模态默认读作快移，文件并未声明",
    "modal.arc_radius_mismatch":
        "圆弧终点半径 {r_end} mm 与起点半径 {r_start} mm "
        "之差超过 {tol} mm 容差：控制器对半径不一致会"
        "报警、螺旋或钳制，执行将偏离采样路径",
    "modal.arc_chord_only":
        "{count} 条无可定圆心的圆弧（无 I/J、无可用 R 或"
        "退化）：只检查了弦长，弧的凸出部分无界",
    "modal.wcs_declared":
        "{code} 使用 x{count}；原点在文件中声明为 "
        "X{x} Y{y} Z{z}（仅记录、不应用）",
    "modal.wcs_undeclared":
        "{code} 使用 x{count}；原点未在文件中声明",
    "modal.wcs_origin_outside":
        "{code} 声明原点 X{x} Y{y} 位于登记可达盒之外",
    "modal.config_sentinel":
        "config 值 {path} 为哨兵量级（占位规模，>= "
        "1,000,000）：按可疑数据处理、非机器数据——请换"
        "真实值或删除",
    # ---- north overhang ----------------------------------------------
    "north.no_blank": "未给出坯料摆放（--blank-north 或 --blank-polygon）；北悬出检查跳过",
    "north.no_motion": "文件中无运动；工件在台面上的位置未知",
    "north.wire_fail":
        "在电线带内（X >= {xmin}），坯料北缘悬出 {over} mm（北缘减最小刀位 Y "
        "{miny}）；限值为 {limit} mm（对刀仪电线是最先接触物）",
    "north.wall_fail":
        "坯料北缘悬出 {over} mm（北缘减最小刀位 Y {miny}）；北墙限值为 {limit} mm",
    "north.warn": "北悬出 {over} mm，距 {limit} mm 限值不足 {band} mm",
    "north.info": "北悬出 {over} mm，限值 {limit} mm（最小刀位 Y {miny}）",
    # ---- gantry fit ---------------------------------------------------
    "gantry.no_obstacles": "无声明障碍物（--obstacle / --obstacles-json）且无坯料摆放；龙门适配检查跳过",
    "gantry.no_profile": "登记册无龙门剖面数据；龙门适配检查跳过",
    "gantry.top_zero": "{name}：顶高 {top} mm；板面以上无可检查部分",
    "gantry.fail":
        "{name}：X 跨度 [{xmin}, {xmax}] 在其高度内装不进龙门开口（顶高 {top} mm）："
        "该高度段最窄净宽为 {w} mm，允许范围 [{lo}, {hi}]",
    "gantry.east_warn":
        "{name}：东缘 {xmax} 越过保守东侧告警线 {line}（仍在对称剖面限值 {hi} 内）",
    "gantry.fits": "{name}：X 跨度 [{xmin}, {xmax}] 在其高度内可装进龙门开口（允许 [{lo}, {hi}]）",
    "gantry.above_profile": "{name}：顶高 {top} mm 高于实测龙门剖面（数据到 {topz} mm 为止）；以上部分未核实",
    # ---- zone overlap -------------------------------------------------
    "overlap.no_obstacles": "无声明障碍物（--obstacle / --obstacles-json）；分层重叠检查跳过",
    "overlap.hit":
        "{name}：足印 [{xmin}, {ymin}] x [{xmax}, {ymax}] 与对刀仪避让区 "
        "[{zx0}, {zy0}] x [{zx1}, {zy1}] 相交（机器级禁区，由登记的对刀仪数据派生）"
        "——每单障碍物不得放进机器禁区",
    "overlap.clear": "{count} 个声明障碍物均未侵入机器禁区",
    # ---- spindle box --------------------------------------------------
    "spindle.no_dims": "登记册无主轴盒尺寸；扫掠检查跳过",
    "spindle.no_motion": "文件中无刀具运动；主轴盒无扫掠",
    "spindle.south_info":
        "主轴盒整体在龙门开口以南运行（其北缘距横梁南面 {clear} mm），故龙门剖面"
        "不约束它；剖面数据以上（{top} mm）的盒高与机壳侧间隙未检查",
    "spindle.no_station":
        "登记册无龙门工位几何；龙门剖面是否约束主轴盒无法判定，该区域未检查",
    "spindle.tier1_info": "T{num}：主轴盒 stickout {stick} mm —— 第 1 层，记录值（{source}{extra}）",
    "spindle.tier1_measured_note": "；库值即用户为该刀实测的值",
    "spindle.detail_recorded": "记录的 stickout，来自{source}",
    "spindle.setter_hit":
        "主轴盒底（距板面 {bottom} mm，T{num} stickout {stick} mm）低于对刀仪顶"
        "（{top} mm），且盒足印与对刀仪禁区重叠",
    "spindle.band_hit":
        "主轴盒 X 跨度 [{fx0}, {fx1}] 在盒高带 {lo}..{hi} mm 内装不进龙门开口"
        "（允许 [{alo}, {ahi}]）",
    "spindle.tier2_info":
        "T{num}：主轴盒 stickout 为估算值 {formula} mm —— 第 2 层，套环公式"
        "（{detail}）；登记的估算容差 ±{tol} mm 适用于该刀的全部判定",
    "spindle.setter_certain":
        "主轴盒底（估算距板面 {bottom} mm，T{num} 公式 stickout {formula} mm）"
        "即使在最靠近安全一侧的容差端（+{tol} mm）仍低于对刀仪顶（{top} mm），"
        "且盒足印与对刀仪禁区重叠",
    "spindle.setter_near":
        "对刀仪上方的主轴盒底为估算值，落在限值容差带内：估算盒底 {bottom} mm，"
        "对刀仪限值 {limit} mm（对刀仪顶 {top} mm + 余量 {margin} mm），容差 "
        "±{tol} mm —— 为 T{num} 记录实测 stickout 即可定案",
    "spindle.more_near": "……另有 {extra} 段的估算盒底落在对刀仪限值的容差带内",
    "spindle.band_certain":
        "主轴盒 X 跨度 [{fx0}, {fx1}]（T{num}，公式 stickout {formula} mm）在"
        "容差加宽的盒高带 {lo}..{hi} mm 的任何高度都装不进龙门开口（最宽允许 "
        "[{alo}, {ahi}]）",
    "spindle.band_near":
        "T{num}：主轴盒与龙门剖面的适配为估算结论，落在限值容差带内——容差加宽的"
        "高度带既不能证明适配、也不能证明冲突；记录实测 stickout 即可定案",
    "spindle.no_data":
        "T{num}：主轴盒扫掠未核实——刀库与文件头均未记录该刀的 stickout 或刃长，"
        "盒底高度未知",
    "spindle.detail_none": "无 stickout 记录、无公式数据、无刃长",
    "spindle.detail_bound": "以刃长 {flute} mm 作为 stickout 的下界",
    "spindle.never_overlaps":
        "T{num}：该刀的主轴盒足印从不与对刀仪禁区重叠，故其未记录的 stickout "
        "不可能造成对刀仪碰撞（无需第 3 层）",
    "spindle.bound_warn":
        "T{num}：对刀仪上方的主轴盒间隙未核实——stickout 未记录；即使按刃长下界，"
        "盒底也在 {bound} mm，低于对刀仪顶（{top} mm）",
    "spindle.bound_proven":
        "T{num}：对刀仪上方的主轴盒间隙已由刃长下界证明（第 3 层：刃长 {flute} mm）；"
        "stickout 本身未记录",
    "spindle.gantry_unverified_tier3":
        "T{num}：主轴盒与龙门剖面的适配未核实——只知刃长下界（第 3 层），"
        "盒高带无法确定；记录实测 stickout 即可定案",
    "spindle.unattributed":
        "{count} 段运动没有刀号，其主轴盒扫掠无法判定",
    # ---- parser / library --------------------------------------------
    "lib.snapshot": "仓库快照 {name}（日期 {date}；已确认的现行基线）",
    "lib.live": "应用程序实时数据库，位于 {path}",
    "lib.explicit": "命令行给定的数据库：{path}",
    # ---- CLI ----------------------------------------------------------
    "cli.description": "开切前按实测机床包络检查 NC 程序。",
    "cli.help.file": "要检查的 NC 文件",
    "cli.help.config": "机器登记册：插件 id、插件文件或普通登记册 JSON（--machine 的旧别名）",
    "cli.help.machine":
        "机器插件：插件 id（单机或机型）、插件文件路径或普通登记册 JSON"
        "（默认：先按文件声明的机型自动匹配，否则取发现到的唯一单机插件，"
        "再否则用出厂兜底）",
    "cli.help.units_dir":
        "单机插件目录（默认：NCCHECK_UNITS_DIR，否则出厂 config/units）",
    "cli.help.db": "刀具/材料库数据库（默认：自动发现）",
    "cli.help.stock": "坯厚，单位 mm（默认：文件头，其次刀库材料规格）",
    "cli.help.skin": "允许的捅穿余量，单位 mm（默认：登记册值）",
    "cli.help.margin": "对刀仪禁区附加余量，单位 mm（默认：登记册值）",
    "cli.help.blank_north": "坯料北缘，板架坐标 Y",
    "cli.help.blank_east": "坯料东缘，板架坐标 X",
    "cli.help.blank_west": "坯料西缘，板架坐标 X（默认 0）",
    "cli.help.blank_polygon": "JSON 文件，坯料轮廓为板架坐标 [[x, y], ...]",
    "cli.help.min_tool_y": "本单最小刀心 Y（默认：从文件取）",
    "cli.help.obstacle": "声明的夹具/障碍物：板架足印加其板面以上顶高；可重复",
    "cli.help.obstacles_json":
        "JSON 文件，障碍物列表：[{{\"name\": ..., \"xmin\": ..., \"ymin\": ..., "
        "\"xmax\": ..., \"ymax\": ..., \"top\": ...}}]",
    "cli.help.gantry_margin": "龙门剖面内附加余量，单位 mm（默认：登记册值）",
    "cli.help.tool_oal":
        "公式 stickout 层用的每刀总长附表 JSON（默认：登记册 config 旁的 "
        "tool-oal.private.json，如存在）",
    "cli.help.lang": "输出语言：en 或 zh（默认：NCCHECK_LANG，否则 en）",
    "cli.help.list_supported":
        "按厂商列出支持的机型（含厂商网址）后退出；不检查文件",
    "supported.title": "支持的机型",
    "supported.disclaimer":
        "厂商链接是为致谢其公布数据而列；列出不等于厂商背书，"
        "也不构成合作关系。",
    "cli.help.place_x":
        "工程文件（.mks/.prj）：坯料左下角的板架坐标 X；给出后启用板架系检查（须与 --place-y 同给）",
    "cli.help.place_y":
        "工程文件（.mks/.prj）：坯料左下角的板架坐标 Y；给出后启用板架系检查（须与 --place-x 同给）",
    "cli.place_pair_error": "--place-x 与 --place-y 必须同时给出",
    "cli.place_nc_error": "--place-x/--place-y 只适用于工程文件（.mks/.prj）",
    "cli.stock_project": "工程文件坯料块",
    "cli.line_project": "  工程             : {setups} 个装夹面、{ops} 个工序",
    "cli.op_header": "--- 装夹面「{setup}」，工序「{op}」（类型 {type}，刀具 {tool}）---",
    "cli.cross_op_header": "--- 跨工序 ---",
    "cli.stock_none": "未提供",
    "cli.stock_cli": "命令行 --stock-thickness",
    "cli.stock_header": "文件头坯料",
    "cli.stock_library": "刀库材料规格 '{name}'（{table}）",
    "cli.stock_note": "命令行坯厚 {cli} mm 与文件头（{header} mm）不一致；以命令行准",
    "cli.obstacle_error": "--obstacle {raw!r}：应为 XMIN,YMIN,XMAX,YMAX,TOP",
    "cli.line_machine": "  机器登记册 : {name}（{file}）",
    "cli.line_db": "  刀具/材料库 : {value}",
    "cli.line_oal": "  刀具总长附表 : {value}",
    "cli.line_stock": "  坯厚 : {value}（{source}）",
    "cli.line_frame": "  坐标系 : {value}",
    "cli.value.not_found": "未找到",
    "cli.value.none": "无",
    "cli.value.unknown": "未知",
    "cli.frame_plate": "板架坐标（Studio CAM 文件头）",
    "cli.frame_unverified": "未核实（无文件头）",
    "cli.note": "  注：{note}",
    "cli.parse_note": "  解析注：{note}",
    "cli.finding_loc": "（第 {line} 行）",
    "cli.verdict": "结论：{verdict}",
    "cli.line_identity": "  机器身份 : {identity}（参数来源：{source}）",
    "cli.line_plugins": "  插件 : {chain}",
    "cli.line_binding": "  机型绑定 : {note}",
    "plugin.binding_inherited": "声明机型 {declared} —— 继承自机型插件 {model}",
    "plugin.binding_standalone":
        "声明机型 {declared} —— 未找到公共机型插件；独立加载（无继承层）",
    "plugin.binding_model_only": "仅机型插件 {model}（无单机层）",
    "audit.description":
        "按机器登记册审计 Studio MDI 运行日志汇编（TL0 序列、G54 声明、PRB 读数、报警事件）。",
    "audit.help.file": "要审计的运行日志文件（汇编 Markdown）",
    "audit.help.machine": "机器插件：插件 id、插件文件或普通登记册 JSON（--config 的别名）",
    "audit.help.tl0_out": "把锚点换算的 stickout 证据 JSON 写到此路径",
    "audit.line_extracted":
        "  提取 : TL0 读数 {tl0} 条 / {tools} 支刀，G54 声明 {g54} 条，"
        "PRB 读数 {prb} 条，报警事件 {alarms} 条",
    "audit.tl0_header": "TL0 序列：",
    "audit.tl0_entry": "  T{tool}：{value} mm（{when}）",
    "audit.when_unknown": "日期未知",
    "audit.drift":
        "T{tool}：TL0 跨场次变化 {delta} mm（{w1} 的 {v1} mm → {w2} 的 "
        "{v2} mm），超过 {threshold} mm 阈值；该刀装夹很可能已改变",
    "audit.g54_mismatch":
        "日志 G54 X/Y（{x}, {y}）与登记册 G54（{rx}, {ry}）不一致；"
        "登记册可能已过期——重新实测前不得信任任何检查结论",
    "audit.g54_ok": "全部 {n} 条日志 G54 X/Y 声明均与登记册一致",
    "audit.prb_outside":
        "PRB 机器坐标（{mx}, {my}）折算板架为（{px}, {py}），超出可达盒 "
        "X[{xmin}, {xmax}] Y[{ymin}, {ymax}]（余量 {margin} mm）；"
        "登记的盒或 G54 被本次运行证伪",
    "audit.prb_ok": "全部 {n} 条 PRB 读数折算板架后均在可达盒内",
    "audit.alarm": "报警事件{session_part}：{text}",
    "audit.undated_tl0":
        "T{tool}：{count} 条 TL0 读数无日期；无日期读数永不压过有日期读数"
        "成为最新读数",
    "audit.anchor_absent":
        "登记册未记录 tl0_anchor：TL0 目前只能作一致性核对；录入一次单刀"
        "锚点（刀号、其 TL0、其实测 stickout）后才可换算 stickout",
    "audit.anchor_header":
        "stickout 换算（锚点 T{tool}：TL0 {tl0} mm = stickout "
        "{stickout} mm；偏移 K = {k} mm）：",
    "audit.stickout_entry":
        "  T{tool}：TL0 {tl0} mm（{when}）→ stickout {stickout} mm",
    "audit.tl0_out_written": "  stickout 证据已写入：{path}",
    "audit.tl0_out_no_anchor":
        "  --tl0-out 已忽略：登记册无 tl0_anchor，没有可写的 stickout 换算",
    # ---- machine identity ----------------------------------------------
    "identity.unknown":
        "未知（配置未声明机器身份）",
    "identity.source.measured": "本机实测",
    "identity.source.vendor": "厂商公布",
    "identity.source.example": "示例占位",
    "identity.source.unknown": "未注明来源",
    "identity.not_declared":
        "文件未声明机器身份；登记册参数所属机器未与本文件核对",
    "identity.registry_unknown":
        "文件声明的机器是「{declared}」，但登记册配置未声明机器身份；"
        "其参数无法与机器绑定核对",
    "identity.mismatch":
        "文件声明的机器是「{declared}」，但登记册参数属于「{registry}」"
        "（不一致：{fields}）；这套参数可能并不描述本文件针对的机器",
    "identity.match":
        "文件声明的机器是「{declared}」，与登记册参数所属机器"
        "「{registry}」一致",
    "identity.variant_unverifiable":
        "登记册参数属于「{variant}」变体，但本文件格式不区分变体"
        "（Z1 Pro 声明的机器名与 Z1 相同），变体未作比较",
    # ---- project files (.mks / .prj) ----------------------------------
    "title.project_data": "工程数据（Makera Studio 工程）",
    "title.stock_bounds": "刀路位于坯料轮廓内",
    "title.tool_consistency": "跨工序刀号一致性",
    "mks.coverage_note":
        "工程阶段检查：工程文件里存的几何只有切削与近表面运动；安全高度的"
        "快速空移没有存储，也没有快移/进给之分。导出的 NC 程序仍是最终依据",
    "mks.stock_spec_info":
        "坯料块（CAM 实际用的）是 {l} x {w} x {h} mm，但材料规格「{name}」"
        "写的是 {sl} x {sw} x {sh} mm；以坯料块为准",
    "mks.machine_block_info":
        "工程的机器块声称最大进给 {feed} / 最大转速 {rpm}，但工序「{op}」"
        "跑在进给 {ofeed} / 转速 {orpm}；机器块是不可信数据、永不作限值"
        "——以机器登记册为准",
    "mks.extra_roots":
        "场景里有 {roots} 个装夹根节点、工程只有 {setups} 个装夹面"
        "（方案页在场景里累积）；全部链接按 UUID 对接",
    "mks.unknown_type":
        "工序「{op}」：未知刀路类型 {type}；参数已核，几何按一般切削运动处理",
    "mks.no_tool":
        "工序「{op}」：未声明刀具（tools 列表为空）；本工序涉刀检查未核实",
    "mks.no_geometry":
        "工序「{op}」：没有存已计算的刀路几何；几何检查降级为只看声明的深度参数",
    "mks.missing_nodes":
        "工序「{op}」：{total} 个刀路节点链接有 {missing} 个对不上存的几何；"
        "存的几何不完整，缺失部分未经检查",
    "mks.nonfinite_vertices":
        "工序「{op}」：{count} 个存的刀路顶点是非有限值（NaN/Inf），"
        "已连同其线段对一并丢弃；存的几何不完整",
    "mks.duplicate_uuid":
        "工序「{op}」：{count} 个场景 UUID 重复出现（{uuids}）；"
        "对接取了首个，几何可能不是本工序引用的那份",
    "mks.index_mismatch":
        "工序「{op}」：{count} 个刀路节点的索引块与存的顶点对不上"
        "（数量、范围或绘制模式）；这些顶点按存储序读取，几何可能错位",
    "mks.mode_mismatch":
        "工序「{op}」：{count} 个刀路节点声明的绘制模式不是 GL_LINES；"
        "顶点仍按连续线段对读取，几何可能错位",
    "mks.zmin_mismatch":
        "工序「{op}」：存的刀路到达 Z {zmin} mm，但声明的终深是 {depth} mm"
        "（差 {diff} mm）；以存的几何为准",
    "mks.flat_geometry":
        "工序「{op}」：存的几何是平的（没有切削深度）；深度检查不适用",
    "mks.skip_no_placement":
        "未给出坯料在底板上的摆放（--place-x/--place-y）；工程文件跑不了板架系检查",
    "mks.skip_flipped":
        "非首个装夹面（翻面）：板架系检查不适用；只跑了参数与坯料相对检查",
    "mks.skip_no_geometry":
        "没有存的刀路几何；板架系检查跑不了",
    "mks.bounds_hit":
        "刀路到达 ({x}, {y}) mm，超出坯料轮廓 {l} x {w} mm 且超过刀具半径（{r} mm）",
    "mks.bounds_no_stock":
        "工程里没有记坯料尺寸；坯料轮廓检查跳过",
    "mks.bounds_info":
        "全部刀路点都在坯料轮廓 {l} x {w} mm 内（已放刀具半径）",
    "consistency.fail":
        "刀号 T{num} 在不同工序里绑了不同的刀：{detail}",
    "consistency.detail_item": "工序「{op}」用的是 {ident}",
    "consistency.ok": "全部工序的刀号绑定一致",
}

CATALOGS = {"en": _EN, "zh": _ZH}

_locale = DEFAULT_LOCALE


def normalize_locale(name: str | None) -> str:
    """Map a locale name (``zh-CN``, ``en_US`` ...) to a shipped
    catalog key; anything unknown falls back to the default."""
    if not name:
        return DEFAULT_LOCALE
    primary = name.strip().lower().replace("_", "-").split("-")[0]
    return primary if primary in CATALOGS else DEFAULT_LOCALE


def resolve_locale(flag: str | None = None,
                   env: dict | None = None) -> str:
    """Resolution order: explicit flag > NCCHECK_LANG > default."""
    if flag:
        return normalize_locale(flag)
    environ = os.environ if env is None else env
    return normalize_locale(environ.get("NCCHECK_LANG"))


def set_locale(name: str | None) -> str:
    global _locale
    _locale = normalize_locale(name)
    return _locale


def get_locale() -> str:
    return _locale


def t(key: str, **params) -> str:
    """Render a catalog message. Missing keys fall back to English;
    a key missing from English too is returned verbatim (see the
    module docstring — the shipped catalogs are pinned to parity by
    the test suite, so this is a defect surface, not a user path)."""
    template = CATALOGS.get(_locale, {}).get(key)
    if template is None:
        template = _EN.get(key)
    if template is None:
        return key
    return template.format(**params)
