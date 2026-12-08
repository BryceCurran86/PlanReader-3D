"""Source-bound reconstruction animation. No measurement or pricing authority."""
import math
import plotly.graph_objects as go


def _positive(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and value>0


def _wall_mesh(wall,height):
    x,y=wall.start_m; u,v=wall.end_m
    length=math.hypot(u-x,v-y)
    if not _positive(length) or not _positive(wall.thickness_m) or not _positive(height):
        return None
    a=-(v-y)*wall.thickness_m/(2*length); b=(u-x)*wall.thickness_m/(2*length)
    pts=[(x+a,y+b),(u+a,v+b),(u-a,v-b),(x-a,y-b)]
    return ([p[0] for p in pts]*2,[p[1] for p in pts]*2,[0]*4+[height]*4)


def _wall_piece(wall, lo, hi, bottom, top):
    from types import SimpleNamespace
    x,y=wall.start_m; u,v=wall.end_m
    length=math.hypot(u-x,v-y)
    if hi<=lo or top<=bottom or length<=0:
        return None
    piece=SimpleNamespace(start_m=(x+(u-x)*lo/length,y+(v-y)*lo/length),end_m=(x+(u-x)*hi/length,y+(v-y)*hi/length),thickness_m=wall.thickness_m)
    mesh=_wall_mesh(piece,top-bottom)
    if mesh is None: return None
    return mesh[0],mesh[1],[z+bottom for z in mesh[2]]


def _roof_triangles(geometry, axis):
    # Explicit design assumption: gable axis. Never invent a rectangular envelope.
    from shapely.geometry import Polygon, LineString
    from shapely.ops import split, triangulate
    pts=getattr(geometry,'trace_summary',{}).get('external_wall_path_points')
    if not pts or len(pts)<3: return None
    ox,oy=geometry.origin_pdf_pts; scale=geometry.m_per_pt
    poly=Polygon([((x-ox)*scale,(y-oy)*scale) for x,y in pts])
    if not poly.is_valid or poly.is_empty or poly.area<=0: return None
    x0,y0,x1,y1=poly.bounds
    k=0 if axis=='X' else 1
    low,high=(x0,x1) if k==0 else (y0,y1)
    mid=(low+high)/2
    ridge=LineString([(mid,y0-1),(mid,y1+1)]) if k==0 else LineString([(x0-1,mid),(x1+1,mid)])
    pieces=split(poly,ridge).geoms
    triangles=[tuple(t.exterior.coords)[:3] for part in pieces for t in triangulate(part) if part.covers(t)]
    if not triangles or abs(sum(Polygon(t).area for t in triangles)-poly.area)>max(1e-6,poly.area*1e-6): return None
    return triangles,k,low,high


def wall_preview_height(wall, vertical):
    height=wall.height_m
    if not _positive(height) and wall.height_authority in ('unknown_height',''):
        height=vertical.wall_height_m
    return height if _positive(height) else None


def preview_opening_cuts(wall,height,hosted,vertical):
    cursor=0.; length=math.dist(wall.start_m,wall.end_m)
    for op in sorted(hosted.get(wall.wall_id,()),key=lambda o:o['offsetM']):
        lo=op['offsetM']; hi=lo+op['widthM']; bottom=op['sillHeightM']; top=bottom+op['heightM']
        head=getattr(vertical,'door_head_height_m',None)
        if op['openingKind']=='door' and _positive(head): top=head
        if cursor<=lo<hi<=length and 0<=bottom<top<=height:
            yield op,lo,hi,bottom,top
            cursor=hi


def raked_room_mesh(room,geometry,roof_data,pitch):
    from shapely.geometry import Polygon, LineString
    from shapely.ops import split, triangulate
    if not roof_data: return ()
    base=geometry.vertical_evidence.ceiling_height_m or geometry.vertical_evidence.nominal_ceiling_height_m
    eave=geometry.vertical_evidence.wall_height_m
    if not _positive(base) or not _positive(eave) or base>eave: return ()
    _,k,low,high=roof_data
    poly=Polygon(room.polygon_m,room.interior_holes_m)
    if not poly.is_valid or poly.is_empty: return ()
    x0,y0,x1,y1=poly.bounds; mid=(low+high)/2
    if poly.bounds[k]<low-1e-6 or poly.bounds[k+2]>high+1e-6: return ()
    ridge=LineString([(mid,y0-1),(mid,y1+1)]) if k==0 else LineString([(x0-1,mid),(x1+1,mid)])
    triangles=[t for part in split(poly,ridge).geoms for t in triangulate(part) if part.covers(t)]
    if abs(sum(t.area for t in triangles)-poly.area)>max(1e-6,poly.area*1e-6): return ()
    slope=math.tan(math.radians(pitch))
    return tuple(tuple((x,y,base+min((x,y)[k]-low,high-(x,y)[k])*slope) for x,y in list(t.exterior.coords)[:3]) for t in triangles)


def reconstruction_figure(geometry, *, roof_axis=None):
    """Animate real wall coordinates and floor triangles; unknown heights stay unresolved."""
    traces=[]; rising=[]; floors=[]; ceilings=[]; installed=[]; roofs=[]; missing=0
    from pb_vr_source_plan_scene_builder import _project_openings_onto_walls
    openings=getattr(geometry,'openings',())
    pitch=geometry.vertical_evidence.__dict__.get('roof_pitch_deg')
    roof_data=_roof_triangles(geometry,roof_axis) if roof_axis in ('X','Y') and _positive(pitch) and pitch<75 else None
    def add_mesh(mesh,color,name,*,visible=True,opacity=1):
        x,y,z=mesh; idx=len(traces)
        traces.append(go.Mesh3d(x=x,y=y,z=z,i=[0,0,4,4,0,0,1,1,2,2,3,3],j=[1,2,5,6,1,5,2,6,3,7,0,4],k=[2,3,6,7,5,4,6,5,7,6,4,7],color=color,name=name,visible=visible,opacity=opacity,showlegend=False))
        return idx
    # Match each opening once across all walls using the existing VR host selector.
    eligible=[w for w in geometry.walls if hasattr(w,'length_m')]
    hosted=_project_openings_onto_walls(eligible,openings,wall_height_m=geometry.vertical_evidence.wall_height_m or 2.6) if openings and eligible else {}
    for wall in geometry.walls:
        height=wall_preview_height(wall,geometry.vertical_evidence)
        mesh=_wall_mesh(wall,height)
        if mesh is None:
            missing+=1
            x,y=wall.start_m;u,v=wall.end_m
            traces.append(go.Scatter3d(x=[x,u],y=[y,v],z=[0,0],mode='lines',line=dict(color='#d69e2e',width=5),name='Unresolved wall height',showlegend=False))
            continue
        length=math.hypot(wall.end_m[0]-wall.start_m[0],wall.end_m[1]-wall.start_m[1]); cursor=0
        pieces=[]
        for op,lo,hi,bottom,top in preview_opening_cuts(wall,height,hosted,geometry.vertical_evidence):
            pieces.extend([(cursor,lo,0,height),(lo,hi,0,bottom),(lo,hi,top,height)])
            cursor=hi
            if op['openingKind']!='passage':
                panel=_wall_piece(wall,lo,hi,bottom,top)
                if panel:
                    installed.append(add_mesh(panel,'#68b8ed' if op['openingKind']=='window' else '#d7ab50',op['openingKind']+' - preview dimensions',visible=False,opacity=.48 if op['openingKind']=='window' else .9))
        pieces.append((cursor,length,0,height))
        for lo,hi,bottom,top in pieces:
            part=_wall_piece(wall,lo,hi,bottom,top)
            if part is None: continue
            x,y,z=part
            idx=add_mesh((x,y,[0]*8),'#aeb8c3' if wall.role=='internal' else '#718096',wall.wall_id)
            rising.append((idx,z))
    for room in geometry.rooms:
        coords=[p for triangle in room.triangles_m for p in triangle]
        if not coords: continue
        x=[p[0] for p in coords];y=[p[1] for p in coords];n=len(coords)
        tri=dict(i=list(range(0,n,3)),j=list(range(1,n,3)),k=list(range(2,n,3)))
        floors.append(len(traces));traces.append(go.Mesh3d(x=x,y=y,z=[0]*n,**tri,color='#c5b18d',opacity=.9,visible=False,name=room.label or room.room_id,showlegend=False))
        height=geometry.vertical_evidence.ceiling_height_m or geometry.vertical_evidence.nominal_ceiling_height_m
        if room.space_class=='internal' and room.ceiling_profile=='flat' and _positive(height):
            ceilings.append(len(traces));traces.append(go.Mesh3d(x=x,y=y,z=[height]*n,**tri,color='#e5e7eb',opacity=.4,visible=False,name='Flat ceiling candidate',showlegend=False))
        elif room.space_class=='internal' and room.ceiling_profile=='raked' and roof_data and _positive(height):
            rake=raked_room_mesh(room,geometry,roof_data,pitch)
            points=[p for t in rake for p in t]; n=len(points)
            if points:
                ceilings.append(len(traces));traces.append(go.Mesh3d(x=[p[0] for p in points],y=[p[1] for p in points],z=[p[2] for p in points],i=list(range(0,n,3)),j=list(range(1,n,3)),k=list(range(2,n,3)),color='#e5e7eb',opacity=.4,visible=False,name='Raked ceiling - assumed gable direction',showlegend=False))
    if roof_data and _positive(geometry.vertical_evidence.wall_height_m):
        triangles,k,low,high=roof_data
        coords=[p for t in triangles for p in t];n=len(coords)
        base=geometry.vertical_evidence.wall_height_m
        zz=[base+min(p[k]-low,high-p[k])*math.tan(math.radians(pitch)) for p in coords]
        roofs.append(len(traces));traces.append(go.Mesh3d(x=[p[0] for p in coords],y=[p[1] for p in coords],z=zz,i=list(range(0,n,3)),j=list(range(1,n,3)),k=list(range(2,n,3)),color='#64748b',opacity=.85,visible=False,name='Gable roof - assumed orientation',showlegend=False))
    frames=[]
    for step in range(1,9):
        frames.append(go.Frame(name=f'Walls {step}/8',data=[go.Mesh3d(z=[v*step/8 for v in z]) for _,z in rising],traces=[i for i,_ in rising]))
    if floors: frames.append(go.Frame(name='Floors',data=[go.Mesh3d(visible=True) for _ in floors],traces=floors))
    if installed: frames.append(go.Frame(name='Doors and windows',data=[go.Mesh3d(visible=True) for _ in installed],traces=installed))
    if ceilings: frames.append(go.Frame(name='Ceilings',data=[go.Mesh3d(visible=True) for _ in ceilings],traces=ceilings))
    if roofs: frames.append(go.Frame(name='Roof',data=[go.Mesh3d(visible=True) for _ in roofs],traces=roofs))
    fig=go.Figure(data=traces,frames=frames)
    fig.update_layout(scene=dict(aspectmode='data',camera=dict(eye=dict(x=1.5,y=-1.7,z=1.4))),margin=dict(l=0,r=0,t=35,b=0),height=620,title=f'Source reconstruction | {missing} unresolved wall heights',updatemenus=[dict(type='buttons',buttons=[dict(label='Build',method='animate',args=[None,dict(frame=dict(duration=350,redraw=True),transition=dict(duration=0),fromcurrent=True)]),dict(label='Pause',method='animate',args=[[None],dict(mode='immediate',frame=dict(duration=0,redraw=False))])])])
    return fig


def render_live_reconstruction(st, *, doc_path, digest, page_index, key, correction=None):
    with st.expander('3D reconstruction - source geometry preview',expanded=False):
        st.caption('Source-bound visual review only. Unknown heights remain flat; no quantities or prices are authorised.')
        axis=st.selectbox('Roof / raked ceiling design preview (not source-verified)', ['Off','X','Y'],key=key+'_roof_axis')
        st.caption('Opening heights without source figures use existing VR preview defaults. Roof form and rake direction are design assumptions; no roof without closed footprint and documented pitch.')
        cache_key=key+'_3d'; token=(digest,page_index,axis,correction[1].get("packet_sha256") if correction else None)
        geometry_key=key+'_source_geometry'
        geometry_token=(digest,page_index)
        saved=st.session_state.get(geometry_key)
        if saved and saved[0]!=geometry_token:
            st.session_state.pop(geometry_key,None)
            saved=None
        build=st.button('Build 3D from recognised plan',key=key+'_build')
        existing=st.session_state.get(cache_key)
        # Roof choices and correction packets are presentation/design changes,
        # not new source recognition requests.
        if build or (saved and (not existing or existing[0]!=token)):

            from pb_vr_source_plan_scene_builder import extract_source_plan_geometry
            try:
                with st.spinner('Preparing source-bound geometry...'):
                    geometry=saved[1] if saved else extract_source_plan_geometry(doc_path,page_index=page_index)
                if geometry.source_sha256!=digest or geometry.page_index!=page_index:
                    raise ValueError('Source/page changed')
                st.session_state[geometry_key]=(geometry_token,geometry)
                if correction:
                    from pb_live_corrected_geometry import apply_corrected_topology
                    geometry=apply_corrected_topology(geometry,*correction)
                    for note in geometry.trace_summary.get('correction_notes',()): st.caption(note)
                st.session_state[cache_key]=(token,reconstruction_figure(geometry,roof_axis=axis),geometry)
            except (ValueError,OSError,RuntimeError,TypeError) as exc:
                st.session_state.pop(cache_key,None)
                st.warning(f'3D reconstruction unavailable: {exc}')
        cached=st.session_state.get(cache_key)
        if cached and cached[0]==token:
            st.plotly_chart(cached[1],use_container_width=True,key=key+'_scene')
            if len(cached)==3:
                from pb_live_design_quantities import render_design_cost
                render_design_cost(st,cached[2],key+'_design_cost',roof_axis=axis)
