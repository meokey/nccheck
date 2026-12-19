"""Internationalisation tests: catalog parity, locale resolution
order (--lang flag > NCCHECK_LANG > default en), missing-key
fallback, and a known finding rendered in Chinese under the zh
locale. English is the source locale; the rest of the suite pins
the English wording, so these tests only cover the switching
machinery and the zh catalog.
"""

from pathlib import Path

import pytest

from nccheck import cli, i18n
from nccheck.checks import Options, run_checks
from nccheck.parser import parse_program

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def restore_locale():
    yield
    i18n.set_locale("en")


def test_catalogs_have_identical_keys():
    en, zh = i18n.CATALOGS["en"], i18n.CATALOGS["zh"]
    assert set(zh) == set(en)
    assert len(en) > 100  # the full user-facing surface is catalogued


def test_every_template_renders_in_both_locales():
    # Templates must accept the same parameters in every locale;
    # rendering with dummy values must not raise.
    import string
    for key, template in i18n.CATALOGS["en"].items():
        fields = {name for _, name, _, _ in string.Formatter().parse(template)
                  if name}
        params = {name: "1" for name in fields}
        for locale in ("en", "zh"):
            i18n.set_locale(locale)
            assert i18n.t(key, **params)


def test_locale_resolution_order(monkeypatch):
    monkeypatch.delenv("NCCHECK_LANG", raising=False)
    assert i18n.resolve_locale(None) == "en"
    monkeypatch.setenv("NCCHECK_LANG", "zh")
    assert i18n.resolve_locale(None) == "zh"
    assert i18n.resolve_locale("en") == "en"  # flag beats env
    assert i18n.resolve_locale("zh-CN") == "zh"  # normalisation
    assert i18n.resolve_locale("fr") == "en"  # unknown -> default


def test_missing_key_falls_back_to_english(monkeypatch):
    monkeypatch.setitem(i18n.CATALOGS["en"], "test.only_en",
                        "english only {x}")
    monkeypatch.delitem(i18n.CATALOGS["zh"], "test.only_en",
                        raising=False)
    i18n.set_locale("zh")
    assert i18n.t("test.only_en", x="1") == "english only 1"


def test_zh_locale_renders_known_finding_in_chinese(
        example_registry, synthetic_library):
    i18n.set_locale("zh")
    prog = parse_program((FIXTURES / "bad_setter3d.nc").read_text(),
                         example_registry.g54_offset,
                         example_registry.plate_top_machine_z)
    ts = prog.stock["height"] if prog.stock else None
    results = {r.check_id: r for r in run_checks(
        prog, example_registry, synthetic_library,
        Options(stock_thickness=ts))}
    zone = results["setter-zone"]
    assert zone.status == "FAIL"
    assert "\u5bf9\u5200\u4eea" in zone.title
    assert any("\u67f1\u4f53" in f.message for f in zone.findings
               if f.severity == "FAIL")


def _corpus_file() -> Path:
    # A real production program (as in the golden tests): it passes
    # the full CLI path \u2014 private registry plus auto-discovered
    # library. The corpus head is a probe program with no
    # tool declaration, so the verdict is WARN (spindle-box
    # sweep unverified), never a bare PASS.
    tool_dir = Path(__file__).resolve().parents[1]
    parents = tool_dir.parents
    repo_root = parents[1] if len(parents) > 1 else tool_dir
    # Only search the development tree's project area when that
    # layout is present (see test_golden.py).
    corpus = [p for p in sorted(repo_root.rglob("*.nc"))
              if tool_dir not in p.parents] \
        if (repo_root / "05-projects").is_dir() else []
    if not corpus:
        pytest.skip("no NC corpus in this tree")
    return corpus[0]


def _run_cli(capsys, *args):
    rc = cli.main([str(_corpus_file()), *args])
    return rc, capsys.readouterr().out


def test_cli_lang_flag_selects_chinese(capsys):
    rc, out = _run_cli(capsys, "--lang", "zh")
    assert rc == 0
    assert "\u7ed3\u8bba\uff1aWARN" in out
    assert "\u673a\u5668\u767b\u8bb0\u518c" in out


def test_cli_env_selects_chinese_and_flag_overrides(capsys, monkeypatch):
    monkeypatch.setenv("NCCHECK_LANG", "zh")
    rc, out = _run_cli(capsys)
    assert rc == 0
    assert "\u7ed3\u8bba\uff1aWARN" in out
    rc, out = _run_cli(capsys, "--lang", "en")
    assert rc == 0
    assert "verdict: WARN" in out
