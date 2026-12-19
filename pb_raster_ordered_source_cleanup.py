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
        if x1<=x0 or y1<=y0:
            continue
        is_horizontal=(x1-x0)>=(y1-y0)
        # Support both horizontal and 90-degree vertical printed architectural labels
        # while still requiring multiple detached character-shaped ink islands.
        char_extent=(y1-y0)*sy if is_horizontal else (x1-x0)*sx
        word_span=(x1-x0)*sx if is_horizontal else (y1-y0)*sy
        a=max(0,math.floor(x0*sx));b=max(0,math.floor(y0*sy))
        c=min(ink.shape[1],math.ceil(x1*sx));d=min(ink.shape[0],math.ceil(y1*sy))
        if a>=c or b>=d or char_extent<=0 or word_span<=0:
            continue
        inside=[]
        for i in np.unique(ids[b:d,a:c]):
            i=int(i)
            if i==0 or i in blocked:
                continue
            x,y,w,hh,area=stats[i]
            if not (a<=x and b<=y and x+w<=c and y+hh<=d):
                continue
            # Glyph islands have character proportions along the text axis,
            # prohibiting wide structural bars and tiny noise.
            primary=hh if is_horizontal else w
            secondary=w if is_horizontal else hh
            if not (.25*char_extent<=primary<=char_extent and .10*char_extent<=secondary<=.95*char_extent
                    and area>=4 and area<=.72*w*hh):
                continue
            inside.append(i)
        # Multiple independently detached character-shaped components, spread
        # across the word, corroborate the printed text box. An isolated mark
        # or an underline alone is never enough.
        if len(inside)<max(3,math.ceil(chars*.6)):
            continue
        if is_horizontal:
            span=max(stats[i,0]+stats[i,2] for i in inside)-min(stats[i,0] for i in inside)
            box_span=c-a
        else:
            span=max(stats[i,1]+stats[i,3] for i in inside)-min(stats[i,1] for i in inside)
            box_span=d-b
        if span<.6*box_span:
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
