"""Geometry-only design estimates; never feed the commercial issuer."""
import math
from shapely.geometry import Polygon, LineString
from shapely.ops import unary_union


def design_quantities(geometry, *, roof_axis=None):
    """Union overlapping rooms and wall centre lines, keep unresolved scopes explicit."""
    from pb_live_reconstruction_3d import _positive, _roof_triangles, raked_room_mesh, wall_preview_height, preview_opening_cuts
    from pb_vr_source_plan_scene_builder import _project_openings_onto_walls
    floors=[]; ceilings=[]; walls=[]; unresolved=0; raked=[]
    vertical=getattr(geometry,'vertical_evidence',None)
    pitch=getattr(vertical,'roof_pitch_deg',None)
    roof=_roof_triangles(geometry,roof_axis) if roof_axis in ('X','Y') and _positive(pitch) and pitch<75 else None
    for room in geometry.rooms:
        poly=Polygon(room.polygon_m,room.interior_holes_m)
        if not poly.is_valid or poly.is_empty: raise ValueError('Invalid design room')
        floors.append(poly)
        if room.space_class=='internal' and room.ceiling_profile=='flat': ceilings.append(poly)
        elif room.space_class=='internal' and room.ceiling_profile=='raked' and roof and raked_room_mesh(room,geometry,roof,pitch): raked.append(poly)
        else: unresolved+=1
    for wall in geometry.walls:
        line=LineString([wall.start_m,wall.end_m])
        if line.length>0: walls.append(line)
    from pb_live_wall_surfaces import exposed_wall_surfaces
    eligible=[w for w in geometry.walls if vertical and hasattr(w,'wall_id') and _positive(w.thickness_m) and wall_preview_height(w,vertical)]
    hosted=_project_openings_onto_walls(eligible,getattr(geometry,'openings',()),wall_height_m=vertical.wall_height_m or 2.6) if eligible else {}
    surfaces=exposed_wall_surfaces(eligible,hosted,vertical)
    unresolved_walls=len(geometry.walls)-len(eligible)
    flat=unary_union(ceilings); rake=unary_union(raked).difference(flat)
    return {'floor_m2':unary_union(floors).area,'flat_ceiling_m2':flat.area,'raked_ceiling_m2':rake.area/math.cos(math.radians(pitch)) if roof else 0.,'wall_centreline_m':unary_union(walls).length,**surfaces,'unresolved_wall_count':unresolved_walls,'unresolved_ceiling_rooms':unresolved,'measurement_authorized':False,'commercial_publishable':False}



def design_cost(quantities,rates):
    rows=[]
    for field in ('floor_m2','flat_ceiling_m2','wall_centreline_m','net_wall_face_m2','raked_ceiling_m2'):
        rate=float(rates.get(field,0)); qty=float(quantities.get(field,0))
        if not all(math.isfinite(v) and v>=0 for v in (rate,qty)): raise ValueError('Invalid design quantity or rate')
        rows.append({'scope':field,'quantity':qty,'rate':rate,'subtotal':qty*rate})
    return rows,sum(r['subtotal'] for r in rows)


def render_design_cost(st,geometry,key,*,roof_axis=None):
    st.markdown('**Live design quantities and indicative cost**')
    st.caption('Review-only estimates, not verified takeoff. Exposed unioned wall surfaces, including free ends, junction corrections, jambs, heads and sills of hosted preview openings. Opening reveals represent bare wall substrate, not frame-covered finish. Wall length and surface rates are separate scopes; avoid charging twice. Raked ceilings follow the selected design gable. Rates are AUD, entered by you; no automatic trade pricing or GST.')
    q=design_quantities(geometry,roof_axis=roof_axis)
    cols=st.columns(3)
    fields=(('floor_m2','Floor area','m2'),('flat_ceiling_m2','Flat ceiling area','m2'),('wall_centreline_m','Wall centreline','m'),('net_wall_face_m2','Net wall faces','m2'),('raked_ceiling_m2','Raked ceiling','m2'))
    rates={}
    for i,(field,label,unit) in enumerate(fields):
        col=cols[i%3]
        col.metric(label,f'{q[field]:,.2f} {unit}')
        rates[field]=col.number_input(f'AUD / {unit} - {label}',min_value=0.,step=1.,key=key+'_'+field)
    if q['unresolved_ceiling_rooms']: st.caption(f"Ceiling scope excluded pending classification: {q['unresolved_ceiling_rooms']} rooms.")
    st.caption(f"Gross wall faces {q['gross_wall_face_m2']:.2f} m2; opening deductions {q['opening_deduction_m2']:.2f} m2 ({q['deducted_openings']} openings); excluded wall segments {q['unresolved_wall_count']}.")
    st.caption(f"Vertical reveals {q['vertical_reveal_m2']:.2f} m2; heads/sills {q['horizontal_reveal_m2']:.2f} m2; junction and free-end adjustment {q['junction_and_end_adjustment_m2']:+.2f} m2.")
    rows,total=design_cost(q,rates)
    st.dataframe(rows,use_container_width=True)
    st.metric('Indicative design subtotal (AUD)',f'${total:,.2f}')
