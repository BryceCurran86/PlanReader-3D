"""Shared non-billable costing and VR delivery for registered finish sections.

The registered source review owns the areas. Rates are explicit review inputs,
not company pricebook authority. Geometry is emitted only when the source
allocator proved it is identical under both possible orientations.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math

from shapely import wkb


def _rate(value):
    if type(value) not in (str,int,float,Decimal):
        raise ValueError("invalid review rate")
    try:
        rate = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("invalid review rate") from exc
    if not rate.is_finite() or rate < 0 or rate > 1_000_000:
        raise ValueError("invalid review rate")
    return rate


def _rings(shape):
    if shape.is_empty:
        return ()
    polygons = (shape,) if shape.geom_type=="Polygon" else (
        tuple(shape.geoms) if shape.geom_type=="MultiPolygon" else ())
    if not polygons or not shape.is_valid or shape.has_z:
        raise ValueError("invalid wall finish region geometry")
    return tuple({"outer":tuple((float(x),float(z)) for x,z in p.exterior.coords),
                  "holes":tuple(tuple((float(x),float(z)) for x,z in ring.coords)
                                for ring in p.interiors)} for p in polygons)


def project_registered_finish_review(review, *, rates_per_m2=None):
    """Create a separate costing preview and wall-local VR overlay payload.

    Does not replace or append takeoff rows, mutate host walls, charge anything,
    or authorize VR edits. Missing rates remain unpriced. Never turn a
    geometrically ambiguous reflection into a VR material assignment.
    """
    out={"status":"ABSTAINED","costing_preview":(),"vr_wall_finish_regions":(),
         "commercial_publishable":False,"measurement_authorized":False,
         "vr_edit_allowed":False}
    if review.get("status")!="CANDIDATE" or review.get("reason")!="registered_wall_finish_sections_net_reconciled":
        return out
    root=("document_id","revision_id","source_sha256","snapshot_id",
          "physical_face_id","physical_wall_id","wall_local_frame_id",
          "wall_face_mapping_record_id","gross_record_id","net_record_id","scale_record_id")
    if any(type(review.get(k)) is not str or not review[k] for k in root):
        return out
    rates={} if rates_per_m2 is None else rates_per_m2
    sections=tuple(review.get("sections",()))
    ids=set(); costs=[]; overlays=[]
    invariant=(review.get("coordinate_status")=="reflection_invariant" or
               (review.get("coordinate_status")=="opening_frame_registered"
                and bool(review.get("orientation_evidence_ids"))))
    try:
        geometries=tuple(review.get("region_geometry",()))
        geo=dict(geometries)
        if (len(geo)!=len(geometries) or (geo and not invariant)
                or (invariant and set(geo)!={r["region_id"] for r in sections})):
            raise ValueError("ambiguous finish region placement")
        for row in sections:
            rid,code,material=(row[k] for k in ("region_id","finish_code","semantic_finish"))
            if (any(type(v) is not str or not v for v in (rid,code,material))
                    or rid in ids or not row.get("source_region")):
                raise ValueError("invalid source finish region")
            proof=row["source_region"]
            if (proof.get("face_id")!=review["physical_face_id"]
                    or proof.get("source_sha256")!=review["source_sha256"]
                    or not proof.get("definition_id") or not proof.get("occurrence_ids")):
                raise ValueError("finish source lineage mismatch")
            ids.add(rid)
            area,gross,deduct=(row[k] for k in ("net_area_m2","gross_area_m2","opening_deduction_m2"))
            if (any(type(v) not in (float,int) or not math.isfinite(v) or v<0 for v in (area,gross,deduct))
                    or gross<=0 or not math.isclose(area+deduct,gross,rel_tol=0,abs_tol=1e-9)):
                raise ValueError("invalid finish area")
            if area==0:
                continue
            base={**{k:review[k] for k in root},"region_id":rid,"finish_code":code,
                  "semantic_finish":material,"net_area_m2":area,
                  "source_region":proof}
            rate=_rate(rates[code]) if code in rates else None
            cost=None if rate is None else str((Decimal(str(area))*rate).quantize(
                Decimal("0.01"),rounding=ROUND_HALF_UP))
            costs.append({**base,"rate_per_m2":None if rate is None else str(rate),
                          "preview_cost":cost,"status":"unpriced" if rate is None else "review_only"})
            if invariant:
                shape=wkb.loads(geo[rid],hex=True)
                if not math.isclose(shape.area,area,rel_tol=0,abs_tol=1e-9):
                    raise ValueError("VR geometry area mismatch")
                rings=_rings(shape)
                if not rings:
                    raise ValueError("VR positive region missing geometry")
                overlays.append({**base,"rings_wall_local_m":rings,"render_state":"review"})
        if not sections:
            return out
    except (KeyError,TypeError,ValueError,ArithmeticError,AttributeError):
        return out
    return {**out,"status":"REVIEW","costing_preview":tuple(costs),
            "vr_wall_finish_regions":tuple(overlays),
            "vr_geometry_status":review["coordinate_status"] if invariant else "orientation_unresolved"}
