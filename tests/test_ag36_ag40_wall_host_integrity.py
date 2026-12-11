"""Tests for Pass 1 (AG36–AG40): missing internal walls, invented walls, exterior excursions, short piers & door hosts."""
from __future__ import annotations

from pathlib import Path

import pytest

from pb_migration_contracts import EvidenceResolutionStatus
from pb_universal_wall_host_integrity import (
    DoorHostCandidate,
    StructuralWallCandidate,
    WallHostIntegrityReceipt,
    audit_wall_and_door_host_integrity,
)
from tools import audit_no_job_specific_shared_rules as shared_audit

SHA = "a" * 64


def test_ag36_to_ag40_wall_excursion_pier_and_door_host_integrity():
    env = ((0.0, 0.0), (10.0, 0.0), (10.0, 8.0), (0.0, 8.0))
    w_ext = StructuralWallCandidate("w_ext", "cw_ext", "exterior", (0.0, 0.0), (10.0, 0.0), 0.14, (1,), True)
    w_int = StructuralWallCandidate("w_int", "cw_int", "internal", (4.0, 0.0), (4.0, 8.0), 0.11, (2,), True)
    # AG39: genuine short 0.25m pier / jamb flank preserved
    w_pier = StructuralWallCandidate("w_pier", "cw_pier", "pier", (4.0, 0.0), (4.25, 0.0), 0.11, (3,), True, True)
    # AG38: exterior nonstructural excursion (porch edge outside envelope) filtered
    w_porch = StructuralWallCandidate("w_porch", "cw_porch", "porch_edge", (12.0, 0.0), (14.0, 0.0), 0.05, (4,), False)
    # AG37: invented extra wall (no canonical ID or native paths) rejected
    w_ghost = StructuralWallCandidate("w_ghost", None, "internal", (2.0, 2.0), (3.0, 2.0), 0.11, (), False)
    # AG36: canonical internal wall missing from export
    cw_missing = StructuralWallCandidate("w_miss", "cw_missing", "internal", (7.0, 0.0), (7.0, 8.0), 0.11, (5,), True)

    d_ok = DoorHostCandidate("d1", "w_int", 1.5, 0.82, adjacent_pier_ids=("w_pier",))
    d_orphan = DoorHostCandidate("d_bad", "w_ghost", 0.1, 0.82)

    rec = audit_wall_and_door_host_integrity(
        source_sha256=SHA,
        canonical_internal_walls=(w_int, cw_missing),
        exported_walls=(w_ext, w_int, w_pier, w_porch, w_ghost),
        doors=(d_ok, d_orphan),
        canonical_wall_ids=("cw_ext", "cw_int", "cw_pier", "cw_porch", "cw_missing"),
        structural_envelope_ring_m=env,
    )
    assert rec.status == EvidenceResolutionStatus.ABSTAINED
    assert rec.missing_internal_wall_ids == ("cw_missing",)
    assert rec.invented_wall_ids == ("w_ghost",)
    assert rec.filtered_excursion_wall_ids == ("w_porch",)
    assert rec.preserved_short_pier_ids == ("w_pier",)
    assert rec.authenticated_door_ids == ("d1",)
    assert rec.unhosted_door_ids == ("d_bad",)

    # Clean inventory passes
    clean = audit_wall_and_door_host_integrity(
        source_sha256=SHA,
        canonical_internal_walls=(w_int,),
        exported_walls=(w_ext, w_int, w_pier),
        doors=(d_ok,),
        canonical_wall_ids=("cw_ext", "cw_int", "cw_pier"),
        structural_envelope_ring_m=env,
    )
    assert clean.status == EvidenceResolutionStatus.CANDIDATE
    assert clean.preserved_short_pier_ids == ("w_pier",)

    with pytest.raises(TypeError, match="producer-owned"):
        WallHostIntegrityReceipt(
            receipt_id="forged",
            source_sha256=SHA,
            status=EvidenceResolutionStatus.CANDIDATE,
            missing_internal_wall_ids=(),
            invented_wall_ids=(),
            filtered_excursion_wall_ids=(),
            preserved_short_pier_ids=(),
            authenticated_door_ids=(),
            unhosted_door_ids=(),
            retained_walls=(),
        )


def test_ag36_ag40_module_has_zero_job_specific_rules():
    p = Path("pb_universal_wall_host_integrity.py")
    assert shared_audit.audit_shared_source(p.read_text(encoding="utf-8"), filename=str(p)) == ()

def test_proximity_and_unregistered_paths_do_not_prove_wall_identity():
    from dataclasses import replace
    from pb_universal_wall_host_integrity import (
        detect_missing_internal_walls, reject_invented_walls, authenticate_door_wall_hosts,
    )
    wall = StructuralWallCandidate("w", "cw", "internal", (0., 0.), (4., 0.), .1, (7,), True)
    foreign = replace(wall, canonical_wall_id="other", native_path_ids=(8,))
    assert detect_missing_internal_walls((wall,), (foreign,)) == ("cw",)
    assert detect_missing_internal_walls((wall,), (replace(wall, native_path_ids=(8,)),)) == ("cw",)
    assert detect_missing_internal_walls((wall,), (wall,)) == ()
    assert reject_invented_walls((wall,))[0] == ()
    assert reject_invented_walls((replace(wall, native_path_ids=()),), canonical_wall_ids=("cw",))[0] == ()
    assert reject_invented_walls((wall,), canonical_wall_ids=("cw",))[0] == (wall,)
    door = DoorHostCandidate("d", "w", float("nan"), .8)
    assert authenticate_door_wall_hosts((door,), (wall,)) == ((), ("d",))
    assert authenticate_door_wall_hosts((replace(door, offset_along_wall_m=1.),), (wall, wall)) == ((), ("d",))
