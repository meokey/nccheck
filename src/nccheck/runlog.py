"""Run-log audit: read a compiled Studio MDI run log (Markdown)
and audit what the machine actually did against the registry.

The checker proper reasons about programs before a cut; this
module reasons about the evidence after one. A compiled run log
(the format of the wasteboard run-log documents: per-run sections
R0..Rn with prose readings, plus an appendix table of the
tool-length series) carries four extractable evidence classes:

- TL0 values per tool, with date/session context. TL0 is a
  relative length (tool tip extension vs the probe, same setter,
  same spindle datum), so differences between tools and drift of
  one tool across sessions are exact even though the absolute
  stickout needs the one-tool anchor (registry ``tl0_anchor``).
- G54 statements. The registry treats G54 as a stable constant;
  a logged statement that disagrees falsifies the registry, which
  is the audit's most serious output (FAIL).
- PRB trigger readings in machine coordinates. Converted to the
  plate frame via the registry G54, any reading outside the
  registered reachable box falsifies the box (or the G54) — a
  one-directional test: runs that stay inside prove nothing about
  where the box edges are.
- Alarm events. Not defects: calibration data (the R6/R7 spindle
  alarms are the calibration set for the deferred intermittent-cut
  warning), listed as INFO.

Parsing is deliberately narrow: only the shapes the compiled
format actually uses are recognised (prose ``TL0(Tn) = v`` lines,
the appendix table rows, ``G54 = (x, y, z)`` and ``G54 X/Y = a / b``
statements, bracketed PRB readings in both the raw
``[PRB:X,Y,Z:1]`` form and the compiled bold-bracket form, and
alarm lines). Inline dates inside prose are NOT trusted as a
reading's date (they usually reference another run's reading for
comparison); a prose reading takes its date from the enclosing
section headings. The appendix table's date column is
authoritative for its rows.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .i18n import t
from .registry import Registry

# Agreement tolerance (mm) between a logged G54 statement and the
# registry: logged values carry one more decimal than the registry,
# so anything within rounding is agreement.
_G54_TOL = 0.01

_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_NUM = r"-?\d+(?:\.\d+)?"


def fmt(value: float) -> str:
    """Compact number rendering for report text (trailing zeros
    trimmed, at most 4 decimals — the precision the logs carry)."""
    s = f"{value:.4f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


@dataclass
class Tl0Reading:
    tool: int
    value: float
    date: str | None
    session: str | None
    line: int
    # TL0 reference epoch: number of reference-reset events
    # (G10 carrying Z / material-zero setting) recorded before
    # this reading. Readings in different epochs live on
    # different scales and must never be pooled.
    epoch: int = 0

    def when(self) -> str:
        parts = [p for p in (self.date, self.session) if p]
        return " ".join(parts) if parts else t("audit.when_unknown")


@dataclass
class ResetEvent:
    """A TL0 reference reset recorded in the log: a G10 carrying
    a Z word, or a material-zero / work-offset-zeroing event
    known to emit one. Either re-bases the tool-length
    reference, so TL0 values after it are not comparable with
    values before it."""

    date: str | None
    session: str | None
    line: int
    text: str


@dataclass
class G54Reading:
    x: float
    y: float
    z: float | None
    line: int


@dataclass
class PrbReading:
    x: float  # machine frame
    y: float
    z: float | None
    line: int


@dataclass
class AlarmEvent:
    session: str | None
    text: str
    line: int


@dataclass
class RunLog:
    tl0: list[Tl0Reading] = field(default_factory=list)
    g54: list[G54Reading] = field(default_factory=list)
    prb: list[PrbReading] = field(default_factory=list)
    alarms: list[AlarmEvent] = field(default_factory=list)
    resets: list[ResetEvent] = field(default_factory=list)


@dataclass
class AuditFinding:
    severity: str  # 'FAIL' | 'WARN' | 'INFO'
    check_id: str
    message: str
    line: int | None = None


@dataclass
class StickoutEntry:
    tool: int
    tl0: float
    date: str | None
    session: str | None
    stickout_mm: float
    epoch: int = 0

    def when(self) -> str:
        parts = [p for p in (self.date, self.session) if p]
        return " ".join(parts) if parts else t("audit.when_unknown")


@dataclass
class AuditReport:
    log: RunLog
    findings: list[AuditFinding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    stickout: list[StickoutEntry] | None = None

    @property
    def failed(self) -> bool:
        return any(f.severity == "FAIL" for f in self.findings)


# ---------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------

_HEADING_RE = re.compile(r"^(#{2,3})\s+(.*)$")
_SESSION_RE = re.compile(r"^(R[A-Za-z0-9]+)\b")
_TL0_PROSE_RE = re.compile(r"TL0\(T(\d+)\)\s*=\s*(" + _NUM + r")")
_TL0_ANY_RE = re.compile(r"TL0\s*=\s*(" + _NUM + r")")
_G54_TRIPLE_RE = re.compile(
    r"G54\s*=\s*\(\s*(" + _NUM + r")\s*,\s*(" + _NUM + r")"
    r"(?:\s*,\s*(" + _NUM + r"))?\s*\)")
_G54_PAIR_RE = re.compile(r"(" + _NUM + r")\s*/\s*(" + _NUM + r")")
_PRB_RAW_RE = re.compile(
    r"\[PRB:\s*(" + _NUM + r")\s*,\s*(" + _NUM + r")"
    r"(?:\s*,\s*(" + _NUM + r"))?\s*:\s*\d+\s*\]")
_PRB_BRACKET_RE = re.compile(r"PRB\s*\[([^\]]+)\]")
# TL0 reference-reset shapes recognised in a compiled log: a
# code-like G10 carrying a Z value, or an explicit material-zero
# / work-offset-zeroing statement. Prose merely discussing the
# behaviour (no Z value, no setting verb) is not an event.
_G10_Z_RE = re.compile(r"\bG10\b[^|\n]*\bZ\s*-?\d")
_ZEROING_RE = re.compile(
    r"(material[- ]zero|work[- ]offset zero|材料零点|工件零点)"
    r"[^|\n]*(set|setting|zeroing|设置|设定|归零|清零)"
    r"|(set|setting|zeroing|设置|设定|归零|清零)"
    r"[^|\n]*(material[- ]zero|work[- ]offset zero|材料零点|工件零点)",
    re.IGNORECASE)


def _merge_tl0(readings: list[Tl0Reading], new: Tl0Reading) -> None:
    """Append a TL0 reading, merging a duplicate of the same value
    for the same tool (prose and the appendix table repeat each
    other): two records are the same reading when their dates
    AND sessions are compatible (equal, or one missing); the
    merged record keeps whichever date/session is known. The
    same value measured in two different sessions is two
    readings -- merging them would lose a drift context."""
    for old in readings:
        if old.tool == new.tool and abs(old.value - new.value) < 1e-9 \
                and (old.date is None or new.date is None
                     or old.date == new.date) \
                and (old.session is None or new.session is None
                     or old.session == new.session):
            if old.date is None:
                old.date = new.date
            if old.session is None:
                old.session = new.session
            return
    readings.append(new)


def _table_tl0(line: str, lineno: int) -> Tl0Reading | None:
    """One appendix-table row: ``| T10 W09907 TL0 | 4.111 |
    2026-11-26 ... |``. Rows for setter touch values (not TL0)
    and non-TL0 rows (probe-to-blank deltas) are rejected."""
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    if len(cells) < 3 or "TL0" not in cells[0]:
        return None
    if "慢触" in cells[0] or "setter" in cells[0].lower():
        return None  # a setter touch reading, not a TL0 value
    head = re.match(r"T(\d+)\b", cells[0])
    if not head:
        return None
    try:
        value = float(cells[1].replace("*", "").strip())
    except ValueError:
        return None
    date_m = _DATE_RE.search(cells[2])
    sess_m = re.search(r"\b(R[A-Za-z0-9]+)\b", cells[2])
    return Tl0Reading(tool=int(head.group(1)), value=value,
                      date=date_m.group(0) if date_m else None,
                      session=sess_m.group(0) if sess_m else None,
                      line=lineno)


def parse_runlog(text: str) -> RunLog:
    log = RunLog()
    # The compiled format writes the Unicode minus in some tables.
    text = text.replace("\u2212", "-")
    cur_date: str | None = None
    cur_session: str | None = None
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.replace("**", "")
        heading = _HEADING_RE.match(line)
        if heading:
            date_m = _DATE_RE.search(heading.group(2))
            if date_m:
                cur_date = date_m.group(0)
            if heading.group(1) == "###":
                sess_m = _SESSION_RE.match(heading.group(2).strip())
                cur_session = sess_m.group(1) if sess_m else None
            continue
        if line.lstrip().startswith("|"):
            reading = _table_tl0(line, lineno)
            if reading is not None:
                _merge_tl0(log.tl0, reading)
            continue
        if _G10_Z_RE.search(line) or _ZEROING_RE.search(line):
            log.resets.append(ResetEvent(
                date=cur_date, session=cur_session, line=lineno,
                text=line.strip().lstrip("- ").strip()[:160]))
        for m in _TL0_PROSE_RE.finditer(line):
            _merge_tl0(log.tl0, Tl0Reading(
                tool=int(m.group(1)), value=float(m.group(2)),
                date=cur_date, session=cur_session, line=lineno))
        if "TL0" in line and not _TL0_PROSE_RE.search(line):
            # The probe itself is tool 0; its TL0 is stated without
            # a (Tn) qualifier, next to the word for the probe.
            m = _TL0_ANY_RE.search(line)
            if m and ("探针" in line or "probe" in line.lower()):
                _merge_tl0(log.tl0, Tl0Reading(
                    tool=0, value=float(m.group(1)),
                    date=cur_date, session=cur_session, line=lineno))
        m = _G54_TRIPLE_RE.search(line)
        if m:
            log.g54.append(G54Reading(
                x=float(m.group(1)), y=float(m.group(2)),
                z=float(m.group(3)) if m.group(3) else None,
                line=lineno))
        elif "G54 X/Y" in line:
            m = _G54_PAIR_RE.search(line.split("G54 X/Y", 1)[1])
            if m:
                log.g54.append(G54Reading(
                    x=float(m.group(1)), y=float(m.group(2)),
                    z=None, line=lineno))
        m = _PRB_RAW_RE.search(line)
        if m:
            log.prb.append(PrbReading(
                x=float(m.group(1)), y=float(m.group(2)),
                z=float(m.group(3)) if m.group(3) else None,
                line=lineno))
        else:
            m = _PRB_BRACKET_RE.search(line)
            if m:
                nums = [float(v) for v in
                        re.findall(_NUM, m.group(1))]
                if len(nums) >= 2:
                    log.prb.append(PrbReading(
                        x=nums[0], y=nums[1],
                        z=nums[2] if len(nums) > 2 else None,
                        line=lineno))
        if not line.lstrip().startswith("#"):
            # Alarm events in the compiled format are spindle
            # alarms, stated either as the console's "ALARM:" line
            # or as a Chinese spindle-alarm mention. Bare mentions
            # of the alarm category in document prose (the header
            # describes the log as keeping "alarm" entries) are not
            # events, and neither are the negated forms ("zero
            # alarms").
            is_alarm = "ALARM" in line or (
                "主轴报警" in line and "零报警" not in line
                and "无报警" not in line)
            if is_alarm:
                snippet = line.strip().lstrip("- ").strip()
                log.alarms.append(AlarmEvent(
                    session=cur_session, text=snippet[:160],
                    line=lineno))
    # Epoch segmentation: a reading's epoch is the number of
    # reference resets recorded before it. Dated records order
    # by date first (the appendix table repeats older readings
    # at the end of the file, so line order alone would put
    # them in the last epoch); same-date or undated records
    # order by line.
    def _reset_before(reset: ResetEvent, reading: Tl0Reading) -> bool:
        if reset.date and reading.date \
                and reset.date != reading.date:
            return reset.date < reading.date
        return reset.line < reading.line

    for reading in log.tl0:
        reading.epoch = sum(
            1 for reset in log.resets
            if _reset_before(reset, reading))
    return log


# ---------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------

def audit_runlog(log: RunLog, reg: Registry) -> AuditReport:
    report = AuditReport(log=log)
    add = report.findings.append

    # (a) Same-tool TL0 drift across sessions, per reference
    # epoch: a step change exactly at a reset boundary is a
    # reference reset, not tool drift, and pooling across the
    # boundary would either false-alarm or mask real drift.
    by_tool: dict[int, list[Tl0Reading]] = {}
    for r in log.tl0:
        by_tool.setdefault(r.tool, []).append(r)
    for reset in log.resets:
        add(AuditFinding(
            "INFO", "tl0-reference-reset",
            t("audit.reference_reset",
              when=reset.date or t("audit.when_unknown"),
              text=reset.text),
            line=reset.line))
    if log.tl0 and not log.resets:
        # No reset is recorded; whether one intervened outside
        # the log is unknown, and continuity is an assumption
        # the report states rather than hides.
        report.notes.append(t("audit.epoch_unknown"))
    for tool in sorted(by_tool):
        epochs: dict[int, list[Tl0Reading]] = {}
        for r in by_tool[tool]:
            epochs.setdefault(r.epoch, []).append(r)
        for epoch in sorted(epochs):
            readings = epochs[epoch]
            contexts = {(r.date, r.session) for r in readings}
            if len(contexts) < 2:
                continue
            lo = min(readings, key=lambda r: r.value)
            hi = max(readings, key=lambda r: r.value)
            drift = hi.value - lo.value
            if drift > reg.audit_tl0_drift_mm:
                add(AuditFinding(
                    "WARN", "tl0-drift",
                    t("audit.drift", tool=tool, delta=fmt(drift),
                      v1=fmt(lo.value), w1=lo.when(),
                      v2=fmt(hi.value), w2=hi.when(),
                      threshold=fmt(reg.audit_tl0_drift_mm)),
                    line=hi.line))

    # (b) G54 statements vs the registry (registry G54 in machine
    # frame is the negation of the plate-minus-machine offset).
    reg_g54 = (-reg.g54_offset[0], -reg.g54_offset[1])
    g54_bad = 0
    for g in log.g54:
        if abs(g.x - reg_g54[0]) > _G54_TOL \
                or abs(g.y - reg_g54[1]) > _G54_TOL:
            g54_bad += 1
            add(AuditFinding(
                "FAIL", "g54-mismatch",
                t("audit.g54_mismatch", x=fmt(g.x), y=fmt(g.y),
                  rx=fmt(reg_g54[0]), ry=fmt(reg_g54[1])),
                line=g.line))
    if log.g54 and not g54_bad:
        report.notes.append(t("audit.g54_ok", n=len(log.g54)))

    # (c) PRB readings, converted to the plate frame, vs the
    # registered reachable box (one-directional falsification).
    margin = reg.audit_box_margin_mm
    prb_bad = 0
    for p in log.prb:
        px, py = p.x + reg.g54_offset[0], p.y + reg.g54_offset[1]
        if px < reg.box_x[0] - margin or px > reg.box_x[1] + margin \
                or py < reg.box_y[0] - margin \
                or py > reg.box_y[1] + margin:
            prb_bad += 1
            add(AuditFinding(
                "FAIL", "prb-outside-box",
                t("audit.prb_outside", mx=fmt(p.x), my=fmt(p.y),
                  px=fmt(px), py=fmt(py),
                  xmin=fmt(reg.box_x[0]), xmax=fmt(reg.box_x[1]),
                  ymin=fmt(reg.box_y[0]), ymax=fmt(reg.box_y[1]),
                  margin=fmt(margin)),
                line=p.line))
    if log.prb and not prb_bad:
        report.notes.append(t("audit.prb_ok", n=len(log.prb)))

    # (d) Alarm events: calibration data, listed as INFO.
    for a in log.alarms:
        add(AuditFinding(
            "INFO", "alarm-event",
            t("audit.alarm",
              session_part=f" ({a.session})" if a.session else "",
              text=a.text),
            line=a.line))

    # K anchor: convert the latest TL0 per tool to stickout.
    # Latest means newest date (line order breaks same-date
    # ties); an undated reading never wins over a dated one,
    # and a backfilled old reading cannot displace a newer
    # dated one wherever it sits in the file.
    for tool in sorted(by_tool):
        undated = sum(1 for r in by_tool[tool] if r.date is None)
        if undated:
            report.notes.append(t("audit.undated_tl0", tool=tool,
                                  count=undated))
    if reg.tl0_anchor is not None:
        anchor = reg.tl0_anchor
        entries = []
        for tool in sorted(by_tool):
            latest = max(by_tool[tool],
                         key=lambda r: (r.date or "", r.line))
            chosen = anchor.for_date(latest.date)
            # Anchor validity window: an anchor only converts
            # readings from its own epoch. A reset recorded
            # after the anchor's valid_from and before the
            # reading makes the offset stale -- report the
            # conversion unavailable (loud, naming the reset)
            # instead of applying it. An undated anchor with
            # resets in the log cannot be placed in an epoch at
            # all, so it likewise does not convert. A reset on
            # the anchor's own valid_from date is ambiguous
            # (order within the day unknown): stated, converted.
            stale = None
            ambiguous = False
            for reset in log.resets:
                if reset.date and latest.date \
                        and reset.date > latest.date:
                    continue
                if chosen.valid_from is None:
                    stale = reset
                    break
                if reset.date and reset.date > chosen.valid_from:
                    stale = reset
                    break
                if reset.date == chosen.valid_from:
                    ambiguous = True
            if stale is not None:
                add(AuditFinding(
                    "WARN", "tl0-anchor-stale",
                    t("audit.anchor_stale", tool=tool,
                      when=stale.date
                      or t("audit.when_unknown")),
                    line=latest.line))
                continue
            if ambiguous:
                report.notes.append(
                    t("audit.anchor_epoch_ambiguous", tool=tool))
            entries.append(StickoutEntry(
                tool=tool, tl0=latest.value, date=latest.date,
                session=latest.session,
                stickout_mm=latest.value + chosen.offset,
                epoch=latest.epoch))
        report.stickout = entries
    else:
        report.notes.append(t("audit.anchor_absent"))
    return report


def stickout_evidence(report: AuditReport, reg: Registry) -> dict:
    """The --tl0-out evidence document: anchor-converted stickout
    per tool, each entry carrying its date and its provenance.
    Only meaningful when the report has a stickout table."""
    anchor = reg.tl0_anchor
    return {
        "source": "runlog-derived",
        "anchor": {"tool_number": anchor.tool_number,
                   "tl0": anchor.tl0,
                   "stickout_mm": anchor.stickout_mm,
                   "offset_mm": anchor.offset} if anchor else None,
        "entries": [
            {"tool_number": e.tool, "tl0": e.tl0,
             "stickout_mm": e.stickout_mm, "date": e.date,
             "session": e.session, "epoch": e.epoch,
             "source": "runlog-derived"}
            for e in report.stickout or []],
    }
