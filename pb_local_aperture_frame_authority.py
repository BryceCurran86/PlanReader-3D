"""Original-source aperture frame proof, independent of whole-wall completeness.

Local closed solid flanks are structural evidence, not global W4 wall IDs.
This authority cannot grant a wall deduction or invent a vertical axis.
"""
from dataclasses import dataclass
import math

import numpy as np

from pb_layered_wall_doorway_room_ring_shadow import _PageRows
from pb_migration_contracts import EvidenceResolutionStatus as Status, stable_contract_id
from pb_source_observation_authority import ObservationSelector
from pb_physical_opening_authority import PhysicalOpeningAuthority
import pb_opening_host_binding_authority as host


@dataclass(frozen=True)
class LocalApertureFrame:
    record_id: str
    opening_id: str
    source_observation_ids: tuple
    origin_pt: tuple
    axis: tuple
    width_pt: float
    flanks: tuple
    partition_receipt_ids: tuple


@dataclass(frozen=True)
class LocalOpeningKindEvidence:
    record_id: str
    opening_id: str
    opening_subtype: str
    source_text_observation_ids: tuple[str, ...]
    source_path_ids: tuple[int, ...]


def _native_jamb_flanks(support, geometry):
    """Read exact native jambs and four adjacent faces, without a W4 owner.

    Two independently proved faces on each side must end at the same
    jamb station. Keep the common physical flank extent (short nib walls
    may have different outer endpoints). Do not infer missing end ink.
    """
    tol = host._COORD_TOL
    groups = {"left": [], "right": []}
    ends = []
    if len(support) != 6:
        return None
    for obs in support:
        line = host._line(obs)
        if line is None:
            return None
        points = host._endpoints(line)
        along = sorted(host._project(p, geometry.origin, geometry.axis) for p in points)
        cross = sorted(host._project(p, geometry.origin, geometry.normal) for p in points)
        if not all(math.isfinite(v) for v in (*along, *cross)):
            return None
        if cross[1] - cross[0] <= tol and along[1] - along[0] > tol:
            if along[0] < -tol and abs(along[1]) <= tol:
                groups["left"].append((along[0], along[1], sum(cross)/2))
            elif along[1] > geometry.length + tol and abs(along[0]-geometry.length) <= tol:
                groups["right"].append((along[0], along[1], sum(cross)/2))
            else:
                return None
        elif along[1] - along[0] <= tol and cross[1] - cross[0] > tol:
            ends.append((sum(along)/2, *cross))
        else:
            return None
    if len(ends) != 2:
        return None
    flanks = {}
    for role, faces in groups.items():
        if len(faces) != 2:
            return None
        lo = max(f[0] for f in faces)
        hi = min(f[1] for f in faces)
        cross_lo, cross_hi = sorted(f[2] for f in faces)
        edge = hi if role == "left" else lo
        if hi-lo <= tol or cross_hi-cross_lo <= tol:
            return None
        matching = [j for j in ends if abs(j[0]-edge)<=tol
                    and abs(j[1]-cross_lo)<=tol and abs(j[2]-cross_hi)<=tol]
        if len(matching) != 1:
            return None
        flanks[role] = (lo, hi, cross_lo, cross_hi, edge)
    return flanks


