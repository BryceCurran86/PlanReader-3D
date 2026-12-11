"""Unit tests for universal 90-degree mitred corner-return two-face host lineage (AG69/AG70)."""
from __future__ import annotations

from pb_geometry_takeoff_model import MeasurementAuthorityType
from pb_migration_contracts import EvidenceResolutionStatus
import pb_opening_host_binding_authority as host
from pb_physical_wall_candidate_authority import PhysicalWallCandidateRecord
from pb_physical_wall_identity import PhysicalWallEquivalenceResolution, PhysicalWallIdentity
from pb_source_observation_authority import SourceObservationRecord
from pb_wall_room_topology_contracts import JunctionType, WallCandidate


OPENING = host._OpeningGeometry(
    origin=(100.0, 200.0),
    axis=(1.0, 0.0),
    normal=(0.0, 1.0),
    length=42.8,
    thickness=2.55,
)


def _obs(obs_id: str, raw_pid: str, line: tuple[float, float, float, float]) -> SourceObservationRecord:
    return SourceObservationRecord(
        observation_id=obs_id,
        document_id="doc-1",
        revision_id="rev-1",
        source_sha256="a" * 64,
        source_partition_id="page:1",
        page_id="1",
        viewport_id="page:1",
        observation_kind="vector_line",
        source_primitive_ref=f"visible:segment:{raw_pid}",
        raw_text=None,
        geometry=line,
        origin_kind="native_pdf_vector",
        derivation_parent_ids=(),
        producer_method="test",
        producer_version="1",
        producer_generation=1,
        snapshot_id="snap-1",
        observation_payload_sha256="b" * 64,
        status=EvidenceResolutionStatus.CORROBORATED,
    )


def _wall(
    wall_id: str,
    pts: tuple[tuple[float, float], ...],
    source_primitive_ids: tuple[str, ...],
) -> PhysicalWallCandidateRecord:
    wall = WallCandidate(
        candidate_id=wall_id,
        viewport_id="wall-source:page-1",
        representation="single_line",
        centerline_pts=pts,
        face_a_segment_ids=(f"edge:{wall_id}",),
        face_b_segment_ids=None,
        is_curved=False,
        curve_control_pts=None,
        thickness_m=None,
        thickness_authority=MeasurementAuthorityType.PROVISIONAL,
        length_m=None,
        end_node_ids=(f"node:{wall_id}:a", f"node:{wall_id}:b"),
        junction_types=(JunctionType.ENDPOINT, JunctionType.ENDPOINT),
        interior_exterior="unresolved",
        level_id=None,
        status=EvidenceResolutionStatus.CANDIDATE,
        confidence=0.9,
    )
    identity = PhysicalWallIdentity(
        wall_candidate_id=wall_id,
        viewport_id=wall.viewport_id,
        candidate_identity_id=f"candidate:{wall_id}",
        path_fingerprint=pts,
        source_primitive_ids=source_primitive_ids,
        edge_ids=(f"edge:{wall_id}",),
        status=EvidenceResolutionStatus.CORROBORATED,
    )
    return PhysicalWallCandidateRecord(
        wall_candidate_id=wall_id,
        wall_candidate=wall,
        physical_identity=identity,
    )


def _empty_equivalence() -> PhysicalWallEquivalenceResolution:
    return PhysicalWallEquivalenceResolution(
        scope_viewport_id="wall-source:page-1",
        representative_wall_ids=(),
        abstained_wall_ids=(),
        equivalence_groups=(),
        ambiguous_wall_ids=(),
        same_wall_ids=(),
        pair_classifications=(),
        blocking_reasons_by_wall_id={},
    )


def _base_opening_observations(
    *,
    right_outer_end: float = 147.48,
    right_inner_end: float = 144.93,
) -> tuple[SourceObservationRecord, ...]:
    y_neg = 200.0 - 1.275
    y_pos = 200.0 + 1.275
    return (
        _obs("obs_l_neg", "p_l_neg", (97.31, y_neg, 100.0, y_neg)),
        _obs("obs_r_neg", "p_r_neg", (142.8, y_neg, right_outer_end, y_neg)),
        _obs("obs_l_pos", "p_l_pos", (97.31, y_pos, 100.0, y_pos)),
        _obs("obs_r_pos", "p_r_pos", (142.8, y_pos, right_inner_end, y_pos)),
    )


