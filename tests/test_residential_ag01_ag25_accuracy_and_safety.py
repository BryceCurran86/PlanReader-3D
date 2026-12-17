"""Targeted regression & integration tests for AG01-AG25 residential accuracy and commercial safety."""
from __future__ import annotations

import sqlite3

import fitz
import pytest
from shapely.geometry import Polygon

from pb_ordered_review_schedule import replace_ordered_review_rows
from pb_ordered_review_security import review_fingerprint, review_scope, scoped_ratebook_path
from pb_residential_heights_ceilings import (
    extract_ceiling_pitches_and_features,
    extract_line_and_wrapped_text_spans,
)
from pb_residential_materials_measurements import (
    classify_dwelling_wings_and_ceiling_planes,
    compute_independent_residential_measurements,
    identify_room_flooring_finishes,
)
from pb_residential_opening_rules import (
    bind_nearest_opening_labels,
    bind_opening_wall_hosts,
    build_opening_completeness_audit,
)
from pb_residential_ratebook_store import get_estimator_signoff, record_estimator_signoff
from pb_residential_roof_exterior_costing import reconstruct_complex_roof_sections
from pb_residential_room_geometry import consolidate_fixture_split_subregions
from pb_takeoff_authority_v164 import takeoff_row_publishability
from pb_takeoff_row_contract import COMMERCIAL_FIELDS
from pb_unified_building_takeoff import build_unified_nine_trade_takeoff


def test_ag03_ag04_wrapped_multiline_raked_ceiling_tag_detection(tmp_path):
    """Two-line CAD tags like [RAKED\\nCEILING] must bind 12 deg pitch to both ENS and WIR."""
    pdf = tmp_path / "wrapped_raked.pdf"
    with fitz.open() as doc:
        p0 = doc.new_page(width=400, height=300)
        p0.insert_text((55, 65), "ENS.", fontsize=7)
        p0.insert_text((55, 76), "[RAKED", fontsize=7)
        p0.insert_text((55, 84), "CEILING]", fontsize=7)
        p0.insert_text((215, 65), "WIR", fontsize=7)
        p0.insert_text((215, 76), "[RAKED", fontsize=7)
        p0.insert_text((215, 84), "CEILING]", fontsize=7)
        p0.insert_text((55, 195), "GARAGE", fontsize=7)
        p0.insert_text((55, 206), "[FLAT", fontsize=7)
        p0.insert_text((55, 214), "CEILING]", fontsize=7)
        p1 = doc.new_page(width=400, height=300)
        p1.insert_text((40, 40), "SECTION 1", fontsize=8)
        p1.insert_text((40, 70), "12° PITCH RAKED CEILING", fontsize=8)
        doc.save(pdf)

    with fitz.open(pdf) as doc:
        page_words = doc[0].get_text("words")
        single_spans, wrapped_spans = extract_line_and_wrapped_text_spans(page_words)
    all_texts = [t.upper() for t, _ in single_spans] + [t.upper() for t, _, _, _ in wrapped_spans]
    assert any("RAKED CEILING" in t for t in all_texts)
    assert any("FLAT CEILING" in t for t in all_texts)

    feat = extract_ceiling_pitches_and_features(pdf, page_indices=[0, 1])
    assert feat["dominant_pitch_degrees"] == pytest.approx(12.0, abs=0.1)

    regions = [
        {"region_id": "ens", "display_name": "ENS.", "role": "named_region", "polygon_pdf_pts": [(40, 40), (160, 40), (160, 140), (40, 140)]},
        {"region_id": "wir", "display_name": "WIR", "role": "named_region", "polygon_pdf_pts": [(200, 40), (300, 40), (300, 140), (200, 140)]},
        {"region_id": "gar", "display_name": "GARAGE", "role": "named_region", "polygon_pdf_pts": [(40, 170), (260, 170), (260, 270), (40, 270)]},
    ]
    meas = compute_independent_residential_measurements(
        regions,
        [],
        mm_per_pt=100.0,
        wall_height_mm=2590.0,
        page_words=page_words,
        dominant_pitch_degrees=feat["dominant_pitch_degrees"],
    )
    by_id = {c["region_id"]: c for c in meas["ceiling_measurements"]}
    assert by_id["ens"]["ceiling_profile"] == "raked"
    assert by_id["ens"]["pitch_degrees"] == pytest.approx(12.0, abs=0.1)
    assert by_id["wir"]["ceiling_profile"] == "raked"
    assert by_id["wir"]["pitch_degrees"] == pytest.approx(12.0, abs=0.1)
    assert by_id["gar"]["ceiling_profile"] == "flat"


