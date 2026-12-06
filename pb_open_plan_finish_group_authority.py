"""Aggregate finishes for one independently established physical open-plan owner.

Labels are not walls. Grouping operates on original canonical physical owner
and native finish bindings, never on room names or expected benchmark values.
A complete same-material group can issue once; conflicting or partial coverage
does not silently become a full-parent quantity.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

from shapely.geometry import Polygon
from shapely.ops import unary_union

from pb_commercial_section_quantity import SectionFinishBinding
from pb_authenticated_section_metric import allocate_authenticated_section_metrics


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
                                    resolve_binding, interior_holes=()):
    """Group independently authenticated, disjoint sections by finish.

    No new parent, wall or section geometry is produced. The metric allocator
    independently rejects overlapping polygons and duplicate boundary receipts.
    The caller must supply the producer-owned binding registry and the exact
    canonical parent area. Incomplete coverage is explicitly identified.
    """
    if (parent.abstained or parent.blocking_reasons or parent.status!="firm"
            or parent.family not in ("floor_area","ceiling_area")
            or parent.unit!="m2" or len(parent.input_entity_ids)!=1
            or type(parent.value) not in (int,float)
            or not math.isfinite(parent.value) or parent.value<=0):
        raise ValueError("firm original parent required")
    family="floor_finish_area" if parent.family=="floor_area" else "ceiling_lining"
    roots=("source_sha256","revision_id","snapshot_id","page_id","viewport_id")
    root=tuple(parent.metadata.get(k) for k in roots)
    if any(type(v) is not str or not v or v!=v.strip() for v in root):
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
        if b.occurrence_id in marks or b.observation_id in observations:
            raise ValueError("reused original finish mark")
        marks.add(b.occurrence_id)
        observations.add(b.observation_id)
        grouped.setdefault((b.definition_id,b.finish_code,b.semantic_finish),[]).append(b)
    areas,remainder=allocate_authenticated_section_metrics(
        parent_ring=parent_ring,parent_area_m2=parent.value,
        sections=tuple(b.metric for b in bindings),interior_holes=interior_holes)
    by_id=dict(areas)
    shape=Polygon(parent_ring,holes=interior_holes)
    out=[]
    for (definition,code,semantic), members in sorted(grouped.items()):
        members=sorted(members,key=lambda b:b.metric.section_id)
        coverage=unary_union([Polygon(b.metric.polygon_pdf_pts) for b in members])
        complete=coverage.equals(shape)
        out.append(OpenPlanFinishGroup(
            parent.quantity_id,family,definition,code,semantic,
            tuple(b.metric.section_id for b in members),
            tuple(b.occurrence_id for b in members),
            tuple(dict.fromkeys((*parent.evidence_ids,definition,
                *(eid for b in members for eid in
                  (*b.metric.boundary_receipt_ids,b.observation_id))))),
            math.fsum(by_id[b.metric.section_id] for b in members),complete))
    return tuple(out),remainder
