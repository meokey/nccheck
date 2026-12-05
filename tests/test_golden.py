"""Golden tests: every real NC program stored in this repository ran
successfully on the machine, so the checker must not FAIL any of them.
Files with a Studio CAM header must additionally verify cleanly against
the tool library (tool-data check PASS).

The whole module skips when the private registry, the library snapshot
or the NC corpus is absent (e.g. in a public copy of this tool).
"""

from pathlib import Path

import pytest

from nccheck.checks import Options, run_checks
from nccheck.library import Library, discover_library
from nccheck.parser import parse_program

TOOL_DIR = Path(__file__).resolve().parents[1]
_parents = TOOL_DIR.parents
REPO_ROOT = _parents[1] if len(_parents) > 1 else TOOL_DIR
# Real production programs only: exclude this tool's own test
# fixtures. The corpus lives in the development tree's project
# area; only search there when that layout is actually present
# (a standalone checkout of this tool has no such directory, and
# an unbounded parent search is neither safe nor meaningful).
CORPUS = [p for p in sorted(REPO_ROOT.rglob("*.nc"))
          if TOOL_DIR not in p.parents] \
    if (REPO_ROOT / "05-projects").is_dir() else []


@pytest.fixture(scope="module")
def library(private_registry):
    source = discover_library(None, REPO_ROOT)
    if source is None:
        pytest.skip("tool library database not found")
    lib = Library(source)
    yield lib
    lib.close()


@pytest.mark.skipif(not CORPUS, reason="no NC corpus in this tree")
@pytest.mark.parametrize("nc_path", CORPUS,
                         ids=[p.name for p in CORPUS])
def test_real_file_no_fail(nc_path, private_registry, library):
    prog = parse_program(nc_path.read_text(encoding="utf-8",
                                           errors="replace"),
                         private_registry.g54_offset,
                         private_registry.plate_top_machine_z)
    ts = prog.stock["height"] if prog.stock else None
    opts = Options(stock_thickness=ts)
    results = run_checks(prog, private_registry, library, opts)
    failures = [(r.check_id, f.message) for r in results
                for f in r.findings if f.severity == "FAIL"]
    assert not failures, f"{nc_path.name}: {failures}"
    if prog.has_header:
        tool_result = next(r for r in results if r.check_id == "tool-data")
        assert tool_result.status == "PASS", (
            f"{nc_path.name}: tool data not verified: "
            f"{[f.message for f in tool_result.findings]}")
