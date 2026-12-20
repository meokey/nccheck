"""Project-file (.mks / .prj) input tests.

The corpus is local-only: the user's own wasteboard project files in
this repository tree plus third-party Z1 Pro projects staged under
hidden_files/corpus-staging (never distributed). Every test skips
gracefully when its corpus file is absent, as the golden NC tests do.
"""

import io
import json
import struct
import zipfile
from pathlib import Path

import pytest

from nccheck.checks import Options, run_checks
from nccheck.cli import main as cli_main
from nccheck.library import Library, discover_library
from nccheck.mks import (MksError, load_project, project_notes,
                         run_project_checks)
from nccheck.parser import parse_program

TOOL_DIR = Path(__file__).resolve().parents[1]
_parents = TOOL_DIR.parents
REPO_ROOT = _parents[1] if len(_parents) > 1 else TOOL_DIR
GOAL_DIR = _parents[2] if len(_parents) > 2 else TOOL_DIR
STAGING = GOAL_DIR / "hidden_files" / "corpus-staging"

# The wasteboard corpus lives in the development tree's project
# area; only search there when that layout is actually present
# (a standalone checkout of this tool has no such directory, and
# an unbounded parent search is neither safe nor meaningful).
WASTEBOARD = [p for p in sorted(REPO_ROOT.rglob("*.mks"))
              if TOOL_DIR not in p.parents] \
    if (REPO_ROOT / "05-projects").is_dir() else []
STAGED = sorted(STAGING.glob("*.mks")) if STAGING.is_dir() else []
CORPUS = WASTEBOARD + STAGED


def _find(name_part: str) -> Path:
    for p in CORPUS:
        if name_part in p.name:
            return p
    pytest.skip(f"corpus file *{name_part}* not present")


@pytest.fixture(scope="module")
def library(private_registry):
    source = discover_library(None, REPO_ROOT)
    if source is None:
        pytest.skip("tool library database not found")
    lib = Library(source)
    yield lib
    lib.close()


def _by_id(results):
    return {r.check_id: r for r in results}


# ------------------------------------------------------------- parsing

@pytest.mark.skipif(not CORPUS, reason="no .mks corpus in this tree")
@pytest.mark.parametrize("mks_path", CORPUS, ids=[p.name for p in CORPUS])
def test_corpus_parses_and_links_resolve(mks_path):
    project = load_project(mks_path)
    assert project.operations, "no operations extracted"
    if project.has_bin:
        for op in project.operations:
            assert op.missing_nodes == 0, (
                f"{op.name}: {op.missing_nodes} unresolved node links")
    else:
        # A container may legitimately hold only makera.prj (no
        # computed scene): parameters only, no geometry anywhere.
        for op in project.operations:
            assert op.n_vertices == 0


def test_pins_extraction_exact():
    project = load_project(_find("pins"))
    assert len(project.operations) == 1
    op = project.operations[0]
    tool = op.tool
    assert tool is not None
    assert tool.number == 10
    assert tool.diameter == pytest.approx(3.18)
    assert tool.spindle == 12000
    assert tool.feed == 2000
    assert tool.plunge_feed == 660
    assert tool.step_down == pytest.approx(1.2)
    assert tool.step_over_mm == pytest.approx(1.59)
    assert op.end_depth == pytest.approx(12.78)
    assert op.zmin == pytest.approx(-12.78, abs=0.01)
    assert op.n_vertices > 20000
    assert project.stock == pytest.approx((228.6, 142.9, 13.18))


def test_surfacing_extraction():
    project = load_project(_find("surfacing"))
    assert len(project.operations) == 1
    op = project.operations[0]
    assert op.tool is not None
    assert op.tool.number == 7
    assert op.tool.diameter == pytest.approx(25.4)
    assert op.zmin == pytest.approx(-0.33, abs=0.01)


def test_stock_spec_discrepancy_is_an_info(private_registry, library):
    project = load_project(_find("pins"))
    notes = project_notes(project)
    assert any(sev == "INFO" and "228.37" in msg and "141.80" in msg
               for sev, msg in notes), notes


# ------------------------------------------------- verdict equivalence

