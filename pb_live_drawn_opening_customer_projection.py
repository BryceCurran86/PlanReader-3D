"""Append sealed drawn-opening areas to the normal application takeoff path.

Never replace an existing area or use an unlocated issued opening as permission
for a second issuance. The shared publisher independently proves drawn symbols.
"""
from hashlib import sha256
import math
from pathlib import Path


def project_live_drawn_opening_rows(*, source_path, source_sha256, source_scope,
                                    selected_page_indices, claim, existing_rows,
                                    workspace_id, project_id, review_sink=None):
    from pb_drawn_opening_publication import publish_drawn_openings
    from pb_dimension_referenced_room_stage import (
        SCOPE_STRUCTURAL, dimension_page_scope, plan_view_isolation,
    )
    import fitz

    if source_scope is None:
        return ()
    selected = set(selected_page_indices)
    payload = Path(source_path).read_bytes()
    if sha256(payload).hexdigest() != source_sha256:
        raise ValueError("drawn opening source digest mismatch")
    scopes = {}
    with fitz.open(stream=payload, filetype="pdf") as doc:
        for decision in source_scope.decisions:
            index = decision.page_index
            if index not in selected or dimension_page_scope(decision) != SCOPE_STRUCTURAL:
                continue
            usable, plan_box, excluded = plan_view_isolation(doc[index], index, decision, SCOPE_STRUCTURAL)
            if usable:
                scopes[index] = (plan_box, excluded)
    if not scopes:
        return ()
    # Only the already verified customer area inventory can suppress recovery.
    issued = {str(row["quantity_id"]) for row in existing_rows
              if row.get("quantity_family") == "opening_area"}
    quantities = {q.quantity_id: q for q in claim.opening_quantity_evidence}
    openings = {o.canonical_opening_id: o for o in claim.canonical_openings}
    boxes = {}
    for qid in issued:
        q = quantities.get(qid)
        if q is None or len(q.input_entity_ids) != 1:
            return ()
        opening = openings.get(q.input_entity_ids[0])
        if opening is None or opening.source_sha256 != source_sha256:
            return ()
        try:
            page = int(opening.page_id)
        except (TypeError, ValueError):
            return ()
        if page - 1 not in scopes:
            continue
        located = []
        for geometry in opening.source_geometries:
            try:
                values = tuple(float(v) for v in geometry)
            except (TypeError, ValueError):
                continue
            if len(values) < 4 or len(values) % 2 or not all(map(math.isfinite, values)):
                continue
            xs, ys = values[::2], values[1::2]
            located.append((min(xs), min(ys), max(xs), max(ys)))
        if not located:
            # An issued but unlocated area cannot safely be compared for overlap.
            scopes.pop(page - 1, None)
            continue
        boxes.setdefault(page, []).extend(located)
    if not scopes:
        return ()
    result = publish_drawn_openings(payload, project_id=project_id, workspace_id=workspace_id,
                                   existing_boxes=boxes, page_indices=tuple(scopes),
                                   page_view_scopes=scopes)
    if review_sink is not None:
        review_sink.extend(result.commercial_recovery_reviews)
    if result.status != "published":
        return ()
    if issued.intersection(q.quantity_id for q in result.quantities):
        raise ValueError("drawn opening quantity identity collision")
    return result.customer_rows