def test_ag01_ag02_l_shaped_room_consolidation_preserves_whole_and_primary_breakdown():
    """Consolidating a fixture-split walk-in shower leg into an ensuite preserves whole area & breakdown."""
    regions = [
        {
            "region_id": "ens_main",
            "display_name": "ENS.",
            "labels": ["ENS."],
            "role": "named_region",
            "polygon_pdf_pts": [(0.0, 0.0), (28.9, 0.0), (28.9, 19.0), (0.0, 19.0)],
        },
        {
            "region_id": "ens_shower",
            "display_name": "Unlabeled Region 2",
            "labels": [],
            "role": "unlabeled_region",
            "polygon_pdf_pts": [(18.9, 19.2), (28.9, 19.2), (28.9, 36.1), (18.9, 36.1)],
        },
    ]
    consolidated, summary = consolidate_fixture_split_subregions(
        regions,
        mm_per_pt=100.0,
        nominal_wall_thickness_mm=90.0,
    )
    assert len(consolidated) == 1
    ens = consolidated[0]
    assert ens["region_id"] == "ens_main"
    assert ens["primary_region_area_m2"] == pytest.approx(5.491, rel=1e-2)
    assert len(ens["attached_subregion_areas_m2"]) == 1
    assert ens["attached_subregion_areas_m2"][0] == pytest.approx(1.690, rel=1e-2)
    assert Polygon(ens["polygon_pdf_pts"]).area * 0.01 == pytest.approx(7.20, rel=0.05)
    assert summary["consolidated_count"] == 1


def test_ag05_ag08_figured_room_and_subzone_no_double_counting(tmp_path):
    """Built-in robes absorbed by parent figured dimensions must NEVER be double-counted in totals."""
    pdf = tmp_path / "bed_robe.pdf"
    with fitz.open() as doc:
        p0 = doc.new_page(width=300, height=200)
        p0.insert_text((20, 30), "BED 2 VINYL", fontsize=7)
        p0.insert_text((55, 30), "ROBE", fontsize=7)
        doc.save(pdf)

    with fitz.open(pdf) as doc:
        page_words = doc[0].get_text("words")

    # 30 x 42 pts @ 100mm/pt = 12.6 m2 (with robe 6 x 30 pts inside/adjacent)
    regions = [
        {"region_id": "bed2", "display_name": "BED 2", "role": "named_region", "polygon_pdf_pts": [(10, 10), (46, 10), (46, 40), (10, 40)]},
        {"region_id": "robe2", "display_name": "ROBE", "role": "named_region", "polygon_pdf_pts": [(46, 10), (52, 10), (52, 40), (46, 40)]},
    ]
    figured = {
        "bed2": {
            "figured_area_m2": 12.6,
            "dims_mm": [3000.0, 4200.0],
            "source": "figured_dimension_pair",
            "included_subregion_ids": ["robe2"],
        },
        "robe2": {
            "included_in_parent_region_id": "bed2",
        },
    }
    meas = compute_independent_residential_measurements(
        regions,
        [],
        mm_per_pt=100.0,
        wall_height_mm=2700.0,
        page_words=page_words,
        figured_room_matches=figured,
    )
    by_id = {f["region_id"]: f for f in meas["floor_measurements"]}
    assert by_id["bed2"]["finished_installation_area_m2"] == pytest.approx(12.6, rel=1e-4)
    assert by_id["robe2"]["included_in_parent_figured_region_id"] == "bed2"
    # Total across finishes must equal 12.6 ONLY (zero double-counting of robe2!)
    assert sum(meas["floor_totals_by_finish_m2"].values()) == pytest.approx(12.6, rel=1e-4)

    nt = build_unified_nine_trade_takeoff(
        regions=regions,
        openings=[],
        mm_per_pt=100.0,
        wall_height_mm=2700.0,
        joinery_head_height_mm=2100.0,
        page_words=page_words,
        figured_room_matches=figured,
    )
    floor_sum = sum(nt["measurements"]["floor_totals_by_finish_m2"].values())
    assert floor_sum == pytest.approx(12.6, rel=1e-4)
    floors_row = next(t for t in nt["trade_ledger"] if t["trade"] == "5_floors")
    assert floors_row["primary_quantity"] == pytest.approx(12.6, rel=1e-4)


