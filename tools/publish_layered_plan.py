"""Publish a layered floor plan's measured quantities as one sealed, verified customer list (explicit owner opt-in).

    python -m tools.publish_layered_plan --pdf plan.pdf --page 3 --project-id my_project --output-dir out --owner-approved

The list stands on its own: it already holds every opening once, so it must not be added to another opening, floor,
ceiling or finish list of the same project. A normal whole-project handoff publishes the same list by itself when the drawing's printed areas confirm it.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

_COLUMNS = ("section", "element", "location", "finish_system", "quantity", "unit", "quantity_status", "source_page",
            "measurement_method")


def write_publication(result, output_dir: Path, project_id: str) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)

    def dump(name, value):
        (output_dir / name).write_text(json.dumps(value, indent=1, sort_keys=True, default=str), encoding="utf-8")

    dump(f"{project_id}.json", result.sealed_run.to_dict())
    dump("verified_customer_rows.json", list(result.customer_rows))
    dump("not_published.json", list(result.not_published))
    with (output_dir / "customer_list.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow([*_COLUMNS, "measurement_basis"])
        basis = {q.quantity_id: q.metadata["measurement_basis"] for q in result.quantities}
        for row in sorted(result.customer_rows, key=lambda r: (r["section"], r["element"], r["location"], r["quantity_id"])):
            writer.writerow([*(row[c] for c in _COLUMNS), basis[row["quantity_id"]]])
    summary = {"status": result.status, "project_id": project_id, "sealed_run_id": result.sealed_run.run_id,
               "customer_rows_verified": True, "customer_row_count": len(result.customer_rows), "families": result.totals(),
               "printed_area_checks": list(result.measurement.printed_area_checks),
               "not_published": len(result.not_published)}
    dump("publication_summary.json", summary)
    return summary


def main() -> int:
    from pb_layered_plan_publication import publish_layered_plan
    from pb_document_door_head import document_door_head_mm

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--page", type=int, required=True, help="1-based floor plan page")
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--workspace-id", type=int, default=1)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--owner-approved", action="store_true", required=True,
                        help="the project owner has approved publishing these measurements")
    args = parser.parse_args()
    payload = args.pdf.read_bytes()
    result = publish_layered_plan(payload, args.page, project_id=args.project_id, workspace_id=args.workspace_id,
                                  door_head_mm=document_door_head_mm(payload))
    if result.status != "published":
        print(json.dumps({"status": result.status, "reason": result.reason}))
        return 2
    print(json.dumps(write_publication(result, args.output_dir, args.project_id), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
