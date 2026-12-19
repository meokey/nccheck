"""Run-log audit tests (v0.3.2): extraction from the compiled
MDI run-log format, the four audit findings, and the K-anchor
stickout conversion. Synthetic fixtures pin each finding; the
real compiled wasteboard run log is audited opportunistically
when present in this tree.
"""

import json
from pathlib import Path

import pytest

from nccheck import cli, i18n
from nccheck.registry import Registry
from nccheck.runlog import audit_runlog, parse_runlog

TOOL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = TOOL_DIR.parents[1]
REAL_LOG = REPO_ROOT / "05-projects" / "Wasteboard" / "small" / \
    "wasteboard_small_south_runlog_2026-11-28_2026-11-29.md"

MINUS = "\u2212"  # the compiled format mixes Unicode and ASCII minus


@pytest.fixture(autouse=True)
def restore_locale():
    yield
    i18n.set_locale("en")


def _write(tmp_path, text, name="runlog.md"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _audit(text, registry):
    return audit_runlog(parse_runlog(text), registry)


# ---------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------

APPENDIX = """\
## Appendix A

| Tool | Reading | Date / session |
|---|---|---|
| T10 W09907 TL0 | 4.111 | 2026-11-26 manual tool change |
| T10 W09907 TL0 | **4.112** | 2026-11-28 R0b (setter touches) |
| T10 W09907 setter slow touch | {m}61.111 | 2026-11-28 R3 |
| T7 W09901 TL0 | **7.2229** | 2026-11-29 R6 |
| T7 W09901 TL0 | **7.2197** | 2026-11-29 R7 |
| probe-to-blank delta | 2.111 / 2.222 | R3 / R4 |
""".replace("{m}", MINUS)


def test_appendix_table_extraction():
    log = parse_runlog(APPENDIX)
    by_tool = {}
    for r in log.tl0:
        by_tool.setdefault(r.tool, []).append(r)
    # The setter-touch row and the probe-delta row are not TL0.
    assert set(by_tool) == {7, 10}
    t10 = sorted(by_tool[10], key=lambda r: r.value)
    assert [r.value for r in t10] == [4.111, 4.112]
    assert t10[0].date == "2026-11-26"
    assert t10[1].date == "2026-11-28" and t10[1].session == "R0b"
    t7 = sorted(by_tool[7], key=lambda r: r.value)
    assert [r.value for r in t7] == [7.2197, 7.2229]


def test_prose_extraction_merges_with_appendix():
    text = ("## Calibration (2026-11-28)\n\n"
            "### R0b Tool measurement\n"
            f"- touches {MINUS}61.161 / {MINUS}61.101 -> "
            "**TL0(T10) = 4.112** (vs 2026-11-26 reading 4.111)\n"
            "### R0a Power-up\n"
            "- \u63a2\u9488 TL0 = 0.0042 after homing\n"
            + "\n" + APPENDIX)
    log = parse_runlog(text)
    t10 = [r for r in log.tl0 if r.tool == 10]
    # Prose 4.112 (heading date 2026-11-28) merges with the
    # appendix row of the same value/date; 4.111 stays separate.
    assert sorted(r.value for r in t10) == [4.111, 4.112]
    merged = [r for r in t10 if r.value == 4.112][0]
    assert merged.date == "2026-11-28" and merged.session == "R0b"
    # The probe is tool 0.
    assert [r.value for r in log.tl0 if r.tool == 0] == [0.0042]


def test_prb_both_formats_and_plate_prose_ignored():
    text = ("- raw [PRB:-101.111, -102.222, -70.000:1] trigger\n"
            f"- compiled PRB **[{MINUS}130.111, {MINUS}71.222]** folded\n"
            "- folded plate value (100.111, 55.222) is not a reading\n")
    log = parse_runlog(text)
    assert [(p.x, p.y) for p in log.prb] == [
        (-101.111, -102.222), (-130.111, -71.222)]
    assert log.prb[0].z == -70.0 and log.prb[1].z is None


def test_alarm_extraction_excludes_negations():
    text = ("### R6 Surfacing attempt 1\n"
            "- **ALARM: Spindle alarm triggered** at 33 s\n"
            "### R7 Attempt 2\n"
            "- \u518d\u53d1\u4e3b\u8f74\u62a5\u8b66 at the same point\n"
            "### R8 Attempt 3\n"
            "- finished clean, \u96f6\u62a5\u8b66 all the way\n"
            "- no alarm, \u65e0\u62a5\u8b66 either\n")
    log = parse_runlog(text)
    assert [a.session for a in log.alarms] == ["R6", "R7"]


# ---------------------------------------------------------------------
# Findings
# ---------------------------------------------------------------------

def test_tl0_drift_warns(example_registry):
    text = ("## Phase one (2026-01-01)\n### R1 First\n"
            "- **TL0(T5) = 10.000**\n"
            "## Phase two (2026-01-02)\n### R2 Second\n"
            "- **TL0(T5) = 10.080**\n")
    report = _audit(text, example_registry)
    warns = [f for f in report.findings if f.severity == "WARN"]
    assert [f.check_id for f in warns] == ["tl0-drift"]
    assert "10" in warns[0].message and "10.08" in warns[0].message
    assert not report.failed


def test_tl0_within_threshold_no_warn(example_registry):
    text = ("## Phase one (2026-01-01)\n### R1 First\n"
            "- **TL0(T5) = 10.000**\n"
            "## Phase two (2026-01-02)\n### R2 Second\n"
            "- **TL0(T5) = 10.030**\n")
    report = _audit(text, example_registry)
    assert [f for f in report.findings if f.severity == "WARN"] == []


def test_g54_mismatch_fails(example_registry):
    # Example registry G54 (machine frame) is (-200, -200).
    text = f"- check: G54 = ({MINUS}200.500, {MINUS}200.000, {MINUS}70.0)\n"
    report = _audit(text, example_registry)
    fails = [f for f in report.findings if f.severity == "FAIL"]
    assert [f.check_id for f in fails] == ["g54-mismatch"]
    assert report.failed


def test_prb_outside_box_fails(example_registry):
    # Example registry: offset (200, 200), box [0, 200] x [0, 200];
    # this reading converts to plate (-300, 200).
    text = "- trigger [PRB:-500.000, 0.000, 0.000:1]\n"
    report = _audit(text, example_registry)
    fails = [f for f in report.findings if f.severity == "FAIL"]
    assert [f.check_id for f in fails] == ["prb-outside-box"]
    assert report.failed


CLEAN_LOG = (
    "## Phase (2026-01-01)\n### R1 Only run\n"
    f"- check: G54 = ({MINUS}200.000, {MINUS}200.000, {MINUS}80.000), "
    "unchanged\n"
    "- trigger [PRB:-100.000, -50.000, -10.000:1]\n"
    "- **TL0(T5) = 10.000**\n"
    "- all quiet, no alarms\n")


def test_clean_log_has_no_findings(example_registry):
    report = _audit(CLEAN_LOG, example_registry)
    assert report.findings == []
    assert not report.failed
    # Consistency confirmations ride along as notes, not findings.
    assert any("G54" in n for n in report.notes)
    assert any("PRB" in n for n in report.notes)


def test_alarm_events_are_info(example_registry):
    text = ("### R6 Run\n"
            "- **ALARM: Spindle alarm triggered**\n")
    report = _audit(text, example_registry)
    infos = [f for f in report.findings if f.severity == "INFO"]
    assert [f.check_id for f in infos] == ["alarm-event"]
    assert not report.failed


# ---------------------------------------------------------------------
# K anchor
# ---------------------------------------------------------------------

REAL_SERIES = """\
## Appendix A

| Tool | Reading | Date / session |
|---|---|---|
| T10 W09907 TL0 | 4.111 | 2026-11-26 manual |
| T10 W09907 TL0 | **4.112** | 2026-11-28 R0b |
| T7 W09901 TL0 | **7.2229** | 2026-11-29 R6 |
| T7 W09901 TL0 | **7.2197** | 2026-11-29 R7 |
"""


def _anchored_registry(tmp_path) -> Registry:
    data = json.loads(
        (TOOL_DIR / "config" / "machine.example.json").read_text(
            encoding="utf-8"))
    data["tl0_anchor"] = {"tool_number": 10, "tl0": 4.112,
                          "stickout_mm": 40.0}
    path = tmp_path / "anchored.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return Registry.load(path)


def test_anchor_conversion_uses_latest_per_tool(tmp_path):
    reg = _anchored_registry(tmp_path)
    report = _audit(REAL_SERIES, reg)
    assert report.stickout is not None
    entries = {e.tool: e for e in report.stickout}
    # Anchor tool converts to its own measured stickout exactly.
    assert entries[10].tl0 == 4.112
    assert entries[10].stickout_mm == pytest.approx(40.0, abs=1e-9)
    # T7 latest reading is 7.2197 (2026-11-29 R7), not 7.2229.
    assert entries[7].tl0 == 7.2197
    assert entries[7].date == "2026-11-29"
    assert entries[7].stickout_mm == pytest.approx(
        40.0 + (7.2197 - 4.112), abs=1e-9)


def test_anchor_absent_is_consistency_only(example_registry, tmp_path,
                                           capsys):
    report = _audit(REAL_SERIES, example_registry)
    assert report.stickout is None
    assert any("consistency-only" in n for n in report.notes)
    # --tl0-out with no anchor writes nothing.
    log_path = _write(tmp_path, REAL_SERIES)
    out_path = tmp_path / "evidence.json"
    rc = cli.main(["audit", str(log_path), "--config",
                   str(TOOL_DIR / "config" / "machine.example.json"),
                   "--tl0-out", str(out_path)])
    assert rc == 0
    assert not out_path.exists()
    assert "--tl0-out ignored" in capsys.readouterr().out


def test_tl0_out_evidence_file(tmp_path, capsys):
    reg_path = tmp_path / "anchored.json"
    data = json.loads(
        (TOOL_DIR / "config" / "machine.example.json").read_text(
            encoding="utf-8"))
    data["tl0_anchor"] = {"tool_number": 10, "tl0": 4.112,
                          "stickout_mm": 40.0}
    reg_path.write_text(json.dumps(data), encoding="utf-8")
    log_path = _write(tmp_path, REAL_SERIES)
    out_path = tmp_path / "evidence.json"
    rc = cli.main(["audit", str(log_path), "--config", str(reg_path),
                   "--tl0-out", str(out_path)])
    assert rc == 0
    doc = json.loads(out_path.read_text(encoding="utf-8"))
    assert doc["source"] == "runlog-derived"
    entries = {e["tool_number"]: e for e in doc["entries"]}
    assert entries[7]["source"] == "runlog-derived"
    assert entries[7]["date"] == "2026-11-29"
    assert entries[7]["stickout_mm"] == pytest.approx(
        40.0 + (7.2197 - 4.112), abs=1e-9)
    assert "stickout conversion" in capsys.readouterr().out


# ---------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------

def test_cli_audit_clean_and_json(tmp_path, capsys):
    log_path = _write(tmp_path, CLEAN_LOG)
    cfg = str(TOOL_DIR / "config" / "machine.example.json")
    rc = cli.main(["audit", str(log_path), "--config", cfg])
    out = capsys.readouterr().out
    assert rc == 0 and "verdict: PASS" in out
    rc = cli.main(["audit", str(log_path), "--config", cfg,
                   "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0 and payload["mode"] == "audit"
    assert payload["verdict"] == "PASS"
    assert payload["findings"] == []
    assert payload["extracted"]["tl0"][0]["value"] == 10.0
    assert payload["stickout"] is None


def test_cli_audit_g54_mismatch_exit_code(tmp_path, capsys):
    log_path = _write(
        tmp_path,
        f"- G54 = ({MINUS}200.500, {MINUS}200.000, {MINUS}70.0)\n")
    rc = cli.main(["audit", str(log_path), "--config",
                   str(TOOL_DIR / "config" / "machine.example.json")])
    out = capsys.readouterr().out
    assert rc == 1 and "verdict: FAIL" in out
    assert "g54-mismatch" in out


def test_cli_audit_missing_file_exit_2(tmp_path, capsys):
    rc = cli.main(["audit", str(tmp_path / "nope.md"), "--config",
                   str(TOOL_DIR / "config" / "machine.example.json")])
    assert rc == 2
    assert "nccheck:" in capsys.readouterr().err


def test_cli_audit_zh_locale(tmp_path, capsys):
    log_path = _write(tmp_path, CLEAN_LOG)
    rc = cli.main(["audit", str(log_path), "--config",
                   str(TOOL_DIR / "config" / "machine.example.json"),
                   "--lang", "zh"])
    out = capsys.readouterr().out
    assert rc == 0 and "\u7ed3\u8bba\uff1aPASS" in out
    assert "TL0 \u5e8f\u5217" in out


# ---------------------------------------------------------------------
# The real compiled run log (opportunistic)
# ---------------------------------------------------------------------

def test_real_runlog_audits_clean(private_registry):
    if not REAL_LOG.is_file():
        pytest.skip("compiled run log not present in this tree")
    log = parse_runlog(REAL_LOG.read_text(encoding="utf-8"))
    tools = {r.tool for r in log.tl0}
    assert {7, 10} <= tools
    for tool in (7, 10):
        values = sorted(r.value for r in log.tl0 if r.tool == tool)
        assert len(values) == 2 and values[1] - values[0] < 0.01
    assert len(log.g54) == 3 and len(log.prb) == 2
    assert [a.session for a in log.alarms] == ["R6", "R7"]
    report = audit_runlog(log, private_registry)
    assert [f for f in report.findings if f.severity == "FAIL"] == []
    assert [f for f in report.findings if f.severity == "WARN"] == []
    assert not report.failed


def test_anchor_history_segments_by_date(tmp_path):
    # Re-anchored datum: pre-shift readings convert with the old
    # offset, post-shift with the new one.
    data = json.loads(
        (TOOL_DIR / "config" / "machine.example.json").read_text(
            encoding="utf-8"))
    data["tl0_anchor"] = {
        "tool_number": 10, "tl0": 12.0, "stickout_mm": 40.0,
        "valid_from": "2026-12-15",
        "history": [{"tool_number": 10, "tl0": 4.112,
                     "stickout_mm": 40.0,
                     "valid_from": "2026-11-28"}]}
    path = tmp_path / "reanchored.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    reg = Registry.load(path)
    report = _audit(REAL_SERIES, reg)
    entries = {e.tool: e for e in report.stickout}
    # 2026-11-28/29 readings use the historical offset.
    assert entries[10].stickout_mm == pytest.approx(40.0, abs=1e-9)
    assert entries[7].stickout_mm == pytest.approx(
        40.0 + (7.2197 - 4.112), abs=1e-9)
    assert reg.tl0_anchor.offset == pytest.approx(28.0)
