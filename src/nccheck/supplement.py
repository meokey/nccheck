"""Per-tool overall-length (OAL) supplement.

The tool library database records no overall length, so the formula
stickout estimate (stickout = overall length - collar tail) needs the
overall lengths from somewhere else: this small JSON file, kept by
the user next to the machine registry.

An entry in this file is a DECLARATION by the user: this tool
carries a bit collar installed with the collar installer's default
setting, so the formula tier applies to it. Tools absent from the
file never get the formula tier.

Format:
    {"_comment": "...",
     "tools": {"7": {"oal_mm": 45.0, "source": "published spec"},
               "8": 63.5}}

A plain number is accepted as shorthand for {"oal_mm": number} with
no recorded source.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .i18n import t


@dataclass
class OalEntry:
    oal_mm: float
    source: str | None = None

    def describe(self) -> str:
        src = t("supp.oal_src", source=self.source) if self.source else ""
        return t("supp.oal", oal=f"{self.oal_mm:.2f}", src=src)


def load_oal_supplement(path: str | Path) -> dict[int, OalEntry]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    tools = data.get("tools", data)
    out: dict[int, OalEntry] = {}
    for key, val in tools.items():
        if key.startswith("_"):
            continue
        number = int(key)
        if isinstance(val, dict):
            out[number] = OalEntry(float(val["oal_mm"]),
                                   val.get("source"))
        else:
            out[number] = OalEntry(float(val))
    return out
