"""Commercial quantity construction for independently bounded finish sections.

This is an issuer component, not a source authenticator or export adapter.
The production caller must resolve receipts through the original producers,
not construct them from diagnostic section geometry or caller-supplied IDs.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
import math

from pb_authenticated_section_metric import SectionMetric, allocate_authenticated_section_metrics
from pb_geometry_takeoff_model import AuthorityStatus
from pb_migration_contracts import QuantityEvidence, stable_contract_id


@dataclass(frozen=True)
class SectionFinishBinding:
    metric: SectionMetric
    parent_quantity_id: str
    source_sha256: str
    revision_id: str
    snapshot_id: str
    page_id: str
    viewport_id: str
    family: str
    occurrence_id: str
    observation_id: str
    definition_id: str
    finish_code: str
    semantic_finish: str
    # Additional corroborating marks, not additional billable regions.
    additional_mark_pairs: tuple[tuple[str, str], ...] = ()
    authenticated_section_label: str | None = None


def section_binding_marks(binding):
    pairs = ((binding.occurrence_id, binding.observation_id), *binding.additional_mark_pairs)
    if (type(binding.additional_mark_pairs) is not tuple
            or any(type(pair) is not tuple or len(pair) != 2
                   or not all(_valid_id(v) for v in pair) for pair in pairs)
            or len({pair[0] for pair in pairs}) != len(pairs)
            or len({pair[1] for pair in pairs}) != len(pairs)):
        raise ValueError("invalid or reused section finish mark")
    return pairs


def finish_metadata_marks(meta):
    """Read primary and additional marks in both new and historical rows."""
    result = set()
    for key, kind in (("finish_occurrence_record_id", "occurrence"),
                      ("finish_occurrence_evidence_id", "observation")):
        value = meta.get(key)
        if _valid_id(value):
            result.add((kind, value))
    for pair in meta.get("additional_finish_mark_pairs", ()) or ():
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            for kind, value in zip(("occurrence", "observation"), pair):
                if _valid_id(value):
                    result.add((kind, value))
    return result


def _valid_id(value):
    return type(value) is str and bool(value) and value == value.strip()


def build_commercial_section_quantities(*, parent, parent_ring, bindings,
                                        resolve_binding, interior_holes=(),
                                        parent_metric_receipt_id,
                                        allow_shared_divider_receipts: bool = False):
    """Build section evidence only from resolved original finish bindings.

    resolve_binding must be a trusted producer registry lookup; exact object
    identity is required. A supplied binding is never itself proof of source
    authority. Parent is an existing FIRM metric receipt for the same plane,
    not a shadow estimate. Returned rows require a separate section-aware
    source-closed exporter before publication.
    """
    if (type(parent) is not QuantityEvidence or parent.abstained
            or parent.blocking_reasons or parent.status != AuthorityStatus.FIRM.value
            or parent.unit != "m2" or parent.family not in ("floor_area", "ceiling_area")
            or type(parent.value) not in (int, float)
            or not math.isfinite(parent.value) or parent.value <= 0
            or not _valid_id(parent.authority)
            or type(parent.confidence) not in (int, float)
            or not math.isfinite(parent.confidence)
            or not (0.0 <= float(parent.confidence) <= 1.0)
            or len(parent.input_entity_ids) != 1 or not parent.evidence_ids
            or not _valid_id(parent_metric_receipt_id)
            or parent_metric_receipt_id not in parent.evidence_ids):
        raise ValueError("authenticated parent metric receipt required")
    family = "floor_finish_area" if parent.family == "floor_area" else "ceiling_lining"
    root_fields = ("source_sha256","revision_id","snapshot_id","page_id","viewport_id")
    root = tuple(parent.metadata.get(k) for k in root_fields)
    if (not all(_valid_id(x) for x in root) or len(root[0]) != 64
            or any(c not in "0123456789abcdefABCDEF" for c in root[0])):
        raise ValueError("invalid parent source lineage")
    bindings = tuple(bindings)
    marks = set()
    observations = set()
    for binding in bindings:
        if (type(binding) is not SectionFinishBinding
                or type(binding.metric) is not SectionMetric
                or binding.parent_quantity_id != parent.quantity_id
                or binding.family != family
                or tuple(getattr(binding,k) for k in root_fields) != root
                or not all(_valid_id(getattr(binding,k)) for k in (
                    "occurrence_id","observation_id","definition_id","finish_code","semantic_finish"))
                or resolve_binding(binding.metric.section_id) is not binding):
            raise ValueError("unresolved or mismatched original section binding")
        for mark, observation in section_binding_marks(binding):
            if mark in marks or observation in observations:
                raise ValueError("reused original finish mark")
            marks.add(mark)
            observations.add(observation)
    areas, remainder = allocate_authenticated_section_metrics(
        parent_ring=parent_ring,parent_area_m2=parent.value,
        sections=tuple(b.metric for b in bindings),interior_holes=interior_holes,
        allow_shared_divider_receipts=allow_shared_divider_receipts)
    by_id = {b.metric.section_id:b for b in bindings}
    rows = []
    for section_id, value in areas:
        binding = by_id[section_id]
        identity = stable_contract_id("physical_finish_section", {
            "parent":parent.input_entity_ids[0],"family":family,
            "source_sha256":root[0],"revision_id":root[1],"section_id":section_id,
        },digest_chars=32)
        metadata = dict(zip(root_fields,root))
        # Preserve the independently authenticated parent measurement witnesses
        # required by the ordinary commercial authority adapter. Do not infer
        # or substitute absent dimensions or scale records.
        for key in ("figured_dimension_ids", "resolved_scale_id", "scale_status",
                    "scale_conflicts"):
            if key in parent.metadata:
                metadata[key] = parent.metadata[key]
        # Preserve the sealed parent lineage for independently measured RCP
        # sections. These are original receipt IDs, not a new physical owner.
        if parent.family == "ceiling_area" and parent.metadata.get("independent_rcp_parent_receipt_id"):
            for key in ("physical_room_id", "source_room_face_record_id",
                        "geometry_snapshot_id", "independent_rcp_parent_receipt_id"):
                if not _valid_id(parent.metadata.get(key)):
                    raise ValueError("independent RCP parent lineage incomplete")
                metadata[key] = parent.metadata[key]
            if metadata["independent_rcp_parent_receipt_id"] not in parent.evidence_ids:
                raise ValueError("independent RCP parent receipt not retained")
        metadata.update(parent_quantity_id=parent.quantity_id,
                        parent_surface_id=parent.input_entity_ids[0],
                        parent_metric_receipt_id=parent_metric_receipt_id,
                        section_id=section_id,section_surface_id=identity,
                        section_boundary_receipt_ids=binding.metric.boundary_receipt_ids,
                        section_polygon_pdf_pts=binding.metric.polygon_pdf_pts,
                        finish_occurrence_record_id=binding.occurrence_id,
                        finish_occurrence_evidence_id=binding.observation_id,
                        finish_definition_record_id=binding.definition_id,
                        finish_code=binding.finish_code,semantic_finish=binding.semantic_finish)
        metadata["canonical_floor_id" if family == "floor_finish_area" else "canonical_ceiling_id"] = identity
        if binding.authenticated_section_label is not None:
            if not _valid_id(binding.authenticated_section_label):
                raise ValueError("invalid authenticated section label")
            metadata["authenticated_section_label"] = binding.authenticated_section_label
        if binding.additional_mark_pairs:
            metadata["additional_finish_mark_pairs"] = binding.additional_mark_pairs
        evidence = tuple(dict.fromkeys((*parent.evidence_ids,
            *binding.metric.boundary_receipt_ids,binding.observation_id,binding.definition_id,
            *(observation for _, observation in binding.additional_mark_pairs))))
        rows.append(QuantityEvidence(
            quantity_id=stable_contract_id("qty_section_finish",{
                "surface":identity,"occurrence":binding.occurrence_id,
                "definition":binding.definition_id},digest_chars=32),
            family=family,
            semantic_key=f"{family}:{identity}:{binding.finish_code}:{binding.semantic_finish}",
            value=value,unit="m2",input_entity_ids=(identity,),
            formula="authenticated_parent_area * section_pdf_area / parent_net_pdf_area",
            formula_version="section_metric_v1",evidence_ids=evidence,
            authority=parent.authority,status=AuthorityStatus.FIRM.value,
            confidence=parent.confidence,metadata=MappingProxyType(metadata)))
    return tuple(rows),remainder
