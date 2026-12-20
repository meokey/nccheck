"""Tool and material data, read from the CAM software's own library
database (SQLite). That database is the single source of truth for tool
geometry and material specs; nothing from it is duplicated into this
tool's configuration.

Access is strictly read-only and side-effect free:
- if the database uses WAL journalling (or has -wal/-shm sidecars), the
  files are first copied to a temporary directory and the copy is opened;
- the database is always opened with the SQLite URI flag mode=ro.

Discovery order:
1. an explicit path (command line --db);
2. the standard application-data location of the desktop app;
3. a dated snapshot kept in this repository (the newest by filename).
   The snapshot in the repository is the confirmed current baseline of
   the library; reports still cite which source was used, so the data
   behind a report is always traceable.
"""

from __future__ import annotations

import math
import os
import re
import shutil
import sqlite3
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from .i18n import t

DB_BASENAME = "makera_library.db"
SNAPSHOT_RE = re.compile(r"makera_library_(\d{4}-\d{2}-\d{2})\.db")
# Directory names never searched for a snapshot baseline: an
# archived or reference copy with a newer filename date must
# not hijack the confirmed current baseline.
_SNAPSHOT_SKIP_DIRS = {"references", "hidden_files", "archive",
                       "archives", ".git", "__pycache__"}


class LibraryError(Exception):
    """The tool library cannot be used as named (explicit path
    missing, ambiguous snapshot baseline, unreadable database).
    The CLI prints it and exits 2; a silently absent library
    would downgrade every tool verdict without saying why."""


@dataclass
class ToolRecord:
    number: int | None
    name: str
    cutting_diameter: float | None
    source_table: str
    # Tip-to-collet-face distance (the recorded stickout) and flute
    # length. Either may be None when the database does not record it;
    # note that a recorded stickout of 0 means "not set", not zero mm.
    stickout: float | None = None
    flute_length: float | None = None


@dataclass
class LibrarySource:
    kind: str  # 'explicit' | 'live' | 'snapshot'
    path: Path
    snapshot_date: str | None = None

    def describe(self) -> str:
        if self.kind == "snapshot":
            return t("lib.snapshot", name=self.path.name,
                     date=self.snapshot_date)
        if self.kind == "live":
            return t("lib.live", path=self.path)
        return t("lib.explicit", path=self.path)


def _app_data_candidates() -> list[Path]:
    out = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        out.append(Path(appdata) / "Roaming" / "MakeraStudio" / DB_BASENAME)
        out.append(Path(appdata) / "MakeraStudio" / DB_BASENAME)
    out.append(Path.home() / "AppData" / "Roaming" / "MakeraStudio"
               / DB_BASENAME)
    return out


def _snapshot_candidates(search_root: Path) -> list[tuple[str, Path]]:
    found = []
    for p in search_root.rglob("makera_library*.db"):
        if _SNAPSHOT_SKIP_DIRS & set(
                p.relative_to(search_root).parts[:-1]):
            continue
        m = SNAPSHOT_RE.fullmatch(p.name)
        if m:
            found.append((m.group(1), p))
        elif p.name == DB_BASENAME:
            found.append(("0000-00-00", p))
    return sorted(found, key=lambda e: (e[0], str(e[1])),
                  reverse=True)


def discover_library(explicit: str | None,
                     search_root: Path) -> LibrarySource | None:
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            raise LibraryError(
                f"--db {explicit}: no such file (an explicitly "
                f"named library is never silently dropped)")
        return LibrarySource("explicit", p)
    for cand in _app_data_candidates():
        if cand.is_file():
            return LibrarySource("live", cand)
    snaps = _snapshot_candidates(search_root)
    if snaps:
        date = snaps[0][0]
        newest = [p for d, p in snaps if d == date]
        if len(newest) > 1:
            raise LibraryError(
                "ambiguous library snapshot baseline: "
                + ", ".join(str(p) for p in newest)
                + f" share the newest date {date}; keep one "
                  "baseline or pass --db explicitly")
        return LibrarySource(
            "snapshot", newest[0],
            None if date == "0000-00-00" else date)
    return None


