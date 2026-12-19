"""Opt-in ceiling rows for rooms sized by the plan's own dimension chains (``pb_source_chain_bounded_room_shadow``).

For drawings whose walls are only pixels (no named wall layers to measure), a room tagged ``[FLAT CEILING]`` or
``[RAKED CEILING]`` gets one ceiling row when its two printed clear sizes are proven by the walls drawn around them:

* flat: printed width x printed depth;
* raked: the same plan area over the cosine of the one roof pitch a section prints over its ``Raked ceiling`` note;
  with no such pitch, the raked room is listed in ``not_published``;

each plus the owner's allowance of 10 mm past every wall face (perimeter x 10 mm, owner ruling of 12 December 2026),
the measured area kept beside it. The same room also gets one floor row of its printed width x depth (no allowance),
one row per measured surface:

* a floor finish row when exactly one floor finish label (a finish word on a line of its own) is printed inside it;
* with none printed inside it, the finish of the space(s) its labelled doorways open into, when they all print the
  same one label (owner rule, 12 December 2026: a walk-in robe or similar has the floor of the room it opens off
  unless the plan or its notes say otherwise);
* otherwise a floor area row, with the reason in ``not_published``. A printed finish with no customer finish row
  (EPOXY, CARPET, ...) is never replaced by a neighbour's. Rows are sealed and verified through the same sealer, adapter and verifier as the
layered plan rows, and every row is "To review". Off unless the caller asks (``--layered-building-ceiling-totals``).
"""
from __future__ import annotations

from decimal import Decimal
from hashlib import sha256
from math import cos, radians

from pb_layered_plan_publication import (
    _PLAN_FINISH, ALLOWANCE_BASIS, OWNER_CEILING_ALLOWANCE_MM, LayeredPlanPublication,
    ceiling_allowance_from_perimeter_m,
)
from pb_migration_contracts import QuantityEvidence, stable_contract_id
from pb_skylight_size_requests import NEEDED_PREFIX, REASON as SKYLIGHT_REASON, REQUEST_KEY, is_skylight_only

CHAIN_BASIS = "printed clear width x printed clear depth from the plan's dimension chains, walls drawn on all sides"