def prove_local_aperture_frame(authority, selector, peers):
    if type(authority) is not PhysicalOpeningAuthority or type(selector) is not ObservationSelector:
        return None
    existence = authority.prove_existence(selector)
    record = existence.existence_record
    if existence.status is not Status.CORROBORATED or record is None:
        return None
    raster = record.structural_pattern in host.RASTER_WALL_BAND_HOST_PATTERNS
    native = record.structural_pattern == host.JAMB_BOUNDED_TWO_FACE_INTERRUPTION
    if not (raster or native):
        return None
    geometry = host._opening_geometry(authority, record)
    if geometry is None:
        return None
    visibility = authority.source_visibility_authority()
    support = []
    for oid in record.source_observation_ids:
        support_selector = ObservationSelector(
            record.document_id, record.revision_id, record.source_sha256, record.snapshot_id, oid)
        proof = (visibility.resolve_raster_opening_primitive(support_selector)
                 if raster else visibility.resolve_visible(support_selector))
        obs = proof.observation
        if (proof.status is not Status.CORROBORATED or obs is None
                or obs.page_id != record.page_id or obs.observation_id != oid):
            return None
        if native:
            from pb_source_visibility_authority import NATIVE_PDF_VISIBLE_SEGMENT
            if obs.observation_kind != NATIVE_PDF_VISIBLE_SEGMENT:
                return None
        support.append(obs)
    flanks = (host._raster_source_band_flanks(support, geometry) if raster
              else _native_jamb_flanks(support, geometry))
    if not flanks:
        return None
    # The jamb edges are the actual aperture limits. Different local face
    # offsets are retained, not averaged into a fictional uniform wall.
    left, right = flanks['left'], flanks['right']
    width = right[4] - left[4]
    if not math.isfinite(width) or width <= 0:
        return None
    if min(left[3], right[3]) <= max(left[2], right[2]):
        return None
    partitions = []
    for peer in peers:
        if peer == selector:
            continue
        other = authority.prove_existence(peer)
        rival = other.existence_record
        if other.status is not Status.CORROBORATED or rival is None:
            return None
        if rival.record_id == record.record_id or rival.page_id != record.page_id:
            continue
        if rival.viewport_id != record.viewport_id:
            continue
        # Shared piers are allowed only when the apertures themselves are
        # independently partitioned by the physical source authority.
        receipt = authority.partition_receipt(selector, peer)
        if not receipt.is_physically_distinct or not authority.verify_partition_receipt(receipt, selector, peer):
            return None
        partitions.append(receipt.receipt_id)
    payload = dict(opening_id=record.record_id, source_observation_ids=tuple(sorted(record.source_observation_ids)),
        origin_pt=tuple(geometry.origin[i]+left[4]*geometry.axis[i] for i in range(2)),
        axis=geometry.axis, width_pt=width, flanks=tuple(sorted(flanks.items())),
        partition_receipt_ids=tuple(sorted(set(partitions))))
    return LocalApertureFrame(stable_contract_id('local_aperture_frame', dict(payload, snapshot=record.snapshot_id), digest_chars=32), **payload)


def local_metric_axes(frame, *, mm_per_point, height_mm=None):
    """Calculate independent axes; no height inference from wall thickness."""
    if type(frame) is not LocalApertureFrame or type(mm_per_point) not in (int,float) or not math.isfinite(mm_per_point) or mm_per_point <= 0:
        return None, None, None
    width = frame.width_pt * mm_per_point / 1000
    height = height_mm / 1000 if type(height_mm) in (int,float) and math.isfinite(height_mm) and height_mm > 0 else None
    return width, height, width * height if height is not None else None


def local_figured_width_mm(label, opening_id, opening_kind):
    """Use an already source-owned printed width, without requiring scale."""
    from pb_opening_label_dimension_authority import OpeningLabelDimensionResult
    if type(label) is not OpeningLabelDimensionResult or label.status is not Status.CORROBORATED:
        return None
    e = label.evidence
    if e is None or e.opening_record_id != opening_id or not e.source_text_observation_ids:
        return None
    value = e.width_mm
    if value is None and opening_kind in (None, 'door') and e.semantic_kind in (None, 'door') and len(e.dimension_values_mm) == 1:
        value = e.dimension_values_mm[0]
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        return None
    return float(value)


def local_swing_width(frame, peers, drawings, callouts):
    """A unique painted swing and its unique internal figure own a local aperture."""
    from pb_source_quarter_swing_opening_kind_shadow import _witnesses, _leaf_evidence_id
    from pb_source_swing_callout_geometry import _callouts_in_witness
    from pb_opening_kind_authority import SOURCE_QUARTER_SWING_AND_RADIAL_LEAF
    def owns(f, w):
        a = f.origin_pt
        b = tuple(a[i] + f.width_pt*f.axis[i] for i in range(2))
        h = w['centre']
        # The hinge must adjoin a jamb; the drawn leaf need not terminate on
        # the opposite jamb (door leaf and rough opening are not identical).
        if min(math.dist(a,h),math.dist(b,h)) > 5.0:
            return False
        # At least one radial direction must follow the opening axis.
        for t in (w['open_tip'], w['closed_tip']):
            v = tuple(t[i]-h[i] for i in range(2))
            length = math.hypot(*v)
            if length > 0 and abs(sum(v[i]*f.axis[i] for i in range(2)))/length >= .9:
                if .65 <= length/f.width_pt <= 1.35:
                    return True
        return False
    candidates = []
    for w in _witnesses(drawings):
        if w['pattern'] != SOURCE_QUARTER_SWING_AND_RADIAL_LEAF or not owns(frame,w):
            continue
        if any(f.opening_id != frame.opening_id and owns(f,w) for f in peers):
            continue
        hits = _callouts_in_witness(w,callouts)
        if len(hits) == 1:
            candidates.append((w,hits[0]))
    if len(candidates) != 1:
        return None
    w,c = candidates[0]
    return c.value_mm, c.callout_id, _leaf_evidence_id('',w)


