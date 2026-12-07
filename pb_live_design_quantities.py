"""Geometry-only design estimates; never feed the commercial issuer."""
import math
from shapely.geometry import Polygon, LineString
from shapely.ops import unary_union


def design_quantities(geometry):
    """Union overlapping rooms and wall centre lines, keep unresolved scopes explicit."""
    floors=[]; ceilings=[]; walls=[]; unresolved=0
    for room in geometry.rooms:
        poly=Polygon(room.polygon_m,room.interior_holes_m)
        if not poly.is_valid or poly.is_empty: raise ValueError('Invalid design room')
        floors.append(poly)
        if room.space_class=='internal' and room.ceiling_profile=='flat': ceilings.append(poly)
        else: unresolved+=1
    for wall in geometry.walls:
        line=LineString([wall.start_m,wall.end_m])
        if line.length>0: walls.append(line)
    return {'floor_m2':unary_union(floors).area,'flat_ceiling_m2':unary_union(ceilings).area,'wall_centreline_m':unary_union(walls).length,'unresolved_ceiling_rooms':unresolved,'measurement_authorized':False,'commercial_publishable':False}


def design_cost(quantities,rates):
    rows=[]
    for field in ('floor_m2','flat_ceiling_m2','wall_centreline_m'):
        rate=float(rates.get(field,0)); qty=float(quantities[field])
        if not all(math.isfinite(v) and v>=0 for v in (rate,qty)): raise ValueError('Invalid design quantity or rate')
        rows.append({'scope':field,'quantity':qty,'rate':rate,'subtotal':qty*rate})
    return rows,sum(r['subtotal'] for r in rows)


def render_design_cost(st,geometry,key):
    st.markdown('**Live design quantities and indicative cost**')
    st.caption('Review-only estimates, not verified takeoff. Floor polygons are unioned; wall length is centreline only, not wall surface area. Rates are AUD, entered by you; no automatic trade pricing or GST.')
    q=design_quantities(geometry)
    cols=st.columns(3)
    fields=(('floor_m2','Floor area','m2'),('flat_ceiling_m2','Flat ceiling area','m2'),('wall_centreline_m','Wall centreline','m'))
    rates={}
    for col,(field,label,unit) in zip(cols,fields):
        col.metric(label,f'{q[field]:,.2f} {unit}')
        rates[field]=col.number_input(f'AUD / {unit} - {label}',min_value=0.,step=1.,key=key+'_'+field)
    if q['unresolved_ceiling_rooms']: st.caption(f"Ceiling scope excluded pending classification: {q['unresolved_ceiling_rooms']} rooms.")
    rows,total=design_cost(q,rates)
    st.dataframe(rows,use_container_width=True)
    st.metric('Indicative design subtotal (AUD)',f'${total:,.2f}')
