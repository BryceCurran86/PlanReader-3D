"""Regression tests for TC06 material recognition/allocation and H34 hatch/material recognition."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

import pb_hatch_detection_v160 as hatch_mod
import pb_material_schedule_v1222 as mat
from pb_migration_contracts import EvidenceResolutionStatus
from pb_source_finish_specification_witness_shadow import (
    extract_external_elevation_material_witness,
    extract_finish_thickness_witness,
    extract_wall_finish_extent_witness,
)
from pb_source_green_hatch_room_exclusion import (
    SourceGreenHatchRoomWitness,
    collect_native_green_hatch_exclusions,
    quarantine_ordinary_hatched_floor_quantities,
)
from pb_source_native_first_material_evidence_shadow import (
    MaterialBlockWord,
    resolve_material_block_native_first_shadow,
)
from tests.test_live_floor_finish_area_source_closed_export import _quantity
from tests.test_source_green_hatch_room_exclusion import _floor, _pdf
from tools.audit_no_job_specific_shared_rules import audit_shared_source


def test_green_hatch_floor_quarantine_enforces_page_no_case_insensitive_sha_and_valid_witness():
    data = _pdf()
    (witness,) = collect_native_green_hatch_exclusions(data, (_floor(data),))

    # Matching page_no + uppercase SHA still quarantines
    q_match = replace(
        _quantity(),
        input_entity_ids=(witness.canonical_floor_id,),
        metadata={**dict(_quantity().metadata), "source_sha256": witness.source_sha256.upper(), "page_no": "1"},
    )
    (out_match,) = quarantine_ordinary_hatched_floor_quantities((q_match,), (witness,))
    assert out_match.abstained is True and out_match.metadata["inclusion_status"] == "EXCLUSION"

    # Mismatched page_no (live CrossViewFloorFinishProducer key) MUST NOT quarantine
    q_wrong_page = replace(
        _quantity(),
        input_entity_ids=(witness.canonical_floor_id,),
        metadata={**dict(_quantity().metadata), "source_sha256": witness.source_sha256, "page_no": "2"},
    )
    assert quarantine_ordinary_hatched_floor_quantities((q_wrong_page,), (witness,)) == (q_wrong_page,)

    # Mismatched page_id MUST NOT quarantine
    q_wrong_pid = replace(
        _quantity(),
        input_entity_ids=(witness.canonical_floor_id,),
        metadata={"source_sha256": witness.source_sha256, "page_id": "9"},
    )
    assert quarantine_ordinary_hatched_floor_quantities((q_wrong_pid,), (witness,)) == (q_wrong_pid,)

    # Blank/whitespace witness identity is ignored
    bad_w = SourceGreenHatchRoomWitness(
        witness_id="  ", canonical_floor_id=witness.canonical_floor_id,
        physical_floor_surface_id="p", source_room_face_record_id="f",
        source_sha256=witness.source_sha256, page_id="1", native_path_ids=(1,),
    )
    assert quarantine_ordinary_hatched_floor_quantities((q_match,), (bad_w,)) == (q_match,)


def test_hatch_detection_grid_keyword_does_not_reject_floor_or_wall_tile_and_merges_transitively():
    # Legitimate floor/wall tile labels should NOT match _GRID_KEYWORDS_RE
    assert hatch_mod._GRID_KEYWORDS_RE.search("FLOOR TILE") is None
    assert hatch_mod._GRID_KEYWORDS_RE.search("CERAMIC WALL TILE") is None
    # Ceiling/acoustic tile grids MUST still match
    assert hatch_mod._GRID_KEYWORDS_RE.search("ACOUSTIC TILE") is not None
    assert hatch_mod._GRID_KEYWORDS_RE.search("CEILING TILE") is not None
    assert hatch_mod._GRID_KEYWORDS_RE.search("CEILING GRID") is not None

    # Transitive union-find merge + exact max_merge_dist separation
    s_a = hatch_mod.Stroke(0.0, 0.0, 20.0, 20.0)
    s_b = hatch_mod.Stroke(0.0, 20.0, 20.0, 0.0)
    s_c = hatch_mod.Stroke(5.0, 5.0, 25.0, 25.0)
    c0 = hatch_mod.HatchCluster(strokes=[s_a], bbox=(0.0, 0.0, 20.0, 20.0), dominant_angle=45.0)
    c1 = hatch_mod.HatchCluster(strokes=[s_b], bbox=(0.0, 0.0, 20.0, 20.0), dominant_angle=135.0)
    c2 = hatch_mod.HatchCluster(strokes=[s_c], bbox=(5.0, 5.0, 25.0, 25.0), dominant_angle=45.0)
    merged = hatch_mod._merge_cross_hatch_clusters([c0, c1, c2], max_merge_dist=10.0)
    assert len(merged) == 1 and len(merged[0].strokes) == 3

    # Clusters separated by 15 pt (> max_merge_dist=10) must NOT merge (previously 2*10=20 falsely merged!)
    c_far = hatch_mod.HatchCluster(strokes=[s_b], bbox=(35.0, 0.0, 55.0, 20.0), dominant_angle=135.0)
    unmerged = hatch_mod._merge_cross_hatch_clusters([c0, c_far], max_merge_dist=10.0)
    assert len(unmerged) == 2


def test_material_schedule_carpet_tile_and_new_finish_families_and_conflict_status():
    # Carpet tiles must classify as "carpet", NEVER ceramic "tile"
    assert mat.semantic_finish_from_schedule_entry({
        "code": "CP1", "status": "Confirmed",
        "description": "Interface commercial carpet tiles 500x500mm",
        "substrate": "Concrete", "finish": "Carpet tiles",
    }) == "carpet"
    assert mat.semantic_finish_from_schedule_entry({
        "code": "CP2", "status": "Confirmed",
        "description": "Heavy duty carpet tile charcoal",
        "substrate": "", "finish": "",
    }) == "carpet"

    # Ceramic / porcelain floor tiles still classify as "tile"
    assert mat.semantic_finish_from_schedule_entry({
        "code": "FT1", "status": "Confirmed",
        "description": "Porcelain floor tile 600x600 R11",
        "substrate": "", "finish": "",
    }) == "tile"

    # Extended finish families normalize cleanly
    expected = {
        "Engineered timber flooring 190mm oak": "timber",
        "Polished concrete floor honed aggregate": "concrete",
        "Acrylic render finish to masonry": "render",
        "Face brickwork Austral common": "brick",
        "Natural stone terrazzo slab": "stone",
        "Autex acoustic panel wall lining": "acoustic_panel",
    }
    for desc, want in expected.items():
        assert mat.semantic_finish_from_schedule_entry({
            "code": "M1", "status": "Confirmed",
            "description": desc, "substrate": "", "finish": "",
        }) == want

    # build_material_dictionary marks substrate/finish conflicts as "Conflict" (not "Confirmed")
    app = SimpleNamespace(
        lquery=lambda sql, params=(): [
            {
                "id": 1, "page_label": "A900", "page_type": "schedule",
                "extracted_text": "FINISH SCHEDULE\nPT1 - Plasterboard Dulux low sheen paint\nPT1 - Plasterboard Dulux low sheen paint over brick",
                "image_path": "", "document_id": 1, "page_no": 1, "render_zoom": 1.0,
            }
        ]
    )
    res = mat.build_material_dictionary(app, 1)
    assert res["dictionary"]["PT1"]["status"] == "Conflict"
    assert res["dictionary"]["PT1"]["semantic_finish"] == ""
    assert any(i["category"] == "Schedule conflict" and i["code"] == "PT1" for i in res["issues"])


def test_finish_specification_witnesses_plural_height_phrasing_and_lineage_guards():
    # Singular + plural of same material with same thickness must corroborate (no false CONFLICT)
    w_thick = extract_finish_thickness_witness("10mm ceramic tile to floor; 10mm ceramic tiles to skirting")
    assert w_thick.status is EvidenceResolutionStatus.CORROBORATED
    assert w_thick.thickness_mm == 10.0 and w_thick.material_label == "ceramic tile"

    # "1200mm HIGH TILES" and "SPLASHBACK 600mm HIGH" phrasings
    w_ext1 = extract_wall_finish_extent_witness("1200mm HIGH WALL TILES to bathroom")
    assert w_ext1.status is EvidenceResolutionStatus.CORROBORATED
    assert w_ext1.extent_mode == "partial_height" and w_ext1.extent_height_mm == 1200

    w_ext2 = extract_wall_finish_extent_witness("SPLASHBACK 600mm HIGH above bench")
    assert w_ext2.status is EvidenceResolutionStatus.CORROBORATED
    assert w_ext2.extent_height_mm == 600

    # Invalid / blank lineage on elevation witness fails closed
    w_bad_sha = extract_external_elevation_material_witness(
        text="FACE BRICKWORK", view_type="elevation",
        document_id="doc1", revision_id="rev1", source_sha256="not-a-sha",
    )
    assert w_bad_sha.status is EvidenceResolutionStatus.ABSTAINED
    assert w_bad_sha.reason_codes == ("invalid_elevation_material_lineage",)


def test_native_first_ocr_corroboration_rejects_mismatched_reading_on_readable_native_word():
    words = (
        MaterialBlockWord("w1", "7", "FT1", trusted=False, reason_codes=("text_glyph_mapping_unverified",)),
    )
    # Mismatched OCR reading ("FT2" vs readable "FT1") MUST fail closed
    bad = resolve_material_block_native_first_shadow(
        words, corroborate_word=lambda _w: "FT2", require_all_words_trusted=True,
    )
    assert bad.status is EvidenceResolutionStatus.ABSTAINED
    assert bad.ocr_calls_corroborated == 0

    # Matching reading (case-insensitive) succeeds
    ok = resolve_material_block_native_first_shadow(
        words, corroborate_word=lambda _w: "ft1", require_all_words_trusted=True,
    )
    assert ok.status is EvidenceResolutionStatus.CORROBORATED
    assert ok.ocr_calls_corroborated == 1


def test_tc06_h34_modules_pass_zero_job_specific_audit():
    root = Path(__file__).resolve().parents[1]
    for name in (
        "pb_source_green_hatch_room_exclusion.py",
        "pb_hatch_detection_v160.py",
        "pb_material_schedule_v1222.py",
        "pb_source_finish_specification_witness_shadow.py",
        "pb_source_native_first_material_evidence_shadow.py",
    ):
        assert audit_shared_source((root / name).read_text(encoding="utf-8"), filename=name) == ()
