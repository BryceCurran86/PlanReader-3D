from types import SimpleNamespace
from shapely.geometry import box
from pb_source_closed_perimeter_acceptance import detached_named_refuse_enclosure_bars

def test_detached_refuse_enclosure_requires_closed_source_named_void():
    ring=box(0,0,400,300).difference(box(8,8,392,292))
    bars=[SimpleNamespace(polygon=p) for p in (
        box(500,0,508,100),box(592,0,600,100),
        box(508,0,592,8),box(508,92,592,100))]
    words=[(30,30,65,40,"OFFICE",1,0),(120,30,165,40,"STORE",2,0),
           (520,40,548,48,"REFUSE",3,0),(550,40,585,48,"ENCLOSURE",3,0)]
    assert detached_named_refuse_enclosure_bars(ring,bars,8,words)=={id(b) for b in bars}
    assert not detached_named_refuse_enclosure_bars(ring,bars[:-1],8,words)
    assert not detached_named_refuse_enclosure_bars(ring,bars,8,words[:2])
    assert not detached_named_refuse_enclosure_bars(ring,bars,8,words+[(525,60,560,68,"OFFICE",4,0)])
