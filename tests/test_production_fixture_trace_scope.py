"""Production and preview must agree on explicit equipment-layer exclusions."""
import fitz

from pb_source_fixture_layer_scope import explicit_equipment_layer
from pb_new_source_dark_ink_scope import include_source_neutral_dark_strokes
from pb_layered_wall_doorway_room_ring_shadow import _source_wall_ink_candidate_drawings
from pb_physical_wall_candidate_authority import PhysicalWallCandidateProducer, PhysicalWallCandidateSelector
from pb_source_visibility_authority import SourceVisibilityProducer
from pb_migration_contracts import EvidenceResolutionStatus


def test_dark_recovery_cannot_restore_equipment():
    rows = tuple(dict(layer=layer, fill=None, color=(.09,.09,.09),
                      stroke_opacity=1., items=(("l",(0,0),(10,0)),))
                 for layer in ("A-EQUIPMENT", "A-WALL", "A-DOOR-EQUIPMENT", ""))
    scoped, _, _ = _source_wall_ink_candidate_drawings(rows)
    recovered, _ = include_source_neutral_dark_strokes(rows, scoped)
    assert len(recovered) == len(rows)
    assert not recovered[0]["items"]
    assert all(row["items"] for row in recovered[1:])
    assert not explicit_equipment_layer({"layer":"A-STRUCTURAL-EQUIPMENT"})
    assert not explicit_equipment_layer({"layer":""})


def test_actual_pdf_equipment_paths_are_filtered_before_wall_graph():
    with fitz.open() as doc:
        page = doc.new_page(width=320, height=240)
        walls = doc.add_ocg("A-WALL")
        furniture = doc.add_ocg("A-FURNITURE")
        for y in (60,100,140,180):
            page.draw_line((40,y),(280,y),oc=walls)
        page.draw_line((100,80),(160,80),oc=furniture)
        page.draw_line((100,82),(160,82),oc=furniture)
        payload = doc.tobytes()
    producer = SourceVisibilityProducer(producer_method="fixture-trace-test", producer_version="1")
    published = producer.ingest_native_pdf_bytes(document_id="fixture-trace",
        source_bytes=payload, source_locator="memory://fixture.pdf")
    authority = PhysicalWallCandidateProducer.from_source_visibility_producer(producer,page_ids=("1",)).authority()
    scope = authority.resolve_scope(PhysicalWallCandidateSelector(
        document_id=published.revision.document_id, revision_id=published.revision.revision_id,
        source_sha256=published.revision.source_sha256, snapshot_id=published.snapshot.snapshot_id,
        page_id="1",decision_scope_id="wall-source:page-1"))
    assert scope.status is EvidenceResolutionStatus.CORROBORATED
    assert scope.records
    assert {r.geometry for r in scope.filtered_native_primitive_receipts} >= {
        (100.,80.,160.,80.), (100.,82.,160.,82.)}