def test_ag16_ag17_native_vector_finish_hints_bind_tiles():
    """Outlined-vector wet rooms carrying native tile-hatch finish_hints resolve to tiles."""
    regions = [
        {
            "region_id": "ens1",
            "display_name": "ENS / WC",
            "role": "named_region",
            "polygon_pdf_pts": [(10, 10), (110, 10), (110, 90), (10, 90)],
            "finish_hints": ["tiles"],
        }
    ]
    fin = identify_room_flooring_finishes(regions, page_words=[], mm_per_pt=100.0)
    assert fin["ens1"]["flooring_finish"] == "tiles"
    assert fin["ens1"]["finish_source"] == "native_vector_finish_hint"


def test_ag09_ag15_party_wall_wing_split_and_continuous_ceilings(tmp_path):
    """Party wall separates main_house from granny_flat and yields independent ceiling planes."""
    pdf = tmp_path / "dual_occ.pdf"
    with fitz.open() as doc:
        doc.new_page(width=500, height=300)
        doc.save(pdf)

    ext_poly = [(0.0, 0.0), (200.0, 0.0), (200.0, 100.0), (0.0, 100.0)]
    regions = [
        {"region_id": "r_gar", "display_name": "GARAGE", "role": "named_region", "polygon_pdf_pts": [(2, 2), (38, 2), (38, 98), (2, 98)]},
        {"region_id": "r_main", "display_name": "LIVING", "role": "named_region", "polygon_pdf_pts": [(42, 2), (118, 2), (118, 98), (42, 98)]},
        {"region_id": "r_gf", "display_name": "GF LIVING", "role": "named_region", "polygon_pdf_pts": [(122, 2), (198, 2), (198, 98), (122, 98)]},
    ]
    ceiling_rows = [
        {"region_id": "r_gar", "display_name": "GARAGE", "measured_ceiling_area_m2": 34.56},
        {"region_id": "r_main", "display_name": "LIVING", "measured_ceiling_area_m2": 72.96},
        {"region_id": "r_gf", "display_name": "GF LIVING", "measured_ceiling_area_m2": 72.96},
    ]
    exterior_receipt = {
        "polygon_pdf_pts": ext_poly,
        "party_dividers": [{"wall_bounds_pdf_pts": [119.0, 0.0, 121.0, 100.0], "orientation": "vertical"}],
    }
    res = classify_dwelling_wings_and_ceiling_planes(
        pdf,
        floor_plan_page_index=0,
        regions=regions,
        ceiling_rows=ceiling_rows,
        exterior_receipt=exterior_receipt,
        mm_per_pt=100.0,
        page_words=[(140.0, 20.0, 160.0, 30.0, "GF", 0, 0, 0)],
    )
    assert res["dwelling_wing_count"] == 2
    assert res["room_wings"]["r_main"] == "main_house"
    assert res["room_wings"]["r_gf"] == "granny_flat"
    planes = {p["plane_id"]: p["measured_ceiling_area_m2"] for p in res["enclosed_ceiling_planes"]}
    assert "ceiling_plane:main_house_living" in planes
    assert "ceiling_plane:granny_flat_living" in planes
    assert "ceiling_plane:garage" in planes
    assert planes["ceiling_plane:granny_flat_living"] == pytest.approx(80.0, rel=0.05)