def publish_chain_room_ceilings(pdf_bytes: bytes, *, project_id: str, workspace_id: int,
                                room_page_indices=None, pitch_page_indices=None) -> LayeredPlanPublication:
    import fitz

    from pb_customer_output_verification import verify_sealed_customer_output
    from pb_quantity_takeoff_adapter import (
        CommercialMeasurementAuthority, CommercialTakeoffSourceTrace, quantities_to_takeoff_output_rows,
    )
    from pb_source_chain_bounded_room_shadow import (
        STATUS_RESOLVED, CEILING_TAG_PROFILES, ceiling_pitch_witnesses,
        doorway_neighbour_finish_words, resolve_chain_bounded_rooms,
        room_finish_words, room_pattern_finish, resolve_independent_printed_floor_rooms,
    )
    from pb_source_closed_run_export import seal_source_closed_run

    digest = sha256(pdf_bytes).hexdigest()
    document_id = f"live-source:{digest[:32]}"
    revision_id = stable_contract_id("source_revision", {"document_id": document_id, "source_sha256": digest}, digest_chars=32)
    quantities, traces, authorities, missing = [], {}, {}, []
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        def scope(indices):
            if indices is None:
                return tuple(range(len(doc)))
            indices = tuple(indices)
            if any(type(i) is not int or not 0 <= i < len(doc) for i in indices):
                raise ValueError("invalid chain room source page scope")
            return tuple(sorted(set(indices)))

        section_words = tuple((i, doc[i].get_text("words")) for i in scope(pitch_page_indices))
        pitch_witnesses_by_profile = {
            profile: ceiling_pitch_witnesses(section_words, profile=profile)
            for profile in ("raked", "pitched")
        }
        def profile_pitch(profile):
            witnesses = pitch_witnesses_by_profile.get(profile, ())
            return witnesses[0].degrees if witnesses else None
        found = []
        feature_compositions = {}
        unresolved_features = {}
        from pb_live_ceiling_feature_source_review import (
            chain_room_native_feature_mentions, compose_documented_flat_chain_features,
        )
        for i in scope(room_page_indices):
            page = doc[i]
            words = page.get_text("words")
            tagged=resolve_chain_bounded_rooms(page, words=words)
            independent=resolve_independent_printed_floor_rooms(page,words=words,existing_rooms=tagged)
            for room in (*tagged,*independent):
                floor = None
                if room.status == STATUS_RESOLVED:
                    own = room_finish_words(words, room)
                    pattern = None if own else room_pattern_finish(page, words, room)
                    floor = (own, () if own or pattern else doorway_neighbour_finish_words(page, words, room), pattern)
                    feature_mentions = (chain_room_native_feature_mentions(words,room)
                                        if room.tag in CEILING_TAG_PROFILES else ())
                    if feature_mentions:
                        metric_id=stable_contract_id("chain_feature_host_metric",{
                            "source":digest,"page":i+1,"figures":room.figure_boxes,
                            "tag":room.tag_box},digest_chars=32)
                        composition=compose_documented_flat_chain_features(
                            page=page,words=words,room=room,source_sha256=digest,
                            page_no=i+1,metric_id=metric_id,
                            pitch_degrees=profile_pitch(CEILING_TAG_PROFILES[room.tag]))
                        if composition is not None:
                            feature_compositions[(i+1,room.tag_box)]=composition
                        else:
                            # A real feature label with incomplete geometry/profile
                            # is not equivalent to a plain uninterrupted ceiling.
                            unresolved_features[(i+1,room.tag_box)] = feature_mentions
                found.append((i + 1, room, floor))
    # Reuse the exact chain room resolution already performed above. The
    # candidate census identifies recoverable objects; publication still
    # requires the independent producer's existing geometry and seal.
    from pb_cursor_missing_measurement_recovery_shadow import recover_missing_measurements_for_commercial
    reviews = []
    for page_no in sorted({n for n,_,_ in found}):
        chain_rows = tuple({
            "physical_room_id": stable_contract_id("chain_room", {
                "source":digest,"page":page_no,
                "box":[round(v,2) for v in room.rect_pdf_pts]},digest_chars=32),
            "location":" / ".join(room.names) or room.tag,
            "printed_width_mm":room.width_mm,"printed_depth_mm":room.depth_mm,
            "plan_area_m2":float(room.area_m2),
        } for n,room,_ in found if n==page_no and room.status==STATUS_RESOLVED)
        reviews.append(recover_missing_measurements_for_commercial(
            source_sha256=digest,page_index=page_no-1,chain_room_rows=chain_rows))
    for page_no, room, floor in found:
        kind = CEILING_TAG_PROFILES.get(room.tag)
        sloped = kind in ("raked", "pitched")
        pitch_witnesses = pitch_witnesses_by_profile.get(kind, ())
        pitch = profile_pitch(kind)
        if room.status != STATUS_RESOLVED:
            missing.append({"item": f"{room.tag} on page {page_no}", "reason": room.reason})
            continue
        _floor_finish(room, page_no, floor, digest=digest, document_id=document_id, revision_id=revision_id,
                      project_id=project_id, workspace_id=workspace_id, out=(quantities, traces, authorities, missing))
        if room.tag=="[FLOOR ONLY]":
            # This source establishes floor area and material, not the
            # ceiling's independently measured profile or coverage.
            continue
        if kind is None:
            missing.append({"item": f"{room.tag} on page {page_no}", "reason": "ceiling_profile_unresolved"})
            continue
        review_scope = {"source_sha256":digest, "source_page":str(page_no),
                        "room_bbox_pdf_pts":room.rect_pdf_pts,
                        "room_parts_pdf_pts":room.parts or (room.rect_pdf_pts,),
                        "figure_boxes_pdf_pts":room.figure_boxes,
                        "location":" / ".join(room.names) or room.tag, "ceiling_profile":kind,
                        "measurement_authorized":False, "commercial_publishable":False}
        if sloped and pitch is None:
            missing.append({"item": f"{room.tag} on page {page_no}",
                            "reason": f"no single roof pitch over a {kind} ceiling note",
                            "source_ceiling_review":review_scope})
            continue
        plan_m2 = room.area_m2
        measured = (plan_m2 / Decimal(str(cos(radians(pitch))))) if sloped else plan_m2
        feature_composition=feature_compositions.get((page_no,room.tag_box))
        if feature_composition is not None:
            measured=Decimal(str(feature_composition[0]))
        perimeter_m = 2.0 * (room.width_mm + room.depth_mm) / 1000.0
        allowance = ceiling_allowance_from_perimeter_m(perimeter_m)
        value = round(float(measured) + allowance, 3)
        box = [round(v, 2) for v in room.rect_pdf_pts]
        entity = stable_contract_id("chain_room", {"source": digest, "page": page_no, "box": box}, digest_chars=32)
        figures = tuple(stable_contract_id("chain_room_figure", {"source": digest, "page": page_no,
                                                                 "box": [round(v, 2) for v in b]}, digest_chars=32)
                        for b in room.figure_boxes)
        recovery_proof,recovery_id=_hatch_recovery_proof(room,digest,page_no)
        if recovery_id:
            figures=(*figures,recovery_id)
        if feature_composition is not None:
            figures=(*figures,feature_composition[2])
        profile_proof = {"source_sha256": digest, "source_page": str(page_no),
                         "tag": room.tag, "tag_box": tuple(room.tag_box),
                         "room_boundary_reason": room.reason,
                         "room_parts": room.parts or (room.rect_pdf_pts,),
                         "figure_boxes": room.figure_boxes}
        profile_id = stable_contract_id("chain_ceiling_profile_witness", profile_proof, digest_chars=32)
        pitch_proof = tuple({"source_sha256": digest, "source_page": str(w.page_index + 1),
                             "degrees": w.degrees, "note_words": w.note_words,
                             "pitch_word": w.pitch_word} for w in pitch_witnesses) if sloped else ()
        pitch_ids = tuple(stable_contract_id("chain_ceiling_section_pitch", proof, digest_chars=32)
                          for proof in pitch_proof)
        ceiling_evidence = (*figures, profile_id, *pitch_ids)
        # Owner rule, 18 December 2026: a skylight with no usable size does not hold the ceiling back. It is
        # published undeducted, says so, and raises a size request. Every other unresolved feature is still held.
        mentions = unresolved_features.get((page_no, room.tag_box), ())
        size_needed = is_skylight_only(mentions)
        if mentions and not size_needed:
            # The independently measured gross host has its own source
            # authority. Seal it separately from the benchmark/customer
            # lining roster: a known feature with incomplete geometry cannot
            # be priced as the uninterrupted ceiling or claim a net quantity.
            feature_proof={"source_sha256":digest,"source_page":str(page_no),
                           "feature_mentions":mentions,"host_entity_id":entity}
            feature_id=stable_contract_id("chain_unresolved_ceiling_feature",feature_proof,digest_chars=32)
            gross_evidence=(*ceiling_evidence,feature_id)
            gross_semantic=f"ceiling_gross_area:{entity}:{kind}"
            gross_id=stable_contract_id("chain_room_ceiling_gross_area",
                {"entity":entity,"semantic":gross_semantic,"value":value},digest_chars=32)
            gross=QuantityEvidence(quantity_id=gross_id,family="ceiling_gross_area",
                semantic_key=gross_semantic,value=value,unit="m2",input_entity_ids=(entity,),
                evidence_ids=gross_evidence,authority="figured_dimension",status="corroborated",
                confidence=1.,abstained=False,metadata={
                    "document_id":document_id,"revision_id":revision_id,"project_id":project_id,
                    "source_sha256":digest,"workspace_id":workspace_id,"source_page":str(page_no),
                    "commercial_projection_allowed":True,"commercial_finish_permission":False,
                    "inclusion_status":"EXCLUSION","row_role":"reference_only","section":"Ceilings",
                    "element":f"{kind.capitalize()} gross ceiling host (feature unresolved)",
                    "location":review_scope["location"],"substrate":"Ceiling","ceiling_profile":kind,
                    "measurement_basis":"independent gross host before any feature deductions; includes owner allowance",
                    "source_ceiling_profile_evidence":profile_proof,"source_ceiling_profile_evidence_id":profile_id,
                    "source_section_pitch_evidence":pitch_proof,"source_section_pitch_evidence_ids":pitch_ids,
                    "source_unresolved_feature_evidence":feature_proof,"source_unresolved_feature_evidence_id":feature_id,
                    "plan_area_m2":float(plan_m2),"gross_host_area_m2":round(float(measured),6),
                    "owner_allowance_mm":OWNER_CEILING_ALLOWANCE_MM,"owner_allowance_m2":round(allowance,6),
                    "net_ceiling_authorized":False})
            gt=CommercialTakeoffSourceTrace(workspace_id=workspace_id,project_id=project_id,
                document_id=document_id,source_sha256=digest,source_page=str(page_no),
                viewport_id=f"page-{page_no}",revision_id=revision_id,current_revision_id=revision_id,
                canonical_entity_ids=(entity,),evidence_ids=gross_evidence,
                source_bbox=tuple(float(v) for v in room.rect_pdf_pts))
            ga=CommercialMeasurementAuthority(method="figured_dimension",figured_dimension_ids=figures)
            gs=seal_source_closed_run((gross,),project_id=project_id,traces_by_quantity_id={gross_id:gt})
            gr,=quantities_to_takeoff_output_rows((gross,),traces_by_quantity_id={gross_id:gt},
                                               authorities_by_quantity_id={gross_id:ga})
            check=verify_sealed_customer_output(gs,(gr,))
            if set(check.verified_quantity_ids)!={gross_id}:
                raise RuntimeError("gross ceiling reference seal mismatch")
            missing.append({"item":f"{room.tag} on page {page_no}",
                            "reason":"native_ceiling_feature_present_but_composition_unresolved",
                            "source_ceiling_review":{
                                **review_scope,"feature_mentions":mentions,
                                "plan_area_m2":float(plan_m2),"gross_host_area_m2":round(float(measured),6),
                                "owner_allowance_m2":round(allowance,6),"gross_host_with_allowance_m2":value,
                                "pitch_degrees":pitch,"gross_reference_authenticated":True,
                                "gross_reference_row":gr,"gross_reference_seal":gs.to_dict()}})
            continue
        semantic = f"ceiling_lining:{entity}:{kind}"
        qid = stable_contract_id("chain_room_ceiling_lining", {"entity": entity, "semantic": semantic, "value": value},
                                 digest_chars=32)
        location = " / ".join(room.names) or f"{room.tag} room"
        basis = CHAIN_BASIS + (f"; {kind} at the {pitch:g} degree roof pitch printed over the section's {kind} ceiling note"
                               if sloped else "") + ALLOWANCE_BASIS
        if feature_composition is not None:
            basis += "; independently drawn interior feature horizontal coverage replaces host coverage; exposed fascia added once"
        element = f"{kind.capitalize()} ceiling area (printed sizes, plus allowance)"
        feature_meta = {}
        if size_needed:
            basis += "; a skylight is printed in this room with no usable size, so nothing is deducted for it"
            skylight_proof = {"source_sha256": digest, "source_page": str(page_no), "feature_mentions": mentions,
                              "host_entity_id": entity}
            request_id = stable_contract_id("skylight_size_request", skylight_proof, digest_chars=32)
            ceiling_evidence = (*ceiling_evidence, request_id)
            feature_meta = {"source_skylight_not_deducted": skylight_proof, "source_skylight_not_deducted_id": request_id}
            missing.append({"item": f"{room.tag} on page {page_no}", "reason": SKYLIGHT_REASON, REQUEST_KEY: {
                "request_id": request_id, "quantity_id": qid, "source_sha256": digest, "source_page": str(page_no),
                "location": location, "element": element, "measured_quantity_m2": value,
                "skylights": [{"label": m["label"], "bounds_pdf_pts": list(m["bounds_pdf_pts"])} for m in mentions]}})
            element = f"{NEEDED_PREFIX}{element}"
        quantities.append(QuantityEvidence(
            quantity_id=qid, family="ceiling_lining", semantic_key=semantic, value=value, unit="m2",
            input_entity_ids=(entity,), evidence_ids=ceiling_evidence, authority="figured_dimension", status="corroborated",
            confidence=1.0, abstained=False, metadata={
                "document_id": document_id, "revision_id": revision_id, "project_id": project_id, "source_sha256": digest,
                "workspace_id": workspace_id, "source_page": str(page_no), "commercial_projection_allowed": True,
                "section": "Ceilings", "element": element,
                "location": location, "measurement_basis": basis, "ceiling_profile": kind,
                "printed_width_mm": room.width_mm, "printed_depth_mm": room.depth_mm, "plan_area_m2": float(plan_m2),
                "roof_pitch_degrees": pitch if sloped else None, "measured_area_m2": round(float(measured), 3),
                "source_ceiling_profile_evidence": profile_proof,
                "source_ceiling_profile_evidence_id": profile_id,
                "source_section_pitch_evidence": pitch_proof,
                "source_section_pitch_evidence_ids": pitch_ids,
                "owner_allowance_mm": OWNER_CEILING_ALLOWANCE_MM, "allowance_m2": round(allowance, 3),
                "perimeter_m": round(perimeter_m, 3),
                **({"source_finish_hatch_recovery":recovery_proof,
                    "source_finish_hatch_recovery_id":recovery_id} if recovery_id else {}),
                **({"source_flat_feature_lining":feature_composition[1],
                    "source_flat_feature_lining_id":feature_composition[2]}
                   if feature_composition is not None else {}),
                **feature_meta}))
        traces[qid] = CommercialTakeoffSourceTrace(
            workspace_id=workspace_id, project_id=project_id, document_id=document_id, source_sha256=digest,
            source_page=str(page_no), viewport_id=f"page-{page_no}", revision_id=revision_id,
            current_revision_id=revision_id, canonical_entity_ids=(entity,), evidence_ids=ceiling_evidence,
            source_bbox=tuple(float(v) for v in room.rect_pdf_pts))
        authorities[qid] = CommercialMeasurementAuthority(method="figured_dimension", figured_dimension_ids=figures)
    if not quantities:
        return LayeredPlanPublication("abstained", "no_chain_bounded_room", not_published=tuple(missing),
                                      commercial_recovery_reviews=tuple(reviews))
    runs = tuple((run_name, seal_source_closed_run(tuple(q for q in quantities if q.family == family),
                                                   project_id=project_id, traces_by_quantity_id=traces))
                 for family, run_name in (("ceiling_lining", "ceiling_area"), ("floor_finish_area", "floor_finish_area"),
                                          ("floor_area", "floor_area"))
                 if any(q.family == family for q in quantities))
    sealed = seal_source_closed_run(tuple(quantities), project_id=project_id, traces_by_quantity_id=traces)
    rows = tuple(quantities_to_takeoff_output_rows(
        tuple(quantities), traces_by_quantity_id=traces, authorities_by_quantity_id=authorities))
    checked = verify_sealed_customer_output(sealed, rows)
    if set(checked.verified_quantity_ids) != {q.quantity_id for q in quantities} or len(rows) != len(quantities):
        raise RuntimeError("sealed quantities and customer rows do not match one to one")
    return LayeredPlanPublication("published", "chain_bounded_room_ceilings", tuple(quantities), sealed, rows,
                                  tuple(missing), None, runs, tuple(reviews))


