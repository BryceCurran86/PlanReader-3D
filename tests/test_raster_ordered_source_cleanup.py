import numpy as np
from pb_raster_ordered_source_cleanup import remove_isolated_printed_glyph_barriers


def _scene():
    rgb=np.full((60,90,3),255,np.uint8)
    # Four detached hollow glyphs; a long rule exits the printed word box.
    for x in (12,25,38,51):
        rgb[12:24,x:x+9]=0
        rgb[14:22,x+2:x+7]=255
    rgb[26:28,4:76]=0
    walls=np.zeros(rgb.shape[:2],bool)
    lines=(rgb[:,:,0]==0)
    return rgb,lines,walls,[(10,10,62,25,'ROOM',0,0,0)]


def test_only_corroborated_detached_glyphs_are_removed():
    rgb,lines,walls,words=_scene()
    original=rgb.copy(); prior=lines.copy()
    clean,receipt=remove_isolated_printed_glyph_barriers(rgb,lines,walls,words,pixels_per_pt=(1,1))
    assert receipt['corroborated_word_count']==1
    assert receipt['detached_glyph_component_count']==4
    assert receipt['excluded_barrier_pixel_count']>0
    assert clean[26:28,4:76].all()
    assert np.array_equal(rgb,original) and np.array_equal(lines,prior)
    assert not receipt['fixture_removal_complete'] and not receipt['quantity_authorized']


def test_connected_wall_short_hash_and_unknown_ink_are_retained():
    rgb,lines,walls,words=_scene()
    # Wall-witnessed short bar, and two glyph-like components connected
    # outside word = not sufficient independent printed glyph evidence.
    walls[12:24,12:21]=True
    rgb[4:12,25:27]=0
    lines=rgb[:,:,0]==0
    clean,receipt=remove_isolated_printed_glyph_barriers(rgb,lines,walls,words,pixels_per_pt=(1,1))
    assert np.array_equal(clean,lines)
    assert receipt['excluded_barrier_pixel_count']==0
    for invalid_words in ([],[(10,10,62,25,'R',0,0,0)],[(0,0,5,7,'ROOM',0,0,0)]):
        clean,_=remove_isolated_printed_glyph_barriers(rgb,lines,walls,invalid_words,pixels_per_pt=(1,1))
        assert np.array_equal(clean,lines)


def test_wall_mask_contact_protects_component_even_with_other_glyphs():
    rgb,lines,walls,words=_scene()
    walls[12:24,11]=True
    clean,receipt=remove_isolated_printed_glyph_barriers(rgb,lines,walls,words,pixels_per_pt=(1,1))
    assert np.array_equal(clean[12:24,12:21],lines[12:24,12:21])
    assert receipt['detached_glyph_component_count']==3
