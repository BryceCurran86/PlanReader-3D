"""The exterior audit preserves every unresolved source band, without authority."""
from types import SimpleNamespace

from shapely.geometry import box

import pb_source_outer_house_continuity_shadow as roles
from pb_new_exterior_wall_preflight import _outside_wall_band_census


def test_census_preserves_all_bands_and_composite_local_owners(monkeypatch):
    # More than the legacy 32-owner sample, with two distinct bands sharing
    # a primary path. Native ownership is not a unique band identity.
    bands = [
        SimpleNamespace(
            path_index=i // 2,
            native_path_indices=lambda i=i: (i // 2, 1000 + i),
            polygon=box(i * 3, 0, i * 3 + 2, 1),
        )
        for i in range(80)
    ]
    monkeypatch.setattr(
        roles, "classify_outside_envelope_role",
        lambda band, drawings, words: (
            roles.ROLE_UNPROVEN, "outside_structural_ink_not_droppable",
        ),
    )

    rows = _outside_wall_band_census(
        bands, (), (), disposition="unresolved_veto",
    )
    assert len(rows) == len(bands)
    assert [row.band_index for row in rows] == list(range(len(bands)))
    assert rows[0].primary_native_path_id == rows[1].primary_native_path_id
    assert rows[0].native_path_ids != rows[1].native_path_ids
    assert rows[79].native_path_ids == (39, 1079)
    assert rows[79].bounds_pdf_pts == (237., 0., 239., 1.)
    for row in rows:
        payload = row.to_dict()
        assert payload["disposition"] == "unresolved_veto"
        assert payload["physical_wall_authenticated"] is False
        assert payload["measurement_authorized"] is False


def test_census_empty_and_existing_detached_gate(monkeypatch):
    assert _outside_wall_band_census(
        [], (), (), disposition="unresolved_veto",
    ) == ()
    band = SimpleNamespace(
        path_index=3, native_path_indices=lambda: (3,),
        polygon=box(0, 0, 1, 1),
    )
    monkeypatch.setattr(
        roles, "classify_outside_envelope_role",
        lambda *args: (roles.ROLE_UNPROVEN, "existing_gate_only"),
    )
    row, = _outside_wall_band_census(
        [band], (), (), disposition="detached_by_existing_gate",
    )
    assert row.to_dict()["existing_source_role"] == roles.ROLE_UNPROVEN
    assert row.to_dict()["measurement_authorized"] is False
