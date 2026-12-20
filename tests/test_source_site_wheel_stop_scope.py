import fitz
import pytest
from pb_source_site_wheel_stop_scope import blank_wheel_stop_outline_paths

@pytest.mark.parametrize("rotated", [False, True])
@pytest.mark.parametrize("defect", [None, "missing_bevel", "no_legend", "conflict", "no_local_tag", "named_wall"])
def test_native_wheel_stop_requires_legend_and_local_end_proof(rotated, defect):
    doc=fitz.open()
    p=doc.new_page(width=400,height=400)
    def pt(x,y): return (y,x) if rotated else (x,y)
    linework=[((20,20),(100,20)),((20,28),(100,28)),((20,20),(20,28)),((100,20),(100,28)),
              ((20,20),(23,22)),((20,28),(23,26)),((23,22),(23,26)),
              ((23,22),(97,22)),((23,26),(97,26))]
    for k,(a,b) in enumerate(linework):
        if k==5 and defect=="missing_bevel": continue
        p.draw_line(pt(*a),pt(*b),width=.4)
    p.draw_line(pt(40,23),pt(60,25),width=.4) # unrelated contained mark
    p.draw_line(pt(5,24),pt(120,24),width=.4) # crossing wall, never owned
    ds=p.get_drawings()
    if defect=="named_wall":
        ds=[{**r,"layer":"A-WALL"} for r in ds]
    x,y=pt(55,35)
    words=[] if defect=="no_local_tag" else [(x,y,x+4,y+4,"WS",1,0)]
    if defect!="no_legend":
        words += [(300,300,305,305,"WS",2,0),(310,300,320,305,"CONCRETE",2,0),(325,300,335,305,"WHEEL",2,0),(340,300,350,305,"STOP",2,0)]
    if defect=="conflict":
        words += [(300,320,305,325,"WS",3,0),(310,320,320,325,"WALL",3,0)]
    masked,ids=blank_wheel_stop_outline_paths(ds,words)
    assert len(masked)==len(ds)
    assert masked[-2:]==tuple(ds[-2:])
    if defect is None:
        assert ids==frozenset(range(9))
        assert all(not masked[i]["items"] for i in ids)
    else:
        assert not ids
