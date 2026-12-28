"""CL50: the 96 signed residential items one by one, measured against expected, from a sealed run of the three scored houses.

    python -m tools.residential_accuracy_report <run folder> [--out report.md]

``run folder`` holds ``sealed/<project>.json`` and ``maps/<project>.identity_map.json``, as the scorer reads them. Nothing here scores or
changes anything: the official scorer decides, and this lays its inputs side by side so that every difference can be seen.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Mapping, Sequence

PROJECTS = {"au_qld_lot16_power": "Lot16", "au_qld_3laurel": "3Laurel", "au_qld_q5446_armstrong32_harlequin": "Q5446"}
TRUTH = Path(__file__).resolve().parents[1] / "benchmarks/frozen_holdout/full_plan_v2/projects"


def deviations(truth: Mapping[str, Any], sealed: Mapping[str, Any], identity_map: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Each signed item with what was expected, what was measured and how far apart they are; ``measured`` is None where nothing was given."""
    by_object: dict[str, dict[str, Mapping[str, Any]]] = defaultdict(dict)
    for q in sealed.get("quantities") or ():
        if not q.get("abstained") and q.get("value") is not None:
            for ref in q.get("object_identity_refs") or ():
                by_object[ref][str(q.get("quantity_id"))] = q
    bound = {b["benchmark_item_id"]: b for b in identity_map.get("bindings") or ()}
    out = []
    for item in truth["items"]:
        if not item.get("denominator_eligible", True):
            continue
        b = bound.get(item["item_id"]) or {}
        found = {k: q for ref in b.get("production_object_identity_refs") or () for k, q in by_object[ref].items()
                 if not b.get("production_family") or q.get("family") == b["production_family"]}
        expected = float(item["expected_quantity"])
        measured = round(sum(float(q["value"]) for q in found.values()), 4) if found else None
        apart = None if measured is None else measured - expected
        out.append({"item_id": item["item_id"], "description": item.get("description") or "", "unit": item.get("unit") or "", "expected": expected, "measured": measured,
                    "difference": None if apart is None else round(apart, 4), "difference_pct": None if apart is None or not expected else round(100.0 * apart / expected, 2),
                    "tolerance_pct": round(100.0 * float(item.get("tolerance_fraction") or 0.0), 2)})
    return out


def report(rows: Mapping[str, Sequence[Mapping[str, Any]]]) -> str:
    fig = lambda v, places=3: "not measured" if v is None else f"{v:,.{places}f}"
    lines = ["| House | Signed items | Measured | Within tolerance | Largest difference |", "|---|---|---|---|---|"]
    for name, items in rows.items():
        read = [r for r in items if r["measured"] is not None]
        inside = [r for r in read if abs(r["difference_pct"] or 0.0) <= r["tolerance_pct"]]
        worst = max(read, key=lambda r: abs(r["difference_pct"] or 0.0), default=None)
        lines.append(f"| {name} | {len(items)} | {len(read)} | {len(inside)} | " + (f"{worst['difference_pct']:+.2f}% ({worst['description'] or worst['item_id']})" if worst else "none") + " |")
    for name, items in rows.items():
        lines += ["", f"### {name}", "", "| Item | Expected | Measured | Difference |", "|---|---|---|---|"]
        for r in items:
            apart = "" if r["difference_pct"] is None else f"{r['difference']:+.3f} {r['unit']} ({r['difference_pct']:+.2f}%)"
            lines.append(f"| {(r['description'] or r['item_id']).replace('|', '/')} | {fig(r['expected'])} {r['unit']} | {fig(r['measured'])}{' ' + r['unit'] if r['measured'] is not None else ''} | {apart} |")
    return "\n".join(lines) + "\n"


def read_run(folder: Path) -> dict[str, list[dict[str, Any]]]:
    load = lambda p: json.loads(p.read_text(encoding="utf-8"))
    return {name: deviations(load(TRUTH / pid / "reference_takeoff.json"), load(folder / "sealed" / f"{pid}.json"), load(folder / "maps" / f"{pid}.identity_map.json"))
            for pid, name in PROJECTS.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--out", type=Path)
    given = parser.parse_args()
    text = report(read_run(given.run))
    given.out.write_text(text, encoding="utf-8") if given.out else print(text)


if __name__ == "__main__":
    main()
