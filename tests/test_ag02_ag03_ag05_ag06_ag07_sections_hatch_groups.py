"""Tests for AG02, AG03, AG05, AG06, AG07:
- AG02 / AG07: section ring validation, shared divider receipts, commercial section validation
- AG06 / AG07: grouped open-plan floor & ceiling finish authority and quantity issuance
- AG05: legend-driven hatch-swatch binding, content-hashed receipts, finish legend categories
- AG03 / AG15: square-room two-axis figured RCP correspondence & strict registrar validation
"""
from __future__ import annotations

from dataclasses import replace
import hashlib

import fitz
import pytest
from shapely.geometry import box

from pb_authenticated_section_metric import (
    SectionMetric,
    allocate_authenticated_section_metrics,
)
from pb_commercial_section_quantity import (
    SectionFinishBinding,
    build_commercial_section_quantities,
)
from pb_geometry_takeoff_model import AuthorityStatus
from pb_migration_contracts import QuantityEvidence
from pb_open_plan_finish_group_authority import (
    build_grouped_open_plan_finish_quantities,
    resolve_open_plan_finish_groups,
)
from pb_source_legend_symbol_taxonomy_shadow import (
    LegendCategory,
    SourceLegendSymbolTaxonomyShadowAuthority,
)
from pb_source_rcp_ceiling_correspondence_registrar import (
    assign_ceiling_to_footprint,
    rcp_set_evidence,
    register_rcp_ceiling_correspondence,
)
from pb_source_wall_material_hatch_pattern_binding_shadow import (
    SourceWallMaterialHatchPatternBindingShadowAuthority,
    WallHatchType,
)


def _rect(x0, y0, x1, y1):
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


ROOT = dict(
    source_sha256="a" * 64,
    revision_id="rev-1",
    snapshot_id="snap-1",
    page_id="1",
    viewport_id="vp-1",
)


def _parent(family="floor_area", value=20.0, **overrides):
    kwargs = dict(
        quantity_id="parent-1",
        family=family,
        semantic_key=f"{family}:parent-1",
        value=value,
        unit="m2",
        input_entity_ids=("surface-1",),
        evidence_ids=("metric-1",),
        authority="documented_dimension",
        status=AuthorityStatus.FIRM.value,
        confidence=1.0,
        metadata=ROOT,
    )
    kwargs.update(overrides)
    return QuantityEvidence(**kwargs)


def _binding(key, bounds, *, family="floor_finish_area", receipts=None, definition_id="def-1", code="FT1", finish="porcelain tile"):
    return SectionFinishBinding(
        metric=SectionMetric(key, receipts or (f"boundary-{key}",), _rect(*bounds)),
        parent_quantity_id="parent-1",
        **ROOT,
        family=family,
        occurrence_id=f"occ-{key}",
        observation_id=f"obs-{key}",
        definition_id=definition_id,
        finish_code=code,
        semantic_finish=finish,
    )


# --- AG02 / AG07: Authenticated section metrics & commercial section quantities ---


def test_section_metric_accepts_closed_ring_and_rejects_bowtie():
    closed_parent = ((0, 0), (10, 0), (10, 10), (0, 10), (0, 0))
    closed_sec = SectionMetric("s1", ("b1",), ((0, 0), (5, 0), (5, 10), (0, 10), (0, 0)))
    areas, rem = allocate_authenticated_section_metrics(
        parent_ring=closed_parent, parent_area_m2=20.0, sections=(closed_sec,)
    )
    assert areas == (("s1", 10.0),)
    assert rem == pytest.approx(10.0)

    bowtie = SectionMetric("bad", ("b2",), ((0, 0), (10, 10), (10, 0), (0, 10)))
    with pytest.raises(ValueError):
        allocate_authenticated_section_metrics(
            parent_ring=closed_parent, parent_area_m2=20.0, sections=(bowtie,)
        )


