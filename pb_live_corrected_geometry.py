"""Review-only metric topology adapter. Never mutate the automatic extraction."""
from dataclasses import replace
from shapely.geometry import Polygon, LineString
from shapely.ops import unary_union
from pb_vr_source_plan_scene_builder import SourceRoomPolygon, SourceWallSegment, SourceOpeningCandidate, triangulate_polygon_2d


def apply_corrected_topology(geometry, block, packet):
    if (block.get('status')!='applied' or block.get('measurement_authorized') is not False
        or block.get('commercial_publishable') is not False
        or block.get('source_sha256')!=geometry.source_sha256 or block.get('page_index')!=geometry.page_index
        or block.get('packet_sha256')!=packet.get('packet_sha256') or block.get('review_revision')!=packet.get('review_revision')
        or packet.get('scope',{}).get('source_sha256')!=geometry.source_sha256
        or packet.get('scope',{}).get('pdf_page')!=geometry.page_index+1):
        raise ValueError('Correction scope or authority mismatch')
    ox,oy=geometry.origin_pdf_pts; scale=geometry.m_per_pt
    def metric(points): return tuple(((float(x)-ox)*scale,(float(y)-oy)*scale) for x,y in points)
    marks={m['correction_id']:m for m in block.get('marks',())}
    walls=list(geometry.walls); openings=list(geometry.openings); notes=[]; exclusions=[]
    for row in packet.get('corrections',()):
        mark=marks.get(row['correction_id'],{}); category=row['category']
        points=metric(row.get('native_points_pdf_pts',()))
        if category=='exclusion' and len(points)>=3:
            exclusions.append(Polygon(points));continue
        if mark.get('outcome') not in ('applied','applied_with_open_end') or len(points)!=2: continue
        line=LineString(points)
        if category=='reject_candidate':
            # Only a unique geometric match; never delete multiple consolidated walls.
            hits=[w for w in walls if line.intersection(LineString([w.start_m,w.end_m]).buffer(w.thickness_m/2,cap_style=2)).length>1e-6]
            if len(hits)==1 and not any(line.intersection(LineString([(o.center_m[0]-o.width_m/2,o.center_m[1]),(o.center_m[0]+o.width_m/2,o.center_m[1])] if o.horizontal else [(o.center_m[0],o.center_m[1]-o.width_m/2),(o.center_m[0],o.center_m[1]+o.width_m/2)])).length>1e-6 for o in openings):
                walls.remove(hits[0]);notes.append('Rejected wall: '+hits[0].wall_id)
            else: notes.append('Unresolved reject: '+row['correction_id'])
        elif category in ('external_wall','internal_wall'):
            # User specifies a line, not thickness. Show an unresolved wall line.
            walls.append(SourceWallSegment('review-'+row['correction_id'],'exterior' if category=='external_wall' else 'internal',points[0],points[1],0.,height_authority='unknown_height',thickness_authority='user_line_thickness_unresolved'))
        elif category in ('swing_door','cavity_slider','garage_door','window','opening'):
            a,b=points;mid=((a[0]+b[0])/2,(a[1]+b[1])/2)
            openings.append(SourceOpeningCandidate('review-'+row['correction_id'],'window' if category=='window' else ('passage' if category=='opening' else 'door'),category,mid,line.length,abs(a[0]-b[0])>=abs(a[1]-b[1])))
    excluded=unary_union(exclusions) if exclusions else None
    rooms=[]
    for r in block.get('rooms',()):
        if r.get('exclusion')=='excluded': continue
        poly=Polygon(metric(r['polygon_pdf_pts']))
        if not poly.is_valid or poly.is_empty: raise ValueError('Invalid corrected room polygon')
        matches=[old for old in geometry.rooms if Polygon(old.polygon_m,old.interior_holes_m).intersection(poly).area>poly.area*.5]
        old=matches[0] if len(matches)==1 else None
        if old:
            # Preserve existing structural exclusions / holes.
            for hole in old.interior_holes_m: poly=poly.difference(Polygon(hole))
        if excluded is not None: poly=poly.difference(excluded)
        parts=poly.geoms if poly.geom_type=='MultiPolygon' else [poly]
        for i,part in enumerate(parts):
            if part.is_empty: continue
            if part.geom_type!='Polygon': raise ValueError('Unsupported corrected room geometry')
            pts=tuple(part.exterior.coords)[:-1];holes=tuple(tuple(h.coords)[:-1] for h in part.interiors)
            triangles=triangulate_polygon_2d(pts,holes)
            if not triangles or any(not part.covers(Polygon(t)) for t in triangles) or abs(sum(Polygon(t).area for t in triangles)-part.area)>max(1e-6,part.area*1e-6): raise ValueError('Corrected room triangulation incomplete')
            rooms.append(SourceRoomPolygon('review-'+r['room_id']+'-'+str(i),pts,part.area,part.bounds,triangles,label=old.label if old else '',floor_finish_hint=old.floor_finish_hint if old else '',space_class=old.space_class if old else 'unresolved',ceiling_profile=old.ceiling_profile if old else 'unresolved',interior_holes_m=holes))
    summary=dict(geometry.trace_summary);summary.pop('external_wall_path_points',None);summary['user_assisted_review']=True;summary['correction_notes']=notes
    return replace(geometry,walls=tuple(walls),openings=tuple(openings),rooms=tuple(rooms),trace_summary=summary)