def _hatch_recovery_proof(room,digest,page_no):
    if not room.source_area_annotation_boxes:
        return None,None
    proof={"source_sha256":digest,"source_page":str(page_no),
           "room_tag_box":room.tag_box,"room_bbox":room.rect_pdf_pts,
           "figure_boxes":room.figure_boxes,"printed_area_boxes":room.source_area_annotation_boxes,
           "figured_area_m2":float(room.area_m2),"room_names":room.names,
           "reason":room.reason}
    return proof,stable_contract_id("chain_room_source_hatch_recovery",proof,digest_chars=32)


def _floor_choice(floor) -> tuple:
    """``(finish code or None, basis or reason)`` from the room's own labels and its doorway neighbours' labels."""
    own, neighbours = floor[:2]
    pattern = floor[2] if len(floor)>2 else None
    if own:
        if len(own) == 1 and own[0] in _PLAN_FINISH:
            return _PLAN_FINISH[own[0]], f"finish {own[0]} printed inside the room"
        return None, (f"{' and '.join(own)} printed in the room" + (" (no customer finish row)" if len(own) == 1 else ""))
    if pattern is not None:
        word, _, _ = pattern
        if word in _PLAN_FINISH:
            return _PLAN_FINISH[word], f"finish {word} corroborated by repeated native room grid and two independently labelled same-sheet grids"
        return None, (f"source grid matches {word} (no customer finish row)" if word else
                      "room has a drawn floor grid but its material or full coverage is unproven; doorway inheritance refused")
    seen = {word for side, words in neighbours if side != "leaked" for word in words}
    if any(side == "leaked" for side, _words in neighbours):
        return None, "no finish printed in the room, and a doorway opens into a space that could not be closed off"
    if len(seen) == 1 and next(iter(seen)) in _PLAN_FINISH:
        word = next(iter(seen))
        return _PLAN_FINISH[word], (f"no finish printed in the room; the room it opens off prints {word} (owner rule of "
                                    "12 December 2026: same floor as the room it opens off unless the plan says otherwise)")
    if not neighbours:
        return None, "no finish printed in the room and no labelled doorway"
    return None, ("no finish printed in the room or in the room it opens off" if not seen
                  else f"no finish printed in the room; the rooms it opens off print {' and '.join(sorted(seen))}")


