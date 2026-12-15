"""Conservative original RCP feature review on an independently measured host.

The exact native feature label, explicit sizes/depth, closed source outline and
same-plane metric receipt must agree. No feature quantity or host deduction is
authorized by this review. Ordinary fixtures and unlabeled paths remain unknown.
"""
from __future__ import annotations

import hashlib
import math
import re
from shapely.geometry import Polygon, box
from pb_migration_contracts import stable_contract_id
from pb_section_source_authentication import _native_closed_polygon
from pb_cursor_feature_ceiling_commercial_integration_shadow import integrate_feature_ceiling_measurement_for_commercial

_LABEL = re.compile(r"^(ACCESS HATCH|BULKHEAD|COFFER|SOFFIT|SKYLIGHT)\s+(\d+(?:\.\d+)?)\s*[X×]\s*(\d+(?:\.\d+)?)\s*MM(?:\s+(LINED SHAFT|UNLINED OPENING))?(?:\s+(DROP|DEPTH)\s+(\d+(?:\.\d+)?)\s*MM)?(?:\s+(PARALLEL TO CEILING|CEILING OPENING))?$")
_FEATURE = re.compile(r"\b(?:ACCESS HATCH|BULKHEAD|COFFER|SOFFIT|SKYLIGHT)\b")


def _native_feature_labels(words, host):
    """Shared source-scope census; a mention alone is never feature authority."""
    lines={}
    for w in words:
        if len(w)>=8:
            lines.setdefault(tuple(w[5:7]),[]).append(w)
    for address,line in lines.items():
        line=sorted(line,key=lambda w:w[7])
        text=" ".join(str(w[4]).upper() for w in line)
        if not _FEATURE.search(text):
            continue
        glyph=box(min(w[0] for w in line),min(w[1] for w in line),
                  max(w[2] for w in line),max(w[3] for w in line))
        if host.intersects(glyph):
            yield address,line,glyph,text


def chain_room_native_feature_mentions(words, room):
    """Retain source-only feature marks in the actual room, not its envelope."""
    from shapely.ops import unary_union
    host = unary_union([box(*part) for part in (room.parts or (room.rect_pdf_pts,))])
    return tuple({"label":text, "bounds_pdf_pts":tuple(glyph.bounds),
                  "native_words":tuple(tuple(w) for w in line)}
                 for _address,line,glyph,text in _native_feature_labels(words, host))


def chain_room_has_native_feature_mention(words, room):
    """Detect unresolved source features only within the actual room parts."""
    return bool(chain_room_native_feature_mentions(words,room))


def discover_native_ceiling_features(drawings, words, *, host, sx, sy, source_sha256, page_id, metric_id):
    """Only original, explicit, dimension-corroborated interior feature outlines."""
    if not host.is_valid or not all(math.isfinite(v) and v>0 for v in (sx,sy)):
        return (), "invalid_independent_feature_metric"
    candidates=[]
    for address,line,glyph,text in _native_feature_labels(words, host):
        if not host.contains(glyph):
            return (), "native_feature_label_crosses_host"
        match=_LABEL.fullmatch(text)
        if match is None:
            return (), "explicit_native_feature_dimensions_or_depth_missing"
        candidates.append((address,line,glyph,match))
    if not candidates:
        return (), "no_explicit_native_feature"
    outlines=[]
    for index,drawing in enumerate(drawings):
        typ=str(drawing.get("type",""))
        if "s" not in typ:
            continue
        try:
            opacity=float(drawing.get("stroke_opacity") or 0)
            width=float(drawing.get("width") or 0)
        except (TypeError,ValueError):
            continue
        if not 0<opacity<=1 or not math.isfinite(width) or width<=0:
            continue
        if "".join(str(drawing.get("dashes") or "").split()) not in ("","[]0"):
            continue
        poly=_native_closed_polygon(drawing)
        if poly is not None and host.contains(poly) and not host.boundary.intersects(poly):
            outlines.append((index,poly))
    specs=[]
    used=[]
    for address,line,glyph,match in candidates:
        kind,a,b,shaft_type,vertical,depth,profile=match.groups()
        lined_shaft = shaft_type == "LINED SHAFT"
        unlined_opening = shaft_type == "UNLINED OPENING"
        a,b=sorted((float(a),float(b)))
        if min(a,b)<=0 or (kind!="ACCESS HATCH" and not unlined_opening
                           and (depth is None or float(depth)<=0)):
            return (), "explicit_native_feature_dimensions_or_depth_missing"
        if kind=="ACCESS HATCH" and (depth is not None or lined_shaft):
            return (), "unsupported_hatch_vertical_lining"
        if shaft_type and kind!="SKYLIGHT":
            return (), "feature_shaft_type_mismatch"
        if unlined_opening and depth is not None:
            return (), "conflicting_unlined_opening_depth"
        hits=[]
        for index,poly in outlines:
            if not poly.contains(glyph) or not poly.equals(box(*poly.bounds)):
                continue
            x0,y0,x1,y1=poly.bounds
            actual=sorted(((x1-x0)*sx,(y1-y0)*sy))
            # Original dimensions must match the actual outline, to source
            # representation precision (1 mm). No guessed symbol sizes.
            if all(math.isclose(given,got,rel_tol=0,abs_tol=1.)
                   for given,got in zip((a,b),actual)):
                hits.append((index,poly))
        if len(hits)!=1:
            return (), "native_feature_outline_not_unique"
        index,poly=hits[0]
        if any(poly.intersection(p).area>1e-9 for p in used):
            return (), "competing_native_feature_coverage"
        if sum(poly.contains(other_glyph) for _,_,other_glyph,_ in candidates)!=1:
            return (), "competing_native_feature_labels"
        used.append(poly)
        proof={"source_sha256":source_sha256,"page_id":page_id,"metric_id":metric_id,
               "native_path_index":index,"native_words":tuple(tuple(w) for w in line),
               "polygon_pdf_pts":tuple(poly.exterior.coords),"size_mm":(a,b)}
        fid=stable_contract_id("native_ceiling_feature",proof,digest_chars=32)
        specs.append({"feature_id":fid,"kind":kind.replace(" ","_"),
                      "horizontal_area_m2":a*b/1e6,
                      "exposed_perimeter_m":2*(a+b)/1000,
                      "vertical_drop_or_depth_m":float(depth or 0)/1000,
                      "evidence_ids":(metric_id,fid),"original_feature_proof":proof,
                      "lined_shaft_explicit":bool(lined_shaft),
                      "unlined_opening_explicit":unlined_opening,
                      "parallel_to_ceiling_explicit":profile=="PARALLEL TO CEILING",
                      "ceiling_opening_explicit":profile=="CEILING OPENING"})
    return tuple(specs), "native_feature_geometry_candidate"