_PAIRS = [
    ("pins", "wasteboard_small_south_pins_2026-11-28.nc"),
    ("throughs", "wasteboard_small_south_throughs_2026-11-28.nc"),
    ("counterbores", "wasteboard_small_south_counterbores_2026-11-28.nc"),
    ("surfacing",
     "wasteboard_small_south_L5_surfacing_2026-11-29-4152f0d5.nc"),
]
_SHARED = ["travel-box", "setter-zone", "z-floor", "tool-data",
           "modal", "north-overhang", "spindle-box"]


@pytest.mark.parametrize("mks_part,nc_name", _PAIRS,
                         ids=[p[0] for p in _PAIRS])
def test_verdict_equivalence_with_sibling_nc(mks_part, nc_name,
                                             private_registry, library):
    mks_path = _find(mks_part)
    nc_path = mks_path.parent / nc_name
    if not nc_path.is_file():
        pytest.skip(f"sibling NC {nc_name} not present")
    project = load_project(mks_path)
    per_op, consistency = run_project_checks(
        project, private_registry, library, Options(), (0.0, 0.0))
    assert consistency.status != "FAIL"
    mks_results = _by_id(per_op[0][1])
    # The full blank rectangle is now declared to the gantry
    # check (east/south edges from placement + stock), so the
    # overall verdict may FAIL on gantry-fit alone at this
    # arbitrary (0, 0) placement; the shared checks below must
    # still agree with the sibling NC and none may FAIL.
    if per_op[0][2] == "FAIL":
        assert [r.check_id for r in per_op[0][1]
                if r.status == "FAIL"] == ["gantry-fit"]

    prog = parse_program(nc_path.read_text(encoding="utf-8",
                                           errors="replace"),
                         private_registry.g54_offset,
                         private_registry.plate_top_machine_z)
    ts = prog.stock["height"] if prog.stock else None
    nc_opts = Options(stock_thickness=ts, blank_north=142.9,
                      blank_west=0.0)
    nc_results = _by_id(run_checks(prog, private_registry, library,
                                   nc_opts))
    for check_id in _SHARED:
        assert nc_results[check_id].status != "FAIL", (
            f"NC {check_id}: "
            f"{[f.message for f in nc_results[check_id].findings]}")
        assert mks_results[check_id].status == \
            nc_results[check_id].status, (
                f"{check_id}: .mks says {mks_results[check_id].status}, "
                f".nc says {nc_results[check_id].status}")


# ------------------------------------------------------- placement

def test_plate_checks_skip_without_placement(private_registry, library):
    project = load_project(_find("pins"))
    per_op, _c = run_project_checks(project, private_registry, library,
                                    Options(), None)
    results = _by_id(per_op[0][1])
    assert results["travel-box"].status == "SKIP"
    assert results["spindle-box"].status == "SKIP"
    # Parameter and stock-relative checks always run.
    assert results["z-floor"].status == "PASS"
    assert results["modal"].status == "PASS"
    assert results["stock-bounds"].status == "PASS"

    per_op, _c = run_project_checks(project, private_registry, library,
                                    Options(), (0.0, 0.0))
    results = _by_id(per_op[0][1])
    assert results["travel-box"].status != "SKIP"
    assert results["spindle-box"].status != "SKIP"


# ------------------------------------------------------- trust rules

def test_machine_block_never_governs(private_registry, library):
    """The pins project's machine block claims a 1200 mm/min feed cap
    while its tool runs at 2000: the modal check must judge against
    the registry (2000 cap) and pass, and the discrepancy must be
    surfaced as a project note."""
    project = load_project(_find("pins"))
    assert project.machine_block.get("max_feed") == 1200
    per_op, _c = run_project_checks(project, private_registry, library,
                                    Options(), None)
    results = _by_id(per_op[0][1])
    assert results["modal"].status == "PASS"
    notes = project_notes(project)
    assert any("1200" in msg for _sev, msg in notes), notes


# ------------------------------------------------------- stickout tier 1

