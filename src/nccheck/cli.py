"""Command line interface.

Usage:
    nccheck FILE.nc [--machine PLUGIN] [--units-dir DIR]
            [--config REGISTRY.json] [--db LIBRARY.db]
            [--stock-thickness MM] [--skin MM] [--margin MM]
            [--blank-north MM] [--blank-east MM] [--blank-south MM]
            [--blank-west MM]
            [--blank-polygon FILE.json] [--min-tool-y MM]
            [--obstacle [NAME:]XMIN,YMIN,XMAX,YMAX,TOP]...
            [--obstacles-json FILE.json] [--gantry-margin MM]
            [--tool-oal-json FILE.json] [--lang en|zh]
            [--format text|json]
    nccheck audit RUNLOG.md [--machine PLUGIN] [--units-dir DIR]
            [--config REGISTRY.json] [--tl0-out EVIDENCE.json]
            [--lang en|zh] [--format text|json]
    nccheck --list-supported [--lang en|zh] [--format text|json]

--machine names a machine plugin (a plugin id, a plugin file, or
a plain registry JSON); --config is its legacy alias. With no
selection, the registry is auto-matched against the checked
file's declared machine, else the single discovered unit plugin
is used.

Exit code is 1 when any check (or audit finding) FAILs, 2 when an
input is invalid (a non-finite or out-of-range safety value, a
malformed config/supplement/obstacle declaration, an unusable
header stock dimension, an unreadable input file -- the message
names the parameter), and 0 otherwise. The printed/JSON verdict
distinguishes FAIL / WARN / SKIP / PASS so a warning-bearing or
partially-skipped run never reads as a clean pass; the exit code
stays FAIL-only by design.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .checks import Obstacle, Options, run_checks, run_checks_detailed
from .datapack import (DEFAULT_PACK_NAME, DataPackError,
                       load_datapack)
from .i18n import resolve_locale, set_locale, t
from .library import Library, LibraryError, discover_library
from .parser import parse_program, scan_declared_machine
from .plugins import PluginError, resolve_registry
from .registry import Registry
from .report import (build_conclusion, build_setup_sheet,
                     render_conclusion, render_modal_readout,
                     render_setup_sheet)
from .runlog import audit_runlog, fmt, parse_runlog, stickout_evidence
from .supplement import load_oal_supplement
from .validate import loads_json, require_finite, require_interval

TOOL_DIR = Path(__file__).resolve().parents[2]
# Repository content root for library discovery. In the
# development tree this tool sits inside a larger content
# repository (marked by its 05-projects directory) and the
# tool-library snapshot lives elsewhere in it, so the parent is
# the search root there. A standalone checkout has no such
# parent content: the search then stays inside the tool tree
# instead of walking the whole parent directory.
_parents = TOOL_DIR.parents
_parent = _parents[1] if len(_parents) > 1 else TOOL_DIR
SEARCH_ROOT = _parent if (_parent / "05-projects").is_dir() \
    else TOOL_DIR


def _selection(args) -> str | None:
    """The user's machine selection: --machine wins over its
    legacy alias --config."""
    return getattr(args, "machine", None) or \
        getattr(args, "config", None)


def _float_arg(name: str, minimum: float | None = None,
               exclusive: bool = False):
    """argparse type for a safety-bearing float flag: finite,
    and within the flag's range (stock thickness > 0, margins
    >= 0; coordinate flags finite only, since negative
    coordinates are legitimate). argparse reports the flag and
    exits 2 on a violation."""
    def parse(raw: str) -> float:
        try:
            return require_finite(name, raw, minimum=minimum,
                                  exclusive=exclusive)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(str(exc)) from None
    return parse


def _resolve(args, declared=None) -> Registry:
    return resolve_registry(
        _selection(args), declared=declared,
        units_dir=getattr(args, "units_dir", None))


def _plugin_header_lines(reg) -> list[str]:
    """Report-header lines naming the resolved plugin chain and
    the model-binding outcome (empty for a plain registry file)."""
    chain = reg.plugin_chain
    if chain is None or (chain.unit_id is None and
                         chain.model_id is None):
        return []
    lines = [t("cli.line_plugins", chain=chain.describe())]
    if chain.binding == "inherited":
        note = t("plugin.binding_inherited",
                 declared=chain.declared_model or "?",
                 model=chain.model_id)
    elif chain.binding == "standalone":
        note = t("plugin.binding_standalone",
                 declared=chain.declared_model or "?")
    elif chain.binding == "model":
        note = t("plugin.binding_model_only", model=chain.model_id)
    else:
        note = None
    if note:
        lines.append(t("cli.line_binding", note=note))
    return lines


def _plugins_json(reg) -> dict | None:
    return reg.plugin_chain.as_dict() if reg.plugin_chain else None


def _resolve_stock(prog, lib, cli_value):
    """Stock thickness priority: command line > file header > library
    material spec. Returns (value, source description)."""
    if cli_value is not None:
        return cli_value, t("cli.stock_cli")
    if prog.stock and prog.stock.get("height"):
        return prog.stock["height"], t("cli.stock_header")
    if lib is not None and prog.material_name:
        spec = lib.material_spec(prog.material_name)
        if spec and spec.get("height"):
            return require_finite(
                "library material spec height", spec["height"],
                minimum=0.0, exclusive=True), t(
                "cli.stock_library", name=prog.material_name,
                table=spec['source_table'])
    return None, t("cli.stock_none")


def _obstacle(name, xmin, ymin, xmax, ymax, top, ap) -> Obstacle:
    """One declared obstacle through the finite/range gate:
    footprint sides are non-inverted intervals (coordinates may
    be negative), the top is finite. Violations are CLI errors
    (exit 2) naming the obstacle and side."""
    try:
        x0, x1 = require_interval(f"obstacle {name!r} x",
                                  (xmin, xmax))
        y0, y1 = require_interval(f"obstacle {name!r} y",
                                  (ymin, ymax))
        top = require_finite(f"obstacle {name!r} top", top)
    except ValueError as exc:
        ap.error(str(exc))
    return Obstacle(name, x0, y0, x1, y1, top)


def _load_obstacles(args, ap) -> list[Obstacle]:
    obstacles: list[Obstacle] = []
    for i, raw in enumerate(args.obstacle):
        name, _, nums = raw.partition(":")
        if not nums:
            name, nums = t("name.obstacle_n", n=i + 1), name
        parts = nums.split(",")
        if len(parts) != 5:
            ap.error(t("cli.obstacle_error", raw=raw))
        obstacles.append(_obstacle(name.strip(), *parts, ap))
    if args.obstacles_json:
        try:
            items = loads_json(Path(
                args.obstacles_json).read_text(
                    encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            ap.error(f"--obstacles-json: {exc}")
        if not isinstance(items, list):
            ap.error("--obstacles-json: top level must be a JSON "
                     "array of obstacle objects")
        for j, item in enumerate(items):
            try:
                obstacles.append(_obstacle(
                    str(item.get(
                        "name", t("name.obstacle_n", n=j + 1))),
                    item["xmin"], item["ymin"], item["xmax"],
                    item["ymax"], item["top"], ap))
            except (KeyError, TypeError, AttributeError) as exc:
                ap.error(
                    f"--obstacles-json entry {j}: missing or "
                    f"malformed field ({exc})")
    return obstacles


def _load_polygon(args, ap):
    """--blank-polygon JSON through the finite gate (NaN and
    Infinity literals refused); point shape/range validation
    itself lives in Options. CLI errors exit 2."""
    if not args.blank_polygon:
        return None
    try:
        return loads_json(Path(args.blank_polygon).read_text(
            encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        ap.error(f"--blank-polygon: {exc}")


def _load_tool_oal(args, reg, ap):
    """(path, entries) for the OAL supplement; a malformed or
    non-finite supplement is a CLI error (exit 2) naming the
    entry, never a traceback or a silently NaN stickout."""
    oal_path = _resolve_oal_path(args, reg)
    if oal_path is None:
        return None, None
    try:
        return oal_path, load_oal_supplement(oal_path)
    except (OSError, ValueError) as exc:
        ap.error(f"--tool-oal-json {oal_path}: {exc}")


def _load_datapack(args, reg, ap):
    """(path, pack) for the private data pack: --datapack PATH,
    --datapack none to disable, else datapack.private.json
    discovered beside the registry config (same search as the
    OAL supplement). A malformed pack is a CLI error (exit 2)
    naming the file and field -- never silently ignored."""
    chosen = getattr(args, "datapack", None)
    if chosen == "none":
        return None, None
    if chosen:
        path = Path(chosen)
    else:
        path = None
        dirs: list[Path] = []
        if reg.source_path is not None:
            dirs.append(reg.source_path.parent)
        if reg.plugin_chain is not None:
            for pth in (reg.plugin_chain.unit_path,
                        reg.plugin_chain.model_path):
                if pth is not None:
                    dirs.extend([pth.parent, pth.parent.parent])
        seen: list[Path] = []
        for d in dirs:
            if d not in seen:
                seen.append(d)
        for d in seen:
            candidate = d / DEFAULT_PACK_NAME
            if candidate.is_file():
                path = candidate
                break
        if path is None:
            return None, None
    try:
        return path, load_datapack(path)
    except DataPackError as exc:
        ap.error(str(exc))


def _resolve_oal_path(args, reg) -> Path | None:
    """OAL supplement discovery: beside the resolved registry's
    own file; for a plugin chain, also the plugin directories and
    the config root they live under (units/, models/, config/)."""
    if args.tool_oal_json:
        return Path(args.tool_oal_json)
    dirs: list[Path] = []
    if reg.source_path is not None:
        dirs.append(reg.source_path.parent)
    if reg.plugin_chain is not None:
        for p in (reg.plugin_chain.unit_path,
                  reg.plugin_chain.model_path):
            if p is not None:
                dirs.extend([p.parent, p.parent.parent])
    seen: list[Path] = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
    for d in seen:
        candidate = d / "tool-oal.private.json"
        if candidate.is_file():
            return candidate
    return None


def _checks_json(results) -> list[dict]:
    return [
        {"id": r.check_id, "title": r.title, "status": r.status,
         "data": r.data,
         "findings": [
             {"severity": f.severity, "line": f.line,
              "message": f.message} for f in r.findings]}
        for r in results]


_SOURCE_KEYS = {
    "measured": "identity.source.measured",
    "vendor-published": "identity.source.vendor",
    "example": "identity.source.example",
}


def _identity_line(reg) -> str:
    """The report-header line binding the registry's parameters to
    the machine they belong to (identity + parameter source)."""
    ident = reg.identity
    name = ident.label() if ident.known else t("identity.unknown")
    src = ident.parameter_source
    src_label = t(_SOURCE_KEYS[src]) if src in _SOURCE_KEYS else (
        src or t("identity.source.unknown"))
    return t("cli.line_identity", identity=name, source=src_label)


# ---- display helpers: relative paths + terminal colour ----------
_COLOR = False
_STATUS_CODES = {"PASS": "32", "WARN": "33", "FAIL": "31",
                 "SKIP": "2;36", "INFO": "2"}
ISSUES_URL = "https://github.com/meokey/nccheck/issues"


def display_path(path) -> str:
    """Relative path when the file sits under the cwd or a sibling
    tree (at most two leading ../), else the full path -- the
    header stays short without hiding where a far file lives.
    JSON output keeps full/as-given paths."""
    p = Path(path)
    if not p.is_absolute():
        return str(p)
    try:
        rel = os.path.relpath(p, Path.cwd())
    except ValueError:  # different Windows drive
        return str(p)
    ups = rel.split(os.sep).count("..")
    return rel if ups <= 2 else str(p)


def _enable_windows_vt() -> bool:
    """Turn on ANSI processing in the Windows console; any
    failure means no colour, never a crash."""
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(
            handle, mode.value | 0x0004))  # VT processing
    except Exception:
        return False


def _init_color(choice: str | None) -> None:
    global _COLOR
    if choice == "never" or "NO_COLOR" in os.environ:
        _COLOR = False
        return
    if choice == "always":
        _COLOR = sys.platform != "win32" or _enable_windows_vt() \
            or True  # forced: emit codes even if VT setup failed
        return
    _COLOR = bool(sys.stdout.isatty()) and (
        sys.platform != "win32" or _enable_windows_vt())


def _c(text: str, code: str) -> str:
    return f"\x1b[{code}m{text}\x1b[0m" if _COLOR else text


def _status_word(word: str) -> str:
    return _c(word, "1;" + _STATUS_CODES.get(word, "0"))


def _heading(line: str) -> str:
    return _c(line, "1")


def _dim(line: str) -> str:
    """Declarative notes (estimate basis, method, footer) read
    grey so findings and verdicts carry the eye."""
    return _c(line, "2")


def _conclusion_style(kind: str, text: str) -> str:
    return _c(text, "1;" + _STATUS_CODES.get(kind, "0"))


def _print_conclusion(conclusion) -> None:
    for i, line in enumerate(render_conclusion(
            conclusion, style=_conclusion_style)):
        print(_heading(line) if i == 0 else line)


def _print_footer() -> None:
    print(_dim(t("report.footer_issues", url=ISSUES_URL)))


def _print_results(results) -> None:
    # Detail reads worst-first: FAIL > WARN > SKIP > PASS;
    # findings within a check in file line order.
    rank = {"FAIL": 0, "WARN": 1, "SKIP": 2, "PASS": 3}
    for r in sorted(results, key=lambda r: rank.get(r.status, 4)):
        print(f"[{_status_word(f'{r.status:4}')}] "
              f"{r.check_id}: {r.title}")
        for f in sorted(r.findings,
                        key=lambda f: (f.line is None, f.line or 0)):
            loc = t("cli.finding_loc", line=f.line) if f.line else ""
            print(f"       {_status_word(f.severity)}: "
                  f"{f.message}{loc}")


def _run_project(args, ap) -> int:
    """Project-file (.mks / .prj) flow: one report section per
    (setup, operation), stock auto-loaded from the project, plate
    checks only with a user-supplied placement. The registry is
    resolved after the project loads, so its declared machine
    identity can drive plugin auto-matching."""
    from .mks import (MksError, load_project, project_notes,
                      run_project_checks)
    try:
        source = discover_library(args.db, SEARCH_ROOT)
        lib = Library(source) if source is not None else None
    except LibraryError as exc:
        print(f"nccheck: {exc}", file=sys.stderr)
        return 2
    try:
        try:
            project = load_project(Path(args.file))
        except MksError as exc:
            print(f"nccheck: {exc}", file=sys.stderr)
            return 2
        try:
            reg = _resolve(args, declared=project.machine_identity)
        except PluginError as exc:
            print(f"nccheck: {exc}", file=sys.stderr)
            return 2
        config_path = reg.source_path or Path("(registry)")
        polygon = _load_polygon(args, ap)
        obstacles = _load_obstacles(args, ap)
        oal_path, tool_oal = _load_tool_oal(args, reg, ap)
        datapack_path, datapack = _load_datapack(args, reg, ap)
        try:
            opts = Options(
                stock_thickness=args.stock_thickness,
                stock_source=t("cli.stock_project"),
                skin_allowance=args.skin, setter_margin=args.margin,
                blank_north=args.blank_north,
                blank_east=args.blank_east,
                blank_south=args.blank_south,
                blank_west=args.blank_west, blank_polygon=polygon,
                min_tool_y=args.min_tool_y, obstacles=obstacles,
                gantry_margin=args.gantry_margin, tool_oal=tool_oal,
                material=args.material, chipload_mm=args.chipload,
                flutes=args.flutes, datapack=datapack)
        except ValueError as exc:
            ap.error(str(exc))
        placement = (args.place_x, args.place_y) \
            if args.place_x is not None else None
        per_op, consistency = run_project_checks(
            project, reg, lib, opts, placement)
        notes = project_notes(project)
        if lib is not None:
            notes = notes + [("WARN", w) for w in lib.warnings]
    except LibraryError as exc:
        print(f"nccheck: {exc}", file=sys.stderr)
        return 2
    finally:
        if lib is not None:
            lib.close()

    failed = consistency.status == "FAIL" or \
        any(verdict == "FAIL" for _op, _r, verdict in per_op)
    overall_verdict = _verdict(
        [consistency]
        + [r for _op, results, _v in per_op for r in results])
    stock_h = project.stock[2] if project.stock else None
    if args.format == "json":
        payload = {
            "file": args.file,
            "format": "mks" if project.has_bin or
            Path(args.file).suffix.lower() == ".mks" else "prj",
            "machine": reg.name,
            "machine_identity": reg.identity.as_dict(),
            "plugins": _plugins_json(reg),
            "config": str(config_path),
            "tool_data_source": source.describe() if source else None,
            "oal_supplement": str(oal_path) if oal_path else None,
            "datapack": str(datapack_path) if datapack_path else None,
            "stock": ({"length": project.stock[0],
                       "width": project.stock[1],
                       "height": project.stock[2]}
                      if project.stock else None),
            "stock_source": t("cli.stock_project"),
            "placement": ({"x": placement[0], "y": placement[1]}
                          if placement else None),
            "notes": [message for _sev, message in notes],
            "operations": [
                {"setup": op.setup_name, "setup_uuid": op.setup_uuid,
                 "name": op.name, "type": op.op_type,
                 "tool_number": op.tool.number if op.tool else None,
                 "checks": _checks_json(results),
                 "verdict": verdict}
                for op, results, verdict in per_op],
            "tool_consistency": _checks_json([consistency])[0],
            "conclusion": build_conclusion(
                [consistency]
                + [r for _op, results, _v in per_op
                   for r in results], overall_verdict),
            "verdict": overall_verdict,
            "issues_url": ISSUES_URL,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        _init_color(getattr(args, "color", None))
        print(f"nccheck: {display_path(args.file)}")
        print(t("cli.line_machine", name=reg.name,
                file=config_path.name))
        print(_identity_line(reg))
        for line in _plugin_header_lines(reg):
            print(line)
        print(t("cli.line_db",
                value=source.describe() if source
                else t("cli.value.not_found")))
        print(t("cli.line_oal",
                value=display_path(oal_path) if oal_path
                else t("cli.value.none")))
        print(t("cli.line_datapack",
                value=display_path(datapack_path) if datapack_path
                else t("cli.value.none")))
        print(t("cli.line_stock",
                value=stock_h if stock_h is not None
                else t("cli.value.unknown"),
                source=t("cli.stock_project")))
        print(t("cli.line_project", setups=len(project.setups),
                ops=len(project.operations)))
        for _sev, message in notes:
            print(t("cli.note", note=message))
        print()
        _print_conclusion(build_conclusion(
            [consistency]
            + [r for _op, results, _v in per_op
               for r in results], overall_verdict))
        print()
        print(_heading(t("report.detail_header")))
        for op, results, _verdict in per_op:
            tool_label = t("cli.value.none")
            if op.tool is not None:
                tool_label = f"T{op.tool.number}" \
                    if op.tool.number is not None \
                    else (op.tool.name or tool_label)
            print(t("cli.op_header", setup=op.setup_name, op=op.name,
                    type=op.op_type if op.op_type is not None else "?",
                    tool=tool_label))
            _print_results(results)
            print()
        print(t("cli.cross_op_header"))
        _print_results([consistency])
        print()
        print(t("cli.verdict",
                verdict=_status_word(overall_verdict)))
        _print_footer()
    return 1 if failed else 0


# Every option that takes a value, across the file-check and
# audit parsers. Routing must skip these values: a value that
# happens to read 'audit' (--machine audit) or
# '--list-supported' (--db --list-supported) is a value, never
# a subcommand or a flag.
_VALUE_OPTIONS = {
    "--lang", "--config", "--machine", "--units-dir", "--db",
    "--stock-thickness", "--skin", "--margin", "--blank-north",
    "--blank-east", "--blank-south", "--blank-west",
    "--blank-polygon",
    "--min-tool-y", "--obstacle", "--obstacles-json",
    "--gantry-margin", "--tool-oal-json", "--place-x",
    "--place-y", "--format", "--tl0-out", "--material",
    "--chipload", "--flutes", "--datapack", "--color",
}


def _first_positional(argv: list[str]) -> tuple[int, str] | None:
    """(index, token) of the first bare (non-option) token,
    skipping the values of known value-taking options (both
    '--opt value' and '--opt=value' forms) and honouring '--'
    as the end of options; used to spot the 'audit'
    subcommand before the file-check parser sees the
    arguments."""
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--":
            return (i + 1, argv[i + 1]) if i + 1 < len(argv) \
                else None
        if tok in _VALUE_OPTIONS:
            i += 2
            continue
        if tok.startswith("-") and tok != "-":
            i += 1
            continue
        return i, tok
    return None


def _has_flag(argv: list[str], flag: str) -> bool:
    """True when `flag` appears as an option token (not as an
    option value, and not after '--')."""
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--":
            return False
        if tok == flag:
            return True
        if tok in _VALUE_OPTIONS:
            i += 2
            continue
        i += 1
    return False


def _verdict(results) -> str:
    """Aggregate verdict over check results: FAIL > WARN >
    SKIP > PASS. A run with warnings or skipped checks never
    reports a bare PASS."""
    statuses = {r.status for r in results}
    for status in ("FAIL", "WARN", "SKIP"):
        if status in statuses:
            return status
    return "PASS"


def _run_audit_cli(argv: list[str]) -> int:
    """Run-log audit flow: `nccheck audit RUNLOG.md ...` (the
    'audit' token itself has already been removed from argv)."""
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--lang", default=None)
    pre_args, _ = pre.parse_known_args(argv)
    set_locale(resolve_locale(pre_args.lang))
    ap = argparse.ArgumentParser(
        prog="nccheck audit", description=t("audit.description"))
    ap.add_argument("file", help=t("audit.help.file"))
    ap.add_argument("--lang", default=None,
                    choices=("en", "zh"), help=t("cli.help.lang"))
    ap.add_argument("--config", default=None, help=t("cli.help.config"))
    ap.add_argument("--machine", default=None,
                    help=t("audit.help.machine"))
    ap.add_argument("--units-dir", default=None,
                    help=t("cli.help.units_dir"))
    ap.add_argument("--tl0-out", default=None,
                    help=t("audit.help.tl0_out"))
    ap.add_argument("--format", choices=("text", "json"), default="text")
    args = ap.parse_args(argv)

    try:
        reg = _resolve(args)
    except PluginError as exc:
        print(f"nccheck: {exc}", file=sys.stderr)
        return 2
    config_path = reg.source_path or Path("(registry)")
    try:
        text = Path(args.file).read_text(encoding="utf-8-sig",
                                         errors="replace")
    except OSError as exc:
        print(f"nccheck: {exc}", file=sys.stderr)
        return 2
    report = audit_runlog(parse_runlog(text), reg)
    log = report.log

    tl0_written: str | None = None
    tl0_note: str | None = None
    if args.tl0_out:
        if report.stickout is not None:
            try:
                Path(args.tl0_out).write_text(
                    json.dumps(stickout_evidence(report, reg),
                               indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")
            except OSError as exc:
                print(f"nccheck: --tl0-out {args.tl0_out}: {exc}",
                      file=sys.stderr)
                return 2
            tl0_written = args.tl0_out
        else:
            tl0_note = t("audit.tl0_out_no_anchor")

    verdict = "FAIL" if report.failed else (
        "WARN" if any(f.severity == "WARN"
                      for f in report.findings) else "PASS")
    if args.format == "json":
        payload = {
            "file": args.file,
            "mode": "audit",
            "machine": reg.name,
            "machine_identity": reg.identity.as_dict(),
            "plugins": _plugins_json(reg),
            "config": str(config_path),
            "extracted": {
                "tl0": [
                    {"tool": r.tool, "value": r.value, "date": r.date,
                     "session": r.session, "line": r.line}
                    for r in log.tl0],
                "g54": [
                    {"x": g.x, "y": g.y, "z": g.z, "line": g.line}
                    for g in log.g54],
                "prb": [
                    {"x_machine": p.x, "y_machine": p.y, "z": p.z,
                     "line": p.line} for p in log.prb],
                "alarms": [
                    {"session": a.session, "text": a.text,
                     "line": a.line} for a in log.alarms],
            },
            "notes": report.notes,
            "findings": [
                {"severity": f.severity, "id": f.check_id,
                 "message": f.message, "line": f.line}
                for f in report.findings],
            "stickout": (
                [{"tool_number": e.tool, "tl0": e.tl0, "date": e.date,
                  "session": e.session, "stickout_mm": e.stickout_mm}
                 for e in report.stickout]
                if report.stickout is not None else None),
            "tl0_out": tl0_written,
            "verdict": verdict,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(f"nccheck audit: {args.file}")
        print(t("cli.line_machine", name=reg.name,
                file=config_path.name))
        print(_identity_line(reg))
        for line in _plugin_header_lines(reg):
            print(line)
        print(t("audit.line_extracted",
                tl0=len(log.tl0),
                tools=len({r.tool for r in log.tl0}),
                g54=len(log.g54), prb=len(log.prb),
                alarms=len(log.alarms)))
        for note in report.notes:
            print(t("cli.note", note=note))
        print()
        for f in report.findings:
            loc = t("cli.finding_loc", line=f.line) if f.line else ""
            print(f"[{f.severity:4}] {f.check_id}: {f.message}{loc}")
        if report.findings:
            print()
        print(t("audit.tl0_header"))
        for r in sorted(log.tl0,
                        key=lambda r: (r.tool, r.date or "", r.line)):
            print(t("audit.tl0_entry", tool=r.tool, value=fmt(r.value),
                    when=r.when()))
        if report.stickout is not None and reg.tl0_anchor is not None:
            anchor = reg.tl0_anchor
            print()
            print(t("audit.anchor_header", tool=anchor.tool_number,
                    tl0=fmt(anchor.tl0), stickout=fmt(anchor.stickout_mm),
                    k=fmt(anchor.offset)))
            for e in report.stickout:
                print(t("audit.stickout_entry", tool=e.tool,
                        tl0=fmt(e.tl0), when=e.when(),
                        stickout=fmt(e.stickout_mm)))
        if tl0_written:
            print(t("audit.tl0_out_written", path=tl0_written))
        if tl0_note:
            print(tl0_note)
        print()
        print(t("cli.verdict", verdict=verdict))
    return 1 if report.failed else 0


def _run_list_supported(argv: list[str]) -> int:
    """`nccheck --list-supported`: shipped model plugins grouped
    by vendor, with vendor websites and the thanks-not-endorsement
    disclaimer. No file is checked."""
    from .supported import (SupportedError, list_supported,
                            render_text)
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--lang", default=None)
    pre.add_argument("--format", choices=("text", "json"),
                     default="text")
    pre_args, _ = pre.parse_known_args(argv)
    set_locale(resolve_locale(pre_args.lang))
    try:
        entries = list_supported()
    except SupportedError as exc:
        print(f"nccheck: {exc}", file=sys.stderr)
        return 2
    if pre_args.format == "json":
        payload = {
            "supported": [
                {"plugin_id": e.plugin_id, "brand": e.brand,
                 "model": e.model_label,
                 "vendor_url": e.vendor_url}
                for e in entries],
            "disclaimer": t("supported.disclaimer"),
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(render_text(entries))
    return 0


def main(argv: list[str] | None = None) -> int:
    # The 'audit' subcommand is routed before the file-check parser:
    # its first positional token decides.
    raw = list(argv) if argv is not None else sys.argv[1:]
    first = _first_positional(raw)
    if _has_flag(raw, "--list-supported") and first is None:
        return _run_list_supported(raw)
    if first is not None and first[1] == "audit":
        idx = first[0]
        return _run_audit_cli(raw[:idx] + raw[idx + 1:])
    # Resolve the output locale first (flag > env > default) so that
    # even the parser's own help text follows it.
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--lang", default=None)
    pre_args, _ = pre.parse_known_args(argv)
    set_locale(resolve_locale(pre_args.lang))
    ap = argparse.ArgumentParser(
        prog="nccheck", description=t("cli.description"))
    ap.add_argument("file", help=t("cli.help.file"))
    ap.add_argument("--lang", default=None,
                    choices=("en", "zh"), help=t("cli.help.lang"))
    ap.add_argument("--config", default=None, help=t("cli.help.config"))
    ap.add_argument("--machine", default=None,
                    help=t("cli.help.machine"))
    ap.add_argument("--units-dir", default=None,
                    help=t("cli.help.units_dir"))
    ap.add_argument("--db", default=None, help=t("cli.help.db"))
    ap.add_argument("--stock-thickness",
                    type=_float_arg("--stock-thickness", 0.0, True),
                    default=None,
                    help=t("cli.help.stock"))
    ap.add_argument("--material", default=None,
                    help=t("cli.help.material"))
    ap.add_argument("--chipload",
                    type=_float_arg("--chipload", 0.0, True),
                    default=None, help=t("cli.help.chipload"))
    ap.add_argument("--flutes", type=int, default=None,
                    help=t("cli.help.flutes"))
    ap.add_argument("--datapack", default=None,
                    help=t("cli.help.datapack"))
    ap.add_argument("--color", default="auto",
                    choices=("auto", "always", "never"),
                    help=t("cli.help.color"))
    ap.add_argument("--skin", type=_float_arg("--skin", 0.0),
                    default=None,
                    help=t("cli.help.skin"))
    ap.add_argument("--margin", type=_float_arg("--margin", 0.0),
                    default=None,
                    help=t("cli.help.margin"))
    ap.add_argument("--blank-north",
                    type=_float_arg("--blank-north"), default=None,
                    help=t("cli.help.blank_north"))
    ap.add_argument("--blank-east",
                    type=_float_arg("--blank-east"), default=None,
                    help=t("cli.help.blank_east"))
    ap.add_argument("--blank-south",
                    type=_float_arg("--blank-south"), default=None,
                    help=t("cli.help.blank_south"))
    ap.add_argument("--blank-west",
                    type=_float_arg("--blank-west"), default=None,
                    help=t("cli.help.blank_west"))
    ap.add_argument("--blank-polygon", default=None,
                    help=t("cli.help.blank_polygon"))
    ap.add_argument("--min-tool-y",
                    type=_float_arg("--min-tool-y"), default=None,
                    help=t("cli.help.min_tool_y"))
    ap.add_argument("--obstacle", action="append", default=[],
                    metavar="[NAME:]XMIN,YMIN,XMAX,YMAX,TOP",
                    help=t("cli.help.obstacle"))
    ap.add_argument("--obstacles-json", default=None,
                    help=t("cli.help.obstacles_json"))
    ap.add_argument("--gantry-margin",
                    type=_float_arg("--gantry-margin", 0.0),
                    default=None,
                    help=t("cli.help.gantry_margin"))
    ap.add_argument("--tool-oal-json", default=None,
                    help=t("cli.help.tool_oal"))
    ap.add_argument("--place-x", type=_float_arg("--place-x"),
                    default=None,
                    help=t("cli.help.place_x"))
    ap.add_argument("--place-y", type=_float_arg("--place-y"),
                    default=None,
                    help=t("cli.help.place_y"))
    ap.add_argument("--format", choices=("text", "json"), default="text")
    ap.add_argument("--list-supported", action="store_true",
                    help=t("cli.help.list_supported"))
    args = ap.parse_args(argv)

    if args.list_supported:
        ap.error("--list-supported takes no file argument")
    is_project = Path(args.file).suffix.lower() in (".mks", ".prj")
    if (args.place_x is None) != (args.place_y is None):
        ap.error(t("cli.place_pair_error"))
    if args.place_x is not None and not is_project:
        ap.error(t("cli.place_nc_error"))

    if is_project:
        return _run_project(args, ap)
    try:
        text = Path(args.file).read_text(encoding="utf-8-sig",
                                         errors="replace")
    except OSError as exc:
        print(f"nccheck: {args.file}: {exc}", file=sys.stderr)
        return 2
    try:
        reg = _resolve(args, declared=scan_declared_machine(text))
    except PluginError as exc:
        print(f"nccheck: {exc}", file=sys.stderr)
        return 2
    config_path = reg.source_path or Path("(registry)")
    prog = parse_program(text, reg.g54_offset, reg.plate_top_machine_z)
    if prog.header_stock_error is not None:
        print(f"nccheck: {prog.header_stock_error}",
              file=sys.stderr)
        return 2

    try:
        source = discover_library(args.db, SEARCH_ROOT)
        lib = Library(source) if source is not None else None
    except LibraryError as exc:
        print(f"nccheck: {exc}", file=sys.stderr)
        return 2
    try:
        try:
            ts, ts_source = _resolve_stock(
                prog, lib, args.stock_thickness)
        except ValueError as exc:
            ap.error(str(exc))
        header_notes: list[str] = []
        if (args.stock_thickness is not None and prog.stock
                and prog.stock.get("height")
                and abs(args.stock_thickness - prog.stock["height"])
                > reg.stock_thickness_tolerance):
            header_notes.append(t(
                "cli.stock_note", cli=args.stock_thickness,
                header=prog.stock['height']))

        polygon = _load_polygon(args, ap)
        obstacles = _load_obstacles(args, ap)
        oal_path, tool_oal = _load_tool_oal(args, reg, ap)
        datapack_path, datapack = _load_datapack(args, reg, ap)
        try:
            opts = Options(
                stock_thickness=ts, stock_source=ts_source,
                skin_allowance=args.skin, setter_margin=args.margin,
                blank_north=args.blank_north,
                blank_east=args.blank_east,
                blank_south=args.blank_south,
                blank_west=args.blank_west, blank_polygon=polygon,
                min_tool_y=args.min_tool_y, obstacles=obstacles,
                gantry_margin=args.gantry_margin, tool_oal=tool_oal,
                material=args.material, chipload_mm=args.chipload,
                flutes=args.flutes, datapack=datapack)
        except ValueError as exc:
            ap.error(str(exc))
        results, resolved_tools = run_checks_detailed(
            prog, reg, lib, opts)
        if lib is not None:
            header_notes = header_notes + lib.warnings
    except LibraryError as exc:
        print(f"nccheck: {exc}", file=sys.stderr)
        return 2
    finally:
        if lib is not None:
            lib.close()

    failed = any(r.status == "FAIL" for r in results)
    sheet = build_setup_sheet(
        prog, file_name=args.file, machine_name=reg.name,
        stock_thickness=ts, stock_source=ts_source,
        declared_material=args.material, tools=resolved_tools,
        rapid_rate=reg.rapid_rate_mm_min)
    if args.format == "json":
        payload = {
            "file": args.file,
            "machine": reg.name,
            "machine_identity": reg.identity.as_dict(),
            "plugins": _plugins_json(reg),
            "config": str(config_path),
            "tool_data_source": source.describe() if source else None,
            "oal_supplement": str(oal_path) if oal_path else None,
            "datapack": str(datapack_path) if datapack_path else None,
            "stock_thickness": ts,
            "stock_source": ts_source,
            "frame_verified": prog.frame_verified,
            "notes": header_notes,
            "checks": [
                {"id": r.check_id, "title": r.title, "status": r.status,
                 "data": r.data,
                 "findings": [
                     {"severity": f.severity, "line": f.line,
                      "message": f.message} for f in r.findings]}
                for r in results],
            "setup_sheet": sheet,
            "modal_readout": prog.modal_snapshots,
            "conclusion": build_conclusion(results,
                                           _verdict(results)),
            "verdict": _verdict(results),
            "issues_url": ISSUES_URL,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        _init_color(getattr(args, "color", None))
        print(f"nccheck: {display_path(args.file)}")
        print(t("cli.line_machine", name=reg.name,
                file=config_path.name))
        print(_identity_line(reg))
        for line in _plugin_header_lines(reg):
            print(line)
        print(t("cli.line_db",
                value=source.describe() if source
                else t("cli.value.not_found")))
        print(t("cli.line_oal",
                value=display_path(oal_path) if oal_path
                else t("cli.value.none")))
        print(t("cli.line_datapack",
                value=display_path(datapack_path) if datapack_path
                else t("cli.value.none")))
        print(t("cli.line_stock",
                value=ts if ts is not None else t("cli.value.unknown"),
                source=ts_source))
        print(t("cli.line_frame",
                value=t("cli.frame_plate") if prog.frame_verified
                else t("cli.frame_unverified")))
        for note in header_notes:
            print(t("cli.note", note=note))
        for note in prog.notes:
            print(t("cli.parse_note", note=note))
        print()
        _print_conclusion(build_conclusion(
            results, _verdict(results)))
        print()
        print(_heading(t("report.detail_header")))
        _print_results(results)
        print()
        print(_heading(t("report.expert_header")))
        setup_lines = render_setup_sheet(
            sheet, file_display=display_path(args.file))
        for i, line in enumerate(setup_lines):
            if i == 0:
                print(_heading(line))
            elif i >= len(setup_lines) - 2:
                print(_dim(line))  # estimate + method notes
            else:
                print(line)
        print()
        for i, line in enumerate(render_modal_readout(
                prog.modal_snapshots,
                header_frame=prog.frame_verified,
                default_plane=reg.modal_default_plane,
                default_coolant=reg.modal_default_coolant)):
            print(_heading(line) if i == 0 else line)
        print()
        print(t("cli.verdict",
                verdict=_status_word(_verdict(results))))
        _print_footer()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
