"""Source-owned doorway reference when thin threshold ink closes a thick wall gap.

Only recover a physically interrupted pair of same-weight parallel wall faces
with native perpendicular returns on both extremities. A printed schedule tag
inside that gap, independent figured scale, and exactly one closed named
room face must agree. No new canonical/tracer closure or commercial permission.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Mapping, Sequence

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_doorway_tag_opening_shadow import DoorwayTagOpening


@dataclass(frozen=True)
class NativeJambGapOpening(DoorwayTagOpening):
    native_gap_proof: Mapping | None = None

REASON_NATIVE_GAP = "door_tag_between_native_paired_wall_jambs"
TOL = 0.35  # native vector representation tolerance, points
FACE_TOL = 3.0  # existing doorway face-contact convention


@dataclass(frozen=True)
class _Stroke:
    index: int
    horizontal: bool
    rail: float
    lo: float
    hi: float
    width: float


def _native_strokes(drawings):
    out = []
    for i, row in enumerate(drawings):
        try:
            color = row.get("color")
            if (row.get("type") != "s" or row.get("fill") is not None
                    or row.get("stroke_opacity") != 1.0
                    or not color or any(not 0 <= float(c) <= .04 for c in color)
                    or "".join(str(row.get("dashes") or "").split()) not in ("", "[]0")):
                continue
            width = float(row["width"])
            items = row.get("items", ())
            if len(items) != 1 or items[0][0] != "l":
                continue
            a, b = items[0][1:3]
            ax, ay, bx, by = map(float, (*a, *b))
            if not all(math.isfinite(v) for v in (width, ax, ay, bx, by)) or width <= 0:
                continue
            if abs(ay-by) <= .01 and abs(ax-bx) > TOL:
                out.append(_Stroke(i, True, (ay+by)/2, min(ax,bx), max(ax,bx), width))
            elif abs(ax-bx) <= .01 and abs(ay-by) > TOL:
                out.append(_Stroke(i, False, (ax+bx)/2, min(ay,by), max(ay,by), width))
        except (TypeError, KeyError, ValueError):
            continue
    return tuple(out)


def _same(a, b, tol=TOL):
    return abs(a-b) <= tol


def _gap_for_tag(strokes, bbox, ring, width_mm, ratio):
    x0,y0,x1,y1=ring.ring_bbox_pdf_pts
    cx,cy=(bbox[0]+bbox[2])/2,(bbox[1]+bbox[3])/2
    target=width_mm/ratio
    result={}
    for horiz in (True, False):
        along,across=(cx,cy) if horiz else (cy,cx)
        faces,span=((y0,y1),(x0,x1)) if horiz else ((x0,x1),(y0,y1))
        reach=(bbox[3]-bbox[1]) if horiz else (bbox[2]-bbox[0])
        # Both native faces must flank the opening tag; the named room face
        # must meet one of those rails. No nearest-mark or scale-only match.
        local=[s for s in strokes if s.horizontal==horiz and abs(s.rail-across)<=reach+FACE_TOL
               and (s.hi>=along-target*1.1 and s.lo<=along+target*1.1)]
        candidates=[]
        for a in local:
            if a.hi>=along or a.hi-a.lo<target/2:
                continue
            for b in local:
                if (b.lo<=along or b.hi-b.lo<target/2 or not _same(a.rail,b.rail,.01)
                        or not _same(a.width,b.width,.0001)
                        or abs((b.lo-a.hi)*ratio-width_mm)>max(1.,width_mm*.01)):
                    continue
                # A same/heavier stroke through the gap contradicts a broken
                # structural face. A thinner threshold line is not a wall.
                if any(_same(s.rail,a.rail,.01) and s.width>=a.width-.0001
                       and min(s.hi,b.lo)-max(s.lo,a.hi)>TOL for s in local):
                    continue
                candidates.append((a,b))
        for a,b in candidates:
            for c,d in candidates:
                if (c.rail<=a.rail or not _same(a.width,c.width,.0001)
                        or not _same(a.hi,c.hi) or not _same(b.lo,d.lo)
                        or c.rail-a.rail<=2*a.width
                        or not a.rail-reach<=across<=c.rail+reach
                        or not any(min(abs(f-a.rail),abs(f-c.rail))<=FACE_TOL for f in faces)
                        or a.hi<span[0]-TOL or b.lo>span[1]+TOL):
                    continue
                # Both ends must have the actual perpendicular return across
                # the two native faces, with the wall-face stroke weight.
                caps=[]
                for end in (a.hi,b.lo):
                    hits=[s for s in strokes if s.horizontal!=horiz
                          and _same(s.rail,end) and _same(s.lo,a.rail)
                          and _same(s.hi,c.rail) and _same(s.width,a.width,.0001)]
                    if not hits:
                        break
                    caps.append(tuple(sorted(s.index for s in hits)))
                if len(caps)!=2:
                    continue
                key=(horiz,a.rail,c.rail,a.hi,b.lo,a.width)
                proof={"horizontal":horiz,"face_rails_pdf_pts":(a.rail,c.rail),
                       "gap_interval_pdf_pts":(a.hi,b.lo),"wall_stroke_width_pt":a.width,
                       "native_wall_face_path_indices":tuple(sorted({a.index,b.index,c.index,d.index})),
                       "native_jamb_path_indices":caps[0]+caps[1]}
                result.setdefault(key,proof)
    return tuple(result.values())


def recover_closed_ring_native_gaps(drawings, tags, rings, schedule, existing_doors, *,
                                    source_sha256, page_index, mm_per_point, ring_polygons):
    """Independent reference-only receipts, not tracer geometry.

    Restrict to previously unbound tags and closed rectangular named rings.
    Roster conflicts and incomplete dimensions abstain; prior candidates stay
    byte-for-byte unchanged. All coordinates come from the original PDF.
    """
    if (type(mm_per_point) not in (int,float) or not math.isfinite(mm_per_point)
            or mm_per_point<=0):
        return ()
    from shapely.geometry import Polygon, box
    def rectangular(r):
        pts=ring_polygons.get(r.record_id,())
        if len(pts)<4:
            return False
        shape=Polygon(pts)
        return shape.is_valid and shape.equals(box(*r.ring_bbox_pdf_pts))
    eligible=[r for r in rings if r.status is EvidenceResolutionStatus.CANDIDATE
              and len(r.room_names)==1 and not r.bounding_closure_ids and rectangular(r)]
    if not eligible:
        return ()
    schedule_by_mark={}
    for row in schedule:
        schedule_by_mark.setdefault(str(row.type_mark).upper(),[]).append(row)
    claimed={(d.mark,tuple(d.tag_bbox)) for d in existing_doors
             if d.status is EvidenceResolutionStatus.CANDIDATE}
    strokes=_native_strokes(drawings)
    pending=[]
    for mark,bbox in tags:
        mark=str(mark).strip().upper(); bbox=tuple(bbox)
        if not re.fullmatch(r"D\d+",mark) or (mark,bbox) in claimed:
            continue
        entries=schedule_by_mark.get(mark,())
        if len(entries)!=1:
            continue
        entry=entries[0]
        if (entry.dimension_basis not in ("leaf","frame","rough_opening","clear_opening")
                or any(type(v) not in (int,float) or not math.isfinite(v) or v<=0
                       for v in (entry.width_mm,entry.height_mm))
                or type(entry.page_no) is not int or entry.page_no<=0):
            continue
        cx,cy=(bbox[0]+bbox[2])/2,(bbox[1]+bbox[3])/2
        nearby=[r for r in eligible
                if r.ring_bbox_pdf_pts[0]-FACE_TOL<=cx<=r.ring_bbox_pdf_pts[2]+FACE_TOL
                and r.ring_bbox_pdf_pts[1]-FACE_TOL<=cy<=r.ring_bbox_pdf_pts[3]+FACE_TOL]
        matches=[(r,p) for r in nearby for p in _gap_for_tag(strokes,bbox,r,entry.width_mm,mm_per_point)]
        if len(matches)!=1:
            continue
        r,geom=matches[0]
        lo,hi=geom["gap_interval_pdf_pts"]
        proof={**geom,"source_sha256":source_sha256,"source_page":str(page_index+1),
               "ring_record_id":r.record_id,"native_tag_bbox":bbox,"mark":mark,
               "schedule_page":str(entry.page_no),"schedule_width_mm":float(entry.width_mm),
               "schedule_height_mm":float(entry.height_mm),"schedule_dimension_basis":entry.dimension_basis,
               "schedule_parse_source":str(getattr(entry,"parse_source","") or ""),
               "schedule_basis_source":str(getattr(entry,"basis_source","") or ""),
               "figured_mm_per_point":mm_per_point,"drawn_gap_mm":round((hi-lo)*mm_per_point,4)}
        gid=stable_contract_id("chain_native_jamb_gap",proof,digest_chars=32)
        pending.append(NativeJambGapOpening(gid,mark,bbox,EvidenceResolutionStatus.CANDIDATE,
                        REASON_NATIVE_GAP,gid,tuple(r.room_names),(r.record_id,),
                        proof["drawn_gap_mm"],float(entry.width_mm),float(entry.height_mm),
                        entry.dimension_basis,native_gap_proof=proof))
    # Two tags must never claim one pair of physical jambs.
    from collections import Counter
    counts=Counter((d.native_gap_proof["horizontal"],d.native_gap_proof["face_rails_pdf_pts"],
                    d.native_gap_proof["gap_interval_pdf_pts"]) for d in pending)
    return tuple(d for d in pending if counts[(d.native_gap_proof["horizontal"],
                    d.native_gap_proof["face_rails_pdf_pts"],d.native_gap_proof["gap_interval_pdf_pts"])]==1)


def valid_native_gap_receipt(door, ring, source_sha256):
    proof=getattr(door,"native_gap_proof",None)
    if not isinstance(proof,Mapping):
        return False
    return (door.reason_code==REASON_NATIVE_GAP and door.status is EvidenceResolutionStatus.CANDIDATE
            and proof.get("source_sha256")==source_sha256 and proof.get("ring_record_id")==ring.record_id
            and proof.get("mark")==door.mark and proof.get("native_tag_bbox")==door.tag_bbox
            and proof.get("schedule_width_mm")==door.width_mm and proof.get("schedule_height_mm")==door.height_mm
            and proof.get("drawn_gap_mm")==door.gap_mm
            and door.record_id==door.closure_id==stable_contract_id("chain_native_jamb_gap",proof,digest_chars=32))
