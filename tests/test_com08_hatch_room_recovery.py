import numpy as np
import pb_source_chain_bounded_room_shadow as C


def test_periodic_light_hatch_removes_only_original_narrow_light_rows():
    g=np.full((140,140),255,dtype=np.uint8)
    for y in range(20,120,10):
        g[y,15:125]=160
    g[15:125,65:69]=25
    g[44:47,15:125]=160 # competing wide nonperiodic ink: fail closed
    before=g.copy()
    assert not C._remove_periodic_light_finish_hatch(g,1,(0,0,140,140),8)
    assert np.array_equal(g,before)
    g[44:47,15:125]=255
    g[15:125,65:69]=25
    assert C._remove_periodic_light_finish_hatch(g,1,(0,0,140,140),8)
    assert np.all(g[15:125,65:69]==25)
    assert np.all(g[20,15:65]==255)


def test_printed_area_requires_explicit_unique_square_metre_annotation():
    words=[(10,10,20,15,"12.64",0,0,0),(21,10,25,15,"m²",0,0,1)]
    assert str(C._printed_room_area(words,(0,0,100,100))[0])=="12.64"
    assert C._printed_room_area(words[:1],(0,0,100,100)) is None
    assert C._printed_room_area(words+[(10,20,20,25,"9.1",1,0,0),(21,20,25,25,"m²",1,0,1)],(0,0,100,100)) is None