def _floor_finish(room, page_no, floor, *, digest, document_id, revision_id, project_id, workspace_id, out) -> None:
    """One floor row of the room's printed size: a finish row when the room's finish is known (``_floor_choice``), else
    a floor area row."""
    from pb_quantity_takeoff_adapter import CommercialMeasurementAuthority, CommercialTakeoffSourceTrace

    quantities, traces, authorities, missing = out
    location = " / ".join(room.names) or f"{room.tag} room"
    code, why = _floor_choice(floor)
    pattern = floor[2] if len(floor)>2 and not floor[0] else None
    if code is None:
        diagnostic = {"item": f"{location}: floor finish", "reason": why + "; its floor area is issued"}
        if pattern is not None:
            from dataclasses import asdict
            word, witnesses, references = pattern
            # Preserve the unresolved source candidates for the coordinated
            # authority review. They do not become finish quantity evidence.
            diagnostic["source_floor_pattern_candidates"] = {
                "source_sha256": digest, "source_page": str(page_no), "room_bbox": room.rect_pdf_pts,
                "candidate_finish": word,
                "room_grids": [asdict(w) for w in witnesses],
                "labelled_grids": [{"label": label, "label_box": box, "grid": asdict(w)}
                                    for label, box, w in references],
            }
        missing.append(diagnostic)
    box = [round(v, 2) for v in room.rect_pdf_pts]
    entity = stable_contract_id("chain_room_floor", {"source": digest, "page": page_no, "box": box}, digest_chars=32)
    figures = tuple(stable_contract_id("chain_room_figure", {"source": digest, "page": page_no,
                                                             "box": [round(v, 2) for v in b]}, digest_chars=32)
                    for b in room.figure_boxes)
    value = round(float(room.area_m2), 3)
    common = {"document_id": document_id, "revision_id": revision_id, "project_id": project_id, "source_sha256": digest,
              "workspace_id": workspace_id, "source_page": str(page_no), "commercial_projection_allowed": True,
              "location": location, "printed_width_mm": room.width_mm, "printed_depth_mm": room.depth_mm}
    if code is not None:
        family, semantic = "floor_finish_area", f"floor_finish_area:{entity}:{code[0]}:{code[1]}"
        meta = {"section": "Floor finishes", "element": "Floor finish area", "canonical_floor_id": entity,
                "measurement_basis": CHAIN_BASIS + f"; {why}; this row is also the room's floor area (one row per "
                                                   "measured surface)",
                "finish_code": code[0], "semantic_finish": code[1], "finish_system": code[2]}
    else:
        family, semantic = "floor_area", f"floor_area:{entity}"
        meta = {"section": "Floors", "element": "Floor area (printed sizes)", "measurement_basis": CHAIN_BASIS}
    recovery_proof,recovery_id=_hatch_recovery_proof(room,digest,page_no)
    if recovery_id:
        meta.update(source_finish_hatch_recovery=recovery_proof,
                    source_finish_hatch_recovery_id=recovery_id)
    evidence = (*figures,recovery_id) if recovery_id else figures
    # The actual source-owned orthogonal parts, not the enclosing rectangle,
    # establish overlap ownership for nonrectangular floors.
    if room.parts:
        shape_proof = {"source_sha256": digest, "source_page": str(page_no),
                       "parts": room.parts, "source_bbox": room.rect_pdf_pts}
        shape_id = stable_contract_id("chain_floor_shape", shape_proof, digest_chars=32)
        meta.update(source_floor_shape=shape_proof, source_floor_shape_id=shape_id)
        evidence = (*evidence, shape_id)
    if code is not None and pattern is not None:
        from dataclasses import asdict
        word, witnesses, references = pattern
        proof = {"source_sha256":digest,"source_page":str(page_no),"finish_word":word,
                 "room_grids":[asdict(w) for w in witnesses],
                 "labelled_grids":[{"label_box":b,"grid":asdict(w)} for _,b,w in references]}
        proof_id = stable_contract_id("chain_room_floor_pattern",proof,digest_chars=32)
        meta.update({"source_floor_pattern_evidence":proof,"source_floor_pattern_evidence_id":proof_id})
        evidence = (*evidence,proof_id)
    qid = stable_contract_id(f"chain_room_{family}", {"entity": entity, "semantic": semantic, "value": value},
                             digest_chars=32)
    quantities.append(QuantityEvidence(
        quantity_id=qid, family=family, semantic_key=semantic, value=value, unit="m2",
        input_entity_ids=(entity,), evidence_ids=evidence, authority="figured_dimension", status="corroborated",
        confidence=1.0, abstained=False, metadata={**common, **meta}))
    traces[qid] = CommercialTakeoffSourceTrace(
        workspace_id=workspace_id, project_id=project_id, document_id=document_id, source_sha256=digest,
        source_page=str(page_no), viewport_id=f"page-{page_no}", revision_id=revision_id,
        current_revision_id=revision_id, canonical_entity_ids=(entity,), evidence_ids=evidence,
        source_bbox=tuple(float(v) for v in room.rect_pdf_pts))
    authorities[qid] = CommercialMeasurementAuthority(method="figured_dimension", figured_dimension_ids=figures)


