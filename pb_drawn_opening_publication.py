"""Opt-in opening area rows for openings drawn as plan symbols at a printed size (``pb_drawn_opening_symbol_shadow``).

Owner approval of 12 December 2026 for the opening-detector review: recover openings the canonical raster opening path
does not issue, from the original drawing (a door's wall gap and drawn leaf at its printed width, a coded opening's
drawn frame at its coded width), without touching any opening already issued.

* A door width label gives the width; the height is the document's own corroborated joinery head height (AFL), the
  authority the canonical door rows already use (``DocumentJoineryHeadHeightProducer``). Without it the door is listed
  in ``not_published``.
* An opening code label (``HHWW``) gives both sizes.
* An opening whose drawn symbol lies on an opening the run already issues (``existing_boxes``, page pt) is that opening:
  it is not issued again and is listed in ``kept``. Only openings with no issued opening on them are added.

Rows are sealed and verified through the same sealer, adapter and verifier as every other opt-in row; every row is
"To review". Off unless the caller asks (``--layered-building-ceiling-totals``)."""
from __future__ import annotations

from hashlib import sha256
from typing import Mapping, Optional, Sequence

from pb_layered_plan_publication import LayeredPlanPublication
from pb_migration_contracts import EvidenceResolutionStatus, QuantityEvidence, stable_contract_id

DOOR_BASIS = ("printed door width x the document's joinery head height; the door is the one drawn wall gap of that "
              "width, with its leaf drawn, whose span holds the width label")
CODED_BASIS = "coded opening size (height x width from the label's HHWW code); the opening is its one drawn frame"
_SAME_OPENING_PT = 3.0


def _overlaps(a, b, pad: float) -> bool:
    return not (a[2] + pad < b[0] or b[2] + pad < a[0] or a[3] + pad < b[1] or b[3] + pad < a[1])


def _issued_aperture_contact(item, box):
    """Classify issued geometry along the resolved aperture's own axis.

    Canonical source geometry can be a zero-width line. Require positive
    longitudinal coverage, not padded rectangle contact. Partial coverage
    is ambiguous and must remain quarantined rather than issue twice.
    """
    a = item.opening_box
    if item.axis not in {"horizontal", "vertical"}:
        return "ambiguous" if _overlaps(a, box, _SAME_OPENING_PT) else None
    along = 0 if item.axis == "horizontal" else 1
    across = 1 - along
    if (a[across + 2] + _SAME_OPENING_PT < box[across]
            or box[across + 2] + _SAME_OPENING_PT < a[across]):
        return None
    span = a[along + 2] - a[along]
    coverage = min(a[along + 2], box[along + 2]) - max(a[along], box[along])
    if coverage <= 0:
        return None
    if span <= 0:
        return "ambiguous"
    if coverage >= 0.8 * span:
        return "covered"
    return "ambiguous"


def _arbitrate_new_openings(resolved, existing):
    """Return unique source-owned claims, preserving prior issued quantities.

    Exact redundant observations are not new quantities. Conflicting claims
    must all abstain, irrespective of their discovery order. Compare complete
    observations (including axis, candidates and closed-leaf source evidence),
    not just equal dimensions or bounding boxes.
    """
    unique, kept, missing = [], [], []
    for page_no, item in resolved:
        contacts = {_issued_aperture_contact(item, box)
                    for box in existing.get(page_no, ())}
        if "covered" in contacts:
            kept.append({"item": f"{item.label} on page {page_no}",
                         "reason": "an issued opening is drawn here; kept as it is"})
        elif "ambiguous" in contacts:
            missing.append({"item": f"{item.label} on page {page_no}",
                            "reason": "partial issued aperture coverage requires unique source ownership"})
        elif any(page_no == other_page and item == other for other_page, other in unique):
            kept.append({"item": f"{item.label} on page {page_no}",
                         "reason": "exact duplicate drawn opening observation"})
        else:
            unique.append((page_no, item))
    conflicts = set()
    for i, (page_no, item) in enumerate(unique):
        for j in range(i + 1, len(unique)):
            other_page, other = unique[j]
            if page_no == other_page and _overlaps(item.opening_box, other.opening_box, 0.0):
                conflicts.update((i, j))
    accepted = []
    for i, (page_no, item) in enumerate(unique):
        if i in conflicts:
            missing.append({"item": f"{item.label} on page {page_no}",
                            "reason": "overlapping new opening claims require unique source ownership"})
        else:
            accepted.append((page_no, item))
    return accepted, kept, missing



