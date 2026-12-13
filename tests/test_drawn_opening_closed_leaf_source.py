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
