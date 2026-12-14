"""Line-hygiene tests: compacted line-length ceiling and
console-only directives in a played file. All programs are
hand-written synthetic strings; the ceiling used here is a
synthetic test value, not any machine's real buffer size."""

import dataclasses

from nccheck.checks import check_modal
from nccheck.parser import Program, parse_program

LIMIT = 20


def _reg(example_registry, **over):
    base = dict(line_length_max=LIMIT)
    base.update(over)
    return dataclasses.replace(example_registry, **base)


def _modal(text, reg):
    prog = parse_program(text, reg.g54_offset,
                         reg.plate_top_machine_z)
    return check_modal(prog, reg)


def _hits(res, needle):
    return [f for f in res.findings if needle in f.message]


# ------------------------------------------------------- line length

def test_line_at_ceiling_is_silent(example_registry):
    # Compacted "G1X10.000Y10.000F500" is exactly LIMIT bytes.
    line = "G1 X10.000 Y10.000 F500"
    assert len(line.replace(" ", "")) == LIMIT
    res = _modal(f"G90 G21\nT3 M6\n{line}\nM5\n",
                 _reg(example_registry))
    assert not _hits(res, "line-length ceiling")


def test_line_over_ceiling_warns(example_registry):
    line = "G1 X10.0000 Y10.000 F500"  # one byte over compacted
    assert len(line.replace(" ", "")) == LIMIT + 1
    res = _modal(f"G90 G21\nT3 M6\n{line}\nM5\n",
                 _reg(example_registry))
    hits = _hits(res, "line-length ceiling")
    assert len(hits) == 1
    assert hits[0].severity == "WARN"
    assert hits[0].line == 3


def test_comments_and_whitespace_do_not_count(example_registry):
    # Long comments (both styles) and padding whitespace are
    # stripped before measuring; only code bytes count.
    text = ("G90 G21 ; a very long trailing comment that would "
            "exceed any ceiling on its own\n"
            "T3 M6 (another long parenthesised comment here)\n"
            "G1    X10    Y10    F500\n"
            "; a full-line comment, also far over the ceiling\n"
            "M5\n")
    res = _modal(text, _reg(example_registry))
    assert not _hits(res, "line-length ceiling")


def test_nested_paren_comment_is_comment(example_registry):
    # Hand-written files nest parentheses inside a comment; the
    # tail must not be measured (or parsed) as code.
    text = ("G90 G21\nT3 M6\n"
            "(Why v2: the preamble (M495) raises Z first, so the "
            "relative move from an assumed height failed)\n"
            "G1 X10 Y10 F500\nM5\n")
    res = _modal(text, _reg(example_registry))
    assert not _hits(res, "line-length ceiling")


def test_message_line_excluded(example_registry):
    # M117 text is not compacted like code and truncation there
    # is benign; it must not trip the ceiling.
    text = ("G90 G21\nT3 M6\n"
            "M117 (a long operator message that runs well past "
            "the ceiling)\n"
            "G1 X10 Y10 F500\nM5\n")
    res = _modal(text, _reg(example_registry))
    assert not _hits(res, "line-length ceiling")


def test_no_ceiling_declared_skips_loudly(example_registry):
    res = _modal("G90 G21\nT3 M6\nG1 X10 Y10 F500\nM5\n",
                 _reg(example_registry, line_length_max=None))
    hits = _hits(res, "line lengths were not checked")
    assert len(hits) == 1
    assert hits[0].severity == "INFO"


def test_multiple_overlong_lines_aggregate(example_registry):
    long_line = "G1 X10.0000 Y10.000 F500"
    text = f"G90 G21\nT3 M6\n{long_line}\n{long_line}\nM5\n"
    res = _modal(text, _reg(example_registry))
    hits = _hits(res, "line-length ceiling")
    assert len(hits) == 1
    assert "2 line(s)" in hits[0].message


# ------------------------------------------------- console directives

def test_dollar_directives_warn(example_registry):
    text = "G90 G21\nT3 M6\n$J X1 F0.5\n$H\nG1 X10 Y10 F500\nM5\n"
    res = _modal(text, _reg(example_registry))
    hits = _hits(res, "console-only")
    assert len(hits) == 1
    assert hits[0].severity == "WARN"
    assert "$J" in hits[0].message and "$H" in hits[0].message
    assert hits[0].line == 3


def test_realtime_characters_warn(example_registry):
    text = "G90 G21\nT3 M6\n?\nG1 X10 Y10 F500\n!\nM5\n"
    res = _modal(text, _reg(example_registry))
    hits = _hits(res, "console-only")
    assert len(hits) == 1
    assert "?" in hits[0].message and "!" in hits[0].message


def test_dollar_in_comment_is_silent(example_registry):
    text = ("G90 G21 ; $J and $H mentioned in a comment\n"
            "T3 M6\nG1 X10 Y10 F500 (not a $H either)\nM5\n")
    res = _modal(text, _reg(example_registry))
    assert not _hits(res, "console-only")


def test_normal_file_is_silent(example_registry):
    text = ("%\nG90 G21\nT3 M6\nS8000 M3\nG0 X10 Y10 Z3\n"
            "G1 Z-2 F200\nG0 Z3\nM5\n%\n")
    res = _modal(text, _reg(example_registry))
    assert not _hits(res, "line-length ceiling")
    assert not _hits(res, "console-only")


def test_project_program_skips_loudly(example_registry):
    prog = Program(has_modal_stream=False)
    res = check_modal(prog, _reg(example_registry))
    hits = _hits(res, "line-length and console-directive")
    assert len(hits) == 1
    assert hits[0].severity == "INFO"
