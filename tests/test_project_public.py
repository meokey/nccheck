"""Gate 6 (public link verification) regression tests.

Born from the v0.4.0 docs 404: docs/ had no index.md, so the
GitHub Pages root 404'd while subpages worked, and the promo
post shipped with a dead DOCS link. tools/ is dev-only and does
not project to the public repo, so these tests skip there --
the gate itself only exists in the dev tree.
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "project_public.py"
if not TOOL.is_file():
    pytest.skip("dev-only projection tool not present",
                allow_module_level=True)

_spec = importlib.util.spec_from_file_location("project_public", TOOL)
pp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pp)


def tree(**files):
    return {rel: text.encode("utf-8") for rel, text in files.items()}


HEALTHY = tree(**{
    "README.md": "[docs](docs/index.md) [guide](docs/guide.md#top)\n",
    "docs/index.md": "[guide](guide.md) [home](../README.md) "
                     "[ext](https://example.com/x) [anchor](#top)\n",
    "docs/guide.md": "[index](index.md)\n",
})


def test_healthy_tree_passes():
    assert pp.check_public_links(HEALTHY) == []


def test_missing_docs_index_fails():
    broken = {rel: data for rel, data in HEALTHY.items()
              if rel != "docs/index.md"}
    problems = pp.check_public_links(broken)
    assert any("docs/index.md missing" in p for p in problems)


def test_broken_relative_link_fails_and_is_named():
    broken = dict(HEALTHY)
    broken["docs/guide.md"] = b"[nope](no-such-page.md)\n"
    problems = pp.check_public_links(broken)
    assert len(problems) == 1
    assert "docs/guide.md:1" in problems[0]
    assert "no-such-page.md" in problems[0]


def test_broken_readme_link_fails():
    broken = dict(HEALTHY)
    broken["README.md"] = b"[docs](docs/missing.md)\n"
    problems = pp.check_public_links(broken)
    assert any("README.md" in p for p in problems)


def test_public_urls_cover_root_subpages_and_release():
    urls = pp.public_urls(
        ["docs/index.md", "docs/guide.md", "docs/faq.md"],
        release_url="https://example.com/releases/v1")
    assert urls == [
        "https://meokey.github.io/nccheck/",
        "https://meokey.github.io/nccheck/faq.html",
        "https://meokey.github.io/nccheck/guide.html",
        "https://example.com/releases/v1",
    ]


def test_live_check_requires_200():
    statuses = {"https://a/": 200, "https://b/": 404}
    problems = pp.check_public_urls(
        list(statuses), fetch=statuses.__getitem__)
    assert problems == ["https://b/ returned HTTP 404"]


def test_live_check_fetch_error_is_failure_not_pass():
    def boom(url):
        raise OSError("dns")
    problems = pp.check_public_urls(["https://a/"], fetch=boom)
    assert len(problems) == 1
    assert "fetch failed" in problems[0]


def _write_source(root: Path, files: dict) -> None:
    manifest = {
        "dev_only": ["sync-manifest.json", "tools/**"],
        "exclude_private": [],
        "project": ["docs/*.md", "README.md"],
        "public_native": [],
        "synthetize": [],
        "leak_markers": [],
    }
    root.mkdir(parents=True, exist_ok=True)
    (root / "sync-manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8")
    for rel, text in files.items():
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")


def _run_main(monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", ["project_public.py"] + argv)
    return pp.main()


def test_projection_fails_without_docs_index(tmp_path, monkeypatch,
                                              capsys):
    src = tmp_path / "src"
    _write_source(src, {"docs/guide.md": "# guide\n"})
    rc = _run_main(monkeypatch, ["--source", str(src),
                                 "--out", str(tmp_path / "out")])
    assert rc == 1
    assert "gate 6" in capsys.readouterr().out


def test_projection_fails_with_broken_link(tmp_path, monkeypatch,
                                           capsys):
    src = tmp_path / "src"
    _write_source(src, {
        "docs/index.md": "[gone](gone.md)\n",
    })
    rc = _run_main(monkeypatch, ["--source", str(src),
                                 "--out", str(tmp_path / "out")])
    assert rc == 1
    assert "gone.md" in capsys.readouterr().out


def test_projection_passes_healthy(tmp_path, monkeypatch, capsys):
    src = tmp_path / "src"
    _write_source(src, {
        "README.md": "[docs](docs/index.md)\n",
        "docs/index.md": "[guide](guide.md)\n",
        "docs/guide.md": "# guide\n",
    })
    rc = _run_main(monkeypatch, ["--source", str(src),
                                 "--out", str(tmp_path / "out")])
    assert rc == 0
    assert "gate 6 public links" in capsys.readouterr().out


# -- write-after-gates + --out overlap guard (Must 3) ---------------------

def _write_source_v2(root: Path, files: dict, **manifest_over) -> None:
    manifest = {
        "dev_only": ["sync-manifest.json", "tools/**"],
        "exclude_private": [],
        "project": ["docs/*.md", "README.md"],
        "public_native": [],
        "synthetize": [],
        "leak_markers": [],
    }
    manifest.update(manifest_over)
    root.mkdir(parents=True, exist_ok=True)
    (root / "sync-manifest.json").write_text(
        json.dumps(manifest), encoding="utf-8")
    for rel, text in files.items():
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")


HEALTHY_FILES = {
    "README.md": "[docs](docs/index.md)\n",
    "docs/index.md": "# index\n",
}


def test_leak_gate_failure_writes_no_output(tmp_path, monkeypatch):
    src = tmp_path / "src"
    _write_source_v2(
        src, {**HEALTHY_FILES, "README.md": "SECRETXYZ\n"},
        leak_markers=[{"label": "x", "pattern": "SECRETXYZ"}])
    out = tmp_path / "out"
    rc = _run_main(monkeypatch, ["--source", str(src),
                                 "--out", str(out)])
    assert rc == 1
    assert not out.exists()


def test_gate_failure_leaves_previous_output_untouched(
        tmp_path, monkeypatch):
    src = tmp_path / "src"
    _write_source_v2(src, {"docs/guide.md": "# no index\n"})
    out = tmp_path / "out"
    out.mkdir()
    (out / "sentinel.txt").write_text("previous good tree\n")
    rc = _run_main(monkeypatch, ["--source", str(src),
                                 "--out", str(out)])
    assert rc == 1
    assert (out / "sentinel.txt").read_text() == "previous good tree\n"
    assert not list(tmp_path.glob("out.staging-*"))


def test_reference_diff_failure_writes_no_output(tmp_path, monkeypatch):
    src = tmp_path / "src"
    _write_source_v2(src, HEALTHY_FILES)
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"gone.md": "0" * 40}), encoding="utf-8")
    out = tmp_path / "out"
    rc = _run_main(monkeypatch, ["--source", str(src), "--out", str(out),
                                 "--reference-tree", str(ref)])
    assert rc == 1
    assert not out.exists()


def test_out_overlapping_source_refused(tmp_path, monkeypatch):
    src = tmp_path / "src"
    _write_source_v2(src, HEALTHY_FILES)
    for out in (src, tmp_path, src / "nested-out"):
        rc = _run_main(monkeypatch, ["--source", str(src),
                                     "--out", str(out)])
        assert rc == 1, out
        # Source tree intact after every refusal.
        assert (src / "sync-manifest.json").is_file()
        assert (src / "README.md").is_file()


def test_healthy_projection_replaces_stale_output(tmp_path, monkeypatch):
    src = tmp_path / "src"
    _write_source_v2(src, HEALTHY_FILES)
    out = tmp_path / "out"
    out.mkdir()
    (out / "stale.txt").write_text("stale\n")
    rc = _run_main(monkeypatch, ["--source", str(src),
                                 "--out", str(out)])
    assert rc == 0
    assert (out / "docs" / "index.md").is_file()
    assert not (out / "stale.txt").exists()
    assert not list(tmp_path.glob("out.staging-*"))
    assert not list(tmp_path.glob("out.previous-*"))
