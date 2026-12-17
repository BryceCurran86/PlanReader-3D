"""Candidate-only raster junction and labelled robe-slider topology repairs.

Do not mutate the wall inventory. The source-backed seam pixels and the
sliding frame thresholds are returned separately for room formation.
"""
from collections import defaultdict
import re
import numpy as np
import cv2
from pb_drawn_opening_symbol_shadow import _runs


def recover_raster_contacts(rgb, walls, barriers, words, *, pixels_per_pt, mm_per_pt):
    if rgb.shape[:2] != walls.shape or walls.shape != barriers.shape or not (mm_per_pt > 0 and min(pixels_per_pt) > 0):
        raise ValueError('invalid raster contact input')
    hi, lo = rgb.max(2), rgb.min(2)
    # Include antialiased dark and orange wall-paint transitions. Only holes
    # bounded by existing wall pixels qualify; no expansion of wall geometry.
    ink = (hi <= 100) | ((rgb[:,:,0] > 175) & (rgb[:,:,1] > 65) & (rgb[:,:,1] < 190) & (rgb[:,:,2] < 135) & (rgb[:,:,0].astype(int)-rgb[:,:,1] > 40))
    seam = np.zeros_like(walls, dtype=bool)
    for axis, k in enumerate(pixels_per_pt):
        size = max(1, int(round(k*.96))) | 1
        kernel = np.ones((1,size) if axis == 0 else (size,1), np.uint8)
        seam |= cv2.morphologyEx(walls.astype(np.uint8),cv2.MORPH_CLOSE,kernel).astype(bool) & ~barriers & ink
    dark = (hi <= 165) & (hi-lo <= 30)
    result = barriers.copy() | seam
    groups = defaultdict(list)
    for w in words: groups[w[5],w[6]].append(w)
    labels = []
    for ws in groups.values():
        text = ' '.join(w[4] for w in sorted(ws,key=lambda w:w[7])).lower()
        bounds = (min(w[0] for w in ws),min(w[1] for w in ws),max(w[2] for w in ws),max(w[3] for w in ws))
        labels.append((text,bounds))
    receipts = []
    for text,b in labels:
        if not re.fullmatch(r'\d+\s+sld\s+drs',text): continue
        # The printed orientation determines the rail direction.
        vertical = b[3]-b[1] > b[2]-b[0]
        cross, along = ((b[0]+b[2])/2,(b[1]+b[3])/2) if vertical else ((b[1]+b[3])/2,(b[0]+b[2])/2)
        ns, ss = pixels_per_pt if vertical else pixels_per_pt[::-1]
        host, source = (walls,dark) if vertical else (walls.T,dark.T)
        candidates = defaultdict(list)
        for col in range(max(0,round((cross-450/mm_per_pt)*ns)), min(host.shape[1],round((cross+450/mm_per_pt)*ns))):
            r0=max(0,round((along-2400/mm_per_pt)*ss)); r1=min(host.shape[0],round((along+2400/mm_per_pt)*ss))
            for (a0,a),(z,z1) in zip(_runs(host[r0:r1,col]),_runs(host[r0:r1,col])[1:]):
                if min(a-a0,z1-z)<2: continue
                a+=r0; z+=r0
                if not 800 <= (z-a)/ss*mm_per_pt <= 2500 or not a <= along*ss <= z: continue
                coverage=float(source[a:z,col].mean())
                if coverage < .97: continue
                # At most two consecutive raster pixels absent on the drawn rail.
                if any(e-s>2 for s,e in _runs(~source[a:z,col])): continue
                candidates[a,z].append((col,coverage))
        valid=[]
        for (a,z), rails in candidates.items():
            if len(rails)<2 or (max(c for c,_ in rails)-min(c for c,_ in rails))/ns < .45: continue
            # Adjacent wardrobe text must belong to the same frame span.
            robes=[]
            for label,bb in labels:
                if label not in ('robe','robes','wardrobe','bir'): continue
                rc,ra=((bb[0]+bb[2])/2,(bb[1]+bb[3])/2) if vertical else ((bb[1]+bb[3])/2,(bb[0]+bb[2])/2)
                if a/ss<=ra<=z/ss and min(abs(rc-c/ns) for c,_ in rails)<=600/mm_per_pt: robes.append(bb)
            if len(robes)==1: valid.append((a,z,rails,robes[0]))
        if len(valid)!=1: continue
        a,z,rails,robe=valid[0]; col,coverage=max(rails,key=lambda r:r[1]); target=result if vertical else result.T
        target[a:z,col]=True
        coords=[col/ns,a/ss,col/ns,z/ss] if vertical else [a/ss,col/ns,z/ss,col/ns]
        c_lo, c_hi = min(c for c, _ in rails) / ns, max(c for c, _ in rails) / ns
        bounds_pts = [round(c_lo, 2), round(a / ss, 2), round(c_hi, 2), round(z / ss, 2)] if vertical else [round(a / ss, 2), round(c_lo, 2), round(z / ss, 2), round(c_hi, 2)]
        receipts.append(dict(kind='robe_slider_threshold',label=text.upper(),bounds_pdf_pts=bounds_pts,line_pdf_pts=coords,source_rail_coverage=coverage,rail_count=len(rails),label_bounds=b,robe_bounds=robe,physical_opening_authenticated=False))
    return result, seam, receipts