def test_shared_divider_receipt_allowed_for_two_adjacent_sections_only():
    s1 = SectionMetric("s1", ("edge-w", "divider-mid"), _rect(0, 0, 4, 10))
    s2 = SectionMetric("s2", ("divider-mid", "edge-e"), _rect(4, 0, 10, 10))
    # Default fails closed
    with pytest.raises(ValueError):
        allocate_authenticated_section_metrics(
            parent_ring=_rect(0, 0, 10, 10), parent_area_m2=20.0, sections=(s1, s2)
        )
    # Explicit shared-divider policy allows exactly two boundary-touching sections
    areas, rem = allocate_authenticated_section_metrics(
        parent_ring=_rect(0, 0, 10, 10),
        parent_area_m2=20.0,
        sections=(s1, s2),
        allow_shared_divider_receipts=True,
    )
    assert areas == (("s1", 8.0), ("s2", 12.0))
    assert rem == pytest.approx(0.0)

    # Non-adjacent sections cannot share a divider receipt
    far_left = SectionMetric("a", ("div",), _rect(0, 0, 3, 10))
    far_right = SectionMetric("b", ("div",), _rect(7, 0, 10, 10))
    with pytest.raises(ValueError):
        allocate_authenticated_section_metrics(
            parent_ring=_rect(0, 0, 10, 10),
            parent_area_m2=20.0,
            sections=(far_left, far_right),
            allow_shared_divider_receipts=True,
        )

    # Three sections cannot all share the same divider receipt
    p1 = SectionMetric("p1", ("div",), _rect(0, 0, 5, 5))
    p2 = SectionMetric("p2", ("div",), _rect(5, 0, 10, 5))
    p3 = SectionMetric("p3", ("div",), _rect(0, 5, 10, 10))
    with pytest.raises(ValueError):
        allocate_authenticated_section_metrics(
            parent_ring=_rect(0, 0, 10, 10),
            parent_area_m2=20.0,
            sections=(p1, p2, p3),
            allow_shared_divider_receipts=True,
        )


@pytest.mark.parametrize(
    "field,bad_val",
    [
        ("value", True),
        ("value", float("nan")),
        ("confidence", 1.5),
        ("confidence", float("nan")),
        ("confidence", True),
        ("authority", " "),
    ],
)
def test_commercial_section_rejects_invalid_parent_scalars(field, bad_val):
    b = _binding("a", (0, 0, 4, 10))
    p = _parent()
    object.__setattr__(p, field, bad_val)
    with pytest.raises(ValueError):
        build_commercial_section_quantities(
            parent=p,
            parent_ring=_rect(0, 0, 10, 10),
            bindings=(b,),
            resolve_binding={"a": b}.get,
            parent_metric_receipt_id="metric-1",
        )


# --- AG06 / AG07: Grouped open-plan finish authority & quantity issuance ---


def test_grouped_open_plan_finish_quantities_conserve_area_for_floor_and_ceiling():
    a = _binding("prep-a", (0, 0, 4, 10), receipts=("b-w", "div-1"))
    b = _binding("prep-b", (4, 0, 10, 10), receipts=("div-1", "b-e"))
    reg = {x.metric.section_id: x for x in (a, b)}

    rows, rem = build_grouped_open_plan_finish_quantities(
        parent=_parent("floor_area", value=25.0),
        parent_ring=_rect(0, 0, 10, 10),
        bindings=(a, b),
        resolve_binding=reg.get,
        parent_metric_receipt_id="metric-1",
        allow_shared_divider_receipts=True,
    )
    assert len(rows) == 1
    assert rows[0].family == "floor_finish_area"
    assert rows[0].value == pytest.approx(25.0)
    assert rows[0].metadata["covers_parent"] is True
    assert rows[0].metadata["grouped_section_ids"] == ("prep-a", "prep-b")
    assert rem == pytest.approx(0.0)

    # Mixed materials emit two distinct group rows summing to parent without double-counting
    c = _binding("ceil-a", (0, 0, 4, 10), family="ceiling_lining", definition_id="d1", code="GRID", finish="grid tile")
    d = _binding("ceil-b", (4, 0, 10, 10), family="ceiling_lining", definition_id="d2", code="FPB", finish="flushset")
    creg = {x.metric.section_id: x for x in (c, d)}
    crows, crem = build_grouped_open_plan_finish_quantities(
        parent=_parent("ceiling_area", value=25.0),
        parent_ring=_rect(0, 0, 10, 10),
        bindings=(c, d),
        resolve_binding=creg.get,
        parent_metric_receipt_id="metric-1",
    )
    assert len(crows) == 2
    assert sorted(r.value for r in crows) == pytest.approx([10.0, 15.0])
    assert all(r.family == "ceiling_lining" and r.metadata["covers_parent"] is False for r in crows)
    assert crem == pytest.approx(0.0)


def test_open_plan_group_rejects_non_hex_sha_and_missing_parent_evidence():
    b = _binding("a", (0, 0, 4, 10))
    bad_meta = dict(ROOT, source_sha256="z" * 64)
    with pytest.raises(ValueError):
        resolve_open_plan_finish_groups(
            parent=_parent(metadata=bad_meta),
            parent_ring=_rect(0, 0, 10, 10),
            bindings=(b,),
            resolve_binding={"a": b}.get,
        )
    with pytest.raises(ValueError):
        resolve_open_plan_finish_groups(
            parent=_parent(evidence_ids=()),
            parent_ring=_rect(0, 0, 10, 10),
            bindings=(b,),
            resolve_binding={"a": b}.get,
        )