def project_scoped_chain_surface_rows(source_path, *, source_sha256, source_scope,
                                       selected_page_indices, project_id, workspace_id, review_sink=None):
    """Append-only application fallback; never replace an existing ceiling.

    Only one positively classified floor plan with no competing drawing view is measured.
    Pitch evidence is restricted to positively classified section sheets.
    The exact original bytes and the producer's sealed row bijection must
    agree before the rows may enter the existing customer review route.
    """
    from pathlib import Path
    from pb_source_floor_plan_page_scope import FLOOR_PLAN, NOT_FLOOR_PLAN, SourceFloorPlanPageScope
    from pb_customer_output_verification import verify_sealed_customer_output

    if not isinstance(source_scope, SourceFloorPlanPageScope):
        return ()
    selected = tuple(selected_page_indices)
    if selected != source_scope.selected_page_indices:
        return ()
    floors = tuple(d.page_index for d in source_scope.decisions if d.classification == FLOOR_PLAN)
    if len(floors) != 1:
        return ()
    floor = next(d for d in source_scope.decisions if d.page_index == floors[0])
    # A legend is annotation, not another geometric view. Retain a plan
    # with a legend but refuse mixed elevations, details and sections.
    view_types = set(floor.view_types) | set(floor.viewport_types)
    if view_types - {"floor_plan", "legend"} or (floor.is_mixed_sheet and "legend" not in view_types):
        return ()
    sections = tuple(d.page_index for d in source_scope.decisions
                     if d.classification == NOT_FLOOR_PLAN and d.sheet_role == "section" and not d.is_mixed_sheet)
    if not set(floors + sections) <= set(selected):
        return ()
    payload = Path(source_path).read_bytes()
    if sha256(payload).hexdigest() != source_sha256:
        return ()
    result = publish_chain_room_ceilings(payload, project_id=project_id, workspace_id=workspace_id,
                                        room_page_indices=floors, pitch_page_indices=sections)
    if review_sink is not None:
        review_sink.extend(result.commercial_recovery_reviews)
        review_sink.extend(item for item in result.not_published
                           if "source_ceiling_review" in item or REQUEST_KEY in item)
    if result.status != "published" or result.sealed_run is None:
        return ()
    checked = verify_sealed_customer_output(result.sealed_run, result.customer_rows)
    families = {"ceiling_lining", "floor_area", "floor_finish_area"}
    if (set(result.sealed_run.source_sha256s) != {source_sha256}
            or set(checked.verified_quantity_ids) != {q.quantity_id for q in result.quantities}
            or checked.customer_row_count != len(result.quantities)
            or any(q.family not in families for q in result.quantities)
            or any(row.get("quantity_status") != "To review"
                   or str(row.get("source_page")) != str(floors[0] + 1)
                   for row in result.customer_rows)):
        raise RuntimeError("chain ceiling application review scope mismatch")
    return tuple(result.customer_rows)