def review_original_rcp_features(*,source,ceiling,metric_record,metric_id):
    """Called only after the existing independent RCP metric/viewport gates."""
    def blocked(reason):
        return {"status":"ABSTAINED","reason":reason,"measurement_authorized":False,
                "commercial_publishable":False}
    if metric_record is None:
        return blocked("independent_feature_metric_unavailable")
    from pb_cross_view_ceiling_finish_authority import _source_bytes
    import fitz
    meta=metric_record.area_evidence.metadata
    payload=_source_bytes(source,ceiling.revision_id)
    published=source.published_snapshot_for_revision(ceiling.revision_id)
    if (type(payload) is not bytes or hashlib.sha256(payload).hexdigest()!=ceiling.source_sha256
            or published is None or published.snapshot.snapshot_id!=ceiling.snapshot_id
            or published.revision.source_sha256!=ceiling.source_sha256
            or published.revision.document_id!=ceiling.document_id):
        return blocked("feature_original_lineage_mismatch")
    host=Polygon(ceiling.polygon_pdf_pts)
    x0,y0,x1,y1=host.bounds
    if not host.equals(box(x0,y0,x1,y1)) or x1<=x0 or y1<=y0:
        return blocked("independent_feature_metric_shape_unavailable")
    sx=meta["horizontal_value_mm"]/(x1-x0)
    sy=meta["vertical_value_mm"]/(y1-y0)
    with fitz.open(stream=payload,filetype="pdf") as doc:
        page=doc[int(ceiling.source_page)-1]
        specs,reason=discover_native_ceiling_features(page.get_drawings(),page.get_text("words"),
            host=host,sx=sx,sy=sy,source_sha256=ceiling.source_sha256,
            page_id=str(ceiling.source_page),metric_id=metric_id)
    if not specs:
        return blocked(reason)
    # A projected plan host is not proof of a flat finished ceiling. Keep
    # feature quantities candidate until independent profile and complete
    # feature ownership permit a single reconciled host seal.
    result = integrate_feature_ceiling_measurement_for_commercial(
        host_ceiling_id=ceiling.canonical_ceiling_id,source_sha256=ceiling.source_sha256,
        revision_id=ceiling.revision_id,host_gross_area_m2=ceiling.area_m2,features=specs)
    return {**result,"native_feature_proofs":tuple(s["original_feature_proof"] for s in specs),
            "independent_host_profile_authenticated":False}