def raster_local_swing_width(frame, record, producer, callouts):
    """Reuse the original raster arc/leaf solver in the authenticated aperture box."""
    import cv2
    import numpy as np
    import pb_physical_opening_authority as po
    from pb_source_swing_callout_geometry import _callouts_in_witness
    from pb_opening_kind_authority import SOURCE_QUARTER_SWING_AND_RADIAL_LEAF
    try:
        png, _, native_frame, dpi = producer.render_raster_opening_source_page(record.revision_id, record.page_id)
        if native_frame.rotation:
            return None
        gray = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        placements = producer.raster_opening_image_placements(record.revision_id, record.page_id)
        scales = producer.raster_opening_registration_scale(record.revision_id, record.page_id) or (1.,1.)
    except (ValueError, TypeError, AttributeError):
        return None
    if gray is None:
        return None
    a = frame.origin_pt
    b = tuple(a[i]+frame.width_pt*frame.axis[i] for i in range(2))
    vertical = abs(frame.axis[1]) > abs(frame.axis[0])
    axis = 'vertical' if vertical else 'horizontal'
    if abs(frame.axis[0 if vertical else 1]) > .01:
        return None
    # Use original jamb face bounds, not an invented swing centre.
    flanks = dict(frame.flanks)
    # The signed normal interval is relative to the local origin on the wall axis.
    n = (-frame.axis[1], frame.axis[0])
    corners = [tuple(pt[i]+n[i]*v for i in range(2)) for pt in (a,b) for v in (min(flanks['left'][2],flanks['right'][2]),max(flanks['left'][3],flanks['right'][3]))]
    box = (min(pt[0] for pt in corners),min(pt[1] for pt in corners),max(pt[0] for pt in corners),max(pt[1] for pt in corners))
    ratio = po._raster_swing_perpendicular_scale_ratio(box,axis,placements)
    if ratio is None:
        return None
    k=dpi/72.; xy=tuple(round(v*k) for v in box)
    x0,y0,x1,y1 = (xy[1],xy[0],xy[3],xy[2]) if vertical else xy
    # Crop to the aperture and adjacent swing to avoid full-sheet morphology.
    margin=round((x1-x0)*1.4)+10
    work=gray.T if vertical else gray
    ox=max(0,x0-margin); oy=max(0,y0-margin)
    crop=work[oy:min(work.shape[0],y1+margin+1),ox:min(work.shape[1],x1+margin+1)]
    mass=(crop<po.RASTER_MASS_THRESHOLD).astype(np.uint8)
    line=(crop<po.RASTER_LINE_THRESHOLD).astype(np.uint8)
    sx,sy=(scales[1],scales[0]) if vertical else scales
    thick=cv2.morphologyEx(mass,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_RECT,(po._raster_odd(po._raster_scaled_px(po.RASTER_POCHE_MIN_PT,dpi,sx)),po._raster_odd(po._raster_scaled_px(po.RASTER_POCHE_MIN_PT,dpi,sy)))))
    thin=po._raster_hairline_mask(line,thick)
    pair=po._RasterBandPair((),(),x0-ox+1,x1-ox-1,y0-oy,y1-oy,0,0,())
    solutions=po._raster_door_swing_solutions(thin,pair,dpi=dpi,perpendicular_scale_ratio=ratio,along_scale=sx)
    if len(solutions)!=1:
        return None
    q=solutions[0]
    def pt(x,y):
        v=((x+ox)/k,(y+oy)/k)
        return v[::-1] if vertical else v
    h=pt(q.hinge_x,q.face_y); c=pt(q.hinge_x+q.direction*q.radius_px,q.face_y); o=pt(q.hinge_x,q.face_y+q.side*q.perpendicular_radius_px)
    w=dict(centre=h,closed_tip=c,open_tip=o,radius=max(q.radius_px,q.perpendicular_radius_px)/k,pattern=SOURCE_QUARTER_SWING_AND_RADIAL_LEAF)
    hits=_callouts_in_witness(w,callouts)
    if len(hits)!=1:
        return None
    hit=hits[0]
    return hit.value_mm,hit.callout_id,stable_contract_id('raster_local_swing',{'frame':frame.record_id,'hinge':h,'closed':c,'open':o},digest_chars=32)


