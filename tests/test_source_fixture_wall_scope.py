from pb_source_fixture_wall_scope import blank_legend_fixture_paths
import pb_source_fixture_wall_scope as scope


def test_fixture_paths_masked_without_erasing_mask_or_wall(monkeypatch):
    rows = ({'fill':(1,1,1),'items':('mask',)}, {'fill':None,'items':('fixture',)}, {'fill':None,'items':('wall',),'layer':'Enclosure_WallInternal'})
    monkeypatch.setattr(scope,'classify_architectural_symbol_holes',lambda *a,**k: ({'source_path_ids':(0,1)}, {'source_path_ids':(1,2)}))
    out, ids = blank_legend_fixture_paths(rows,rows,(),())
    assert ids == (1,)
    assert out[0] == rows[0] and out[2] == rows[2]
    assert not out[1]['items'] and len(out)==len(rows)


def test_unaligned_source_indices_never_mask_unrelated_paths():
    rows=({"items":("wall",)},)
    assert blank_legend_fixture_paths((),rows,(),())==(rows,())


def test_nested_white_mask_cannot_borrow_fixture_label():
    import fitz
    from pb_source_room_trace_acceptance_runtime import classify_architectural_symbol_holes
    def mask(x,y,X,Y):
        r=fitz.Rect(x,y,X,Y)
        return {"rect":r,"fill":(1.,1.,1.),"fill_opacity":1,"items":[("re",r,1)]}
    def stroke(a,b):
        return {"color":(0.,0.,0.),"fill":None,"rect":fitz.Rect(*a,*b),
                "items":[("l",fitz.Point(*a),fitz.Point(*b))]}
    def segmented_box(x,y,X,Y):
        points=[(x,y),((x+X)/2,y),(X,y),(X,(y+Y)/2),(X,Y),
                ((x+X)/2,Y),(x,Y),(x,(y+Y)/2),(x,y)]
        return [stroke(a,b) for a,b in zip(points,points[1:])]
    rows=[mask(0,0,100,100),mask(40,40,60,60)]
    rows+=segmented_box(0,0,100,100)+segmented_box(40,40,60,60)
    words=[(47,47,53,53,"BT")]
    legend=["BT","BUCKET TRAP"]
    receipts=classify_architectural_symbol_holes((),rows,words,legend,discover_fixture_masks=True)
    assert len(receipts)==1 and receipts[0]["source_path_ids"][0]==1
    out,ids=blank_legend_fixture_paths(rows,rows,words,legend)
    assert set(ids)==set(range(10,18))
    assert out[:10]==tuple(rows[:10])
    assert len(out)==len(rows)
    # Equal competing masks do not establish a unique local owner.
    ambiguous=rows+[mask(40,40,60,60)]
    assert not classify_architectural_symbol_holes((),ambiguous,words,legend,discover_fixture_masks=True)
    assert blank_legend_fixture_paths(ambiguous,ambiguous,words,legend)[1]==()

def test_fixture_broad_phase_keeps_exact_boundary_and_native_order():
    import fitz
    from pb_source_room_trace_acceptance_runtime import classify_architectural_symbol_holes
    r=fitz.Rect(0,0,20,20)
    mask={"rect":r,"fill":(1.,1.,1.),"fill_opacity":1,"items":[("re",r,1)]}
    def stroke(a,b):
        return {"color":(0.,0.,0.),"fill":None,"items":[("l",fitz.Point(*a),fitz.Point(*b))]}
    pts=[(0,0),(10,0),(20,0),(20,10),(20,20),(10,20),(0,20),(0,10),(0,0)]
    rows=[mask]+[stroke(a,b) for a,b in zip(pts,pts[1:])]
    rows += [stroke((-.5,2),(-.5,4)),stroke((-.7,2),(-.7,4)),
             stroke((10,10),(10.25,10)),stroke((-10,10),(10,10))]
    rows += [stroke((30,i),(31,i)) for i in range(100)]
    out=classify_architectural_symbol_holes((),rows,[(8,8,12,12,"BT")],
                                            ["BT","BUCKET TRAP"],discover_fixture_masks=True)
    assert len(out)==1
    assert out[0]["source_path_ids"]==tuple(range(10))
