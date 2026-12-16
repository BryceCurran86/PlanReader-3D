import pytest
from shapely.geometry import box
from pb_geometry_approved_interior import structural_rows, reviewed_outer


def test_nonstructural_mask_preserves_original_wall_opening_and_unknown_ordinals():
    layers=['Enclosure_WallInternal','Finish_Floor','Interior_Joinery',
            'Enclosure_WallExternal','Door','Structure_Slab','']
    rows=[{'layer':layer,'items':[('original',i)]} for i,layer in enumerate(layers)]
    kept,counts=structural_rows(rows)
    assert len(kept)==len(rows)
    for i in (0,3,4,6):
        assert kept[i] is rows[i]
    for i in (1,2,5):
        assert kept[i]['items']==()
    assert counts=={'Finish_Floor':1,'Interior_Joinery':1,'Structure_Slab':1}
    assert rows[1]['items']==[('original',1)]


def test_reviewed_source_scope_and_boundary_gate():
    receipt=dict(source_sha256='a'*64,page_index=2,native_preflight_status='CANDIDATE',
        remaining_unwitnessed_edges=[],physical_exterior_authenticated=False,quantity_authorized=False,
        polygon_pdf_pts=[(0,0),(10,0),(10,8),(0,8)],interior_tracing_allowed=True)
    assert reviewed_outer(None,receipt,'a'*64,2).equals(box(0,0,10,8))
    for changes in (dict(source_sha256='b'*64),dict(page_index=3),
                    dict(remaining_unwitnessed_edges=[{}]),dict(quantity_authorized=True),
                    dict(interior_tracing_allowed=False),dict(polygon_pdf_pts=[(0,0),(10,8),(10,0),(0,8)])):
        with pytest.raises(ValueError):
            reviewed_outer(None,dict(receipt,**changes),'a'*64,2)
    assert not receipt['physical_exterior_authenticated']


def test_changed_exterior_requires_replay_not_owner_override(monkeypatch):
    import pb_geometry_approved_interior as mod
    receipt=dict(source_sha256='a'*64,page_index=2,native_preflight_status='CANDIDATE',
        remaining_unwitnessed_edges=[],physical_exterior_authenticated=False,quantity_authorized=False,
        polygon_pdf_pts=[(0,0),(10,0),(10,8),(0,8)],exterior_candidate_geometry_changed=True,
        source_topology_polygon_pdf_pts=[],dimensions={'exterior_role_witness':{'unwitnessed_edges':[]}},opening_bridges={})
    monkeypatch.setattr(mod,'_resolve_hosted_aperture_faces',lambda *a: ([(0,0),(9,0),(9,8),(0,8)],[{}],[]))
    with pytest.raises(ValueError,match='not_reproduced'):
        reviewed_outer(None,receipt,'a'*64,2)


def test_ordered_native_cleanup_reuses_drafting_masks_and_preserves_owners(monkeypatch):
    from types import SimpleNamespace
    from pb_geometry_approved_interior import clean_ordered_native_rows
    import pb_layered_wall_doorway_room_ring_shadow as historical
    import pb_new_typed_vector_ink_scope as glyphs
    import pb_new_source_annotation_layer_scope as annotations
    import pb_source_structural_cleanup as drafting
    layers=['Wall','Door','Window','', 'Annotation_Dim','Marker_Section','Interior_Joinery','', 'Furniture']
    raw=tuple(dict(layer=l,items=[('l',(0,0),(1,1))], **({'source_typed_role':'post'} if i==8 else {})) for i,l in enumerate(layers))
    blank={'items':()}
    def blank_at(rows,ids):
        return tuple(blank if i in ids else r for i,r in enumerate(rows))
    monkeypatch.setattr(historical,'mask_native_outline_recovery_drawings',lambda *args: raw)
    monkeypatch.setattr(glyphs,'scope_outlined_vector_lettering',lambda *args: SimpleNamespace(drawings=blank_at(raw,{0,1,7})))
    monkeypatch.setattr(annotations,'blank_explicit_annotation_layers',lambda original,rows: (blank_at(rows,{4}),1))
    monkeypatch.setattr(annotations,'blank_text_frame_strokes',lambda original,rows,words:(blank_at(rows,{2}),1))
    monkeypatch.setattr(drafting,'anonymous_drafting_path_groups',lambda *args: {'sheet_frame':{0,3}})
    page=SimpleNamespace(get_text=lambda _: '')
    out,types,receipt=clean_ordered_native_rows(page,raw,[])
    assert receipt['excluded_path_indices']==[3,4,5,6,7]
    assert sum(receipt['exclusions_by_stage'].values())==5
    assert receipt['source_typed_post_count']==1
    assert all(out[i]['items']==raw[i]['items'] for i in (0,1,2,8))
    assert all(r['items'] for r in raw)
    assert types=={'Marker_Section':1,'Interior_Joinery':1}
    assert not receipt['quantity_authorized']


def test_native_cleanup_actual_pdf_layers():
    import fitz
    from pb_geometry_approved_interior import clean_ordered_native_rows
    with fitz.open() as doc:
        page=doc.new_page(width=300,height=200)
        # Identical stroke geometry, different source roles. A wall layer
        # and opening owner survive even if as short as an annotation stroke.
        layers=['A-WALL-INT','Annotation_Dim','Marker_ElevationExterior',
                'Interior_PlumbingFixture','Door','Window','Unknown']
        for i,name in enumerate(layers):
            oc=doc.add_ocg(name)
            page.draw_line((20+i*30,40),(20+i*30,44),color=(0,0,0),width=.5,oc=oc)
        raw=tuple(page.get_drawings())
        assert [r['layer'] for r in raw]==layers
        kept,_,receipt=clean_ordered_native_rows(page,raw,page.get_text('words'))
        assert receipt['excluded_path_indices']==[1,2,3]
        assert [i for i,r in enumerate(kept) if r['items']]==[0,4,5,6]
        assert all(r['items'] for r in raw)
