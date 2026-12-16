"""Hash-aligned short raster ink review; no wall or measurement authority."""
from math import isfinite


def review_short_hash_bands(rgb, *, pixels_per_pt, stage, segments, outer_polygon):
    import numpy as np
    from shapely.geometry import Polygon, box
    from pb_dimension_referenced_room_stage import FACE_TOLERANCE_PT
    out = dict(status='ABSTAINED', candidates=[], physical_wall_authenticated=False,
               takeoff_eligible=False, tracer_geometry_changed=False)
    scale = stage.get('scale', {})
    factor = scale.get('mm_per_pt')
    if (scale.get('status') != 'CONSENSUS' or not isinstance(factor, (int, float))
            or not isfinite(factor) or factor <= 0 or len(outer_polygon) < 4):
        return out
    if not isinstance(rgb, np.ndarray) or rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[2] != 3:
        return out
    sx, sy = pixels_per_pt
    if not all(isfinite(s) and s > 0 for s in (sx,sy)):
        return out
    outer = Polygon(outer_polygon)
    if not outer.is_valid or outer.is_empty:
        return out
    scope = outer.buffer(3)
    # Original neutral image ink only; not composited vector dimension overlays.
    maximum, minimum = rgb.max(axis=2), rgb.min(axis=2)
    ink = (maximum <= 125) & (maximum - minimum <= 20)
    refs = stage.get('reference_lines', ())
    bands = {}
    for f in stage.get('figures', ()):
        if not 60 <= f['value_mm'] <= 120:
            continue
        a,b = f['endpoints']
        n = 0 if abs(a[1]-b[1]) <= .01 else 1 if abs(a[0]-b[0]) <= .01 else None
        if n is None: continue
        lo,hi = sorted((a[n],b[n]))
        if hi-lo <= 0 or abs((hi-lo)*factor-f['value_mm']) > 10: continue
        pair = []
        for c in (lo,hi):
            matches = [r['line_id'] for r in refs if abs(r['direction'][n]) < .01
                       and abs(r['point'][n]-c) <= .15 and f['observation_id'] in r['observation_ids']]
            if len(matches)!=1: break
            pair.extend(matches)
        if len(pair)!=2 or pair[0]==pair[1]: continue
        key=(n,round(lo,3),round(hi,3))
        bands.setdefault(key, dict(ref_ids=pair, observations=set(), thickness_mm=f['value_mm']))['observations'].add(f['observation_id'])
    for (n,l,h), meta in sorted(bands.items()):
        ns,ss=(sx,sy) if n==0 else (sy,sx)
        low, high = round(l*ns)+1, round(h*ns)-1
        if high<=low or low<0 or high>ink.shape[1-n]: continue
        arr=ink[:,low:high] if n==0 else ink[low:high,:].T
        hits=arr.mean(axis=1)>=.85
        changes=np.flatnonzero(np.diff(np.r_[False,hits,False]))
        for start,stop in zip(changes[::2],changes[1::2]):
            lo,hi=float(start)/ss,float(stop)/ss
            # Exclude tiny corners and perpendicular cross-sections; junction
            # caps can still qualify and must not become independent walls.
            if not 2*(h-l) <= hi-lo or not 100 <= (hi-lo)*factor < 600: continue
            bounds=(l,lo,h,hi) if n==0 else (lo,l,hi,h)
            if not scope.covers(box(*bounds)): continue
            intervals=[]
            for s in segments:
                if abs(s[n]-s[n+2])>.01 or not l-FACE_TOLERANCE_PT<=s[n]<=h+FACE_TOLERANCE_PT: continue
                a,b=sorted((s[1-n],s[3-n])); a,b=max(lo,a),min(hi,b)
                if b>a: intervals.append((a,b))
            covered=0.; end=lo
            for a,b in sorted(intervals):
                covered+=max(0.,b-max(a,end));end=max(end,b)
            if covered/(hi-lo)>.35: continue
            out['candidates'].append(dict(bounds_pdf_pts=list(bounds),
                direction='vertical' if n==0 else 'horizontal',
                dimension_observation_ids=sorted(meta['observations']),reference_line_ids=meta['ref_ids'],
                nominal_thickness_mm=meta['thickness_mm'],source_run_length_mm=round((hi-lo)*factor,1),
                long_line_coverage_fraction=round(covered/(hi-lo),4),
                role='short_native_ink_band_or_junction_candidate'))
    out['status']='CANDIDATE' if out['candidates'] else 'ABSTAINED'
    out['newly_supported_reference_line_ids']=sorted({k for r in out['candidates'] for k in r['reference_line_ids']}
        & {r['line_id'] for r in refs if r['status']!='FACE_BOUND'})
    return out
