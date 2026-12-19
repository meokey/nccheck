"""Per-tool supplement: overall length (OAL) and tool kind.

The tool library database records no overall length, so the formula
stickout estimate (stickout = overall length - collar tail) needs the
overall lengths from somewhere else: this small JSON file, kept by
the user next to the machine registry.

An entry in this file is a DECLARATION by the user: this tool
carries a bit collar installed with the collar installer's default
setting, so the formula tier applies to it. Tools absent from the
file never get the formula tier.

An entry may also declare the tool's kind: 'cutter' (the default
when an entry carries no kind), 'laser', 'probe', 'pen' or
'drag_knife'. Kind is user-declared data -- it lives in this
private supplement, never in a model plugin -- and drives the
spindle-rotation checks: a non-rotating attachment must never be
commanded to rotate. A kind-only entry (no oal_mm) is how an
attachment with no meaningful overall length is declared. An
unrecognised kind string is kept verbatim and reported by the
checks as unknown; it is never silently read as 'cutter'. A tool
with no entry at all has unknown kind (not declared either way).

Format:
    {"_comment": "...",
     "tools": {"7": {"oal_mm": 45.0, "source": "published spec"},
               "8": 63.5,
               "9": {"kind": "probe", "source": "user declaration"}}}

A plain number is accepted as shorthand for {"oal_mm": number} with
no recorded source.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .i18n import t
from .validate import loads_json, require_finite

# Recognised tool kinds. Anything else in a supplement entry is an
# unknown kind: reported, never guessed.
TOOL_KINDS = ("cutter", "laser", "probe", "pen", "drag_knife")
# Kinds that must never rotate.
NON_ROTATING_KINDS = ("probe", "pen", "drag_knife")


@dataclass
class OalEntry:
    oal_mm: float | None
    source: str | None = None
    # Declared tool kind as written, or None when the entry does
    # not declare one (the checks then read it as 'cutter').
    kind: str | None = None

    def __post_init__(self):
        # Same gate as the file loader, for programmatic entries:
        # a non-finite oal_mm would make the formula stickout
        # NaN and silently falsify spindle-box comparisons.
        if self.oal_mm is not None:
            self.oal_mm = require_finite(
                "oal_mm", self.oal_mm, minimum=0.0, exclusive=True)

    def describe(self) -> str:
        src = t("supp.oal_src", source=self.source) if self.source else ""
        if self.oal_mm is None:
            return t("supp.kind_only", kind=self.kind or "?", src=src)
        return t("supp.oal", oal=f"{self.oal_mm:.2f}", src=src)


def load_oal_supplement(path: str | Path) -> dict[int, OalEntry]:
    """Load the supplement. An oal_mm must be a finite number
    > 0 and the file must not carry NaN/Infinity literals: a
    non-finite overall length would turn the formula stickout
    estimate NaN and silently falsify every spindle-box
    comparison. Violations raise ValueError naming the entry;
    the CLI reports them and exits 2."""
    data = loads_json(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(
            f"tool supplement {path}: top level must be a JSON "
            f"object")
    tools = data.get("tools", data)
    if not isinstance(tools, dict):
        raise ValueError(
            f"tool supplement {path}: 'tools' must be a JSON "
            f"object keyed by tool number")
    out: dict[int, OalEntry] = {}
    for key, val in tools.items():
        if key.startswith("_"):
            continue
        number = int(key)
        if isinstance(val, dict):
            if "oal_mm" not in val and "kind" not in val:
                raise ValueError(
                    f"tool supplement entry {key!r} declares neither "
                    f"oal_mm nor kind")
            out[number] = OalEntry(
                require_finite(f"tools.{key}.oal_mm", val["oal_mm"],
                               minimum=0.0, exclusive=True)
                if "oal_mm" in val else None,
                val.get("source"),
                str(val["kind"]) if val.get("kind") is not None
                else None)
        else:
            out[number] = OalEntry(require_finite(
                f"tools.{key}.oal_mm", val,
                minimum=0.0, exclusive=True))
    return out