def test_ag11_ag14_open_passage_does_not_steal_adjacent_door_and_location_keys_unique(tmp_path):
    """Open passage 2100x1000 callout must never hijack an adjacent 870 hinged door, and duplicate windows get unique location keys."""
    pdf = tmp_path / "openings_check.pdf"
    with fitz.open() as doc:
        p0 = doc.new_page(width=400, height=300)
        p0.insert_text((93, 100), "870", fontsize=7)
        p0.insert_text((110, 100), "2,100 x 1,000", fontsize=7)
        p0.insert_text((50, 15), "1200 x 1810 ASW", fontsize=7)
        p0.insert_text((250, 15), "1200 x 1810 ASW", fontsize=7)
        doc.save(pdf)

    regions = [
        {"region_id": "bed2", "display_name": "BED 2", "role": "named_region", "polygon_pdf_pts": [(20, 20), (180, 20), (180, 140), (20, 140)]},
        {"region_id": "bed3", "display_name": "BED 3", "role": "named_region", "polygon_pdf_pts": [(180, 20), (340, 20), (340, 140), (180, 140)]},
    ]
    openings = [
        {"opening_id": "op_d1", "kind": "hinged_door", "label": "870", "bounds_pdf_pts": [92.0, 95.0, 100.7, 96.5]},
        {"opening_id": "op_w1", "kind": "window", "label": "1200 x 1810 ASW", "bounds_pdf_pts": [55.0, 18.0, 73.1, 20.0]},
        {"opening_id": "op_w2", "kind": "window", "label": "1200 x 1810 ASW", "bounds_pdf_pts": [255.0, 18.0, 273.1, 20.0]},
    ]
    with fitz.open(pdf) as doc:
        page_words = doc[0].get_text("words")
    labeled = bind_nearest_opening_labels(openings, page_words, mm_per_pt=100.0)
    bound = bind_opening_wall_hosts(labeled, regions, mm_per_pt=100.0)
    audit = build_opening_completeness_audit(bound, mm_per_pt=100.0)
    by_id = {m["opening_id"]: m for m in audit["openings"]}
    # 870 hinged door keeps 870mm (NOT overwritten by nearby 2,100 x 1,000!)
    assert by_id["op_d1"]["takeoff_width_mm"] == pytest.approx(870.0, abs=1.0)
    # Identical 1200x1810 windows get distinct physical_location_keys & centroids
    assert by_id["op_w1"]["physical_location_key"] != by_id["op_w2"]["physical_location_key"]
    assert by_id["op_w1"]["centroid_pdf_pts"] != by_id["op_w2"]["centroid_pdf_pts"]


def test_ag19_ag20_independent_elevation_gables_and_complex_l_roof():
    """Complex L-shaped roof reconstructs multiple wings & valleys and stays provisional."""
    l_poly = Polygon([(0, 0), (140, 0), (140, 80), (60, 80), (60, 140), (0, 140)])
    recon = reconstruct_complex_roof_sections(
        l_poly,
        scale_m_per_pt=0.1,
        main_pitch_degrees=22.0,
        secondary_pitch_degrees=5.0,
        outdoor_covered_areas={"ALFRESCO": 18.0},
        gable_evidenced=True,
    )
    assert recon["geometry_authority"] == "PROVISIONAL_ENVELOPE_ESTIMATE"
    assert recon["quantity_authorized"] is False
    assert recon["primary_and_wing_count"] == 2
    assert recon["section_count"] == 3
    assert recon["valley_count"] == 2
    assert recon["total_valley_lm"] > 0.0
    assert recon["total_ridge_lm"] > 0.0
    assert recon["gables_kept_separate"] is True