def reject_unresolved_chain_ceiling_scope(rows, reviews):
    """Do not let a later fallback turn a known feature/profile gap into flat area.

    Compare only exact source/page scope. An unrelated ceiling on the same
    plane can remain; unknown cross-page correspondence is not disjoint proof.
    """
    from shapely.geometry import box
    import math
    def rect(value):
        if (not isinstance(value,(tuple,list)) or len(value)!=4
                or any(type(v) not in (int,float) or not math.isfinite(v) for v in value)
                or value[0]>=value[2] or value[1]>=value[3]):
            return None
        return box(*value)
    kept=[]
    for row in rows:
        area=rect(row.get("source_bbox"))
        blocked=False
        for item in reviews:
            scope=item.get("source_ceiling_review",{})
            if row.get("source_sha256")!=scope.get("source_sha256"):
                continue
            host=rect(scope.get("room_bbox_pdf_pts"))
            if (area is None or host is None or str(row.get("source_page"))!=str(scope.get("source_page"))
                    or area.intersection(host).area>0):
                blocked=True
                break
        if not blocked:
            kept.append(row)
    return tuple(kept)

def admit_disjoint_chain_floor_rows(recovered, existing, *, source_evidence=()):
    return _admit_disjoint_chain_rows(
        recovered, existing, source_evidence=source_evidence,
        families={"floor_area", "floor_finish_area"})