def compose_documented_flat_chain_features(*,page,words,room,source_sha256,page_no,metric_id,pitch_degrees=None):
    """Independent flat-host composition from the chain producer's original page.

    Never treat the review packet as authority. Require the native flat tag,
    its resolved rectangle, two dimension figures, explicit feature geometry
    and depth, and nonoverlapping interior features. The resulting net
    generic lining area is one surface measurement (not extra billable rows).
    """
    from pb_source_chain_bounded_room_shadow import STATUS_RESOLVED, CEILING_TAG_PROFILES, room_tags
    if (room.status != STATUS_RESOLVED or room.tag not in CEILING_TAG_PROFILES
            or (not room.parts and len(room.figure_boxes)!=2)):
        return None
    raked=CEILING_TAG_PROFILES[room.tag] in ("raked","pitched")
    if raked and (type(pitch_degrees) not in (int,float) or not math.isfinite(pitch_degrees)
                  or not 0<pitch_degrees<90):
        return None
    slope_factor=1/math.cos(math.radians(pitch_degrees)) if raked else 1.
    # Reuse the chain producer's independently figured L-shaped room;
    # never fill the missing corner of its bounding rectangle.
    if room.parts:
        from shapely.ops import unary_union
        if (room.reason != "printed_chain_l_shape_bounded_by_walls"
                or len(room.parts) != 2 or len(set(room.figure_boxes)) < 4):
            return None
        parts = [box(*part) for part in room.parts]
        if any(not p.is_valid or p.area <= 0 for p in parts):
            return None
        if parts[0].intersection(parts[1]).area > 1e-9:
            return None
        host = unary_union(parts)
        if (host.geom_type != "Polygon" or host.interiors
                or tuple(host.bounds) != tuple(room.rect_pdf_pts)):
            return None
    else:
        host=box(*room.rect_pdf_pts)
    if not host.is_valid or not host.contains(box(*room.tag_box)):
        return None
    tags=[(tag,b) for tag,b in room_tags(words) if host.intersects(box(*b))]
    if tags != [(room.tag,room.tag_box)]:
        return None
    sx=room.width_mm/(host.bounds[2]-host.bounds[0])
    sy=room.depth_mm/(host.bounds[3]-host.bounds[1])
    if (not all(math.isfinite(v) and v>0 for v in (sx,sy))
            or not math.isclose(sx,sy,rel_tol=1e-6,abs_tol=1e-6)):
        return None
    if room.parts:
        # Figured area is rounded to four decimal places by the chain
        # producer; the polygon and figured dimensions must corroborate it.
        if not math.isclose(host.area*sx*sy/1e6, float(room.area_m2),
                            rel_tol=0, abs_tol=0.000051):
            return None
    specs,reason=discover_native_ceiling_features(page.get_drawings(),words,
        host=host,sx=sx,sy=sy,source_sha256=source_sha256,page_id=str(page_no),metric_id=metric_id)
    if not specs:
        return None
    # A skylight's curb is not its shaft lining. A hatch label alone
    # does not prove a ceiling deduction. On a raked plane, only explicitly
    # parallel feature faces/shafts with documented vertical depth qualify.
    for s in specs:
        kind=s["kind"]
        if kind=="SKYLIGHT":
            if not (s["lined_shaft_explicit"] or s["unlined_opening_explicit"]):
                return None
        elif kind=="ACCESS_HATCH":
            if not s["ceiling_opening_explicit"]:
                return None
        elif kind not in {"COFFER","BULKHEAD","SOFFIT"}:
            return None
        if raked and kind!="ACCESS_HATCH" and not s["parallel_to_ceiling_explicit"]:
            return None
    from pb_universal_ceiling_feature_measurement import (
        CeilingFeatureSpec,CeilingFeatureKind,measure_and_deduplicate_ceiling_features)
    rec=measure_and_deduplicate_ceiling_features(host_ceiling_id=metric_id,
        source_sha256=source_sha256,revision_id=f"source:{source_sha256}",
        host_gross_area_m2=float(room.area_m2)*slope_factor,features=tuple(
            CeilingFeatureSpec(s["feature_id"],CeilingFeatureKind(s["kind"]),
                s["horizontal_area_m2"]*slope_factor,s["exposed_perimeter_m"],s["vertical_drop_or_depth_m"],
                True,tuple(s["evidence_ids"])) for s in specs))
    from pb_migration_contracts import EvidenceResolutionStatus
    if rec.status is not EvidenceResolutionStatus.CANDIDATE:
        return None
    area=math.fsum((rec.host_net_area_m2,rec.total_feature_horizontal_m2,
                   rec.total_vertical_fascia_and_shaft_m2))
    if not math.isfinite(area) or area<=0:
        return None
    # These receipts are derived by rereading the immutable source and by
    # the existing chain geometry authority. Preserve the explicit source
    # word/path evidence, not a caller's candidate flag.
    proof={"source_sha256":source_sha256,"page_no":page_no,
           "flat_tag_box":room.tag_box,"figure_boxes":room.figure_boxes,
           "host_profile":room.tag,"host_pitch_degrees":pitch_degrees if raked else None,
           "host_polygon":tuple(host.exterior.coords),
           "features":tuple(s["original_feature_proof"] for s in specs),
           "host_net_m2":rec.host_net_area_m2,
           "feature_horizontal_m2":rec.total_feature_horizontal_m2,
           "feature_vertical_m2":rec.total_vertical_fascia_and_shaft_m2,
           "measured_lining_m2":area}
    if room.parts:
        proof["host_parts"] = tuple(room.parts)
    eid=stable_contract_id("source_flat_feature_lining",proof,digest_chars=32)
    return area,proof,eid
