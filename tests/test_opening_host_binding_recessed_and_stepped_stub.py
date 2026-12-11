"""Unit tests for stepped reveal-stub and recessed double-mitred corner-return host lineage (AG70/AG72)."""
from __future__ import annotations

from pb_geometry_takeoff_model import MeasurementAuthorityType
from pb_migration_contracts import EvidenceResolutionStatus
import pb_opening_host_binding_authority as host
from pb_physical_wall_candidate_authority import PhysicalWallCandidateRecord
from pb_physical_wall_identity import PhysicalWallEquivalenceResolution, PhysicalWallIdentity
from pb_source_observation_authority import SourceObservationRecord
from pb_wall_room_topology_contracts import JunctionType, WallCandidate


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


def test_stepped_reveal_stub_collinear_continuation_resolves_host_band() -> None:
    opening = host._OpeningGeometry(
        origin=(100.0, 200.0),
        axis=(1.0, 0.0),
        normal=(0.0, 1.0),
        length=24.66,
        thickness=3.12,
    )
    obs = (
        _obs("o_ln", "s_ln", (98.87, 198.44, 100.0, 198.44)),
        _obs("o_rn", "s_rn", (124.66, 198.44, 125.80, 198.44)),
        _obs("o_lp", "s_lp", (98.87, 201.56, 100.0, 201.56)),
        _obs("o_rp", "s_rp", (124.66, 201.56, 125.80, 201.56)),
    )
    # Left side has short 1.70pt jamb-reveal block [97.17, 98.87] not owned by W4,
    # followed by collinear W4 wall faces [94.33, 96.88].
    w_ln = _wall("w_ln", ((94.33, 198.72), (96.88, 198.72)), ("p_ln",))
    w_lp = _wall("w_lp", ((94.33, 201.28), (96.88, 201.28)), ("p_lp",))
    w_rn = _wall("w_rn", ((125.80, 198.72), (142.0, 198.72)), ("p_rn",))
    w_rp = _wall("w_rp", ((125.80, 201.28), (142.0, 201.28)), ("p_rp",))
    source_lines = {
        "j_ln": (97.17, 198.72, 98.87, 198.72),
        "j_lp": (97.17, 201.28, 98.87, 201.28),
        "p_ln": (94.33, 198.72, 96.88, 198.72),
        "p_lp": (94.33, 201.28, 96.88, 201.28),
        "p_rn": (125.80, 198.72, 142.0, 198.72),
        "p_rp": (125.80, 201.28, 142.0, 201.28),
    }

    res = host._resolve_two_face_reveal_stub_flank_lineage_host_from_records(
        obs, (w_ln, w_lp, w_rn, w_rp), opening, _empty_equivalence(), source_lines
    )
    assert res.status is EvidenceResolutionStatus.CORROBORATED
    assert host.TWO_FACE_SOURCE_LINEAGE_HOST_RESOLVED in res.reason_codes
    assert set(res.bands[0].member_ids) == {"w_ln", "w_lp", "w_rn", "w_rp"}


def test_recessed_double_mitred_corner_return_resolves_host_band() -> None:
    opening = host._OpeningGeometry(
        origin=(100.0, 200.0),
        axis=(0.0, 1.0),
        normal=(-1.0, 0.0),
        length=34.02,
        thickness=2.55,
    )
    obs = (
        _obs("o_ln", "s_ln", (101.28, 199.15, 101.28, 200.0)),
        _obs("o_rn", "s_rn", (101.28, 234.02, 101.28, 234.87)),
        _obs("o_lp", "s_lp", (98.72, 199.15, 98.72, 200.0)),
        _obs("o_rp", "s_rp", (98.72, 234.02, 98.72, 234.87)),
    )
    # Inner face at x=100.99 (off=-0.99), outer face at x=98.44 (off=+1.56),
    # turning in +x (turn_sign=-1.0 along normal=(-1,0)) on BOTH sides.
    w_lin = _wall("w_lin", ((100.99, 198.16), (140.0, 198.16)), ("c_lin",))
    w_lout = _wall("w_lout", ((98.44, 195.61), (140.0, 195.61)), ("c_lout",))
    w_rin = _wall("w_rin", ((100.99, 235.86), (115.0, 235.86)), ("c_rin",))
    w_rout = _wall("w_rout", ((98.44, 238.41), (115.0, 238.41)), ("c_rout",))
    source_lines = {
        "r_lin": (100.99, 198.16, 100.99, 199.15),
        "r_lout": (98.44, 195.61, 98.44, 199.15),
        "r_rin": (100.99, 234.87, 100.99, 235.86),
        "r_rout": (98.44, 234.87, 98.44, 238.41),
        "c_lin": (100.99, 198.16, 140.0, 198.16),
        "c_lout": (98.44, 195.61, 140.0, 195.61),
        "c_rin": (100.99, 235.86, 115.0, 235.86),
        "c_rout": (98.44, 238.41, 115.0, 238.41),
    }

    res = host._resolve_two_face_recessed_corner_return_lineage_host_from_records(
        obs, (w_lin, w_lout, w_rin, w_rout), opening, _empty_equivalence(), source_lines
    )
    assert res.status is EvidenceResolutionStatus.CORROBORATED
    assert host.TWO_FACE_SOURCE_LINEAGE_HOST_RESOLVED in res.reason_codes
    assert set(res.bands[0].member_ids) == {"w_lin", "w_lout", "w_rin", "w_rout"}


def test_recessed_double_mitred_corner_abstains_on_opposing_turn_directions() -> None:
    opening = host._OpeningGeometry(
        origin=(100.0, 200.0),
        axis=(0.0, 1.0),
        normal=(-1.0, 0.0),
        length=34.02,
        thickness=2.55,
    )
    obs = (
        _obs("o_ln", "s_ln", (101.28, 199.15, 101.28, 200.0)),
        _obs("o_rn", "s_rn", (101.28, 234.02, 101.28, 234.87)),
        _obs("o_lp", "s_lp", (98.72, 199.15, 98.72, 200.0)),
        _obs("o_rp", "s_rp", (98.72, 234.02, 98.72, 234.87)),
    )
    # Right side swaps outer/inner so it turns in the opposite direction (-x vs +x).
    w_lin = _wall("w_lin", ((100.99, 198.16), (140.0, 198.16)), ("c_lin",))
    w_lout = _wall("w_lout", ((98.44, 195.61), (140.0, 195.61)), ("c_lout",))
    w_rin = _wall("w_rin", ((98.44, 235.86), (60.0, 235.86)), ("c_rin",))
    w_rout = _wall("w_rout", ((100.99, 238.41), (60.0, 238.41)), ("c_rout",))
    source_lines = {
        "r_lin": (100.99, 198.16, 100.99, 199.15),
        "r_lout": (98.44, 195.61, 98.44, 199.15),
        "r_rin": (98.44, 234.87, 98.44, 235.86),
        "r_rout": (100.99, 234.87, 100.99, 238.41),
        "c_lin": (100.99, 198.16, 140.0, 198.16),
        "c_lout": (98.44, 195.61, 140.0, 195.61),
        "c_rin": (98.44, 235.86, 60.0, 235.86),
        "c_rout": (100.99, 238.41, 60.0, 238.41),
    }

    res = host._resolve_two_face_recessed_corner_return_lineage_host_from_records(
        obs, (w_lin, w_lout, w_rin, w_rout), opening, _empty_equivalence(), source_lines
    )
    assert res.status is EvidenceResolutionStatus.ABSTAINED
    assert not res.bands