def _rezip_with_prj(src: Path, dst: Path, mutate) -> Path:
    zin = zipfile.ZipFile(src)
    doc = json.loads(zin.read("makera.prj"))
    mutate(doc)
    with zipfile.ZipFile(dst, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "makera.prj":
                data = json.dumps(doc).encode("utf-8")
            zout.writestr(item, data)
    zin.close()
    return dst


def test_project_stickout_is_tier1(tmp_path, private_registry, library):
    src = _find("pins")

    def mutate(doc):
        tool = doc["project"]["lstCoordinate"]["0"]["path"][0] \
            ["tools"][0]
        tool["stickoutLength"] = 25.0

    edited = _rezip_with_prj(src, tmp_path / "pins_stickout.mks",
                             mutate)
    project = load_project(edited)
    assert project.operations[0].tool.stickout == 25.0
    per_op, _c = run_project_checks(project, private_registry, library,
                                    Options(), (0.0, 0.0))
    spindle = _by_id(per_op[0][1])["spindle-box"]
    source = spindle.data["stickout_sources"]["10"]
    assert source["tier"] == "recorded-project"
    assert source["stickout_mm"] == 25.0


def test_cross_operation_tool_number_conflict_fails(
        tmp_path, private_registry, library):
    src = _find("pins")

    def mutate(doc):
        setup = doc["project"]["lstCoordinate"]["0"]
        import copy
        second = copy.deepcopy(setup["path"][0])
        second["pathName"] = "Conflicting twin"
        second["tools"][0]["id"] = "{00000000-0000-0000-0000-000000000000}"
        second["tools"][0]["toolName"] = "OtherTool_9.99"
        setup["path"].append(second)

    edited = _rezip_with_prj(src, tmp_path / "pins_conflict.mks",
                             mutate)
    project = load_project(edited)
    _per_op, consistency = run_project_checks(
        project, private_registry, library, Options(), None)
    assert consistency.status == "FAIL"


# ------------------------------------------------------- edge cases

def test_third_party_edge_file_degrades(private_registry, library):
    path = _find("Jiang-Single")
    project = load_project(path)
    assert len(project.operations) == 1
    op = project.operations[0]
    assert op.tool is None
    per_op, consistency = run_project_checks(
        project, private_registry, library, Options(), None)
    results = _by_id(per_op[0][1])
    assert per_op[0][2] != "FAIL"
    assert consistency.status != "FAIL"
    assert results["tool-data"].status == "SKIP"
    severities = {f.severity for f in results["project-data"].findings}
    assert "WARN" in severities  # no tool declared + unknown type 4


def test_prj_only_parameters(tmp_path, private_registry, library):
    src = _find("pins")
    zin = zipfile.ZipFile(src)
    prj_path = tmp_path / "pins.prj"
    prj_path.write_bytes(zin.read("makera.prj"))
    zin.close()
    project = load_project(prj_path)
    assert not project.has_bin
    op = project.operations[0]
    assert op.n_vertices == 0
    per_op, _c = run_project_checks(project, private_registry, library,
                                    Options(), None)
    results = _by_id(per_op[0][1])
    # Declared depth still judges against the stock: 12.78 of 13.18.
    assert results["z-floor"].status == "PASS"
    assert results["travel-box"].status == "SKIP"
    assert results["stock-bounds"].status == "SKIP"


def test_truncated_mks_is_a_clean_error(tmp_path):
    src = _find("pins")
    broken = tmp_path / "broken.mks"
    broken.write_bytes(src.read_bytes()[:100])
    with pytest.raises(MksError):
        load_project(broken)
    assert cli_main([str(broken)]) == 2


def test_forged_scene_version_is_a_clean_error(tmp_path):
    def s(text: str) -> bytes:
        raw = text.encode("utf-8")
        return struct.pack("<I", len(raw)) + raw

    bin_data = s("scene_v2") + struct.pack("<I", 0) + s("group") + \
        struct.pack("<I", 0)
    prj = json.dumps({"project": {"lstCoordinate": {}}}).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("makera", b"")
        z.writestr("makera.prj", prj)
        z.writestr("makera.bin", bin_data)
    forged = tmp_path / "forged.mks"
    forged.write_bytes(buf.getvalue())
    with pytest.raises(MksError, match="scene_v2"):
        load_project(forged)
    assert cli_main([str(forged)]) == 2
