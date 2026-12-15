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