def admit_disjoint_chain_ceiling_rows(recovered, existing, *, source_evidence=()):
    """Only independently sealed ceiling rows on the same disjoint source plane."""
    return _admit_disjoint_chain_rows(
        recovered, existing, source_evidence=source_evidence,
        families={"ceiling_lining"})


def _admit_disjoint_chain_rows(recovered, existing, *, source_evidence, families):
    """Admit independently sealed chain surfaces only outside existing ownership.

    The caller supplies already verified projection rows from one source run.
    Bounds are an overlap veto, never a new measurement or material authority.
    Unprojected numeric native evidence and unknown source scope fail closed.
    """
    import math
    from shapely.geometry import box
    from shapely.ops import unary_union

    existing = tuple(existing)
    represented = set()
    for row in existing:
        represented.add(row.get("quantity_id"))
        represented.update(row.get("canonical_entity_ids") or ())
        meta = row.get("commercial_projection_provenance", {}).get("quantity", {}).get("metadata", {})
        represented.add(meta.get("upstream_room_area_quantity_id"))
        represented.add(meta.get("canonical_room_id"))
        represented.add(meta.get("canonical_floor_id"))
        represented.add(meta.get("canonical_ceiling_id"))
        represented.add(meta.get("parent_surface_id"))
    represented.discard(None)
    for q in source_evidence:
        if q.abstained:
            continue
        if q.blocking_reasons:
            return ()
        if q.quantity_id not in represented and not set(q.input_entity_ids) & represented:
            return ()

    def bounds(row):
        raw = row.get("source_bbox")
        if not isinstance(raw, (tuple, list)) or len(raw) != 4:
            return None
        try:
            a, b, c, d = (float(v) for v in raw)
        except (TypeError, ValueError):
            return None
        if not all(math.isfinite(v) for v in (a,b,c,d)) or a >= c or b >= d:
            return None
        envelope = box(a,b,c,d)
        meta = row.get("commercial_projection_provenance", {}).get("quantity", {}).get("metadata", {})
        # The independently sealed ceiling profile already names the exact
        # orthogonal parts, just as the floor shape receipt does. A ceiling's
        # L envelope must not veto its neighbour in the unoccupied notch.
        is_ceiling = row.get("quantity_family") == "ceiling_lining"
        proof_key = "source_ceiling_profile_evidence" if is_ceiling else "source_floor_shape"
        id_key = proof_key + "_id"
        contract = "chain_ceiling_profile_witness" if is_ceiling else "chain_floor_shape"
        proof = meta.get(proof_key)
        if proof is None:
            return None if meta.get(id_key) else envelope
        try:
            if (proof["source_sha256"] != row["source_sha256"]
                    or str(proof["source_page"]) != str(row["source_page"])
                    or meta[id_key] != stable_contract_id(contract, proof, digest_chars=32)
                    or meta[id_key] not in row.get("evidence_ids", ())):
                return None
            if is_ceiling:
                from pb_source_chain_bounded_room_shadow import CEILING_TAG_PROFILES
                if proof["tag"] not in CEILING_TAG_PROFILES:
                    return None
                if meta.get("ceiling_profile") != CEILING_TAG_PROFILES[proof["tag"]]:
                    return None
                raw_parts = proof["room_parts"]
                minimum_parts = 1
            else:
                if tuple(proof["source_bbox"]) != tuple(raw):
                    return None
                raw_parts = proof["parts"]
                minimum_parts = 2
            parts = []
            for part in raw_parts:
                x0,y0,x1,y1 = map(float, part)
                if not all(math.isfinite(v) for v in (x0,y0,x1,y1)) or x0 >= x1 or y0 >= y1:
                    return None
                piece = box(x0,y0,x1,y1)
                if not envelope.covers(piece):
                    return None
                parts.append(piece)
            shape = unary_union(parts)
            if (len(parts) < minimum_parts or shape.is_empty or not shape.is_valid
                    or shape.geom_type != "Polygon" or shape.bounds != envelope.bounds
                    or shape.interiors
                    or abs(shape.area - sum(p.area for p in parts)) > 1e-6):
                return None
            return shape
        except (KeyError, TypeError, ValueError, OverflowError):
            return None

    def conflicts(row, candidate_box, other, other_box):
        return (other.get("quantity_id") == row.get("quantity_id")
                or bool(set(other.get("canonical_entity_ids") or ()) & set(row.get("canonical_entity_ids") or ()))
                or other.get("source_sha256") != row.get("source_sha256")
                or str(other.get("source_page")) != str(row.get("source_page"))
                or other_box is None
                or other_box.intersection(candidate_box).area > 0)

    viable = []
    previous = tuple((row, bounds(row)) for row in existing)
    for row in recovered:
        if row.get("quantity_family") not in families:
            continue
        candidate_box = bounds(row)
        if (candidate_box is None or not row.get("source_sha256") or not row.get("source_page")
                or not row.get("quantity_id") or not row.get("canonical_entity_ids")):
            continue
        if not any(conflicts(row, candidate_box, old, old_box) for old, old_box in previous):
            viable.append((row, candidate_box))
    # Do not elect the first of two new competing measurements. Both stay
    # unprojected, while unrelated viable rows and all earlier authority
    # remain intact. The acceptance set is invariant to the input ordering.
    return tuple(row for i, (row, candidate_box) in enumerate(viable)
                 if not any(i != j and conflicts(row, candidate_box, other, other_box)
                            for j, (other, other_box) in enumerate(viable)))


