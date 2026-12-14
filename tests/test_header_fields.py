"""Header-block coverage: declared feed ceiling, thumbnail skip,
unknown-block raw capture, and bare-marker tolerance.

Synthetic headers only, built from fields real Studio exports
demonstrably carry (plus one invented block kind for the generic
unknown-block path)."""

from nccheck.parser import parse_program, scan_declared_machine

G54 = (-205.0, -209.0)
PLATE_Z = -80.0

HEADER = """;@MKR|BEGIN
;@MKR|SCHEMA|v=1.0.0
;@MKR|MACHINE|id=Z1|name=Makera Z1
;@MKR|UNIT|value=mm
;@MKR|MAXFEEDRATE|value=1200
;@MKR|END
"""


def parse(text):
    return parse_program(text, G54, PLATE_Z)


def test_maxfeedrate_recorded_as_hint():
    prog = parse(HEADER + "G21\nG1 X10 Y10 F800\n")
    assert prog.declared_max_feed_rate == 1200.0


def test_maxfeedrate_absent_or_invalid_stays_none():
    assert parse("G21\nG1 X10 F800\n").declared_max_feed_rate is None
    bad = HEADER.replace("value=1200", "value=fast")
    assert parse(bad).declared_max_feed_rate is None
    zero = HEADER.replace("value=1200", "value=0")
    assert parse(zero).declared_max_feed_rate is None


def test_thumbnail_block_skipped_unparsed():
    text = (HEADER
            + ";(thumbnail_image_begin)\n"
            + ";iVBORw0KGgoAAAANSUhEUg==\n"
            + "G1 X999 Y999 F9999\n"  # payload must not become motion
            + ";(thumbnail_image_end)\n"
            + "G21\nG1 X10 Y10 F800\n")
    prog = parse(text)
    assert prog.has_thumbnail is True
    assert prog.max_feed == (800.0, 12)
    bounds = prog.tool_centre_bounds()
    assert bounds is not None and bounds[2] <= 10.0
    # Payload lines contribute no line-hygiene facts either.
    assert all(no not in (8, 9, 10)
               for no, _ in prog.compact_line_lengths)


def test_no_thumbnail_no_flag():
    assert parse(HEADER + "G21\n").has_thumbnail is False


def test_unknown_block_recorded_raw_not_judged():
    text = (HEADER
            + ";@MKR|FUTUREBLOCK|index=3|kind=whatever\n"
            + ";@MKR|FUTUREBLOCK|index=4\n"
            + "G21\nG1 X10 Y10 F800\n")
    prog = parse(text)
    assert prog.header_extra["FUTUREBLOCK"] == [
        {"index": "3", "kind": "whatever"}, {"index": "4"}]
    assert prog.has_header is True
    assert len(prog.segments) == 1


def test_known_blocks_not_duplicated_into_extra():
    prog = parse(HEADER + "G21\n")
    for kind in ("MACHINE", "UNIT", "MAXFEEDRATE"):
        assert kind not in prog.header_extra


def test_bare_marker_header_tolerated():
    text = ("@MKR|BEGIN\n"
            "@MKR|MACHINE|id=Z1|name=Makera Z1\n"
            "@MKR|MAXFEEDRATE|value=1200\n"
            "@MKR|END\n"
            "G21\nG1 X10 Y10 F800\n")
    prog = parse(text)
    assert prog.has_header is True
    assert prog.machine is not None and prog.machine.model == "Z1"
    assert prog.declared_max_feed_rate == 1200.0
    assert len(prog.segments) == 1
    declared = scan_declared_machine(text)
    assert declared is not None and declared.model == "Z1"
