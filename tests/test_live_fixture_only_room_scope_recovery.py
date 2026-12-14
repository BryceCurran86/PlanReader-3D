"""Original-byte fixture-only restoration is deliberately narrow."""
import hashlib
from types import SimpleNamespace as NS
import fitz

from pb_layered_wall_doorway_room_face_scope_shadow import _native_fixture_only_holes
from pb_migration_contracts import EvidenceResolutionStatus as Status

OUTER=((0,0),(40,0),(40,40),(0,40))
HOLE=((10,10),(20,10),(20,20),(10,20))


def original(foreign=False):
    with fitz.open() as d:
        page=d.new_page(width=100,height=100)
        page.draw_rect(fitz.Rect(10,10,20,20),color=None,fill=(1,1,1))
        page.draw_line((10,10),(20,10))
        if foreign:
            page.draw_line((12,12),(18,18))
        return d.tobytes()


def probe(monkeypatch, payload, support=(0,1), classification="nonstructural_fixture"):
    import pb_source_room_trace_acceptance_runtime as module
    sha=hashlib.sha256(payload).hexdigest()
    monkeypatch.setattr(module,"classify_architectural_symbol_holes",lambda *a:(
        dict(classification=classification,structural_deduction_authorized=False,
             legend_code="FX",source_path_ids=(0,1)),))
    ring=NS(record_id="r",source_sha256=sha,page_index=0,status=Status.CANDIDATE,
        polygon_pdf_pts=OUTER,hole_count=1,interior_hole_rings_pdf_pts=(HOLE,),
        bounding_wall_path_indices_per_hole=(support,),area_pt2=1500)
    return _native_fixture_only_holes(NS(rings=(ring,)),source_bytes=payload,
                                       source_sha256=sha,page_id="1")


def test_only_exact_native_fixture_paths_restore_an_island(monkeypatch):
    assert probe(monkeypatch,original()) == {"r":(0,1)}
    assert not probe(monkeypatch,original(True))
    assert not probe(monkeypatch,original(),support=(99,))
    assert not probe(monkeypatch,original(),classification="unresolved")