def _source_opening_kind(item):
    """A resolved leaf or explicit door-type label owns door semantics.

    A bare slider, corner, or stack label can describe glazing of either
    kind. Require a door-specific designation, or the compound corner
    stack designation used for a traversable corner stacking door frame.
    Do not classify from dimensions, expected takeoff trade or identity map.
    """
    if item.kind == "door" and item.leaf in {"hinged", "sliding"}:
        return "door"
    if item.kind != "coded_opening":
        return None
    import re
    words = set(re.findall(r"[A-Z]+", item.label.upper()))
    if words & {"WINDOW", "SGW", "FG", "AWNING"}:
        return None
    if words & {"SGD", "DOOR", "DOORS"}:
        return "door"
    if words & {"CRNR", "CORNER"} and words & {"STACK", "STACKER", "STACKING"}:
        return "door"
    return None


def document_head_height(pdf_bytes: bytes) -> Optional[tuple[float, str]]:
    """``(head height mm, evidence id)`` of the document's corroborated AFL joinery head height, else None."""
    import fitz

    from pb_document_joinery_head_height_authority import DocumentJoineryHeadHeightProducer
    from pb_source_visibility_authority import SourceVisibilityProducer

    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        pages = tuple(str(n) for n in range(1, len(doc) + 1))
    source = SourceVisibilityProducer(producer_method="drawn-opening-publication", producer_version="1.0.0")
    digest = sha256(pdf_bytes).hexdigest()
    published = source.ingest_native_pdf_bytes(
        document_id=f"live-source:{digest[:32]}", source_bytes=pdf_bytes,
        source_locator="memory://drawn-opening-publication.pdf", page_ids=pages)
    result = DocumentJoineryHeadHeightProducer.from_source_visibility_producer(source).publish_revision(
        published.revision.revision_id)
    evidence = result.evidence
    if (result.status is not EvidenceResolutionStatus.CORROBORATED or evidence is None or evidence.datum != "AFL"
            or not float(evidence.head_height_mm) > 0):
        return None
    return float(evidence.head_height_mm), str(evidence.evidence_id)