class Library:
    """Read-only view over the tool/material database."""

    def __init__(self, source: LibrarySource):
        self.source = source
        # Non-fatal data problems found while querying (e.g.
        # duplicate cutter rows); the CLI surfaces them as
        # report notes so a verdict never rests on an
        # arbitrarily picked row in silence.
        self.warnings: list[str] = []
        self._warned: set[str] = set()
        self._extra_cols: dict[str, list[str]] = {}
        self._tmpdir: tempfile.TemporaryDirectory | None = None
        src = source.path
        needs_copy = any(
            Path(str(src) + suffix).exists() for suffix in ("-wal", "-shm"))
        target = src
        if needs_copy:
            self._tmpdir = tempfile.TemporaryDirectory(prefix="nccheck-db-")
            tmp = Path(self._tmpdir.name)
            for suffix in ("", "-wal", "-shm"):
                side = Path(str(src) + suffix)
                if side.exists():
                    shutil.copy2(side, tmp / (src.name + suffix))
            target = tmp / src.name
        # Quote the path: a '?' or '#' in a directory name must
        # not truncate the URI or inject query parameters.
        uri = f"file:{quote(str(target))}?mode=ro"
        try:
            self._conn = sqlite3.connect(uri, uri=True)
        except sqlite3.Error as exc:
            raise LibraryError(
                f"cannot open library database {src}: {exc}"
            ) from None
        self._conn.row_factory = sqlite3.Row
        # Optional geometry columns differ between database generations;
        # detect them once so queries only name columns that exist.
        self._uuid_tables: set[str] = set()
        for table in ("t_CustomCutterList", "t_MakeraCutterList"):
            try:
                cols = {r[1] for r in
                        self._conn.execute(f"PRAGMA table_info({table})")}
            except sqlite3.Error:
                cols = set()
            self._extra_cols[table] = [
                c for c in ("cutterStickoutLength", "cutterFluteLength")
                if c in cols]
            if "cutterId" in cols:
                self._uuid_tables.add(table)

    def close(self) -> None:
        self._conn.close()
        if self._tmpdir is not None:
            self._tmpdir.cleanup()
            self._tmpdir = None

    def __enter__(self) -> "Library":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- tools ---------------------------------------------------------
    def _warn_once(self, message: str) -> None:
        if message not in self._warned:
            self._warned.add(message)
            self.warnings.append(message)

    def _tool_query(self, table: str, where: str, params: tuple):
        extra = self._extra_cols.get(table, [])
        cols = ", ".join(["cutterNumber", "cutterName", "cutterDiameter",
                          "cutterTipDiameter", *extra])
        rows = self._all(
            f"SELECT {cols} FROM {table} WHERE {where} "
            f"ORDER BY rowid LIMIT 2", params)
        if len(rows) > 1:
            self._warn_once(
                f"library table {table} has duplicate rows for "
                f"{where} {params}; the first by rowid was used")
        return rows[0] if rows else None

    def _record(self, table: str, row) -> ToolRecord:
        if table == "t_CustomCutterList":
            dia = _custom_cutting_diameter(row)
        else:
            dia = _positive(row["cutterDiameter"])
        keys = row.keys()
        return ToolRecord(
            row["cutterNumber"], row["cutterName"], dia, table,
            stickout=_positive(row["cutterStickoutLength"])
            if "cutterStickoutLength" in keys else None,
            flute_length=_positive(row["cutterFluteLength"])
            if "cutterFluteLength" in keys else None)

    def tool_by_number(self, number: int) -> ToolRecord | None:
        """User-defined tools carry the Studio tool number directly."""
        row = self._tool_query("t_CustomCutterList",
                               "cutterNumber = ?", (number,))
        return self._record("t_CustomCutterList", row) \
            if row is not None else None

    def tool_by_name(self, name: str) -> ToolRecord | None:
        row = self._tool_query("t_CustomCutterList",
                               "cutterName = ?", (name,))
        if row is not None:
            return self._record("t_CustomCutterList", row)
        row = self._tool_query("t_MakeraCutterList",
                               "cutterName = ?", (name,))
        if row is not None:
            return self._record("t_MakeraCutterList", row)
        return None

    def tool_by_uuid(self, uuid: str) -> ToolRecord | None:
        """Look a tool up by its Studio library UUID (the cutterId
        column). Project files record this UUID per tool; it is the
        preferred join key when present. Tables without the column
        (older database generations) are skipped."""
        for table in ("t_CustomCutterList", "t_MakeraCutterList"):
            if table not in self._uuid_tables:
                continue
            row = self._tool_query(table, "cutterId = ?", (uuid,))
            if row is not None:
                return self._record(table, row)
        return None

    def max_cutting_diameter(self) -> float | None:
        """Largest cutting diameter recorded in the library (user
        tools and vendor catalogue), or None when no diameter is
        recorded. Used only as a stated bound for unknown-tool
        segments, never as a tool's own diameter."""
        best = None
        for table in ("t_CustomCutterList", "t_MakeraCutterList"):
            for row in self._all(
                    f"SELECT cutterDiameter, cutterTipDiameter "
                    f"FROM {table}", ()):
                dia = _custom_cutting_diameter(row) \
                    if table == "t_CustomCutterList" \
                    else _positive(row["cutterDiameter"])
                if dia is not None and (best is None or dia > best):
                    best = dia
        return best

    # -- materials -----------------------------------------------------
    def material_spec(self, name: str) -> dict | None:
        for table in ("t_CustomerMaterialSpecs", "t_MaterialSpecs"):
            rows = self._all(
                f"SELECT materialName, length, width, height FROM {table} "
                "WHERE materialName = ? ORDER BY rowid LIMIT 2",
                (name,))
            if len(rows) > 1:
                self._warn_once(
                    f"library table {table} has duplicate rows "
                    f"for material {name!r}; the first by rowid "
                    f"was used")
            row = rows[0] if rows else None
            if row is not None:
                return {"name": row["materialName"],
                        "length": row["length"], "width": row["width"],
                        "height": row["height"], "source_table": table}
        return None

    def _all(self, sql: str, params: tuple) -> list:
        try:
            return self._conn.execute(sql, params).fetchall()
        except sqlite3.Error as exc:
            # A table/column this database generation does not
            # carry is "not recorded"; anything else (corrupt
            # file, I/O error) is a broken library, reported
            # as such instead of masquerading as "not found".
            if "no such table" in str(exc) or \
                    "no such column" in str(exc):
                return []
            raise LibraryError(
                f"library database {self.source.path}: {exc}"
            ) from None

    def _one(self, sql: str, params: tuple) -> sqlite3.Row | None:
        rows = self._all(sql, params)
        return rows[0] if rows else None


def _positive(value) -> float | None:
    """A recorded length, or None when unset (missing, blank, or 0 —
    in this database 0 in a length field means 'not recorded').
    Non-finite values are unrecorded too: an infinite stickout
    would put the spindle-box bottom at infinity and pass every
    collision check silently."""
    if value in (None, ""):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and v > 0 else None


def _custom_cutting_diameter(row: sqlite3.Row) -> float | None:
    """In the user-tool table, cutterDiameter holds the shank diameter;
    the actual cutting diameter of a user tool is its tip diameter
    (equal to the cutting diameter for flat tools)."""
    tip = _positive(row["cutterTipDiameter"])
    if tip is not None:
        return tip
    return _positive(row["cutterDiameter"])
