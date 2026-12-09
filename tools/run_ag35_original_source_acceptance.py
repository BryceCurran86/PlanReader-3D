"""Read-only original-source acceptance & evidence runner for AG16–AG35.

Runs strictly read-only against local private original PDFs (never mutates any file,
never copies private PDFs, never bypasses ``trace_canonical_source_bytes``, and always
keeps ``live_app_verified=False`` and ``frozen120_score_granted=False``).

Usage:
    python tools/run_ag35_original_source_acceptance.py --source-dir "<path-to-private-sources>"
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import fitz

from pb_figured_dimension_evidence import extract_dimension_evidence_bundle
from pb_three_laurel_22_finish_combined_customer import issue_original_three_laurel_22_finish_customer_rows
from pb_universal_pdf_rcp_and_exclusion_bridge import extract_multisheet_rcp_inventory_from_pdf
from tools.pb_gpt1_acacia_source_packet import inspect_acacia_original_file


def _audit_maryborough_rcp(source_dir: Path) -> dict[str, Any]:
    pdf = source_dir / "Arch_Combined_Maryborough_Service_Station.pdf"
    if not pdf.is_file():
        return {"status": "SOURCE_NOT_PRESENT"}
    inv = extract_multisheet_rcp_inventory_from_pdf(pdf.read_bytes())
    return {
        "status": inv.status.value,
        "rcp_pages": list(inv.rcp_pages),
        "registered_target_pages": list(inv.registered_target_pages),
        "resolved_region_count": len(inv.resolved_regions),
        "coldroom_panel_region_count": len(inv.coldroom_panel_regions),
        "open_plan_abstained_region_count": len(inv.open_plan_abstained_regions),
        "figured_extent_count": len(inv.figured_extents),
        "figured_extents": [e.to_dict() for e in inv.figured_extents],
        "open_plan_abstained_regions": [r.to_dict() for r in inv.open_plan_abstained_regions],
    }


def _audit_three_laurel_22(source_dir: Path) -> dict[str, Any]:
    pdf = source_dir / "3LAUREL - Construction Plan Set Rev3 08.05.26.pdf"
    if not pdf.is_file():
        return {"status": "SOURCE_NOT_PRESENT"}
    res = issue_original_three_laurel_22_finish_customer_rows(pdf, workspace_id=1)
    return {
        "status": res.status,
        "family_counts": list(res.family_counts),
        "row_count": len(res.customer_rows),
        "reason_codes": list(res.reason_codes),
    }


def _audit_acacia_separate(source_dir: Path) -> dict[str, Any]:
    other_dir = source_dir / "other plans"
    out = {}
    for region, fname in (
        ("Sydney", "01_acacia_sydney.pdf"),
        ("Melbourne", "02_acacia_melbourne.pdf"),
        ("Brisbane", "03_acacia_brisbane.pdf"),
    ):
        pdf = other_dir / fname
        if not pdf.is_file():
            out[region] = {"status": "SOURCE_NOT_PRESENT"}
            continue
        pkg = inspect_acacia_original_file(pdf, expected_region=region)
        doc = fitz.open(pdf)
        try:
            native_dims = {
                str(idx + 1): len(extract_dimension_evidence_bundle(doc[idx], page_num=idx + 1).observations)
                for idx in (1, 7, 8, 9)
            }
        finally:
            doc.close()
        out[region] = {
            "status": pkg.status,
            "source_pages": pkg.source_pages,
            "native_text_dimension_counts": native_dims,
            "commercial_quantities_authorized": False,
        }
    return out


def run_original_source_acceptance(source_dir: Path) -> dict[str, Any]:
    return {
        "maryborough_rcp_bridge": _audit_maryborough_rcp(source_dir),
        "three_laurel_22": _audit_three_laurel_22(source_dir),
        "acacia_separate": _audit_acacia_separate(source_dir),
        "live_app_verified": False,
        "frozen120_score_granted": False,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    report = run_original_source_acceptance(args.source_dir)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
