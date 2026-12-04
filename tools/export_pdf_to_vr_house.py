#!/usr/bin/env python3
"""Export an uploaded architectural floor-plan PDF into VR review + editable local design copy.

Generates strictly local, review-only artifacts (never granting commercial
takeoff authority and never overwriting the source PDF or frozen holdout):

1. ``review_scene.json`` — immutable ``SceneManifest`` (``readOnly: true``)
2. ``editable_design_copy.json`` — opt-in ``planreader-local-vr-review`` v1 draft
   (emitted when source heights are documented OR ``--nominal-height-m`` is
   explicitly confirmed by the user)
3. ``actual_plan_overlay.png`` — visual verification overlay on the original page
4. ``inventory_summary.json`` — full wall, opening, internal/exterior room &
   rejected-room diagnostic inventory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pb_vr_source_plan_scene_builder import (
    build_building_editable_vr_design_copy,
    build_editable_vr_design_copy,
    export_building_review_scene,
    export_source_plan_review_scene,
    extract_building_source_plan,
    extract_source_plan_geometry,
    render_source_plan_overlay_png,
)
from tools.gpt3_safe_original_report_output import (
    preflight_new_diagnostic,
    write_new_diagnostic,
)

_FROZEN_ROOT = _REPO_ROOT / "benchmarks" / "frozen_holdout" / "full_plan_v2"


def _detect_git_head_short() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(_REPO_ROOT),
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        )
        return out.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--pdf", required=True, type=Path, help="Path to original architectural PDF")
    parser.add_argument("--out-dir", required=True, type=Path, help="New or empty output directory")
    parser.add_argument("--page-index", type=int, default=None, help="0-based floor plan page (auto-detected if omitted)")
    parser.add_argument("--scale-ratio", type=float, default=None, help="Override printed 1:N scale ratio")
    parser.add_argument("--workspace-id", type=int, default=1)
    parser.add_argument("--document-id", type=int, default=1)
    parser.add_argument("--project-id", default="SOURCE-PLAN-VR")
    parser.add_argument(
        "--nominal-height-m",
        type=float,
        default=None,
        help="Explicitly user-confirmed nominal wall/ceiling height in metres when PDF lacks documented heights",
    )
    parser.add_argument("--dpi", type=int, default=150, help="Overlay PNG resolution")
    parser.add_argument("--git-head", default="", help="Optional git HEAD short SHA stamped onto overlay banner")
    parser.add_argument(
        "--all-storeys",
        action="store_true",
        help="Discover and export every architectural building storey into one unified multi-level VR scene",
    )
    args = parser.parse_args(argv)

    if not args.pdf.is_file() or args.pdf.is_symlink():
        raise SystemExit("original PDF not found (a regular file is required)")

    protected = (args.pdf, _FROZEN_ROOT, _REPO_ROOT / "documents")
    out_dir = args.out_dir
    review_path = out_dir / "review_scene.json"
    design_path = out_dir / "editable_design_copy.json"
    summary_path = out_dir / "inventory_summary.json"
    overlay_path = out_dir / "actual_plan_overlay.png"

    for target in (review_path, summary_path):
        preflight_new_diagnostic(target, protected_roots=protected)

    git_head = str(args.git_head or "").strip() or _detect_git_head_short()

    if args.all_storeys and args.page_index is None:
        building = extract_building_source_plan(args.pdf, scale_ratio=args.scale_ratio)
        review = export_building_review_scene(
            building,
            workspace_id=args.workspace_id,
            document_id=args.document_id,
            project_id=args.project_id,
        )
        review_json = json.dumps(review, indent=2, sort_keys=True) + "\n"
        write_new_diagnostic(review_path, review_json, protected_roots=protected)

        design_written = False
        hosted_by_level: dict[str, set[str]] = {}
        opening_hosting_by_level: dict[str, Any] = {}
        ve = building.storeys[0].vertical_evidence
        can_build_design = (
            (ve.wall_height_m is not None and ve.wall_height_authority != "unknown_height")
            or args.nominal_height_m is not None
        )
        if can_build_design:
            preflight_new_diagnostic(design_path, protected_roots=protected)
            design = build_building_editable_vr_design_copy(
                review,
                building,
                user_confirmed_nominal_wall_height_m=args.nominal_height_m,
                user_confirmed_nominal_ceiling_height_m=args.nominal_height_m,
            )
            design_json = json.dumps(design, indent=2, sort_keys=True) + "\n"
            write_new_diagnostic(design_path, design_json, protected_roots=protected)
            design_written = True
            for w in design["geometry"]["walls"]:
                lvl = str(w.get("levelId") or "level-1")
                hosted_by_level.setdefault(lvl, set()).update(
                    str(o["openingId"]) for o in w.get("openings", [])
                )
            opening_hosting_by_level = dict(design["nominalAssumptions"].get("openingHostingByLevel", {}))

        overlay_bytes_by_level: dict[str, int] = {}
        for storey in building.storeys:
            lvl_overlay = out_dir / f"actual_plan_overlay_{storey.level_id}.png"
            preflight_new_diagnostic(lvl_overlay, protected_roots=protected)
            render_source_plan_overlay_png(
                args.pdf,
                storey,
                lvl_overlay,
                dpi=args.dpi,
                git_head=git_head,
                hosted_opening_ids=hosted_by_level.get(storey.level_id) if design_written else None,
            )
            overlay_bytes_by_level[storey.level_id] = lvl_overlay.stat().st_size

        inventory = building.inventory_summary()
        inventory["git_head"] = git_head
        if opening_hosting_by_level:
            inventory["opening_hosting_by_level"] = opening_hosting_by_level
        inventory["artifacts"] = {
            "review_scene_sha256": hashlib.sha256(review_json.encode("utf-8")).hexdigest(),
            "editable_design_copy_written": design_written,
            "overlay_png_bytes_by_level": overlay_bytes_by_level,
        }
        write_new_diagnostic(
            summary_path,
            json.dumps(inventory, indent=2, sort_keys=True) + "\n",
            protected_roots=protected,
        )
        print(json.dumps(inventory, indent=2, sort_keys=True))
        return 0

    extracted = extract_source_plan_geometry(
        args.pdf,
        page_index=args.page_index,
        scale_ratio=args.scale_ratio,
    )
    review = export_source_plan_review_scene(
        extracted,
        workspace_id=args.workspace_id,
        document_id=args.document_id,
        project_id=args.project_id,
    )

    review_json = json.dumps(review, indent=2, sort_keys=True) + "\n"
    write_new_diagnostic(review_path, review_json, protected_roots=protected)

    design_written = False
    hosted_opening_ids: set[str] | None = None
    opening_hosting_summary: dict[str, object] | None = None
    ve = extracted.vertical_evidence
    can_build_design = (
        (ve.wall_height_m is not None and ve.wall_height_authority != "unknown_height")
        or args.nominal_height_m is not None
    )
    if can_build_design:
        preflight_new_diagnostic(design_path, protected_roots=protected)
        design = build_editable_vr_design_copy(
            review,
            extracted,
            user_confirmed_nominal_wall_height_m=args.nominal_height_m,
            user_confirmed_nominal_ceiling_height_m=args.nominal_height_m,
        )
        design_json = json.dumps(design, indent=2, sort_keys=True) + "\n"
        write_new_diagnostic(design_path, design_json, protected_roots=protected)
        design_written = True
        hosted_opening_ids = {
            str(o["openingId"])
            for w in design["geometry"]["walls"]
            for o in w.get("openings", [])
        }
        opening_hosting_summary = dict(design["nominalAssumptions"].get("openingHostingSummary", {}))

    preflight_new_diagnostic(overlay_path, protected_roots=protected)
    render_source_plan_overlay_png(
        args.pdf,
        extracted,
        overlay_path,
        dpi=args.dpi,
        git_head=git_head,
        hosted_opening_ids=hosted_opening_ids,
    )

    inventory = extracted.inventory_summary()
    inventory["git_head"] = git_head
    inventory["rooms_breakdown"] = [
        {
            "roomId": r.room_id,
            "label": r.label,
            "spaceClass": r.space_class,
            "ceilingProfile": r.ceiling_profile,
            "areaM2": r.area_m2,
            "vertexCount": len(r.polygon_m),
            "holeCount": len(r.interior_holes_m),
            "floorFinishHint": r.floor_finish_hint,
        }
        for r in extracted.rooms
    ]
    if opening_hosting_summary is not None:
        inventory["opening_hosting_summary"] = opening_hosting_summary
    inventory["rejected_rooms"] = [r.to_dict() for r in extracted.rejected_rooms]
    inventory["artifacts"] = {
        "review_scene_sha256": hashlib.sha256(review_json.encode("utf-8")).hexdigest(),
        "editable_design_copy_written": design_written,
        "overlay_png_bytes": overlay_path.stat().st_size,
    }
    write_new_diagnostic(
        summary_path,
        json.dumps(inventory, indent=2, sort_keys=True) + "\n",
        protected_roots=protected,
    )
    print(json.dumps(inventory, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
