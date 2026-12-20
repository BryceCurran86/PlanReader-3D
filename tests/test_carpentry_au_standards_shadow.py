"""Synthetic proof for Australian carpentry standards shadow pack.

Covers AS 4055 wind class, AS 1684 bracing units, continuous cyclone-rod
chains, AS 4440 SpeedBrace, and the review aggregator. Shadow guarantees only.
"""

from __future__ import annotations

from pb_source_as4055_wind_class_shadow import (
    SourceAs4055WindClassShadowAuthority,
    parse_as4055_wind_class,
)
from pb_source_as1684_wall_bracing_unit_shadow import (
    SourceAs1684WallBracingUnitShadowAuthority,
    parse_as1684_wall_bracing_unit,
)
from pb_source_as1684_cyclone_rod_tie_down_chain_shadow import (
    CHAIN_LINK_ORDER,
    SourceAs1684CycloneRodTieDownChainShadowAuthority,
    parse_as1684_cyclone_rod_tie_down_chain,
)
from pb_source_as4440_speedbrace_shadow import (
    SourceAs4440SpeedBraceShadowAuthority,
    parse_as4440_speedbrace,
)
from pb_cursor_carpentry_au_standards_review_shadow import (
    build_carpentry_au_standards_review_packet,
    carpentry_boq_holds_from_review,
)
import pb_carpentry_trade_authority as carpentry


def test_as4055_explicit_n3():
    res = parse_as4055_wind_class("SITE WIND CLASS N3 PER AS 4055")
    assert res is not None
    assert res["wind_class"] == "N3"
    assert res["region_kind"] == "non_cyclonic"


def test_as4055_explicit_c2():
    res = parse_as4055_wind_class("DESIGN WIND CLASS C2 CYCLONIC")
    assert res is not None
    assert res["wind_class"] == "C2"
    assert res["region_kind"] == "cyclonic"


def test_as4055_bare_finish_code_not_wind():
    assert parse_as4055_wind_class("FINISH CODE C2 RENDER") is None


def test_as4055_no_invented_default():
    assert parse_as4055_wind_class("TIMBER FRAMING SCHEDULE") is None


def test_as4055_conflict_abstains_to_unknown():
    res = parse_as4055_wind_class("WIND CLASS N2 / WIND CLASS C2 CONFLICT")
    assert res is not None
    assert res["wind_class"] == "UNKNOWN"
    assert "N2" in res["observed_classes"] and "C2" in res["observed_classes"]


def test_as1684_bracing_unit_with_capacity():
    text = "WALL BRACING UNIT BU-A1 PLYWOOD SHEET 2400 LG 6.4 KN/M"
    res = parse_as1684_wall_bracing_unit(text)
    assert res is not None
    assert res["bracing_system"] == "PLYWOOD_SHEET"
    assert res["length_m"] == 2.4
    assert res["capacity_kn_per_m"] == 6.4
    assert "BU" in res["unit_mark"]


def test_as1684_bracing_without_capacity_keeps_none():
    text = "BRACING PANEL METHOD A 1800 LG"
    res = parse_as1684_wall_bracing_unit(text)
    assert res is not None
    assert res["bracing_system"] == "METHOD_A"
    assert res["capacity_kn_per_m"] is None


def test_as1684_bracing_lookalike_negative():
    assert parse_as1684_wall_bracing_unit("STEEL CROSS BRACING GUSSET PLATE") is None


def test_cyclone_rod_incomplete_chain():
    text = "TRIPLE GRIP TRUSS TIE-DOWN AT HEEL"
    res = parse_as1684_cyclone_rod_tie_down_chain(text)
    assert res is not None
    assert res["continuous"] is False
    assert "bottom_plate_to_floor_or_slab" in res["missing_link_roles"]


def test_cyclone_rod_full_height_path():
    text = (
        "TD-01 FULL HEIGHT M12 CYCLONE ROD FROM TRUSS TIE-DOWN TRIPLE GRIP "
        "THROUGH TOP PLATE AND STUDS TO SLAB WITH WASHER; BATTEN AND ROOF SCREW PATH NOTED"
    )
    res = parse_as1684_cyclone_rod_tie_down_chain(text)
    assert res is not None
    assert res["rod_diameter_mm"] == 12.0
    assert "TD-01" in res["chain_id"] or "TD01" in res["chain_id"].replace("-", "")
    # Continuous only when every link role is evidenced.
    present = {link.link_role for link in res["links"]}
    assert "truss_or_rafter_to_top_plate" in present
    assert "bottom_plate_to_floor_or_slab" in present


def test_chain_link_order_stable():
    assert CHAIN_LINK_ORDER[0] == "roof_cladding_to_batten"
    assert CHAIN_LINK_ORDER[-1] == "bottom_plate_to_floor_or_slab"


def test_as4440_speedbrace_explicit_angle():
    text = "SPEEDBRACE BOTH SIDES OF RIDGE AT 45 DEG EVERY TRUSS WRAP TO TOP PLATE 12.5 M"
    res = parse_as4440_speedbrace(text)
    assert res is not None
    assert res["brace_system"] == "SPEEDBRACE"
    assert res["plan_angle_deg"] == 45.0
    assert res["both_sides_of_ridge"] is True
    assert res["crosses_every_truss"] is True
    assert res["end_fixing_note"] == "WRAP_AND_NAIL_TO_TOP_PLATE"
    assert res["length_m"] == 12.5


def test_as4440_speedbrace_no_invented_angle():
    text = "AS 4440 STEELBRACE TO TRUSS TOP CHORDS"
    res = parse_as4440_speedbrace(text)
    assert res is not None
    assert res["plan_angle_deg"] is None
    assert res["both_sides_of_ridge"] is None
    assert res["end_fixing_note"] == "UNKNOWN"