def quarantine_invalid_legacy_floor_rows(unit_rows, units, sealed_rows, invalid_rows, coverage, fields):
    """Quarantine invalid legacy polygons, not a name-based room merge.

    Only a current invalid Review candidate from the legacy extractor is
    eligible. A matching sealed floor in the same source/page is the trigger,
    not a claim that two differently situated labels are one physical room.
    Retain diagnostic evidence and all valid or manually entered rows.
    """
    import json
    def named(row):
        return dict(zip(fields, row))
    def key(row):
        return (str(row.get("location") or "").strip().casefold(),
                str(row.get("source_page") or ""))
    sealed = []
    for row in sealed_rows:
        r = named(row)
        if r.get("row_role") != "floor_area" or r.get("quantity_status") != "To review":
            continue
        try:
            prov = json.loads(r.get("notes") or "")
            q = prov["quantity"]
            trace = prov["source_trace"]
            qid = q["quantity_id"]
            if (not qid.startswith(("chain_room_floor_area_", "chain_room_floor_finish_area_"))
                    or qid not in r["source_reference"] or q["abstained"]
                    or str(trace["source_page"]) != str(r["source_page"])):
                continue
            sealed.append((key(r), trace["source_sha256"], qid))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    rejected = []
    for raw, doc_id in invalid_rows:
        r = named(raw)
        if (r.get("row_role") != "floor_area" or r.get("quantity_status") != "Review"
                or "PB RoomFace v2" not in str(r.get("source_reference") or "")
                or not key(r)[0] or unit_rows.count(raw) != 1):
            continue
        sources = {report.get("source_sha256") for report in coverage.get("source_reports", ())
                   if doc_id in report.get("document_ids", ())
                   and int(key(r)[1] or 0)-1 in report.get("page_indices", ())}
        matches = [qid for k, sha, qid in sealed if k == key(r) and sha in sources]
        if len(sources) != 1 or len(matches) != 1:
            continue
        rejected.append(raw)
        coverage.setdefault("invalid_legacy_floor_quarantine", []).append({
            "location": r["location"], "source_page": r["source_page"],
            "document_id": doc_id, "rejected_quantity": r["quantity"],
            "sealed_quantity_id": matches[0], "reason": "invalid_legacy_polygon_not_a_measurement"})
    def rejected_summary(summary):
        return summary.get("room_face") and any(
            summary.get("source") == named(row).get("source_reference")
            and summary.get("label") == named(row).get("location")
            and round(float(summary.get("area_m2") or 0),2) == named(row).get("quantity")
            for row in rejected)
    return ([row for row in unit_rows if row not in rejected],
            [summary for summary in units if not rejected_summary(summary)])


def project_scoped_chain_ceiling_rows(source_path, *, source_sha256, source_scope,
                                       selected_page_indices, existing_rows, project_id, workspace_id):
    if existing_rows:
        return ()
    return tuple(row for row in project_scoped_chain_surface_rows(source_path,
        source_sha256=source_sha256, source_scope=source_scope, selected_page_indices=selected_page_indices,
        project_id=project_id, workspace_id=workspace_id) if row.get("quantity_family")=="ceiling_lining")


__all__ = ["CHAIN_BASIS", "publish_chain_room_ceilings", "project_scoped_chain_ceiling_rows", "project_scoped_chain_surface_rows"]
