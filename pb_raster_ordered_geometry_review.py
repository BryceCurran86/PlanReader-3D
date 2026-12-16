"""Ordered raster geometry review using the canonical source pixel lattice.

This is a noncommercial diagnostic. A witnessed inside-face contour is not
an authenticated exterior and the neutral line mask can still include
fixture ink. Temporary thresholds are kept separate from wall candidates.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import math


def _abstain(reason):
    return dict(status='ABSTAINED', reason=reason, physical_exterior_authenticated=False,
                quantity_authorized=False, commercial_publishable=False)


def _pixel_bounds(bounds, scale, shape):
    sx, sy = scale
    x0, y0, x1, y1 = bounds
    return (max(0, round(x0*sx)), max(0, round(y0*sy)),
            min(shape[1], round(x1*sx)+1), min(shape[0], round(y1*sy)+1))


def _contact_threshold(wall, bounds, axis, scale, thickness_mm, mm_per_pt, *, allow_corner_contact=False, line_mask=None):
    """Both original wall ends must touch the proposed threshold band (or one wall + one corner return/frame for corner assemblies)."""
    x0,y0,x1,y1 = _pixel_bounds(bounds,scale,wall.shape)
    if x1<=x0 or y1<=y0 or axis not in ('vertical','horizontal'):
        return None
    if axis == 'vertical':
        target=wall.T
        lines=line_mask.T if line_mask is not None else None
        x0,y0,x1,y1=y0,x0,y1,x1
        scale=scale[::-1]
    else:
        target=wall
        lines=line_mask
    reach=max(2,round(thickness_mm/mm_per_pt*scale[0]))
    side0=target[y0:y1,max(0,x0-reach):x0+1]
    side1=target[y0:y1,x1-1:min(target.shape[1],x1+reach)]
    if (side0.any(axis=1) & side1.any(axis=1)).any():
        # The full proposed band is a topology-only threshold, never wall paint.
        return (y0,x0,y1,x1) if axis=='vertical' else (x0,y0,x1,y1)
    if allow_corner_contact:
        has0 = bool(side0.any())
        has1 = bool(side1.any())
        if has0 ^ has1:
            # Corner opening: one end contacts a source wall, the open corner end
            # must contact a perpendicular source wall or drawn frame line.
            open_x = x1 if has0 else x0
            band_y0 = max(0, y0 - reach * 2)
            band_y1 = min(target.shape[0], y1 + reach * 2)
            band_x0 = max(0, open_x - reach)
            band_x1 = min(target.shape[1], open_x + reach + 1)
            # A pixel somewhere nearby is not a perpendicular return. Require
            # a continuous column touching the opening-end band and extending
            # beyond it by at least a wall-thickness witness.
            import numpy as np
            witness=target[band_y0:band_y1,band_x0:band_x1].copy()
            if lines is not None:
                witness |= lines[band_y0:band_y1,band_x0:band_x1]
            touching=False
            for column in witness.T:
                edges=np.flatnonzero(np.diff(column.astype(np.int8),prepend=0,append=0))
                for a,b in zip(edges[::2],edges[1::2]):
                    a+=band_y0;b+=band_y0
                    if a<y1 and b>y0 and (a<=y0-reach or b>=y1+reach):
                        touching=True;break
                if touching:break
            if touching:
                return (y0,x0,y1,x1) if axis=='vertical' else (x0,y0,x1,y1)
    return None


def _exact_component_polygon(crop, x, y, scale):
    """Union the exact occupied pixel cells; never bridge diagonals or smooth.

    OpenCV contours through pixel centres can self-touch at a one-pixel
    neck or a hole. Row-run rectangles preserve the four-connected source
    component, including every hole, with no inferred space.
    """
    import numpy as np
    from shapely import box, union_all
    from shapely.affinity import scale as scale_geometry
    sx, sy = scale
    active = {}
    rectangles = []
    for j, row in enumerate(crop):
        edges = np.flatnonzero(np.diff(row.astype(np.int8), prepend=0, append=0))
        current = set(zip(edges[::2], edges[1::2]))
        for a,b in list(active):
            if (a,b) not in current:
                rectangles.append((x+a-.5, y+active.pop((a,b))-.5, x+b-.5, y+j-.5))
        for span in current:
            active.setdefault(span,j)
    for (a,b), start in active.items():
        rectangles.append((x+a-.5,y+start-.5,x+b-.5,y+len(crop)-.5))
    if not rectangles:
        return None
    merged = union_all(box(*np.asarray(rectangles).T))
    if (merged.geom_type != 'Polygon' or not merged.is_valid or merged.is_empty
            or abs(merged.area-int(crop.sum())) > 1e-6):
        return None
    return scale_geometry(merged, xfact=1/sx, yfact=1/sy, origin=(0,0))


def _ordered_room_label(text):
    """Whole-line drafting abbreviations; do not harvest words from notes."""
    from pb_source_room_label_authority import _normalized_room_line
    name=_normalized_room_line(text)
    if name:
        return name
    token=" ".join(str(text or "").strip().upper().replace("’","'").split())
    return {"P'TRY":"PANTRY","L'DRY":"LAUNDRY"}.get(token)


def review_raster_ordered_geometry(page, *, rgb, pixels_per_pt, stage,
                                   outer_polygon, boundary_evidence, progress=lambda _:None):
    import cv2
    import numpy as np
    from shapely.geometry import Polygon
    from pb_raster_perimeter_candidate import source_neutral_line_barrier
    from pb_drawn_opening_symbol_shadow import find_drawn_openings, STATUS_RESOLVED, DOOR, _wall_mask
    from pb_raster_fixed_wall_contacts import recover_raster_contacts

    if (not isinstance(rgb,np.ndarray) or rgb.ndim!=3 or rgb.shape[2]!=3 or
            rgb.dtype!=np.uint8 or len(pixels_per_pt)!=2 or
            not all(math.isfinite(v) and v>0 for v in pixels_per_pt)):
        return _abstain('raster_review_frame_invalid')
    factor=stage.get('scale',{}).get('mm_per_pt')
    if (stage.get('scale',{}).get('status')!='CONSENSUS' or
            not isinstance(factor,(int,float)) or not math.isfinite(factor) or factor<=0):
        return _abstain('raster_hash_scale_unresolved')
    if (not boundary_evidence.get('all_steps_paint_witnessed') or
            boundary_evidence.get('frame_rgb_sha256')!=sha256(np.ascontiguousarray(rgb).tobytes()).hexdigest()):
        return _abstain('raster_exterior_source_paint_witness_incomplete')
    outer=Polygon(outer_polygon)
    if not outer.is_valid or outer.is_empty:
        return _abstain('raster_review_invalid_inside_face')
    stages=[]
    def done(s):
        stages.append(s); progress(s)
    done('raster_inside_face_paint_witness_checked')
    # Use the same original printed chain observations used for hash binding.
    counts=Counter(f['value_mm'] for f in stage.get('figures',())
                   if 60<=f['value_mm']<=300)
    ranked=counts.most_common()
    if not ranked or len(ranked)>1 and ranked[0][1]==ranked[1][1]:
        return _abstain('raster_wall_thickness_figure_ambiguous')
    thickness=float(ranked[0][0])
    sx,sy=pixels_per_pt
    hi,lo=rgb.max(2),rgb.min(2)
    solid=(hi<100)|(hi-lo>=100)
    original_lines=source_neutral_line_barrier(rgb,pixels_per_pt=min(sx,sy)).astype(bool)
    walls=_wall_mask(solid,thickness/factor*min(sx,sy)) & solid
    # Limit wall review to the observed closed envelope and its wall-depth
    # surroundings. The envelope is never painted into the room barriers.
    scope=np.zeros(walls.shape,np.uint8)
    cv2.fillPoly(scope,[np.rint(np.asarray(outer_polygon)*[sx,sy]).astype(np.int32)],1)
    width=max(3,round(300/factor*max(sx,sy))*2+1)
    if width>min(scope.shape):
        return _abstain('raster_wall_depth_exceeds_frame')
    band=cv2.dilate(scope,np.ones((width,width),np.uint8)).astype(bool)
    walls &= band
    neutral=(hi<=125)&(hi-lo<=20)
    short=stage.get('short_raster_hash_band_review',{}).get('candidates',())
    for r in short:
        x0,y0,x1,y1=_pixel_bounds(r['bounds_pdf_pts'],pixels_per_pt,walls.shape)
        walls[y0:y1,x0:x1] |= neutral[y0:y1,x0:x1] & band[y0:y1,x0:x1]
    inventory_digest=sha256(walls.tobytes()).hexdigest()
    done('raster_wall_candidates_and_hashes_locked')
    words=page.get_text('words')
    marks=tuple(find_drawn_openings(page,words=words,residential_extensions=True))
    # Protect the witnessed exterior contour and each observed aperture
    # symbol box as well as the immutable wall and short-hash inventory.
    # This is a veto mask only; no protection pixel becomes wall paint.
    protect=walls.copy().astype(np.uint8)
    cv2.polylines(protect,[np.rint(np.asarray(outer_polygon)*[sx,sy]).astype(np.int32)],True,1,3)
    for mark in marks:
        if mark.opening_box:
            a,b,c,d=_pixel_bounds(mark.opening_box,pixels_per_pt,walls.shape)
            protect[b:d,a:c]=1
    from pb_raster_ordered_source_cleanup import remove_isolated_printed_glyph_barriers
    cleaned_lines,cleanup=remove_isolated_printed_glyph_barriers(
        rgb,original_lines,protect,words,pixels_per_pt=pixels_per_pt)
    barriers=walls | cleaned_lines
    opening_rows=[]
    added_review_openings=[]
    rejected=[]
    for mark in marks:
        bounds=mark.opening_box
        if mark.status!=STATUS_RESOLVED or not bounds:
            rejected.append(dict(label=mark.label,reason=mark.reason,
                                 opening_category=getattr(mark,'opening_category',None)))
            continue
        is_corner=getattr(mark,'opening_category',None)=='corner_stacker'
        threshold=_contact_threshold(walls,bounds,mark.axis,pixels_per_pt,thickness,factor)
        corner_only=False
        if threshold is None and is_corner:
            threshold=_contact_threshold(walls,bounds,mark.axis,pixels_per_pt,thickness,factor,
                                         allow_corner_contact=True,line_mask=original_lines)
            corner_only=threshold is not None
        if threshold is None:
            rejected.append(dict(label=mark.label,reason='missing_two_source_wall_contacts',
                                 opening_category=getattr(mark,'opening_category',None)))
            continue
        x0,y0,x1,y1=threshold
        if not band[y0:y1,x0:x1].all():
            rejected.append(dict(label=mark.label,reason='outside_inside_face_review_scope',
                                 opening_category=getattr(mark,'opening_category',None)))
            continue
        extended=corner_only or bool(getattr(mark,'ordered_extension',False))
        # New AG symbols are retained as aperture candidates, but must not
        # silently change an accepted GPT room partition. Existing reviewed
        # thresholds are replayed first; independent topology approval can
        # subsequently enable the additional candidates.
        if not extended:
            barriers[y0:y1,x0:x1]=True
        destination=added_review_openings if extended else opening_rows
        destination.append(dict(kind=mark.leaf if mark.kind==DOOR else 'coded_frame',
                                 topology_threshold_applied=not extended,
                                 source_extension_candidate=extended,
                                 opening_category=getattr(mark,'opening_category',None),
                                 label=mark.label,
                                 width_mm=getattr(mark,'width_mm',None),
                                 height_mm=getattr(mark,'height_mm',None),
                                 axis=getattr(mark,'axis',None),
                                 bounds_pdf_pts=list(bounds),
                                 closed_leaf_source_evidence=getattr(mark,'closed_leaf_source_evidence',None),
                                 physical_opening_authenticated=False))
    barriers,seam,robes=recover_raster_contacts(rgb,walls,barriers,words,
                                pixels_per_pt=pixels_per_pt,mm_per_pt=factor)
    opening_rows.extend(robes)
    opening_rows.extend(added_review_openings)
    for i,r in enumerate(opening_rows):
        r['opening_id']=f'raster-aperture-{i+1:03}'
    done('source_symbol_thresholds_and_contact_recovery')
    count,groups,stats,_=cv2.connectedComponentsWithStats((~barriers).astype(np.uint8),connectivity=4)
    border=set(np.unique(np.concatenate([groups[0],groups[-1],groups[:,0],groups[:,-1]])))
    # No crop or polygon is used as an artificial closure; components must
    # actually be isolated on the entire stitched source image.
    inside_ids=set(np.unique(groups[scope!=0]))-border-{0}
    outside_ids=set(np.unique(groups[scope==0]))
    inside_ids-=outside_ids
    labels=defaultdict(list)
    lines=defaultdict(list)
    missed=[]
    for w in words: lines[w[5],w[6]].append(w)
    for line in lines.values():
        name=_ordered_room_label(' '.join(str(w[4]) for w in sorted(line,key=lambda w:w[7])))
        if not name: continue
        bounds=(min(w[0] for w in line),min(w[1] for w in line),
                max(w[2] for w in line),max(w[3] for w in line))
        x=round((bounds[0]+bounds[2])/2*sx);y=round((bounds[1]+bounds[3])/2*sy)
        if not (0<=x<scope.shape[1] and 0<=y<scope.shape[0] and scope[y,x]): continue
        receipt=dict(label=name,bbox_pdf_pts=bounds)
        idx=int(groups[y,x])
        if idx in inside_ids: labels[idx].append(receipt)
        else: missed.append(receipt)
    regions=[]; residuals=0; invalid=0; exact_recoveries=0
    min_area=(150/factor)**2*sx*sy
    for i in sorted(inside_ids):
        x,y,w,h,area=map(int,stats[i])
        if area<min_area and not labels[i]:
            residuals+=1
            continue
        crop=(groups[y:y+h,x:x+w]==i).astype(np.uint8)
        contours,hierarchy=cv2.findContours(crop,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_SIMPLE,offset=(x,y))
        roots=[] if hierarchy is None else [j for j,hrow in enumerate(hierarchy[0]) if hrow[3]==-1]
        p=None
        if len(roots)==1:
            def ring(j):
                return (contours[j].reshape(-1,2)/[sx,sy]).tolist()
            root=roots[0]; exterior=ring(root)
            holes=[ring(j) for j,hrow in enumerate(hierarchy[0]) if hrow[3]==root and len(contours[j])>=4]
            if len(exterior)>=4:
                candidate=Polygon(exterior,holes)
                if candidate.is_valid and candidate.area>0:
                    p=candidate
        if p is None:
            p=_exact_component_polygon(crop,x,y,pixels_per_pt)
            if p is None:
                invalid+=1;missed.extend(labels[i]);continue
            exact_recoveries+=1
            exterior=list(p.exterior.coords)[:-1]
            holes=[list(h.coords)[:-1] for h in p.interiors]
        names=[r['label'] for r in labels[i]]
        regions.append(dict(region_id=f'raster-region-{i}',polygon_pdf_pts=exterior,
                            interior_hole_rings_pdf_pts=holes,labels=names,
                            display_name=' / '.join(names) if names else 'Unlabelled region — review',
                            role='named_region' if names else 'unclassified_enclosed_region',
                            physical_room_authenticated=False))
    if sha256(walls.tobytes()).hexdigest()!=inventory_digest:
        raise RuntimeError('raster_wall_inventory_mutated')
    done('bounded_regions_and_shared_spaces')
    return dict(status='CANDIDATE',reason='raster_inside_face_review_not_physical_exterior',
                stage_order=stages,wall_inventory_sha256=inventory_digest,
                wall_candidate_pixel_count=int(walls.sum()),nominal_wall_figure_mm=thickness,
                short_hash_band_count=len(short),seam_pixel_count=int(seam.sum()),
                openings=opening_rows,rejected_openings=rejected,regions=regions,
                added_opening_review_count=len(added_review_openings),
                unbound_labels=missed,narrow_residual_count=residuals,invalid_region_count=invalid,exact_pixel_polygon_recoveries=exact_recoveries,
                physical_exterior_authenticated=False,physical_wall_authenticated=False,
                source_cleanup=cleanup,fixture_removal_complete=False,quantity_authorized=False,commercial_publishable=False)