def test_mitred_corner_return_resolves_corroborated_host_band() -> None:
    y_neg = 200.0 - 1.275
    y_pos = 200.0 + 1.275
    obs = _base_opening_observations()
    left_neg = _wall("wall_left_neg", ((80.0, y_neg), (100.0, y_neg)), ("p_l_neg",))
    left_pos = _wall("wall_left_pos", ((80.0, y_pos), (100.0, y_pos)), ("p_l_pos",))
    corner_outer = _wall(
        "wall_corner_outer",
        ((147.48, y_neg), (147.48, 240.0)),
        ("p_c_out_1", "p_c_out_2"),
    )
    corner_inner = _wall(
        "wall_corner_inner",
        ((144.93, y_pos), (144.93, 240.0)),
        ("p_c_in_1", "p_c_in_2"),
    )
    # Subset peer sharing only p_c_in_2 should be superseded by strict superset owner.
    subset_peer = _wall(
        "wall_corner_inner_subset",
        ((144.93, 220.0), (144.93, 260.0)),
        ("p_c_in_2",),
    )
    source_lines = {
        "p_c_out_1": (147.48, y_neg, 147.48, 212.0),
        "p_c_out_2": (147.48, 212.0, 147.48, 240.0),
        "p_c_in_1": (144.93, y_pos, 144.93, 212.0),
        "p_c_in_2": (144.93, y_pos, 144.93, 240.0),
    }

    res = host._resolve_two_face_mitred_corner_return_lineage_host_from_records(
        obs,
        (left_neg, left_pos, corner_outer, corner_inner, subset_peer),
        OPENING,
        _empty_equivalence(),
        source_lines,
    )
    assert res.status is EvidenceResolutionStatus.CORROBORATED
    assert host.TWO_FACE_SOURCE_LINEAGE_HOST_RESOLVED in res.reason_codes
    assert len(res.bands) == 1
    assert set(res.bands[0].member_ids) == {
        "wall_left_neg",
        "wall_left_pos",
        "wall_corner_outer",
        "wall_corner_inner",
    }


def test_mitred_corner_return_abstains_when_return_difference_not_wall_thickness() -> None:
    y_neg = 200.0 - 1.275
    y_pos = 200.0 + 1.275
    # Equal return lengths (0pt difference != 2.55pt thickness) -> not a 90° mitred corner.
    obs = _base_opening_observations(right_outer_end=145.0, right_inner_end=145.0)
    left_neg = _wall("wall_left_neg", ((80.0, y_neg), (100.0, y_neg)), ("p_l_neg",))
    left_pos = _wall("wall_left_pos", ((80.0, y_pos), (100.0, y_pos)), ("p_l_pos",))
    corner_outer = _wall("wall_corner_outer", ((145.0, y_neg), (145.0, 240.0)), ("p_c_out",))
    corner_inner = _wall("wall_corner_inner", ((145.0, y_pos), (145.0, 240.0)), ("p_c_in",))
    source_lines = {
        "p_c_out": (145.0, y_neg, 145.0, 240.0),
        "p_c_in": (145.0, y_pos, 145.0, 240.0),
    }

    res = host._resolve_two_face_mitred_corner_return_lineage_host_from_records(
        obs,
        (left_neg, left_pos, corner_outer, corner_inner),
        OPENING,
        _empty_equivalence(),
        source_lines,
    )
    assert res.status is EvidenceResolutionStatus.ABSTAINED
    assert not res.bands


def test_mitred_corner_return_abstains_when_perpendicular_turns_wrong_way() -> None:
    y_neg = 200.0 - 1.275
    y_pos = 200.0 + 1.275
    obs = _base_opening_observations()
    left_neg = _wall("wall_left_neg", ((80.0, y_neg), (100.0, y_neg)), ("p_l_neg",))
    left_pos = _wall("wall_left_pos", ((80.0, y_pos), (100.0, y_pos)), ("p_l_pos",))
    # Running in -y (away from the inner face) contradicts the mitred corner geometry.
    wrong_outer = _wall("wall_wrong_outer", ((147.48, y_neg), (147.48, 160.0)), ("p_c_out",))
    wrong_inner = _wall("wall_wrong_inner", ((144.93, y_pos), (144.93, 160.0)), ("p_c_in",))
    source_lines = {
        "p_c_out": (147.48, y_neg, 147.48, 160.0),
        "p_c_in": (144.93, y_pos, 144.93, 160.0),
    }

    res = host._resolve_two_face_mitred_corner_return_lineage_host_from_records(
        obs,
        (left_neg, left_pos, wrong_outer, wrong_inner),
        OPENING,
        _empty_equivalence(),
        source_lines,
    )
    assert res.status is EvidenceResolutionStatus.ABSTAINED
    assert not res.bands
