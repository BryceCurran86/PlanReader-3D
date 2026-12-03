"""Source-space flank profiles and raster overlay opposition (not wall identity)."""
from __future__ import annotations

import math


def flank_profiles(flanks, geometry, normal):
    """Project each closed flank independently; never average unlike bands."""
    def unit(v):
        return len(v)==2 and all(math.isfinite(x) for x in v) and abs(math.hypot(*v)-1)<=1e-9
    if not all(unit(v) for v in (normal, geometry.normal, geometry.axis)):
        return ()
    dot=lambda a,b: sum(x*y for x,y in zip(a,b))
    if abs(dot(geometry.axis, geometry.normal))>1e-9 or abs(abs(dot(normal,geometry.normal))-1)>1e-9:
        return ()
    sign=1 if dot(normal,geometry.normal)>0 else -1
    center=dot(geometry.origin,normal)
    if set(flanks)!={'left','right'}:
        return ()
    result=[]
    for role in ('left','right'):
        lo,hi,a,b,edge=flanks[role]
        if not all(math.isfinite(v) for v in (lo,hi,a,b,edge)) or hi<=lo or b<=a:
            return ()
        faces=tuple(sorted((round(center+sign*a,9),round(center+sign*b,9))))
        if faces[1]-faces[0]<=1e-6:
            return ()
        result.append((role,lo,hi,faces,edge))
    return tuple(result)


def remote_overlay_without_aligned_paint(line, image_png, *, dpi, host_interval, axis, normal, half_band):
    """A remote original line is not a neutral raster wall-band witness.

    The caller must independently authenticate native chromatic paint, the
    image-backed page and its tile coverage. This test never establishes a
    global DISTINCT relationship; it only opposes a raster frame rival.
    """
    from pb_raster_unchanged_band_segments import _decode_png_bgr_cached
    import numpy as np
    if len(line)!=4 or not all(math.isfinite(v) for v in (*line,*host_interval,*axis,*normal,half_band)) or dpi<=0 or half_band<=0:
        return False
    dot=lambda a,b: sum(x*y for x,y in zip(a,b))
    start,end=line[:2],line[2:]
    lo,hi=sorted((dot(start,axis),dot(end,axis)))
    if not (hi<host_interval[0]-2.5 or lo>host_interval[1]+2.5):
        return False
    if abs(dot(start,normal)-dot(end,normal))>1e-6 or hi-lo<4:
        return False
    horizontal=abs(axis[0])==1 and axis[1]==0
    vertical=abs(axis[1])==1 and axis[0]==0
    if not (horizontal or vertical):
        return False
    image=_decode_png_bgr_cached(image_png)
    if image is None:
        return False
    along=0 if horizontal else 1
    across=1-along
    scale=dpi/72
    l,h=sorted(round(p[along]*scale) for p in (start,end))
    c=round(start[across]*scale)
    radius=math.ceil(half_band*scale)
    scan=image if vertical else image.transpose(1,0,2)
    if not (0<=l<h<scan.shape[0] and 0<=c-radius<=c+radius<scan.shape[1]):
        return False
    pixels=scan[l:h+1,c-radius:c+radius+1]
    hi_rgb,lo_rgb=pixels.max(axis=2),pixels.min(axis=2)
    stations=np.any((hi_rgb<=150)&(hi_rgb-lo_rgb<=22),axis=1)
    # Even a short continuous neutral run that could be a wall primitive
    # vetoes exclusion. Isolated perpendicular crossings are not enough.
    edges=np.flatnonzero(np.diff(stations.astype(np.int8),prepend=0,append=0))
    return all((b-a)*72/dpi<4.0 for a,b in zip(edges[::2],edges[1::2]))
