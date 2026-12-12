"""Audit shared PlanReader rules for hardcoded benchmark job selectors.

This is a fail-closed *incremental regression guard*, not proof of full
repository generality. It only audits a deliberately enumerated set of
generic engine modules. Private SHA locks / drawing-specific fixtures belong
in source-admission adapters and tests, never in these common policy modules.

Historical source-specific floor/ceiling geometry is isolated in source-
admission adapters, not shared policy. The generic correspondence engine
is audited like other common producers. The adapter remains an explicit
migration blocker until source-owned generic geometry proves parity.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Iterable

_PROJECT = re.compile(
    r"(?:maryborough|acacia|q5446|3[_ -]?laurel|lot[_ -]?16)",
    re.IGNORECASE,
)
_HARDWIRED_SHA = re.compile(r"^[a-f0-9]{64}$", re.IGNORECASE)

# Proven current-main generic producer paths; extend when a common producer is
# introduced. Never add source-specific adapters here as an excuse to delete
# private-original SHA authentication.
SHARED_PRODUCTION_RULES = (
    "pb_external_footprint_first_trace.py",
    "pb_physical_wall_candidate_authority.py",
    "pb_physical_opening_authority.py",
    "pb_opening_host_binding_authority.py",
    "pb_opening_host_frame_authority.py",
    "pb_live_opening_area_quantity_publication.py",
    "pb_live_floor_finish_customer_projection.py",
    "pb_live_ceiling_customer_projection.py",
    "pb_live_ceiling_area_customer_projection.py",
    "pb_live_wall_opening_authority_composition.py",
    "pb_source_floor_plan_page_scope.py",
    "pb_source_green_hatch_room_exclusion.py",
    "pb_source_internal_door_completeness_shadow.py",
    "pb_layered_wall_doorway_room_ring_shadow.py",
    "pb_source_room_trace_acceptance_runtime.py",
    "pb_new_source_trace_preview.py",
    # Shared source-closed project handoff: registered signed-family issuers
    # are looked up by immutable source SHA in
    # pb_source_registered_family_issuers.py, never by project here (#4594 P0).
    "tools/run_source_closed_project_handoff.py",
    "pb_planreader_3d_app.py",
    # General wall / floor-finish layer roles and the producers that read them (no template layer literals).
    "pb_source_layer_roles.py",
    "pb_layered_plan_measurement_shadow.py",
    "pb_document_door_head.py",
    "pb_layered_plan_publication.py",
    "pb_source_tiled_face.py",
    "pb_native_balanced_area_table.py",
    "pb_opening_label_aperture_reconciliation.py",
    "pb_source_room_tagged_dimension_area_shadow.py",
    "pb_source_wall_bounded_room_dimension_shadow.py",
    "pb_source_chain_bounded_room_shadow.py",
    "pb_chain_room_ceiling_publication.py",
    "pb_source_rcp_closed_ceiling_region_producer.py",
    "pb_source_rcp_ceiling_correspondence_registrar.py",
    "pb_source_elevation_wall_tile_shadow.py",
    "pb_source_floor_wall_face_correspondence_shadow.py",
    "pb_source_floor_opening_correspondence_shadow.py",
    "pb_source_painted_wall_corner_witness.py",
    "pb_source_shared_dwelling_envelope_shadow.py",
    "pb_source_wall_endpoint_aperture_review_shadow.py",
    "pb_source_room_gap_audit.py",
    "pb_source_room_opening_review.py",
    "pb_vr_source_plan_scene_builder.py",
    "pb_editable_3d_inspector_panel.py",
    "tools/export_pdf_to_vr_house.py",
    "pb_registered_floor_finish_scope.py",
    "pb_physical_scale_authority.py",
    "pb_source_dimension_witness_scale_shadow.py",
    "pb_source_fixture_wall_scope.py",
    "pb_source_structural_cleanup.py",
    "pb_source_native_tiled_room_face_authority.py",
    "pb_source_cross_view_floor_correspondence_shadow.py",
    "pb_cross_view_floor_finish_authority.py",
    "pb_cross_view_ceiling_finish_authority.py",
    "pb_cross_view_room_area_authority.py",
    "pb_live_section_floor_connection.py",
    "pb_live_section_ceiling_connection.py",
    "pb_live_section_discovery.py",
    "pb_section_source_authentication.py",
    "pb_section_figured_metric_connection.py",
    "pb_live_section_customer_output.py",
    "pb_live_floor_area_quantity_publication.py",
    "pb_live_floor_finish_area_source_closed_export.py",
    "pb_live_floor_family_customer_output.py",
    "pb_registered_finish_material.py",
    "pb_registered_finish_review_completeness.py",
)
# Named, unresolved owner/P1 blocker; NOT a valid production exemption.
KNOWN_LEGACY_UNIVERSALISATION_BLOCKERS = (
    "pb_legacy_cross_sheet_geometry.py",
    "pb_legacy_cross_sheet_source_admission.py",
)


@dataclass(frozen=True)
class ProjectSpecificFinding:
    filename: str
    line: int
    kind: str
    literal: str


def audit_shared_source(source: str, *, filename: str) -> tuple[ProjectSpecificFinding, ...]:
    """Detect project identifiers or fixed SHA literals in executable AST.

    Docstrings are descriptive text and may mention test cases. Comments do not
    exist in AST. This catches named functions/variables and string/identity
    constants, but cannot decide whether arbitrary numeric thresholds have
    been overfit; cross-project visual/source replay remains mandatory.
    """
    tree = ast.parse(source, filename=filename)
    findings: list[ProjectSpecificFinding] = []

    def record(node: ast.AST, kind: str, value: str) -> None:
        if _PROJECT.search(value) or _HARDWIRED_SHA.fullmatch(value):
            findings.append(ProjectSpecificFinding(
                filename, getattr(node, "lineno", 1), kind, value[:120]
            ))

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            record(node, "declaration", node.name)
        elif isinstance(node, ast.Name):
            record(node, "identifier", node.id)
        elif isinstance(node, ast.Attribute):
            record(node, "attribute", node.attr)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            # Skip only leading module/class/function docstrings; don't skip
            # ordinary expressions or string identities used by an algorithm.
            record(node, "constant", node.value)

    # Remove only true AST docstrings, not executable string predicates.
    docstring_nodes: set[ast.Constant] = set()
    for parent in ast.walk(tree):
        if isinstance(parent, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if parent.body and isinstance(parent.body[0], ast.Expr):
                value = parent.body[0].value
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    docstring_nodes.add(value)
    docstrings = {
        (getattr(node, "lineno", 1), "constant", node.value[:120])
        for node in docstring_nodes
    }
    findings = [
        item for item in findings
        if (item.line, item.kind, item.literal) not in docstrings
    ]
    # one physical source line can have repeated AST references
    return tuple(sorted(set(findings), key=lambda x: (x.line, x.kind, x.literal)))


def audit_paths(
    repository_root: Path,
    filenames: Iterable[str] = SHARED_PRODUCTION_RULES,
) -> tuple[ProjectSpecificFinding, ...]:
    result: list[ProjectSpecificFinding] = []
    for filename in filenames:
        path = repository_root / filename
        if not path.is_file():
            raise FileNotFoundError(f"unreviewed_shared_rule_missing:{filename}")
        result.extend(audit_shared_source(
            path.read_text(encoding="utf-8"), filename=filename,
        ))
    return tuple(result)


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    results = audit_paths(root)
    for item in results:
        print(f"{item.filename}:{item.line}: {item.kind}: {item.literal}")
    print(f"audited_shared_rules={len(SHARED_PRODUCTION_RULES)}")
    print(f"unresolved_legacy_blockers={','.join(KNOWN_LEGACY_UNIVERSALISATION_BLOCKERS)}")
    return 1 if results else 0


if __name__ == "__main__":
    raise SystemExit(main())
