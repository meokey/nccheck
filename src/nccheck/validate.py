"""Single finite/range gate for safety-bearing numeric inputs.

Every number that can move a check verdict -- CLI float
arguments, registry values, OAL supplement entries, header stock
dimensions, declared obstacles -- passes through here. A NaN or
infinity silently falsifies every comparison downstream (a deep
cut against a NaN stock thickness reads as within the skin), and
a negative margin or an inverted interval quietly widens a
forbidden zone's complement, so these are load-time errors
naming the parameter, never values a check has to survive.

Coordinate-like inputs (blank edges, placement, frame offsets)
are only required to be finite: negative coordinates are
legitimate. Callers state the range each parameter actually has
via ``minimum`` / ``exclusive``.
"""

from __future__ import annotations

import json
import math


def require_finite(name: str, value, minimum: float | None = None,
                   exclusive: bool = False) -> float:
    """`value` as a finite float within its declared range, or
    ValueError naming `name`. Booleans are not numbers here."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{name} must be a number, got {value!r}")
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValueError(
            f"{name} must be a number, got {value!r}") from None
    if not math.isfinite(v):
        raise ValueError(f"{name} must be finite, got {value!r}")
    if minimum is not None and (v <= minimum if exclusive
                                else v < minimum):
        bound = f"> {minimum:g}" if exclusive else f">= {minimum:g}"
        raise ValueError(f"{name} must be {bound}, got {v:g}")
    return v


def require_interval(name: str, value) -> tuple[float, float]:
    """A [lo, hi] pair of finite numbers with lo <= hi (a
    reachable-box axis, an obstacle footprint side). An inverted
    interval is an error, never silently swapped: which end the
    author mistyped is not the checker's to guess."""
    try:
        lo_raw, hi_raw = value
    except (TypeError, ValueError):
        raise ValueError(
            f"{name} must be a [min, max] pair, got {value!r}") \
            from None
    lo = require_finite(f"{name}[0]", lo_raw)
    hi = require_finite(f"{name}[1]", hi_raw)
    if lo > hi:
        raise ValueError(
            f"{name} interval is inverted: [{lo:g}, {hi:g}] "
            f"(min must be <= max)")
    return lo, hi


def _reject_constant(token: str):
    # Python's json accepts the non-standard literals NaN /
    # Infinity / -Infinity; a config carrying one is naming a
    # non-finite safety input, so refuse the file outright.
    raise ValueError(
        f"non-finite JSON literal {token!r} is not allowed in "
        f"checker input; write a finite number or omit the value")


def _finite_float(text: str) -> float:
    v = float(text)
    if not math.isfinite(v):
        raise ValueError(
            f"non-finite JSON number {text!r} is not allowed in "
            f"checker input; write a finite number or omit the "
            f"value")
    return v


def loads_json(text: str):
    """json.loads that refuses NaN/Infinity literals and
    overflow-to-infinity numbers (1e999). Raises ValueError
    (JSONDecodeError included) on any refusal."""
    return json.loads(text, parse_constant=_reject_constant,
                      parse_float=_finite_float)
