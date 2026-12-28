"""Stairs as drawn: risers, treads and the length of the flights, listed on one floor only."""
from __future__ import annotations

import re
from typing import Any, Mapping, Optional, Sequence

_PRINTED_RE = re.compile(r"\b(\d{1,2})\s*R(?:ISERS?)?\s*(?:@|AT)\s*(\d{3})\b|\bRISERS\s*=\s*(\d{1,2})\s*(?:@|AT)\s*(\d{3})\b", re.IGNORECASE)


USUAL_RISER_MM = 180


def stairs_on_this_floor(stairs: Sequence[Mapping[str, Any]], text: str = "", *, storey: Mapping[str, Any] | None = None) -> Optional[dict[str, Any]]:
    """What the stairs drawn here are made of. One drawn again on the floor above is listed there, where all of it shows; a floor between two others
    keeps the flights it draws, as they are the ones that climb this storey."""
    again, lowest = set((storey or {}).get("stairs_also_above") or ()), not (storey or {}).get("storey_below")
    here = [s for i, s in enumerate(stairs or ()) if s.get("tread_lines") and not (i in again and (lowest or list(s.get("directions") or ()) == ["UP"]))]
    if not here:
        return None
    flights = [int(n) for s in here for n in s["tread_lines"]]
    goings = [int(s.get("going_mm") or 0) for s in here for _n in s["tread_lines"]]
    printed = [(int(m.group(1) or m.group(3)), int(m.group(2) or m.group(4))) for m in _PRINTED_RE.finditer(str(text or ""))]
    printed = [(n, h) for n, h in printed if 2 <= n <= 25 and 115 <= h <= 200]
    out = {"stairs": len(here), "flights": flights, "risers": sum(flights), "treads": sum(max(0, n - 1) for n in flights),
           "going_mm": sorted(set(goings)), "run_lm": round(sum(max(0, n - 1) * g for n, g in zip(flights, goings)) / 1000.0, 3), "riser_mm": None, "printed": False,
           "rail_lm": round(sum(max(0, n - 1) * (g * g + USUAL_RISER_MM ** 2) ** 0.5 for n, g in zip(flights, goings)) / 1000.0, 3)}
    if printed and sum(n for n, _h in printed) >= out["risers"]:
        heights = [h for n, h in printed for _ in range(n)]
        out.update(risers=len(heights), riser_mm=sorted({h for _n, h in printed}), rise_mm=sum(heights), printed=True)
        if len(out["going_mm"]) == 1:           # the rail follows the slope
            going = out["going_mm"][0]
            out["rail_lm"] = round(sum((going * going + h * h) ** 0.5 for h in heights) / 1000.0, 3)
    return out


__all__ = ["stairs_on_this_floor"]