# --- AG05: Material hatch and legend recognition ---


def test_hatch_legend_swatch_binding_and_conflict_abstention():
    auth = SourceWallMaterialHatchPatternBindingShadowAuthority()
    swatches = [
        (WallHatchType.DIAGONAL_SINGLE, "T1", "Ceramic Floor Tile"),
        (WallHatchType.CROSS_HATCH_DIAMOND, "V1", "Sheet Vinyl"),
    ]
    rec = auth.bind_hatch_from_legend_swatch(
        surface_id="FLOOR_SEC_1",
        hatch_type=WallHatchType.DIAGONAL_SINGLE,
        legend_swatches=swatches,
        interior_lines_count=8,
        average_spacing_pt=4.0,
    )
    assert rec is not None
    assert rec.bound_material == "T1:Ceramic Floor Tile"
    assert rec.is_structural is False

    # Missing hatch pattern fails closed
    assert auth.bind_hatch_from_legend_swatch(
        surface_id="FLOOR_SEC_2",
        hatch_type=WallHatchType.STIPPLE_DOTS,
        legend_swatches=swatches,
    ) is None

    # Conflicting legend definitions for the same hatch pattern fail closed
    conflicting = swatches + [(WallHatchType.DIAGONAL_SINGLE, "T2", "Terrazzo")]
    assert auth.bind_hatch_from_legend_swatch(
        surface_id="FLOOR_SEC_3",
        hatch_type=WallHatchType.DIAGONAL_SINGLE,
        legend_swatches=conflicting,
    ) is None


def test_hatch_receipt_id_depends_on_content_and_rejects_duplicate_wall_ids():
    auth = SourceWallMaterialHatchPatternBindingShadowAuthority()
    b1 = auth.bind_wall_hatch(wall_id="W1", hatch_type=WallHatchType.SOLID_FILL)
    b2 = auth.bind_wall_hatch(wall_id="W1", hatch_type=WallHatchType.DIAGONAL_SINGLE)
    r1 = auth.compile_hatch_binding_receipt(
        document_id="DOC", revision_id="R1", source_sha256="a" * 64, bindings=[b1]
    )
    r2 = auth.compile_hatch_binding_receipt(
        document_id="DOC", revision_id="R1", source_sha256="a" * 64, bindings=[b2]
    )
    assert r1.receipt_id != r2.receipt_id

    with pytest.raises(ValueError, match="duplicate wall_id"):
        auth.compile_hatch_binding_receipt(
            document_id="DOC", revision_id="R1", source_sha256="a" * 64, bindings=[b1, b2]
        )


def test_legend_taxonomy_finish_categories_and_conflict_resolution():
    auth = SourceLegendSymbolTaxonomyShadowAuthority()
    vp_floor = auth.register_legend_viewport(
        sheet_id="A101",
        bbox=(600.0, 10.0, 800.0, 200.0),
        category=LegendCategory.FLOOR_FINISHES,
        symbols=[("FT1", "Porcelain Tile 600x600", (610.0, 20.0, 630.0, 40.0))],
    )
    vp_ceil = auth.register_legend_viewport(
        sheet_id="A102",
        bbox=(600.0, 10.0, 800.0, 200.0),
        category=LegendCategory.CEILING_FINISHES,
        symbols=[("C1", "Flush Set Plasterboard", (610.0, 20.0, 630.0, 40.0))],
    )
    resolved = auth.resolve_finish_code_from_legend("ft1", [vp_floor, vp_ceil], category=LegendCategory.FLOOR_FINISHES)
    assert resolved is not None and resolved.description == "Porcelain Tile 600x600"

    # Conflicting legend viewport for same code fails closed
    vp_conflict = auth.register_legend_viewport(
        sheet_id="A103",
        bbox=(600.0, 10.0, 800.0, 200.0),
        category=LegendCategory.FLOOR_FINISHES,
        symbols=[("FT1", "Carpet Tile", (610.0, 20.0, 630.0, 40.0))],
    )
    assert auth.resolve_finish_code_from_legend("FT1", [vp_floor, vp_conflict]) is None

    # Conflicting code within single viewport raises ValueError
    with pytest.raises(ValueError, match="conflicting legend description"):
        auth.register_legend_viewport(
            sheet_id="A104",
            bbox=(600.0, 10.0, 800.0, 200.0),
            category=LegendCategory.FLOOR_FINISHES,
            symbols=[
                ("FT1", "Tile A", (610.0, 20.0, 630.0, 40.0)),
                ("FT1", "Tile B", (610.0, 50.0, 630.0, 70.0)),
            ],
        )


