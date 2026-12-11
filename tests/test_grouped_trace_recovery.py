import pb_source_grouped_trace_filter as m


def test_grouped_masks_preserve_source_and_named_wall(monkeypatch):
    def row(layer):
        return dict(layer=layer,type="s",fill=None,width=.4,color=(0.,0.,0.),items=(("l",(0,0),(10,0)),))
    original=(row("A-WALL"),row(""),row("A-EQUIPMENT"),row("A-DOOR-EQUIPMENT"))
    monkeypatch.setattr(m,"recover_ticked_dimension_ink",lambda d:{0,1})
    monkeypatch.setattr(m,"recover_native_annotation_leader_paths",lambda d,w:{3})
    a,b,counts=m.blank_grouped_nonstructural_paths(original,original,original,[])
    assert a==b and len(a)==len(original)
    assert a[0]==original[0] and a[3]==original[3]
    assert not a[1]["items"] and not a[2]["items"]
    assert all(r["items"] for r in original)
    assert counts["dimension_ink"]==1 and counts["equipment_layer"]==1


def test_unaligned_masks_abstain():
    assert m.blank_grouped_nonstructural_paths(({},),(),(),[])==((),(),{})
