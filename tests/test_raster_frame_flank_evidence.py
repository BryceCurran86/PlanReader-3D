from types import SimpleNamespace
from io import BytesIO
from PIL import Image
import numpy as np
from pb_raster_frame_flank_evidence import flank_profiles, remote_overlay_without_aligned_paint


def test_unequal_flanks_remain_separate_in_both_bases():
    g=SimpleNamespace(origin=(100.,200.),axis=(1.,0.),normal=(0.,1.))
    flanks={'left':(-10.,0.,-1.2,.96,0.),'right':(20.,30.,-1.44,1.44,20.)}
    a=flank_profiles(flanks,g,(0.,1.))
    assert a[0][3]==(198.8,200.96) and a[1][3]==(198.56,201.44)
    b=flank_profiles(flanks,g,(0.,-1.))
    assert b[0][3]==(-200.96,-198.8) and b[1][3]==(-201.44,-198.56)
    assert not flank_profiles(flanks,g,(1.,0.))
    assert not flank_profiles({'left':flanks['left']},g,(0.,1.))


def png(a):
    b=BytesIO();Image.fromarray(a).save(b,format='PNG');return b.getvalue()


def test_remote_overlay_requires_no_continuous_neutral_raster_run():
    a=np.full((120,120,3),255,dtype=np.uint8)
    a[60:63,19:22]=0
    kwargs=dict(dpi=72,host_interval=(10.,30.),axis=(0.,1.),normal=(1.,0.),half_band=2.)
    assert remote_overlay_without_aligned_paint((20.,50.,20.,100.),png(a),**kwargs)
    assert not remote_overlay_without_aligned_paint((20.,25.,20.,100.),png(a),**kwargs)
    a[60:64,19:22]=0
    assert not remote_overlay_without_aligned_paint((20.,50.,20.,100.),png(a),**kwargs)
    a[60:64,19:22]=(0,100,0)
    assert remote_overlay_without_aligned_paint((20.,50.,20.,100.),png(a),**kwargs)


def test_native_overlay_lookup_only_resolves_named_original_stroke(monkeypatch):
    from test_gptmax_source_face_frame import _fixture, contexts
    from test_raster_connected_host_frame import _scope
    source, _, producer, bound = _fixture(remote=True)
    scope = _scope(producer, bound)
    context = contexts(producer, bound)[0]
    record, = (r for r in scope.records if r.physical_identity.source_primitive_ids == ('d0i0',))
    visibility = producer._opening.source_visibility_authority()
    resolve = visibility.resolve_visible
    calls=[]
    def counted(selector):
        calls.append(selector.observation_id)
        return resolve(selector)
    monkeypatch.setattr(visibility, 'resolve_visible', counted)
    expected_ref = 'visible:segment:d0i0'
    published = source.published_snapshot_for_revision(context.opening.revision_id)
    # The bulk source proof includes lazy native visible aliases.
    oid, = (oid for oid,obs in visibility.authenticated_visible_observations(published,bind_page_id=context.opening.page_id)
            if oid in scope.source_observation_ids and obs.source_primitive_ref == expected_ref)
    calls.clear()
    # The actual original stroke is black. It must not be excluded. The
    # addressing scan must not resolve any unrelated observation IDs.
    proof=producer._remote_native_overlay_opposition(record=record,opening=context.opening,
        geometry=context.geometry,wall_scope=scope,host_interval=(100.,250.),half_band=3.)
    assert proof == ()
    assert calls and set(calls) == {oid}


def test_producer_profiles_preserve_individual_source_flanks_without_frame_promotion(monkeypatch):
    from test_gptmax_source_face_frame import _fixture, contexts
    import pb_opening_host_binding_authority as host
    _, _, producer, bound = _fixture()
    ctx = contexts(producer, bound)
    normal = ctx[0].geometry.normal
    profiles = producer._raster_component_source_face_profiles(ctx, normal)
    assert len(profiles) == 4
    assert len({p[4] for p in profiles}) == 1
    assert {p[0] for p in profiles} == {c.opening.record_id for c in ctx}
    original=host._raster_source_band_flanks
    def stepped(support,geometry):
        result=original(support,geometry)
        if result is None:
            return None
        lo,hi,a,b,edge=result['right']
        return {**result, 'right':(lo,hi,a,b+.2,edge)}
    monkeypatch.setattr(host,'_raster_source_band_flanks',stepped)
    profiles=producer._raster_component_source_face_profiles(ctx,normal)
    assert len(profiles)==4 and len({p[4] for p in profiles})==2
    assert producer._raster_component_source_faces(ctx,normal) is None


def test_native_overlay_opposition_releases_frames_only_on_authenticated_tiled_source(monkeypatch):
    import fitz
    import test_gptmax_source_face_frame as fixture_module
    from test_raster_connected_host_frame import _pdf
    from pb_migration_contracts import EvidenceResolutionStatus as Status
    from pb_new_source_modality_router import classify_source_page_modality
    # Keep identical architectural pixels in both captures. Only the native
    # line colour and image modality vary; no source-role labels are injected.
    with fitz.open(stream=_pdf(),filetype='pdf') as doc:
        page=doc[0]
        image=Image.open(BytesIO(doc.extract_image(page.get_images()[0][0])['image']))
        size=(page.rect.width,page.rect.height)
        image.load()
    width,height=image.size
    for tiled,color,expected in ((True,(1.,0.,0.),True),(True,(0.,0.,0.),False),(False,(1.,0.,0.),False)):
        with fitz.open() as doc:
            page=doc.new_page(width=size[0],height=size[1])
            n=2 if tiled else 1
            for x in range(n):
                for y in range(n):
                    tile=image.crop((x*width//n,y*height//n,(x+1)*width//n,(y+1)*height//n))
                    buf=BytesIO();tile.save(buf,format='PNG')
                    rect=fitz.Rect(x*size[0]/n,y*size[1]/n,(x+1)*size[0]/n,(y+1)*size[1]/n)
                    page.insert_image(rect,stream=buf.getvalue(),keep_proportion=False)
            page.draw_line((10.,64.25),(30.,64.25),color=color,width=.5)
            assert (classify_source_page_modality(page).route=='tiled_raster_underlay') == tiled
            payload=doc.tobytes()
        monkeypatch.setattr(fixture_module,'_pdf',lambda:payload)
        _, composition, _, _=fixture_module._fixture()
        assert len(composition.host_frames)==2
        for frame in composition.host_frames:
            assert (frame.status is Status.CORROBORATED) == expected
            assert any(reason.startswith('opening_host_frame_original_native_overlay_opposed:')
                       for reason in frame.reason_codes) == expected
