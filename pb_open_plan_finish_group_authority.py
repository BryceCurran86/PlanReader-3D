"""Aggregate finishes for one independently established physical open-plan owner.

Labels are not walls. Grouping operates on original canonical physical owner
and native finish bindings, never on room names or expected benchmark values.
A complete same-material group can issue once; conflicting or partial coverage
does not silently become a full-parent quantity.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
import math

from shapely.geometry import Polygon
from shapely.ops import unary_union

from pb_commercial_section_quantity import SectionFinishBinding, section_binding_marks
from pb_authenticated_section_metric import allocate_authenticated_section_metrics
from pb_geometry_takeoff_model import AuthorityStatus
from pb_migration_contracts import QuantityEvidence, stable_contract_id


def _valid_hex_sha256(value: object) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(c in "0123456789abcdefABCDEF" for c in value)
    )


@dataclass(frozen=True)
class OpenPlanFinishGroup:
    parent_quantity_id: str
    family: str
    definition_id: str
    finish_code: str
    semantic_finish: str
    section_ids: tuple[str, ...]
    occurrence_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    area_m2: float
    covers_parent: bool


def resolve_open_plan_finish_groups(*, parent, parent_ring, bindings,
                                    resolve_binding, interior_holes=(),
                                    allow_shared_divider_receipts: bool = False):
    """Group independently authenticated, disjoint sections by finish.

    No new parent, wall or section geometry is produced. The metric allocator
    independently rejects overlapping polygons and duplicate boundary receipts.
    The caller must supply the producer-owned binding registry and the exact
    canonical parent area. Incomplete coverage is explicitly identified.
    """
    if (type(parent) is not QuantityEvidence
            or parent.abstained or parent.blocking_reasons or parent.status!="firm"
            or parent.family not in ("floor_area","ceiling_area")
            or parent.unit!="m2" or len(parent.input_entity_ids)!=1
            or not parent.evidence_ids
            or type(parent.value) not in (int,float)
            or not math.isfinite(parent.value) or parent.value<=0
            or type(parent.authority) is not str or not parent.authority.strip()
            or type(parent.confidence) not in (int, float)
            or not math.isfinite(parent.confidence)
            or not (0.0 <= float(parent.confidence) <= 1.0)):
        raise ValueError("firm original parent required")
    family="floor_finish_area" if parent.family=="floor_area" else "ceiling_lining"
    roots=("source_sha256","revision_id","snapshot_id","page_id","viewport_id")
    root=tuple(parent.metadata.get(k) for k in roots)
    if any(type(v) is not str or not v or v!=v.strip() for v in root) or not _valid_hex_sha256(root[0]):
        raise ValueError("original parent scope required")
    bindings=tuple(bindings)
    marks=set()
    observations=set()
    grouped={}
    for b in bindings:
        if (type(b) is not SectionFinishBinding or b.parent_quantity_id!=parent.quantity_id
                or b.family!=family or tuple(getattr(b,k) for k in roots)!=root
                or resolve_binding(b.metric.section_id) is not b
                or any(type(v) is not str or not v or v!=v.strip()
                       for v in (b.occurrence_id,b.observation_id,b.definition_id,
                                 b.finish_code,b.semantic_finish))):
            raise ValueError("unresolved original section binding")
        for mark, observation in section_binding_marks(b):
            if mark in marks or observation in observations:
                raise ValueError("reused original finish mark")
            marks.add(mark)
            observations.add(observation)
        grouped.setdefault((b.definition_id,b.finish_code,b.semantic_finish),[]).append(b)
    areas,remainder=allocate_authenticated_section_metrics(
        parent_ring=parent_ring,parent_area_m2=parent.value,
        sections=tuple(b.metric for b in bindings),interior_holes=interior_holes,
        allow_shared_divider_receipts=allow_shared_divider_receipts)
    by_id=dict(areas)
    shape=Polygon(parent_ring,holes=interior_holes)
    out=[]
    for (definition,code,semantic), members in sorted(grouped.items()):
        members=sorted(members,key=lambda b:b.metric.section_id)
        coverage=unary_union([Polygon(b.metric.polygon_pdf_pts) for b in members])
        complete=(
            coverage.equals(shape)
            or coverage.symmetric_difference(shape).area <= 1e-6 * shape.area
        )
        out.append(OpenPlanFinishGroup(
            parent.quantity_id,family,definition,code,semantic,
            tuple(b.metric.section_id for b in members),
            tuple(mark for b in members for mark, _ in section_binding_marks(b)),
            tuple(dict.fromkeys((*parent.evidence_ids,definition,
                *(eid for b in members for eid in
                  (*b.metric.boundary_receipt_ids,b.observation_id,
                   *(obs for _, obs in b.additional_mark_pairs)))))),
            math.fsum(by_id[b.metric.section_id] for b in members),complete))
    return tuple(out),remainder


def build_grouped_open_plan_finish_quantities(
    *,
    parent,
    parent_ring,
    bindings,
    resolve_binding,
    parent_metric_receipt_id: str,
    interior_holes=(),
    allow_shared_divider_receipts: bool = False,
):
    """Build one QuantityEvidence per authenticated open-plan finish group.

    Conserves exact parent area without double-counting sections: each group's
    quantity represents the union of its disjoint same-material sections under
    the single physical open-plan parent. Incomplete coverage is never silently
    expanded to full parent area; unallocated remainder is returned separately.
    """
    if (
        type(parent_metric_receipt_id) is not str
        or not parent_metric_receipt_id
        or parent_metric_receipt_id != parent_metric_receipt_id.strip()
        or type(parent) is not QuantityEvidence
        or parent_metric_receipt_id not in parent.evidence_ids
    ):
        raise ValueError("authenticated parent metric receipt required")
    groups, remainder = resolve_open_plan_finish_groups(
        parent=parent,
        parent_ring=parent_ring,
        bindings=bindings,
        resolve_binding=resolve_binding,
        interior_holes=interior_holes,
        allow_shared_divider_receipts=allow_shared_divider_receipts,
    )
    root_fields = ("source_sha256", "revision_id", "snapshot_id", "page_id", "viewport_id")
    root = tuple(parent.metadata.get(k) for k in root_fields)
    rows = []
    for grp in groups:
        group_surface_id = stable_contract_id(
            "physical_open_plan_finish_group",
            {
                "parent": parent.input_entity_ids[0],
                "family": grp.family,
                "source_sha256": root[0],
                "revision_id": root[1],
                "definition_id": grp.definition_id,
                "section_ids": grp.section_ids,
            },
            digest_chars=32,
        )
        metadata = dict(zip(root_fields, root))
        for key in ("figured_dimension_ids", "resolved_scale_id", "scale_status", "scale_conflicts"):
            if key in parent.metadata:
                metadata[key] = parent.metadata[key]
        metadata.update(
            parent_quantity_id=parent.quantity_id,
            parent_surface_id=parent.input_entity_ids[0],
            parent_metric_receipt_id=parent_metric_receipt_id,
            group_surface_id=group_surface_id,
            grouped_section_ids=grp.section_ids,
            grouped_occurrence_ids=grp.occurrence_ids,
            finish_definition_record_id=grp.definition_id,
            finish_code=grp.finish_code,
            semantic_finish=grp.semantic_finish,
            covers_parent=grp.covers_parent,
            open_plan_grouped_finish=True,
        )
        metadata[
            "canonical_floor_id" if grp.family == "floor_finish_area" else "canonical_ceiling_id"
        ] = group_surface_id
        rows.append(
            QuantityEvidence(
                quantity_id=stable_contract_id(
                    "qty_open_plan_finish_group",
                    {
                        "group_surface_id": group_surface_id,
                        "definition_id": grp.definition_id,
                        "occurrence_ids": grp.occurrence_ids,
                    },
                    digest_chars=32,
                ),
                family=grp.family,
                semantic_key=f"{grp.family}:{group_surface_id}:{grp.finish_code}:{grp.semantic_finish}",
                value=grp.area_m2,
                unit="m2",
                input_entity_ids=(group_surface_id,),
                formula="sum(authenticated_parent_area * section_pdf_area / parent_net_pdf_area)",
                formula_version="open_plan_finish_group_v1",
                evidence_ids=grp.evidence_ids,
                authority=parent.authority,
                status=AuthorityStatus.FIRM.value,
                confidence=parent.confidence,
                metadata=MappingProxyType(metadata),
            )
        )
    return tuple(rows), remainder
