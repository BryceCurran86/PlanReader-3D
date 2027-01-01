"""How sure the take-off is and what it could not read, and how what was used on site compares with it."""
from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from pb_residential_heights_ceilings import window_height_is_assumed
from pb_residential_whole_building import storeys, whole_cost

OVER_PCT = 10.0


def _could_not_read(page: Mapping[str, Any]) -> list[str]:
    review = page.get("residential_review") or {}
    audit = review.get("drawn_opening_audit") or page.get("drawn_opening_audit") or {}
    out = []

    def said(words: str, found: Any) -> None:
        names = [str(f.get("tag") or f.get("name") or f.get("label") or f.get("text") or "") if isinstance(f, Mapping) else str(f) for f in found or ()]
        names = [n for n in dict.fromkeys(names) if n]
        if found:
            out.append(f"{words}: {len(found)}" + (f" ({', '.join(names[:12])}{' and more' if len(names) > 12 else ''})" if names else ""))

    said("Room names with no room closed round them", page.get("room_names_without_a_room"))
    said("Printed areas with no room traced", page.get("printed_areas_without_a_traced_space"))
    said("Door or window tags with no opening found", audit.get("printed_tags_exceed_openings"))
    said("Windows left out because no type is given", audit.get("windows_left_out_for_want_of_a_type"))
    takeoff = review.get("unified_nine_trade_takeoff") or {}
    tall = [o for o in takeoff.get("openings") or () if not o.get("opening_height_mm")]
    if tall:
        out.append(f"Doors and windows with no height: {len(tall)}")
    standard = sum(window_height_is_assumed(o) for o in takeoff.get("openings") or ())
    if standard:
        out.append(f"Windows with no height to read, taken at the standard height: {standard}")
    unnamed = [r for r in page.get("regions") or () if "UNLABELLED" in str(r.get("display_name") or "").upper()]
    if unnamed:
        out.append(f"Rooms with no name on the plan: {len(unnamed)}")
    return out


def accuracy_report(report: Mapping[str, Any]) -> list[dict[str, Any]]:
    """For each plan: how many lines were measured, estimated or held, which totals add up, and what was not read."""
    rows = []
    for page, schedule, levels in storeys(report):
        lines = [r for r in schedule.get("rows") or () if r.get("kind") == "total"]
        many = {s: sum(r["status"] == s for r in lines) for s in ("Measured", "Estimate", "Needs review")}
        checks = schedule.get("checks") or ()
        failed = [str(c["check"]) for c in checks if not c.get("passed")]
        scale = (page.get("residential_review") or {}).get("scale_cross_check") or {}
        printed = [a for a in (scale.get("axes") or {}).values() if a.get("verified")]
        rows.append({
            "PDF page": page["page_index"] + 1, "Levels": levels, "Lines": len(lines), "Measured": many["Measured"], "Estimate": many["Estimate"], "Needs review": many["Needs review"],
            "Measured (%)": round(100.0 * many["Measured"] / len(lines), 1) if lines else None,
            "Totals that add up": f"{sum(bool(c.get('passed')) for c in checks)} of {len(checks)}",
            "Outside size against the printed size": f"within {max(float(a['relative_difference']) for a in printed) * 100:.1f}%, {len(printed)} way{'s' if len(printed) > 1 else ''}" if printed else "No printed overall size matched",
            "Could not read": "; ".join(_could_not_read(page) + [f"Does not add up: {f}" for f in failed]) or "Nothing known",
            "Held for review": "; ".join(f"{r['item']}: {r.get('note') or 'no reason given'}" for r in lines if r["status"] == "Needs review") or "Nothing",
        })
    done = {int(p["page_index"]) for p, _s, _n in storeys(report)}
    for p in report.get("pages") or ():
        i = int(p.get("page_index", -1))
        if i in done or p.get("already_drawn_on"):
            continue
        rows.append({"PDF page": i + 1, "Could not read": "This plan was not measured: " + str(p.get("reason") or "no rooms were found").replace("_", " ")})
    return rows


def estimated_lines(report: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The priced lines of the building, each under the trade that uses it."""
    from pb_residential_commercial_outputs import _classify_line_to_trade_pack

    out = []
    for x in whole_cost(report)["lines"]:
        quantity = float(x.get("quantity") or 0.0)
        if quantity > 0 and math.isfinite(quantity):
            out.append({"key": str(x["rate_key"]), "Trade": _classify_line_to_trade_pack(str(x["rate_key"]), str(x.get("item") or "")), "Item": str(x.get("item") or x["rate_key"]),
                        "Unit": str(x.get("unit") or ""), "Estimated": round(quantity, 2), "rate": float(x.get("unit_rate") or 0.0)})
    return sorted(out, key=lambda r: (r["Trade"], r["Item"]))


def against_site(lines: Sequence[Mapping[str, Any]], used: Mapping[str, Any]) -> list[dict[str, Any]]:
    """What was used on site beside what was estimated. A line nobody has counted yet has no difference."""
    out = []
    for x in lines:
        row = {"Trade": x["Trade"], "Item": x["Item"], "Unit": x["Unit"], "Estimated": x["Estimated"], "Used on site": None, "Difference": None, "Difference (%)": None, "Cost of the difference ($)": None, "": ""}
        try:
            actual = float(used[x["key"]])
        except (KeyError, TypeError, ValueError):
            actual = math.nan
        if math.isfinite(actual) and actual >= 0:
            more = actual - x["Estimated"]
            share = 100.0 * more / x["Estimated"]
            row.update({"Used on site": actual, "Difference": round(more, 2), "Difference (%)": round(share, 1), "Cost of the difference ($)": round(more * x["rate"], 2),
                        "": "Over the estimate" if share > OVER_PCT else "Under the estimate" if share < -OVER_PCT else "Close"})
        out.append(row)
    return out


def _file(folder: Path, job: str) -> Path:
    return Path(folder) / ((re.sub(r"[^A-Za-z0-9_-]", "_", str(job)) or "job") + ".json")


def site_quantities(folder: Path, job: str) -> dict[str, float]:
    try:
        kept = json.loads(_file(folder, job).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): float(v) for k, v in kept.items() if isinstance(v, (int, float)) and math.isfinite(v) and v >= 0} if isinstance(kept, dict) else {}


def keep_site_quantities(folder: Path, job: str, used: Mapping[str, Optional[float]]) -> None:
    where = _file(folder, job)
    where.parent.mkdir(parents=True, exist_ok=True)
    kept = {str(k): float(v) for k, v in used.items() if v is not None and math.isfinite(float(v)) and float(v) >= 0}
    part = where.with_suffix(".part")
    part.write_text(json.dumps(kept, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(part, where)


__all__ = ["accuracy_report", "estimated_lines", "against_site", "site_quantities", "keep_site_quantities"]