def local_slider_label(frame, lines):
    """Recognise a sliding assembly from a unique aligned adjacent descriptor."""
    import re
    a=frame.origin_pt; u=frame.axis
    hits=[]
    for line in lines:
        if not re.fullmatch(r"(?:[1-9]\d*\s+)?(?:(?:sld|slid|sliding)\s+(?:drs?|doors?)|vsd)",line.text.strip(),re.I):
            continue
        x0,y0,x1,y1=line.bbox
        dx,dy=(x0+x1)/2-a[0],(y0+y1)/2-a[1]
        along=dx*u[0]+dy*u[1]; across=abs(dx*u[1]-dy*u[0])
        if .1*frame.width_pt <= along <= .9*frame.width_pt and across <= 8 and line.observation_ids:
            hits.append(line)
    return hits[0] if len(hits)==1 else None


def local_title_ratio(words):
    """A scale field is not a drainage fall. Require aligned SCALE and paper-size tokens."""
    import re
    hits=[]
    for w in words:
        if w.text.strip().upper()!='SCALE': continue
        x,y=w.center
        row=sorted((v for v in words if abs(v.center[1]-y)<=4 and x < v.center[0] <= x+120),key=lambda v:v.center[0])
        text=' '.join(v.text.strip() for v in row)
        m=re.fullmatch(r"1\s*:\s*(\d+(?:\.\d+)?)\s*@\s*A[0-5]",text,re.I)
        if m and float(m[1])>0: hits.append((float(m[1]),(w.observation_id,*(v.observation_id for v in row))))
    return hits[0] if len(hits)==1 else None


def local_slider_words(frame, words):
    """Assemble adjacent source-owned words along either reading direction."""
    from types import SimpleNamespace
    a=frame.origin_pt; u=frame.axis
    local=[]
    for w in words:
        dx,dy=w.center[0]-a[0],w.center[1]-a[1]
        along=dx*u[0]+dy*u[1]; across=dx*u[1]-dy*u[0]
        if 0<=along<=frame.width_pt and abs(across)<=8:
            local.append((along,across,w))
    candidates=[]
    for direction in (1,-1):
        ordered=sorted(local,key=lambda r:direction*r[0])
        for i in range(len(ordered)):
            for n in (2,3):
                group=ordered[i:i+n]
                if len(group)!=n or max(r[1] for r in group)-min(r[1] for r in group)>2: continue
                if any(abs(group[j+1][0]-group[j][0])>10 for j in range(n-1)): continue
                ws=[r[2] for r in group]; text=' '.join(w.text for w in ws)
                box=(min(w.bbox[0] for w in ws),min(w.bbox[1] for w in ws),max(w.bbox[2] for w in ws),max(w.bbox[3] for w in ws))
                line=SimpleNamespace(text=text,bbox=box,observation_ids=tuple(w.observation_id for w in ws))
                if local_slider_label(frame,[line]) is not None: candidates.append(line)
    # Prefer a complete count+descriptor over its contained descriptor.
    maximal=[c for c in candidates if not any(set(c.observation_ids)<set(d.observation_ids) for d in candidates)]
    return maximal[0] if len(maximal)==1 else None


def _dark_lines_near(drawings, origin, reach):
    """(path, start, end) of the page's dark painted lines with both ends within ``reach`` of a point, in page order.

    The page's lines are read once and compared together; the caller still checks each one it is given.
    """
    def read():
        lines = [
            (i, item[1], item[2])
            for i, row in enumerate(drawings)
            if row.get('type') in ('s','fs') and row.get('color') and not max(row['color']) > .25
            for item in row.get('items', ()) if item[0] == 'l'
        ]
        return lines, np.array(
            [(start[0], start[1], end[0], end[1]) for _i, start, end in lines], dtype=float
        ).reshape(-1, 4)
    lines, ends = drawings.once('dark_lines', read) if type(drawings) is _PageRows else read()
    far = np.hypot(ends[:, 0::2] - float(origin[0]), ends[:, 1::2] - float(origin[1])).max(axis=1, initial=0.)
    # A line whose coordinates are not finite numbers stays in, as it always did.
    return [lines[index] for index in np.flatnonzero(~(far > reach))]