def test_review_packet_shadow_guarantees():
    callouts = [
        ("SITE WIND CLASS N3 PER AS 4055", (10.0, 10.0)),
        ("WALL BRACING UNIT BU-1 PLYWOOD 2400 LG 5.0 KN/M", (20.0, 20.0)),
        (
            "TD-1 M12 CYCLONE ROD TRIPLE GRIP FULL HEIGHT TO SLAB WITH WASHER; "
            "ROOF SCREW AND BATTEN PATH",
            (30.0, 30.0),
        ),
        ("SPEEDBRACE BOTH SIDES 45 DEG EVERY TRUSS WRAP TO TOP PLATE", (40.0, 40.0)),
        ("TRIPLE GRIP TRUSS TIE-DOWN 4.2 KN WIND CLASS N3", (50.0, 50.0)),
    ]
    packet = build_carpentry_au_standards_review_packet(callouts)
    assert packet.status == "CANDIDATE"
    assert packet.commercial_projection_allowed is False
    assert packet.takeoff_eligible is False
    assert packet.job_wind_class == "N3"
    assert len(packet.bracing_units) >= 1
    assert len(packet.speedbrace) >= 1
    assert len(packet.truss_connectors) >= 1
    payload = packet.to_dict()
    assert payload["takeoff_eligible"] is False
    assert payload["commercial_projection_allowed"] is False


def test_review_packet_holds_without_wind():
    callouts = [
        ("WALL BRACING UNIT BU-1 PLYWOOD 2400 LG", (1.0, 1.0)),
    ]
    packet = build_carpentry_au_standards_review_packet(callouts)
    holds = carpentry_boq_holds_from_review(packet)
    assert "as4055_wind_class_required" in holds


def test_authorities_dedup_and_cap():
    wind = SourceAs4055WindClassShadowAuthority()
    brace = SourceAs1684WallBracingUnitShadowAuthority()
    chain = SourceAs1684CycloneRodTieDownChainShadowAuthority()
    speed = SourceAs4440SpeedBraceShadowAuthority()
    dup = [
        ("WIND CLASS N2", (10.0, 10.0)),
        ("WIND CLASS N2", (10.1, 10.1)),
    ]
    assert len(wind.process_callouts(dup)) == 1
    assert len(brace.process_callouts([
        ("WALL BRACING UNIT BU-1 2400 LG", (1.0, 1.0)),
        ("WALL BRACING UNIT BU-1 2400 LG", (1.2, 1.0)),
    ])) == 1
    assert len(chain.process_callouts([
        ("CYCLONE ROD M12 TO SLAB", (2.0, 2.0)),
        ("CYCLONE ROD M12 TO SLAB", (2.1, 2.1)),
    ])) == 1
    assert len(speed.process_callouts([
        ("SPEEDBRACE 45 DEG", (3.0, 3.0)),
        ("SPEEDBRACE 45 DEG", (3.2, 3.0)),
    ])) == 1


def test_carpentry_roof_requires_source_spacing_or_count():
    base = dict(
        element_type="roof_frame",
        element_id="R1",
        description="roof",
        length_m=9.0,
        width_m=6.0,
        area_m2=54.0,
    )
    without = carpentry.calculate_roof_framing_items(carpentry.CarpentryElementSpec(**base))
    assert without == []

    with_spacing = carpentry.calculate_roof_framing_items(
        carpentry.CarpentryElementSpec(
            **base, truss_spacing_mm=900, batten_spacing_mm=900
        )
    )
    assert any(item.unit == "No." for item in with_spacing)
    assert any(item.unit == "lm" for item in with_spacing)

    with_count = carpentry.calculate_roof_framing_items(
        carpentry.CarpentryElementSpec(**base, explicit_truss_count=11)
    )
    nos = [item for item in with_count if item.unit == "No."]
    assert len(nos) == 1
    assert nos[0].quantity == 11.0


def test_wall_studs_abstain_without_source_spacing():
    area_only = carpentry.calculate_wall_framing_items(
        carpentry.CarpentryElementSpec(
            element_type="wall_frame",
            element_id="W1",
            description="wall",
            length_m=6.0,
            height_m=2.7,
            openings=[],
        )
    )
    assert len(area_only) == 2
    assert {item.unit for item in area_only} == {"m²", "lm"}
    assert all(item.unit != "No." for item in area_only)


def test_carpentry_bracing_and_rod_provisional_rows():
    brace = carpentry.calculate_as1684_bracing_items(
        carpentry.CarpentryElementSpec(
            element_type="wall_bracing",
            element_id="BU1",
            description="PLYWOOD_SHEET",
            length_m=2.4,
            wind_class="N3",
            source_page="S10",
        )
    )
    assert len(brace) == 1
    assert brace[0].quantity == 2.4
    assert brace[0].unit == "lm"
    assert brace[0].inclusion_status == "PROVISIONAL"

    rods = carpentry.calculate_as1684_tie_down_rod_items(
        carpentry.CarpentryElementSpec(
            element_type="cyclone_rod",
            element_id="TD1",
            description="hold-down",
            height_m=2.7,
            explicit_member_count=8,
            notes="M12",
            wind_class="C2",
            source_page="S10",
        )
    )
    assert len(rods) == 1
    assert rods[0].quantity == 8.0
    assert rods[0].unit == "No."
    assert rods[0].inclusion_status == "PROVISIONAL"

    assert carpentry.calculate_as1684_tie_down_rod_items(
        carpentry.CarpentryElementSpec(
            element_type="cyclone_rod",
            element_id="TD2",
            description="hold-down",
            height_m=2.7,
        )
    ) == []
