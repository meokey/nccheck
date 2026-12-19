"""Known-but-divergent code warnings: codes the checker
understands but the machine does not honour as written
(silent no-ops, wrong-axis parameter, clamped overrides,
label/function mismatch). Judged only on the observed
dialect (Makera identity); elsewhere the same codes warn as
plain unmodeled. Synthetic programs only.
"""

import dataclasses

from nccheck.checks import check_modal
from nccheck.parser import parse_program
from nccheck.registry import MachineIdentity

BODY = "G90 G21\nT3 M6\nG0 X10 Y10\nM3 S8000\nG1 Z-1 F300\nM5\n"


def _makera(reg):
    return dataclasses.replace(
        reg, identity=MachineIdentity(
            brand="Makera", model="Z1", variant="Pro"))


def _modal(text, reg):
    prog = parse_program(text, reg.g54_offset,
                         reg.plate_top_machine_z)
    return prog, check_modal(prog, reg)


def _hits(res, needle):
    return [f for f in res.findings if needle in f.message]


def test_noop_codes_warn_aggregated(example_registry):
    reg = _makera(example_registry)
    text = BODY + "M331.3\nM332.3\nM331.3\nM490.4\nM490.5\n"
    _p, res = _modal(text, reg)
    for code in ("M331.3", "M332.3", "M490.4", "M490.5"):
        hits = _hits(res, code)
        assert len(hits) == 1, code
        assert hits[0].severity == "WARN"
        assert "no machine-side effect" in hits[0].message
    assert "x2" in _hits(res, "M331.3")[0].message
    # Handled codes do not repeat as generic unmodeled.
    assert not _hits(res, "does not model")


def test_working_accessory_codes_quiet(example_registry):
    reg = _makera(example_registry)
    text = BODY + "M331.4\nM332.4\n"
    _p, res = _modal(text, reg)
    assert not _hits(res, "M331")
    assert not _hits(res, "does not model")


def test_m496_differing_ab_warns(example_registry):
    reg = _makera(example_registry)
    _p, res = _modal(BODY + "M496 A30 B90\n", reg)
    hits = _hits(res, "M496")
    assert len(hits) == 1 and hits[0].severity == "WARN"
    assert "A30" in hits[0].message and "B90" in hits[0].message


def test_m496_equal_ab_quiet(example_registry):
    # Studio emits A=B; that form is unaffected and stays quiet.
    reg = _makera(example_registry)
    _p, res = _modal(BODY + "M496 A100 B100\n", reg)
    assert not _hits(res, "M496")
    assert not _hits(res, "does not model")


def test_override_clamp_warns(example_registry):
    reg = _makera(example_registry)
    text = BODY + "M220 S0\nM220 S250\nM223 S30\nM223 S250\n"
    _p, res = _modal(text, reg)
    assert len(_hits(res, "M220")) == 2
    assert len(_hits(res, "M223")) == 2
    assert all(f.severity == "WARN"
               for f in _hits(res, "override"))


def test_override_in_range_quiet(example_registry):
    reg = _makera(example_registry)
    text = BODY + "M220 S10\nM220 S200\nM223 S50\nM223 S200\n"
    _p, res = _modal(text, reg)
    assert not _hits(res, "override")
    assert not _hits(res, "does not model")


def test_override_s_is_not_rpm(example_registry):
    # M220/M223 S words are percents: they must not pollute the
    # modal rpm or the spindle-cap maximum.
    reg = _makera(example_registry)
    prog, _res = _modal(BODY + "M220 S100\nM223 S100\n", reg)
    assert prog.max_spindle == (8000.0, 4)


def test_m801_semantics_warn(example_registry):
    reg = _makera(example_registry)
    _p, res = _modal(BODY + "M801\nM801\n", reg)
    hits = _hits(res, "M801")
    assert len(hits) == 1 and hits[0].severity == "WARN"
    assert "x2" in hits[0].message
    assert "M851" in hits[0].message


def test_off_dialect_stays_unmodeled(example_registry):
    # Example identity is not the observed dialect: the codes
    # warn as plain unmodeled, no divergent judgement.
    text = BODY + "M331.3\nM496 A30 B90\nM220 S0\nM801\n"
    _p, res = _modal(text, example_registry)
    assert _hits(res, "does not model")
    assert not _hits(res, "no machine-side effect")
    assert not _hits(res, "override outside")
    assert not _hits(res, "semantics in doubt")


def test_divergent_facts_in_json_data(example_registry):
    reg = _makera(example_registry)
    _p, res = _modal(BODY + "M220 S0\n", reg)
    facts = res.data["divergent_codes"]
    assert facts[0]["code"] == "M220" and facts[0]["s"] == 0.0
    assert "M220" not in (res.data.get("unmodeled_codes") or {})