def local_slider_geometry(frame, drawings):
    """Require two overlapping, offset leaves with source-owned end returns.

    A single wall face, glazing line or room label cannot prove a slider.
    Return original path identities only; the caller retains metric authority.
    """
    if type(frame) is not LocalApertureFrame or not frame.flanks:
        return None
    a, u, w = frame.origin_pt, frame.axis, frame.width_pt
    n = (-u[1], u[0])
    def project(p):
        dx, dy = float(p[0])-a[0], float(p[1])-a[1]
        return dx*u[0]+dy*u[1], dx*n[0]+dy*n[1]
    leaves, returns = [], []
    flanks = dict(frame.flanks)
    low = min(flanks[k][2] for k in ('left','right'))
    high = max(flanks[k][3] for k in ('left','right'))
    for i, start, end in _dark_lines_near(drawings, a, math.hypot(w+.5, max(abs(low), abs(high))+.5)+1.):
        (x,y),(xx,yy) = project(start),project(end)
        if min(x,xx)<-.5 or max(x,xx)>w+.5 or min(y,yy)<low-.5 or max(y,yy)>high+.5:
            continue
        if abs(y-yy)<=.15 and .35*w<=abs(x-xx)<=.75*w:
            leaves.append((min(x,xx),max(x,xx),(y+yy)/2,i))
        elif abs(x-xx)<=.15 and .25<=abs(y-yy)<=high-low+.5:
            returns.append(((x+xx)/2,min(y,yy),max(y,yy),i))
    candidates=set()
    for l in leaves:
        for r in leaves:
            if l[3]==r[3] or l[0]>.08*w or r[1]<.92*w: continue
            if not .25<=abs(l[2]-r[2])<=high-low: continue
            if not .03*w<=l[1]-r[0]<=.30*w: continue
            caps=[]
            for leaf, end in ((l,l[1]),(r,r[0])):
                matches={t[3] for t in returns if abs(t[0]-end)<=.25 and t[1]-.15<=leaf[2]<=t[2]+.15}
                if len(matches)!=1: break
                caps.extend(matches)
            if len(caps)==2 and caps[0]!=caps[1]:
                candidates.add(tuple(sorted({l[3],r[3],*caps})))
    return next(iter(candidates)) if len(candidates)==1 else None


def local_robe_slider_kind(frame, words, drawings):
    """Classify a robe slider from a robe label plus either slider witness.

    The authenticated aperture frame already proves that this is an opening.
    Requiring both readable descriptor text *and* perfect vector leaf geometry
    would suppress genuine candidates whenever either PDF channel is degraded.
    Accept either independent slider witness when it belongs to the frame and
    a nearby robe label identifies the use.  Multiple labels are resolved by
    proximity; only an effective tie is ambiguous.
    """
    import re

    if type(frame) is not LocalApertureFrame:
        return None
    descriptor = local_slider_words(frame, words)
    source_path_ids = local_slider_geometry(frame, drawings)
    if descriptor is None and source_path_ids is None:
        return None

    robe_tokens = {
        "ROBE", "ROBES", "WARDROBE", "WARDROBES", "BIR", "WIR",
        "BUILTINROBE", "BUILTINWARDROBE", "WALKINROBE",
    }
    a, u, width = frame.origin_pt, frame.axis, frame.width_pt
    robe_labels = []
    for word in words:
        text = re.sub(r"[^A-Z0-9]", "", str(getattr(word, "text", "")).upper())
        if text not in robe_tokens:
            continue
        centre = getattr(word, "center", None)
        observation_id = getattr(word, "observation_id", None)
        if (not isinstance(centre, (tuple, list)) or len(centre) != 2
                or type(observation_id) is not str or not observation_id):
            continue
        dx, dy = float(centre[0])-a[0], float(centre[1])-a[1]
        along = dx*u[0]+dy*u[1]
        across = abs(dx*u[1]-dy*u[0])
        # The label must address the aperture/alcove, not merely occur in the
        # same viewport.  Bounds scale with the proved opening rather than a
        # project-specific coordinate or expected width.
        if -.25*width <= along <= 1.25*width and across <= max(12.0, .75*width):
            along_overrun = max(0.0, -along, along-width) / max(width, 1.0)
            distance = across / max(width, 12.0) + along_overrun
            robe_labels.append((distance, observation_id))
    if not robe_labels:
        return None
    robe_labels.sort()
    # Two labels at effectively the same aperture-relative distance do not
    # provide a unique use identity.  A clearly nearer label owns the frame.
    if len(robe_labels) > 1 and abs(robe_labels[1][0]-robe_labels[0][0]) <= .05:
        return None
    robe_observation_id = robe_labels[0][1]

    text_ids = tuple(dict.fromkeys((
        *(descriptor.observation_ids if descriptor is not None else ()),
        robe_observation_id,
    )))
    payload = {
        "opening_id": frame.opening_id,
        "opening_subtype": "robe_slider",
        "source_text_observation_ids": text_ids,
        "source_path_ids": tuple(source_path_ids or ()),
    }
    return LocalOpeningKindEvidence(
        record_id=stable_contract_id("local_opening_kind", payload, digest_chars=32),
        **payload,
    )
