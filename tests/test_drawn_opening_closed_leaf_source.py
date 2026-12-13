import numpy as np
from pb_drawn_opening_symbol_shadow import _closed_leaf_source
from pb_physical_opening_authority import _RasterDoorSwingSolution


def test_closed_leaf_uses_source_hinge_face_and_rejects_competing_swing(monkeypatch):
    import pb_physical_opening_authority as A
    dark=np.ones((300,300),dtype=bool)
    mask=np.zeros_like(dark)
    k=300/72
    def solution(mask,pair,**kw):
        assert kw["dpi"]==300
        return (_RasterDoorSwingSolution("low",pair.gap_x0,1,pair.row1,1,100,100,.9,.9),)
    monkeypatch.setattr(A,"_raster_door_swing_solutions",solution)
    gap=(10.,20.,40.,24.)
    line,proof=_closed_leaf_source(dark,mask,k,"horizontal",gap)
    assert line[0][0]==10 and line[1][0]==40
    assert abs(line[0][1]-24)<.3
    assert line[0][1]==line[1][1] and line[0][1]!=22
    assert proof["arc_coverage"]==.9
    monkeypatch.setattr(A,"_raster_door_swing_solutions",lambda *a,**kw:())
    assert _closed_leaf_source(dark,mask,k,"horizontal",gap)==((),None)



def test_cavity_leaf_requires_two_capped_rails_and_continuous_original_pocket():
    import numpy as np
    from pb_drawn_opening_symbol_shadow import _closed_cavity_leaf_source
    dark=np.zeros((160,260),dtype=bool)
    mask=np.zeros_like(dark)
    # opening x=50..150, wall rows=60..76, leaf at rows 64/69.
    dark[60:76,:50]=True;dark[60:76,150:]=True
    mask[60:76,:50]=True;mask[60:76,150:]=True
    dark[64,100:]=True;dark[69,100:]=True
    dark[65:69,101:]=False;dark[64:70,100]=True
    line,proof=_closed_cavity_leaf_source(dark,mask,1.,"horizontal",(50.,60.,150.,76.),100.,8.)
    assert line==((50.,66.5),(150.,66.5)) and proof["pocket_end"]=="high"
    assert proof["leaf_thickness_mm"]==40.
    no_cap=dark.copy();no_cap[65:69,100]=False
    assert _closed_cavity_leaf_source(no_cap,mask,1.,"horizontal",(50.,60.,150.,76.),100.,8.)==((),None)
    no_slot=dark.copy();no_slot[65:69,150:]=True
    assert _closed_cavity_leaf_source(no_slot,mask,1.,"horizontal",(50.,60.,150.,76.),100.,8.)==((),None)
