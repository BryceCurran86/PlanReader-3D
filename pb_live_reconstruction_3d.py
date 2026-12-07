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


def reconstruction_figure(geometry):
    """Animate real wall coordinates and floor triangles; unknown heights stay unresolved."""
    traces=[]; rising=[]; floors=[]; ceilings=[]; missing=0
    for wall in geometry.walls:
        height=wall.height_m
        if not _positive(height) and wall.height_authority in ('unknown_height',''):
            height=geometry.vertical_evidence.wall_height_m
        mesh=_wall_mesh(wall,height)
        if mesh is None:
            missing+=1
            x,y=wall.start_m;u,v=wall.end_m
            traces.append(go.Scatter3d(x=[x,u],y=[y,v],z=[0,0],mode='lines',line=dict(color='#d69e2e',width=5),name='Unresolved wall height',showlegend=False))
            continue
        x,y,z=mesh
        idx=len(traces);rising.append((idx,z))
        traces.append(go.Mesh3d(x=x,y=y,z=[0]*8,i=[0,0,4,4,0,0,1,1,2,2,3,3],j=[1,2,5,6,1,5,2,6,3,7,0,4],k=[2,3,6,7,5,4,6,5,7,6,4,7],color='#aeb8c3' if wall.role=='internal' else '#718096',name=wall.wall_id,showlegend=False,hovertemplate=wall.role+' wall<extra></extra>'))
    for room in geometry.rooms:
        coords=[p for triangle in room.triangles_m for p in triangle]
        if not coords: continue
        x=[p[0] for p in coords];y=[p[1] for p in coords];n=len(coords)
        tri=dict(i=list(range(0,n,3)),j=list(range(1,n,3)),k=list(range(2,n,3)))
        floors.append(len(traces));traces.append(go.Mesh3d(x=x,y=y,z=[0]*n,**tri,color='#c5b18d',opacity=.9,visible=False,name=room.label or room.room_id,showlegend=False))
        height=geometry.vertical_evidence.ceiling_height_m or geometry.vertical_evidence.nominal_ceiling_height_m
        if room.space_class=='internal' and room.ceiling_profile=='flat' and _positive(height):
            ceilings.append(len(traces));traces.append(go.Mesh3d(x=x,y=y,z=[height]*n,**tri,color='#e5e7eb',opacity=.4,visible=False,name='Flat ceiling candidate',showlegend=False))
    frames=[]
    for step in range(1,9):
        frames.append(go.Frame(name=f'Walls {step}/8',data=[go.Mesh3d(z=[v*step/8 for v in z]) for _,z in rising],traces=[i for i,_ in rising]))
    if floors: frames.append(go.Frame(name='Floors',data=[go.Mesh3d(visible=True) for _ in floors],traces=floors))
    if ceilings: frames.append(go.Frame(name='Ceilings',data=[go.Mesh3d(visible=True) for _ in ceilings],traces=ceilings))
    fig=go.Figure(data=traces,frames=frames)
    fig.update_layout(scene=dict(aspectmode='data',camera=dict(eye=dict(x=1.5,y=-1.7,z=1.4))),margin=dict(l=0,r=0,t=35,b=0),height=620,title=f'Source reconstruction | {missing} unresolved wall heights',updatemenus=[dict(type='buttons',buttons=[dict(label='Build',method='animate',args=[None,dict(frame=dict(duration=350,redraw=True),transition=dict(duration=0),fromcurrent=True)]),dict(label='Pause',method='animate',args=[[None],dict(mode='immediate',frame=dict(duration=0,redraw=False))])])])
    return fig


def render_live_reconstruction(st, *, doc_path, digest, page_index, key):
    with st.expander('3D reconstruction - source geometry preview',expanded=False):
        st.caption('Source-bound visual review only. Unknown heights remain flat; no quantities or prices are authorised.')
        cache_key=key+'_3d'; token=(digest,page_index)
        if st.button('Build 3D from recognised plan',key=key+'_build'):
            from pb_vr_source_plan_scene_builder import extract_source_plan_geometry
            try:
                with st.spinner('Preparing source-bound geometry...'):
                    geometry=extract_source_plan_geometry(doc_path,page_index=page_index)
                if geometry.source_sha256!=digest or geometry.page_index!=page_index:
                    raise ValueError('Source/page changed')
                st.session_state[cache_key]=(token,reconstruction_figure(geometry))
            except (ValueError,OSError,RuntimeError,TypeError) as exc:
                st.session_state.pop(cache_key,None)
                st.warning(f'3D reconstruction unavailable: {exc}')
        cached=st.session_state.get(cache_key)
        if cached and cached[0]==token:
            st.plotly_chart(cached[1],use_container_width=True,key=key+'_scene')