def publish_drawn_openings(pdf_bytes: bytes, *, project_id: str, workspace_id: int,
                           existing_boxes: Mapping[int, Sequence[Sequence[float]]] = (),
                           page_indices=None, head_height=None, page_view_scopes=None) -> LayeredPlanPublication:
    """Opening area rows of the drawn openings no issued opening covers. ``existing_boxes``: {page number: [box pt]}.
    ``head_height``: ``(mm, evidence id)`` when the caller already has it, else read from the document."""
    import fitz

    from pb_customer_output_verification import verify_sealed_customer_output
    from pb_drawn_opening_symbol_shadow import CODED, STATUS_RESOLVED, find_drawn_openings
    from pb_quantity_takeoff_adapter import (
        CommercialMeasurementAuthority, CommercialTakeoffSourceTrace, quantities_to_takeoff_output_rows,
    )
    from pb_source_closed_run_export import seal_source_closed_run

    existing = {int(page): [tuple(float(v) for v in box) for box in boxes] for page, boxes in dict(existing_boxes).items()}
    digest = sha256(pdf_bytes).hexdigest()
    document_id = f"live-source:{digest[:32]}"
    revision_id = stable_contract_id("source_revision", {"document_id": document_id, "source_sha256": digest}, digest_chars=32)
    found = []
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        indices = tuple(range(len(doc))) if page_indices is None else tuple(sorted(set(page_indices)))
        if any(type(i) is not int or not 0 <= i < len(doc) for i in indices):
            raise ValueError("invalid drawn opening page scope")
        for i in indices:
            items = find_drawn_openings(doc[i])
            if page_view_scopes is not None:
                plan_box, excluded = page_view_scopes[i]
                def permitted(box):
                    return (box is not None
                            and (plan_box is None or (plan_box[0] <= box[0] <= box[2] <= plan_box[2]
                                 and plan_box[1] <= box[1] <= box[3] <= plan_box[3]))
                            and not any(_overlaps(box, other, 0.0) for other in excluded))
                items = tuple(item for item in items if permitted(item.label_box)
                              and (item.status != STATUS_RESOLVED or permitted(item.opening_box)))
            found.extend((i + 1, item) for item in items)
    from pb_cursor_missing_measurement_recovery_shadow import recover_missing_measurements_for_commercial
    reviews = tuple(recover_missing_measurements_for_commercial(
        source_sha256=digest,page_index=page_no-1,
        drawn_openings=tuple(item for n,item in found if n==page_no),
        existing_opening_boxes_pdf_pts=tuple(existing.get(page_no,())))
        for page_no in sorted({n for n,_ in found}))
    quantities, traces, authorities, missing, kept = [], {}, {}, [], []
    resolved = [(p, o) for p, o in found if o.status == STATUS_RESOLVED]
    for page_no, item in found:
        if item.status != STATUS_RESOLVED:
            missing.append({"item": f"{item.label} on page {page_no}", "reason": item.reason})
    resolved, preserved, conflicting = _arbitrate_new_openings(resolved, existing)
    kept.extend(preserved)
    missing.extend(conflicting)
    if resolved and any(o.kind != CODED for _p, o in resolved) and head_height is None:
        head_height = document_head_height(pdf_bytes)
    for page_no, item in resolved:
        box = item.opening_box
        if item.kind == CODED:
            height_mm, height_id, basis = item.height_mm, None, CODED_BASIS
        elif head_height is None:
            missing.append({"item": f"{item.label} on page {page_no}",
                            "reason": "no corroborated joinery head height in the document"})
            continue
        else:
            (height_mm, height_id), basis = head_height, DOOR_BASIS + f" ({item.leaf} leaf)"
        value = round(item.width_mm * height_mm / 1_000_000.0, 6)
        entity = stable_contract_id("drawn_opening", {"source": digest, "page": page_no,
                                                      "box": [round(v, 2) for v in box]}, digest_chars=32)
        label_id = stable_contract_id("drawn_opening_label", {"source": digest, "page": page_no,
                                                              "box": [round(v, 2) for v in item.label_box]},
                                      digest_chars=32)
        evidence = (label_id,) + ((height_id,) if height_id else ())
        kind = _source_opening_kind(item) or "window or door (coded)"
        semantic = f"door_area:{entity}" if kind == "door" else f"opening_area:{entity}"
        qid = stable_contract_id("drawn_opening_area", {"entity": entity, "semantic": semantic, "value": value},
                                 digest_chars=32)
        quantities.append(QuantityEvidence(
            quantity_id=qid, family="opening_area", semantic_key=semantic, value=value, unit="m2",
            input_entity_ids=(entity,), evidence_ids=evidence, authority="figured_dimension", status="corroborated",
            confidence=1.0, abstained=False, metadata={
                "document_id": document_id, "revision_id": revision_id, "project_id": project_id,
                "source_sha256": digest, "workspace_id": workspace_id, "source_page": str(page_no),
                "commercial_projection_allowed": True, "section": "Openings",
                "element": "Door" if kind == "door" else "Opening (coded size)", "location": item.label,
                "measurement_basis": basis, "opening_kind": kind, "width_mm": item.width_mm, "height_mm": height_mm,
                "drawn_symbol": item.leaf or "frame", "opening_box_pt": list(box), "label": item.label}))
        traces[qid] = CommercialTakeoffSourceTrace(
            workspace_id=workspace_id, project_id=project_id, document_id=document_id, source_sha256=digest,
            source_page=str(page_no), viewport_id=f"page-{page_no}", revision_id=revision_id,
            current_revision_id=revision_id, canonical_entity_ids=(entity,), evidence_ids=evidence,
            source_bbox=tuple(float(v) for v in box))
        authorities[qid] = CommercialMeasurementAuthority(method="figured_dimension", figured_dimension_ids=(label_id,))
    if not quantities:
        return LayeredPlanPublication("abstained", "no_new_drawn_opening", not_published=tuple(missing + kept),
                                      commercial_recovery_reviews=reviews)
    run = seal_source_closed_run(tuple(quantities), project_id=project_id, traces_by_quantity_id=traces)
    rows = tuple(quantities_to_takeoff_output_rows(
        tuple(quantities), traces_by_quantity_id=traces, authorities_by_quantity_id=authorities))
    checked = verify_sealed_customer_output(run, rows)
    if set(checked.verified_quantity_ids) != {q.quantity_id for q in quantities} or len(rows) != len(quantities):
        raise RuntimeError("sealed quantities and customer rows do not match one to one")
    return LayeredPlanPublication("published", "drawn_openings", tuple(quantities), run, rows,
                                  tuple(missing + kept), None, (("opening_area", run),), reviews)


__all__ = ["CODED_BASIS", "DOOR_BASIS", "document_head_height", "publish_drawn_openings"]
