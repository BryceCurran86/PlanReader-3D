import copy
import hashlib

import fitz
import pytest

from pb_layered_wall_doorway_room_ring_shadow import build_layered_wall_doorway_room_rings, build_from_pdf_bytes
from pb_wall_mounted_symbol_ink_shadow import wall_mounted_diagonal_box_paths, without_wall_mounted_diagonal_boxes


def line(a,b,**kw):
    return {"type":"s","color":(0.,0.,0.),"fill":None,"layer":"","stroke_opacity":1.,
            "width":.48,"dashes":"[] 0","items":[("l",fitz.Point(*a),fitz.Point(*b))],**kw}


def box_symbol(x,y,w=12,h=34):
    a,b,c,d=(x,y),(x+w,y),(x+w,y+h),(x,y+h)
    return [line(a,c),line(a,d),line(d,c),line(a,c),line(c,b),line(b,a)]


def fixture():
    return [line((10,5),(10,150)),line((5,5),(5,150)),*box_symbol(10,30),*box_symbol(10,66)]


def test_exact_motifs_never_remove_independent_wall_or_reindex():
    rows=fixture()
    original=copy.deepcopy(rows)
    assert wall_mounted_diagonal_box_paths(rows)==(tuple(range(2,8)),tuple(range(8,14)))
    masked=without_wall_mounted_diagonal_boxes(rows)
    assert len(masked)==len(rows) and masked[:2]==tuple(rows[:2])
    assert all(not row['items'] for row in masked[2:])
    assert rows==original


@pytest.mark.parametrize('case', ['missing_diagonal','no_back','short_back','named_layer','opacity','clipped','dashed','two_back_sides','noncontiguous'])
def test_unsupported_or_contested_motif_not_masked(case):
    rows=fixture()[:8]
    if case=='missing_diagonal': rows[5]=line((10,30),(22,31))
    elif case=='no_back': rows[1]=line((0,5),(0,150))
    elif case=='short_back': rows[1]=line((5,31),(5,64))
    elif case=='named_layer': rows[3]['layer']='WallInternal'
    elif case=='opacity': rows[2]['stroke_opacity']=.4
    elif case=='clipped': rows[2]['scissor']=(10.,30.,22.,40.)
    elif case=='dashed': rows[2]['dashes']='[2 2] 0'
    elif case=='two_back_sides': rows += [line((22,5),(22,150)),line((27,5),(27,150))]
    elif case=='noncontiguous': rows.insert(5,line((90,1),(90,2)))
    assert not wall_mounted_diagonal_box_paths(rows)
    assert without_wall_mounted_diagonal_boxes(rows) is rows


@pytest.mark.parametrize('transform', [lambda x,y:(x,y),lambda x,y:(-y+200,x+100),lambda x,y:(x+100,y-200)])
def test_motif_exclusion_is_invariant_under_quarter_turn_and_translation(transform):
    rows=fixture()
    for row in rows:
        _,a,b=row['items'][0]
        row['items']=[('l',fitz.Point(*transform(*a)),fitz.Point(*transform(*b)))]
    assert wall_mounted_diagonal_box_paths(rows)==(tuple(range(2,8)),tuple(range(8,14)))


def test_original_pdf_route_requires_explicit_source_policy_and_hash():
    with fitz.open() as doc:
        page=doc.new_page(width=200,height=200)
        for row in fixture():
            _,a,b=row['items'][0]
            page.draw_line(a,b,color=(0,0,0),width=.48)
        payload=doc.tobytes()
        rows=page.get_drawings()
    sha=hashlib.sha256(payload).hexdigest()
    assert wall_mounted_diagonal_box_paths(rows)
    baseline=build_layered_wall_doorway_room_rings(rows,source_sha256=sha,page_index=0,dark_painted_wall_source=True)
    explicit_false=build_from_pdf_bytes(payload,source_sha256=sha,page_index=0,dark_painted_wall_source=True,wall_mounted_symbol_exclusion=False)
    assert baseline==explicit_false
    expected=build_layered_wall_doorway_room_rings(without_wall_mounted_diagonal_boxes(rows),source_sha256=sha,page_index=0,dark_painted_wall_source=True)
    result=build_from_pdf_bytes(payload,source_sha256=sha,page_index=0,dark_painted_wall_source=True,wall_mounted_symbol_exclusion=True)
    assert result==expected
    assert not build_from_pdf_bytes(payload,source_sha256='0'*64,page_index=0,dark_painted_wall_source=True,wall_mounted_symbol_exclusion=True).rings
    with pytest.raises(ValueError,match='requires dark_painted_wall_source'):
        build_from_pdf_bytes(payload,source_sha256=sha,page_index=0,wall_mounted_symbol_exclusion=True)
    with pytest.raises(ValueError,match='explicit boolean'):
        build_from_pdf_bytes(payload,source_sha256=sha,page_index=0,dark_painted_wall_source=True,wall_mounted_symbol_exclusion=1)


def test_canonical_preview_blanks_exact_wall_symbol_before_topology(tmp_path):
    from pb_new_source_trace_preview import source_native_trace_preview

    path = tmp_path / "wall-symbol.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=200, height=200)
        for row in fixture():
            _, a, b = row["items"][0]
            page.draw_line(a, b, color=(0, 0, 0), width=.48)
        doc.save(path)

    summary, _png = source_native_trace_preview(path, 0)
    assert summary["source_wall_mounted_symbol_paths_blanked"] == 12
    model = summary["canonical_source_trace_model"]
    assert all(
        not set(range(2, 14)).intersection(row["native_path_indices"])
        for row in model["walls"]
    )


def test_room_scope_forwards_explicit_symbol_and_jamb_policies(monkeypatch):
    import pb_layered_wall_doorway_room_face_scope_shadow as scope
    from pb_source_visibility_authority import SourceVisibilityProducer
    with fitz.open() as doc:
        page=doc.new_page(width=200,height=200)
        for row in fixture():
            _,a,b=row['items'][0]
            page.draw_line(a,b,color=(0,0,0),width=.48)
        payload=doc.tobytes()
    producer=SourceVisibilityProducer(producer_method='test',producer_version='1')
    published=producer.ingest_native_pdf_bytes(document_id='motif',source_bytes=payload,source_locator='memory://motif.pdf',page_ids=('1',))
    calls=[]
    actual=scope.build_from_pdf_bytes
    def capture(*args,**kwargs):
        calls.append(kwargs.copy())
        return actual(*args,**kwargs)
    monkeypatch.setattr(scope,'build_from_pdf_bytes',capture)
    kwargs=dict(revision_id=published.revision.revision_id,page_ids=('1',),require_figured_box=False,finished_face_gate=True,dark_painted_wall_source=True)
    scope.layered_ring_scope_overrides(producer,**kwargs)
    assert 'wall_mounted_symbol_exclusion' not in calls[0] and 'door_jamb_returns' not in calls[0]
    scope.layered_ring_scope_overrides(producer,**kwargs,wall_mounted_symbol_exclusion=True,door_jamb_returns=True)
    assert calls[1]['wall_mounted_symbol_exclusion'] is True and calls[1]['door_jamb_returns'] is True
    for flag in ('wall_mounted_symbol_exclusion','door_jamb_returns'):
        with pytest.raises(ValueError,match='explicit boolean'):
            scope.layered_ring_scope_overrides(producer,**kwargs,**{flag:1})
