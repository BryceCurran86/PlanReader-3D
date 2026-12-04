"""Conservative candidate-only exclusion of a wall-mounted diagonal box motif.

A duplicated diagonal plus four separately drawn rectangle sides is not a
wall merely because two adjacent symbols' caps form a narrow parallel pair.
Only suppress exact anonymous motif paths when an independent continuous
paired wall lies behind the mounting side and extends past both symbol ends.
No source geometry is deleted, no gaps are filled, and no physical role or
commercial authority is issued. Opaque fills remain available as occluders.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
import math

_EPS = .001  # native coordinate representation only, not the topology snap


def _line(row):
    if not isinstance(row, Mapping) or row.get('fill') is not None or row.get('layer'):
        return None
    color = row.get('color')
    if not isinstance(color, (tuple, list)) or len(color) != 3 or any(
            type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= .02 for v in color):
        return None
    opacity = row.get('stroke_opacity')
    if type(opacity) not in (int, float) or opacity != 1 or row.get('scissor') is not None:
        return None
    if row.get('dashes') not in (None, '', '[] 0'):
        return None
    items = row.get('items', ())
    if len(items) != 1 or len(items[0]) != 3 or items[0][0] != 'l':
        return None
    try:
        a, b = (tuple(float(v) for v in point) for point in items[0][1:])
    except (TypeError, ValueError, OverflowError):
        return None
    if len(a)!=2 or len(b)!=2 or not all(math.isfinite(v) for v in (*a,*b)) or math.dist(a,b)<=_EPS:
        return None
    return tuple(sorted((a,b)))


def _same(a,b):
    return all(math.dist(x,y)<=_EPS for x,y in zip(a,b))


def _axis(line):
    (ax,ay),(bx,by)=line
    if abs(ay-by)<=_EPS:
        return True,(ay+by)/2,min(ax,bx),max(ax,bx)
    if abs(ax-bx)<=_EPS:
        return False,(ax+bx)/2,min(ay,by),max(ay,by)
    return None


def wall_mounted_diagonal_box_paths(drawings: Sequence[Mapping]) -> tuple[tuple[int, ...], ...]:
    """Return unique six-path motifs with independent full-span wall backing.

    Only the symbol's original stroke indices are returned. The two backing
    strokes, unrelated overlaps and fill operations are always retained.
    """
    lines = {i: line for i,row in enumerate(drawings) if (line:=_line(row)) is not None}
    buckets=defaultdict(list)
    for i,line in lines.items():
        data=_axis(line)
        if data is not None:
            h,pos,lo,hi=data
            buckets[h,math.floor(pos)].append((i,pos,lo,hi))
    def spanning(h,pos,lo,hi,*,margin,omit):
        return [(i,p) for k in range(math.floor(pos-_EPS),math.floor(pos+_EPS)+1)
                for i,p,a,b in buckets.get((h,k),())
                if i not in omit and abs(p-pos)<=_EPS and a<lo-margin and b>hi+margin]
    motifs=[]
    for first,diag in lines.items():
        if _axis(diag) is not None or any(i not in lines for i in range(first,first+6)):
            continue
        ids=tuple(range(first,first+6)); group=[lines[i] for i in ids]
        a,b=diag
        x0,x1=sorted((a[0],b[0]));y0,y1=sorted((a[1],b[1]))
        w,h=x1-x0,y1-y0
        if min(w,h)<8 or max(w,h)<2*min(w,h):
            continue
        corners=((x0,y0),(x1,y0),(x1,y1),(x0,y1))
        edges=[tuple(sorted((corners[k],corners[(k+1)%4]))) for k in range(4)]
        # Exactly two copies of one diagonal and one of each complete edge.
        if sum(_same(l,diag) for l in group)!=2 or any(sum(_same(l,e) for l in group)!=1 for e in edges):
            continue
        horizontal=w>h;lo,hi=(x0,x1) if horizontal else (y0,y1)
        lower,upper=(y0,y1) if horizontal else (x0,x1)
        # Independent strokes span past BOTH ends, not just a nearby face.
        # Restrict the opposite wall face to the existing 1.2–8 pt pair band.
        mounted=[]
        for pos,sign in ((lower,-1),(upper,1)):
            if not spanning(horizontal,pos,lo,hi,margin=8.,omit=ids):
                continue
            p0,p1=sorted((pos+sign*1.2,pos+sign*8.0))
            backs=[p for k in range(math.floor(p0),math.floor(p1)+1)
                   for i,p,a,b in buckets.get((horizontal,k),())
                   if i not in ids and p0-_EPS<=p<=p1+_EPS and a<lo-8 and b>hi+8]
            if backs:
                mounted.append(pos)
        if len(mounted)==1:
            motifs.append(ids)
    counts=defaultdict(int)
    for ids in motifs:
        for i in ids:
            counts[i]+=1
    return tuple(ids for ids in motifs if all(counts[i]==1 for i in ids))


def without_wall_mounted_diagonal_boxes(drawings):
    """Mask only positive candidate motif strokes; preserve all path indices."""
    ids={i for motif in wall_mounted_diagonal_box_paths(drawings) for i in motif}
    if not ids:
        return drawings
    blank={'layer':'','fill':None,'color':None,'items':()}
    return tuple(blank if i in ids else row for i,row in enumerate(drawings))