# --- AG03 / AG15: Square-room two-axis figured RCP correspondence ---


def _square_room_pdf() -> bytes:
    dx, dy = 20.0, 15.0
    rooms = [(100, 100, 280, 280), (300, 100, 450, 240)]
    doc = fitz.open()
    rcp = doc.new_page(width=1000, height=700)
    for x0, y0, x1, y1 in rooms:
        t = 5.0
        for r in ((x0 - t, y0 - t, x1 + t, y0), (x0 - t, y1, x1 + t, y1 + t), (x0 - t, y0, x0, y1), (x1, y0, x1 + t, y1)):
            rcp.draw_rect(fitz.Rect(*r), color=None, fill=(0, 0, 0))
    rcp.insert_text((800, 600), "REFLECTED CEILING PLAN", fontsize=6)
    rcp.insert_text((800, 612), "SCALE 1:50", fontsize=6)
    rcp.insert_text((800, 100), "CEILING MATERIAL LEGEND", fontsize=6)
    rcp.insert_text((800, 115), "FPB FLUSHSET PLASTER BOARD", fontsize=6)
    rcp.insert_text((170, 180), "FPB", fontsize=6)
    rcp.insert_text((169, 189), "2700", fontsize=6)
    rcp.insert_text((360, 160), "FPB", fontsize=6)
    rcp.insert_text((359, 169), "2700", fontsize=6)

    plan = doc.new_page(width=1000, height=700)
    plan.insert_text((800, 612), "SCALE 1:50", fontsize=6)
    for x0, y0, x1, y1 in rooms:
        for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
            plan.draw_line((a[0] + dx, a[1] + dy), (b[0] + dx, b[1] + dy), color=(0, 0, 0), width=0.48)

    def _tick(p, x, y):
        p.draw_line((x - 2.9, y + 2.9), (x + 2.9, y - 2.9), color=(0, 0, 0), width=0.96)

    # 180 pt at 1:50 = 3175 mm in BOTH X and Y (square room!)
    y = 300 + dy
    plan.draw_line((100 + dx, y), (280 + dx, y), color=(0, 0, 0), width=0.48)
    _tick(plan, 100 + dx, y)
    _tick(plan, 280 + dx, y)
    plan.insert_text((180 + dx, y - 2), "3175", fontsize=6)

    x = 70 + dx
    plan.draw_line((x, 100 + dy), (x, 280 + dy), color=(0, 0, 0), width=0.48)
    _tick(plan, x, 100 + dy)
    _tick(plan, x, 280 + dy)
    plan.insert_text((x - 2, 190 + dy), "3175", fontsize=6, rotate=90)
    return doc.tobytes()


def test_square_room_rcp_correspondence_preserves_two_axis_figured_ids():
    payload = _square_room_pdf()
    sha = hashlib.sha256(payload).hexdigest()
    room = (120.0, 115.0, 300.0, 295.0)
    rec = register_rcp_ceiling_correspondence(
        document_id="doc",
        revision_id="rev",
        source_sha256=sha.upper(),  # case-insensitive SHA accepted
        snapshot_id="snap",
        canonical_ceiling_id="ceil:sq",
        physical_room_id="room:sq",
        canonical_room_id="room:sq",
        source_room_face_record_id="face:sq",
        target_page_id="2",
        target_viewport_id="vp",
        room_polygon_pdf_pts=list(box(*room).exterior.coords),
        source_bytes=payload,
    )
    assert rec is not None
    assert rec.figured_dimension_ids == ("dim_h_3175", "dim_v_3175")
    assert len(rec.figured_dimension_ids) == 2

    # Invalid target_page_id and bool footprint_area_m2 fail closed
    assert register_rcp_ceiling_correspondence(
        document_id="doc",
        revision_id="rev",
        source_sha256=sha,
        snapshot_id="snap",
        canonical_ceiling_id="ceil:sq2",
        physical_room_id="room:sq2",
        canonical_room_id="room:sq2",
        source_room_face_record_id="face:sq2",
        target_page_id="bad_page",
        target_viewport_id="vp",
        room_polygon_pdf_pts=list(box(*room).exterior.coords),
        source_bytes=payload,
    ) is None

    ev = rcp_set_evidence(payload)
    bad = assign_ceiling_to_footprint(
        ev, target_page_no=2, room_polygon_pdf_pts=list(box(*room).exterior.coords), footprint_area_m2=True
    )
    assert bad.status == "ABSTAINED" and bad.reason == "invalid_footprint_area_m2"