def test_ag21_ag24_atomic_workspace_replace_tenant_isolation_and_publication_block(tmp_path):
    """Atomic workspace transaction rolls back on error, ratebook/signoff enforce tenant isolation, and publication stays blocked."""
    db = tmp_path / "workspace.db"
    con = sqlite3.connect(str(db))
    cols_ddl = ", ".join(f"{c} TEXT" for c in COMMERCIAL_FIELDS)
    con.execute("CREATE TABLE documents (id INTEGER PRIMARY KEY, workspace_id INTEGER)")
    con.execute("INSERT INTO documents(id, workspace_id) VALUES (10, 1)")
    con.execute(f"CREATE TABLE takeoff_rows (id INTEGER PRIMARY KEY AUTOINCREMENT, {cols_ddl})")
    # Seed an existing provisional row using canonical column names
    replace_ordered_review_rows(
        con,
        workspace_id=1,
        document_id=10,
        page_no=3,
        live_costing={
            "lines": [
                {"rate_key": "seed_tiles", "item": "Existing Row", "quantity": 10.0, "unit": "m2", "unit_rate": 50.0}
            ]
        },
        timestamp="2026-12-17T00:00:00Z",
    )

    # Invalid negative quantity must roll back atomically without deleting Existing Row!
    with pytest.raises(ValueError):
        replace_ordered_review_rows(
            con,
            workspace_id=1,
            document_id=10,
            page_no=3,
            live_costing={
                "lines": [
                    {"rate_key": "bad_line", "item": "Bad", "quantity": -5.0, "unit": "m2", "unit_rate": 10.0}
                ]
            },
            timestamp="2026-12-17T00:00:00Z",
        )
    remaining = con.execute("SELECT element FROM takeoff_rows WHERE workspace_id=1").fetchall()
    assert remaining == [("Existing Row",)]

    # Valid replace succeeds and populates canonical rows; publication authority MUST fail closed!
    inserted = replace_ordered_review_rows(
        con,
        workspace_id=1,
        document_id=10,
        page_no=3,
        live_costing={
            "lines": [
                {"rate_key": "tiles", "item": "Tiles", "quantity": 12.5, "unit": "m2", "unit_rate": 95.0}
            ]
        },
        timestamp="2026-12-17T00:00:00Z",
    )
    row_dict = dict(
        zip(
            COMMERCIAL_FIELDS,
            con.execute(f"SELECT {', '.join(COMMERCIAL_FIELDS)} FROM takeoff_rows WHERE workspace_id=1").fetchone(),
        )
    )
    con.close()
    assert inserted == 1
    pub_ok, pub_reason = takeoff_row_publishability(row_dict)
    assert pub_ok is False
    assert "ORDERED_REVIEW_ONLY" in pub_reason

    # Tenant isolation on ratebook paths + estimator sign-off
    sc_a = review_scope({"company_id": "acme", "username": "alice", "role": "estimator"})
    sc_b = review_scope({"company_id": "beta", "username": "bob", "role": "estimator"})
    assert sc_a is not None and sc_b is not None
    assert scoped_ratebook_path(sc_a, base=tmp_path) != scoped_ratebook_path(sc_b, base=tmp_path)
    # Local unauthenticated demo user MUST be rejected
    assert review_scope({"company_id": "acme", "username": "local", "role": "estimator"}) is None

    fp = review_fingerprint(
        document_id=10,
        workspace_id=1,
        page_index=2,
        source_sha="a" * 64,
        wall_sha="b" * 64,
        costing={"lines": [{"rate_key": "tiles", "quantity": 12.5, "unit": "m2", "unit_rate": 95.0, "line_total": 1187.5}]},
    )
    rb_db = scoped_ratebook_path(sc_a, base=tmp_path)
    record_estimator_signoff(
        source_sha256="a" * 64,
        wall_inventory_sha256=fp,
        estimator_name="Alice",
        approved=True,
        company_id=sc_a[0],
        user_id=sc_a[1],
        db_path=rb_db,
    )
    ok_so = get_estimator_signoff(
        source_sha256="a" * 64,
        wall_inventory_sha256=fp,
        company_id=sc_a[0],
        user_id=sc_a[1],
        db_path=rb_db,
    )
    assert ok_so["approved_for_quote"] is True
    assert ok_so["signoff_integrity_valid"] is True
    bad_so = get_estimator_signoff(
        source_sha256="a" * 64,
        wall_inventory_sha256=fp,
        company_id=sc_b[0],
        user_id=sc_b[1],
        db_path=rb_db,
    )
    assert bad_so["approved_for_quote"] is False
    assert bad_so["status"] == "REVIEW_ONLY_TENANT_MISMATCH"
