import sqlite3
import sys
from pathlib import Path

import pytest

TOOL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = TOOL_DIR.parents[1]
sys.path.insert(0, str(TOOL_DIR / "src"))

from nccheck.library import Library, LibrarySource  # noqa: E402
from nccheck.registry import Registry  # noqa: E402


@pytest.fixture(scope="session")
def example_registry() -> Registry:
    return Registry.load(TOOL_DIR / "config" / "machine.example.json")


@pytest.fixture(scope="session")
def private_registry() -> Registry:
    path = TOOL_DIR / "config" / "z1pro-registry.private.json"
    if not path.is_file():
        pytest.skip("private machine registry not present")
    return Registry.load(path)


@pytest.fixture()
def synthetic_library(tmp_path) -> Library:
    """A minimal tool/material database with known contents:
    tool #3 'TestTool_4.0', shank 6 mm, cutting diameter 4 mm,
    recorded stickout 20 mm; tool #4 'TestTool_2.0', cutting
    diameter 2 mm, stickout NOT recorded (NULL), flute 8 mm."""
    db_path = tmp_path / "synthetic_library.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE t_CustomCutterList (cutterNumber INTEGER, "
        "cutterName TEXT, cutterDiameter REAL, cutterTipDiameter REAL, "
        "cutterStickoutLength REAL, cutterFluteLength REAL)")
    conn.execute(
        "INSERT INTO t_CustomCutterList VALUES "
        "(3, 'TestTool_4.0', 6.0, 4.0, 20.0, 12.0)")
    conn.execute(
        "INSERT INTO t_CustomCutterList VALUES "
        "(4, 'TestTool_2.0', 6.0, 2.0, NULL, 8.0)")
    conn.execute(
        "CREATE TABLE t_MakeraCutterList (cutterNumber INTEGER, "
        "cutterName TEXT, cutterDiameter REAL, cutterTipDiameter REAL, "
        "cutterStickoutLength REAL, cutterFluteLength REAL)")
    conn.execute(
        "CREATE TABLE t_CustomerMaterialSpecs (materialName TEXT, "
        "length REAL, width REAL, height REAL)")
    conn.execute(
        "CREATE TABLE t_MaterialSpecs (materialName TEXT, "
        "length REAL, width REAL, height REAL)")
    conn.commit()
    conn.close()
    lib = Library(LibrarySource("explicit", db_path))
    yield lib
    lib.close()
