"""Ordinary and outlined live room recovery share the established native masks."""
import hashlib

import fitz
import pytest

import pb_layered_wall_doorway_room_ring_shadow as ring


def _fixture_pdf():
    with fitz.open() as doc:
        page = doc.new_page(width=320, height=240)
        wall = doc.add_ocg('A-WALL')
        opening = doc.add_ocg('A-WINDOW')
        equipment = doc.add_ocg('A-EQUIPMENT')
        # Nested opaque masks: a native legend mark owns only the inner fixture.
        for bounds in ((10,10,110,110),(50,50,70,70)):
            page.draw_rect(bounds, color=None, fill=(1,1,1))
        for x,y,X,Y in ((10,10,110,110),(50,50,70,70)):
            pts=[(x,y),((x+X)/2,y),(X,y),(X,(y+Y)/2),(X,Y),((x+X)/2,Y),(x,Y),(x,(y+Y)/2),(x,y)]
            for a,b in zip(pts,pts[1:]):
                page.draw_line(a,b,color=(0,0,0),width=.4)
        page.draw_line((130,20),(130,110),color=(0,0,0),width=.4,oc=wall)
        page.draw_line((140,20),(140,110),color=(0,0,0),width=.4,oc=opening)
        page.draw_line((150,20),(150,110),color=(0,0,0),width=.4,oc=equipment)
        page.insert_text((54,63),'BT',fontsize=8)
        page.insert_text((180,170),'BT',fontsize=8)
        page.insert_text((180,185),'BUCKET TRAP',fontsize=8)
        return doc.tobytes()


def _capture(monkeypatch, payload, **options):
    calls=[]
    sentinel=object()
    def capture(rows, **kw):
        calls.append((tuple(rows),kw))
        return sentinel
    monkeypatch.setattr(ring,'build_layered_wall_doorway_room_rings',capture)
    result=ring.build_from_pdf_bytes(payload,source_sha256=hashlib.sha256(payload).hexdigest(),page_index=0,**options)
    assert result is sentinel
    return calls[0]


def test_production_outline_fallback_reuses_real_fixture_and_equipment_masks(monkeypatch):
    data=_fixture_pdf()
    with fitz.open(stream=data,filetype='pdf') as d:
        original=tuple(d[0].get_drawings())
    assert len(original)==21
    ordinary,_=_capture(monkeypatch,data,dark_painted_wall_source=True)
    assert ordinary==original
    recovered,options=_capture(monkeypatch,data,dark_painted_wall_source=True,wall_outline_continuity=True)
    assert options['wall_outline_continuity'] is True
    assert len(recovered)==len(original)
    assert recovered[:10]==original[:10] # retain enclosing mask and perimeter
    assert all(not recovered[i]['items'] for i in range(10,18)) # compact fixture only
    assert recovered[18:20]==original[18:20] # named structural and opening
    assert not recovered[20]['items'] # explicit equipment layer


def test_production_outline_does_not_remove_named_opening_from_fixture_mask(monkeypatch):
    import pb_source_fixture_wall_scope as fixtures
    data=_fixture_pdf()
    with fitz.open(stream=data,filetype='pdf') as d:
        original=tuple(d[0].get_drawings())
    old=fixtures.blank_legend_fixture_paths
    def mistaken_mask(orig,rows,words,legend):
        out,ids=old(orig,rows,words,legend)
        # An opening layer is a stronger owner than an overlapping fixture
        # receipt; the wrapper must preserve it before grouping.
        out=list(out); out[19]={'layer':'','fill':None,'color':None,'items':()}
        return tuple(out),(*ids,19)
    monkeypatch.setattr(fixtures,'blank_legend_fixture_paths',mistaken_mask)
    recovered,_=_capture(monkeypatch,data,dark_painted_wall_source=True,wall_outline_continuity=True)
    assert recovered[19]==original[19]
    assert all(not recovered[i]['items'] for i in range(10,18))


def test_source_hash_gate_precedes_masking(monkeypatch):
    import pb_source_fixture_wall_scope as fixtures
    monkeypatch.setattr(fixtures,'blank_legend_fixture_paths',lambda *a: pytest.fail('wrong hash reached native mask'))
    result=ring.build_from_pdf_bytes(_fixture_pdf(),source_sha256='a'*64,page_index=0,
                                    dark_painted_wall_source=True,wall_outline_continuity=True)
    assert not result.rings
    assert ring.REASON_SOURCE_HASH in result.reason_codes


def test_directed_grouped_review_reaches_masked_outline_only_after_existing_gate(monkeypatch):
    from types import SimpleNamespace as NS
    from pb_migration_contracts import EvidenceResolutionStatus as S
    import pb_source_room_trace_acceptance_runtime as runtime
    import pb_source_open_plan_room_ring_shadow as audit
    import pb_source_interior_face_open_plan_runtime as label_runtime

    # Use the actual historical fixture-mask source fixture, not a fabricated
    # masked wall list. The directed threshold resolver is tested separately.
    payload = _fixture_pdf()
    sha = hashlib.sha256(payload).hexdigest()
    with fitz.open(stream=payload, filetype="pdf") as doc:
        original = tuple(doc[0].get_drawings())
        monkeypatch.setattr(label_runtime, "_open_section_labels_present",
                            lambda words: ("PREP", "STORE", "SALES"))
        monkeypatch.setattr(runtime, "selected_view_opening_words", lambda *a, **k: ())
        monkeypatch.setattr(audit, "audit_open_plan_room_rings", lambda *a, **k: NS(
            connected_physical_rooms=(), source_section_ownership=(),
            unresolved_connected_components=()))
        calls = []
        def build(rows, **options):
            calls.append((tuple(rows), options))
            return NS(status=S.CANDIDATE, rings=(), outlined=options.get("wall_outline_continuity"))
        monkeypatch.setattr(ring, "build_layered_wall_doorway_room_rings", build)
        def directed(result, words, *, required_labels, excluded_labels):
            assert required_labels == ("PREP", "STORE") and excluded_labels == ("SALES",)
            return {"measurement_threshold": {"topology_only": True},
                    "quantity_owner_count": 1} if result.outlined else None
        monkeypatch.setattr(runtime, "recover_directed_opening_boundary", directed)
        report = runtime.review_original_section_quantity(
            doc, source_sha256=sha, page_id="1", source_bytes=payload,
            room_label="PREP", family="floor", required_labels=("PREP", "STORE"),
            excluded_labels=("SALES",))
    assert len(calls) == 3
    assert calls[0][0] == calls[1][0] == original
    cleaned, options = calls[2]
    assert options["wall_outline_continuity"] and options["complete_gap_inventory"]
    assert len(cleaned) == len(original)
    assert all(not cleaned[i]["items"] for i in range(10, 18))
    assert cleaned[18:20] == original[18:20]
    assert report["reason"] == "directed_native_opening_threshold"
    assert report["parent_ring_evidence"] == "source_wall_outline_continuity"
    assert report["quantity_owner_count"] == 1
    assert report["candidate_area_m2"] is None
    assert not report["measurement_authorized"] and not report["commercial_publishable"]
