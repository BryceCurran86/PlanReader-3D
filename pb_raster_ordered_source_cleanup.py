"""Conservative role mask for already-registered flattened residential plans.

Word boxes are evidence, not erasers. Only separately connected small glyph
islands in a printed multi-character word can leave the thin-line barrier.
The source frame, wall candidates, hashes and opening reader stay unchanged.
"""
from __future__ import annotations
import math


def remove_isolated_printed_glyph_barriers(rgb, lines, protected_geometry, words, *, pixels_per_pt):
    import cv2
    import numpy as np

    if lines.shape != protected_geometry.shape or rgb.shape[:2] != lines.shape:
        raise ValueError('raster_cleanup_frame_shape_mismatch')
    sx,sy=pixels_per_pt
    if not all(math.isfinite(v) and v>0 for v in (sx,sy)):
        raise ValueError('raster_cleanup_scale_invalid')
    # Use the entire connected ink component, including neutral antialiasing
    # and colored ink, to reject any glyph touching structural geometry.
    hi,lo=rgb.max(2),rgb.min(2)
    ink=((hi<=180)|(hi-lo>=40)).astype(np.uint8)
    count,ids,stats,_=cv2.connectedComponentsWithStats(ink,connectivity=8)
    protected=cv2.dilate(protected_geometry.astype(np.uint8),np.ones((3,3),np.uint8)).astype(bool)
    blocked=set(np.unique(ids[protected]))
    # Background is never a candidate. Select components only inside a
    # native text box and never infer a word from shape alone.
    chosen=set()
    matched=0
    for word in words:
        if len(word)<5 or not isinstance(word[4],str):
            continue
        chars=sum(c.isalnum() for c in word[4])
        if chars<3:
            continue
        try:
            bounds=[float(v) for v in word[:4]]
        except (ValueError,TypeError):
            continue
        if not all(math.isfinite(v) for v in bounds):
            continue
        x0,y0,x1,y1=bounds
        # Restrict to horizontal text, not rotation-dependent guesswork.
        if x1<=x0 or y1<=y0 or (x1-x0)<(y1-y0):
            continue
        h=(y1-y0)*sy
        a=max(0,math.floor(x0*sx));b=max(0,math.floor(y0*sy))
        c=min(ink.shape[1],math.ceil(x1*sx));d=min(ink.shape[0],math.ceil(y1*sy))
        if a>=c or b>=d:
            continue
        inside=[]
        for i in np.unique(ids[b:d,a:c]):
            i=int(i)
            if i==0 or i in blocked:
                continue
            x,y,w,hh,area=stats[i]
            if not (a<=x and b<=y and x+w<=c and y+hh<=d):
                continue
            # Glyph islands have vertical extent, not a lone horizontal dash
            # or dimension tick; prohibit wide bars and tiny noise.
            if not (.25*h<=hh<=h and .10*h<=w<=.95*h and area>=4
                    and area<=.72*w*hh):
                continue
            inside.append(i)
        # Multiple independently detached character-shaped components, spread
        # across the word, corroborate the printed text box. An isolated mark
        # or an underline alone is never enough.
        if len(inside)<max(3,math.ceil(chars*.6)):
            continue
        span=max(stats[i,0]+stats[i,2] for i in inside)-min(stats[i,0] for i in inside)
        if span<.6*(c-a):
            continue
        chosen.update(inside)
        matched+=1
    remove=np.zeros(count,dtype=bool)
    if chosen:
        remove[list(chosen)]=True
    glyph_pixels=remove[ids]
    excluded=lines.astype(bool)&glyph_pixels
    cleaned=lines.astype(bool)&~excluded
    return cleaned,dict(corroborated_word_count=matched,
                        detached_glyph_component_count=len(chosen),
                        excluded_barrier_pixel_count=int(excluded.sum()),
                        original_source_retained=True,
                        wall_inventory_unchanged=True,
                        fixture_removal_complete=False,
                        unclassified_ink_retained=True,
                        quantity_authorized=False)
