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

import json
from dataclasses import dataclass
from pathlib import Path

from .i18n import t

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

    def describe(self) -> str:
        src = t("supp.oal_src", source=self.source) if self.source else ""
        if self.oal_mm is None:
            return t("supp.kind_only", kind=self.kind or "?", src=src)
        return t("supp.oal", oal=f"{self.oal_mm:.2f}", src=src)


def load_oal_supplement(path: str | Path) -> dict[int, OalEntry]:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    tools = data.get("tools", data)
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
                float(val["oal_mm"]) if "oal_mm" in val else None,
                val.get("source"),
                str(val["kind"]) if val.get("kind") is not None
                else None)
        else:
            out[number] = OalEntry(float(val))
    return out
