"""Exposed vertical surfaces of the reconstructed wall solids, by elevation band.

Unioning the actual wall cross sections removes concealed corner, T and crossing
junction faces. Opening voids create reveals only where surrounding solid exists.
Horizontal heads and sills are calculated separately from vertical jambs.
Design preview only; no commercial source authority.
"""
from shapely.geometry import LineString
from shapely.ops import unary_union


def exposed_wall_surfaces(walls, hosted, vertical):
    from pb_live_reconstruction_3d import wall_preview_height, preview_opening_cuts
    records=[]; levels={0.}; count=0; nominal=0.
    for w in walls:
        h=wall_preview_height(w,vertical)
        line=LineString([w.start_m,w.end_m]); length=line.length
        if not h or length<=0 or w.thickness_m<=0: continue
        def strip(lo,hi):
            return LineString([line.interpolate(lo),line.interpolate(hi)]).buffer(w.thickness_m/2,cap_style=2)
        full=strip(0,length); holes=[]; levels.add(h); nominal+=2*length*h
        for op,lo,hi,bottom,top in preview_opening_cuts(w,h,hosted,vertical):
            holes.append((bottom,top,strip(lo,hi))); levels.update((bottom,top));count+=1
        records.append((h,full,holes))
    levels=sorted(levels); gross=net=jamb=horizontal=0.; bands=[]
    for lo,hi in zip(levels,levels[1:]):
        mid=(lo+hi)/2; active=[r for r in records if r[0]>mid]
        original=unary_union([r[1] for r in active]); cut=[]
        for _,full,holes in active:
            void=unary_union([p for b,t,p in holes if b<mid<t]);cut.append(full.difference(void))
        solid=unary_union(cut); dz=hi-lo
        # Split surviving original boundary and newly exposed cut boundaries.
        surviving=solid.boundary.intersection(original.boundary).length
        new=solid.boundary.difference(original.boundary).length
        gross+=original.length*dz; net+=surviving*dz; jamb+=new*dz
        bands.append((lo,hi,original,solid))
    # Only transitions within an otherwise continuous wall are reveals. Do not
    # charge wall tops, slab-contact bottoms or exposed height-step caps.
    for lower,upper in zip(bands,bands[1:]):
        _,_,g0,s0=lower;_,_,g1,s1=upper
        continuous=g0.intersection(g1)
        horizontal+=s0.symmetric_difference(s1).intersection(continuous).area
    return {'gross_wall_face_m2':gross,'opening_deduction_m2':max(0.,gross-net),'vertical_reveal_m2':jamb,'horizontal_reveal_m2':horizontal,'net_wall_face_m2':net+jamb+horizontal,'junction_and_end_adjustment_m2':gross-nominal,'deducted_openings':count}
