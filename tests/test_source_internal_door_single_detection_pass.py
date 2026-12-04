"""The internal door aperture review extracts swing barriers and cavity sliders ONCE (3Laurel task 19).

It used to call the inventory (which runs both detectors) and then run both detectors again on the same page.
The inventory now reads the review's detector results through a private entry; output must be identical.
"""
from __future__ import annotations

import pb_source_internal_door_aperture_review as review_mod
import pb_source_internal_door_completeness_shadow as inv_mod
from pb_source_internal_door_completeness_shadow import (
    _inspect_with_detections,
    inspect_source_internal_door_completeness,
)
from pb_source_internal_swing_room_barrier import detect_source_internal_swing_room_barriers
from pb_source_native_cavity_slider_jamb_shadow import match_source_native_cavity_sliders
from test_layered_wall_doorway_room_ring_shadow_v1 import robe_room, room

SHA = "ab" * 32


def _counting(monkeypatch, module, name, counts):
    real = getattr(module, name)

    def wrapped(*a, **k):
        counts[name] = counts.get(name, 0) + 1
        return real(*a, **k)

    monkeypatch.setattr(module, name, wrapped)


def test_aperture_review_runs_each_detector_once(monkeypatch):
    counts: dict[str, int] = {}
    for module in (review_mod, inv_mod):
        _counting(monkeypatch, module, "detect_source_internal_swing_room_barriers", counts)
        _counting(monkeypatch, module, "match_source_native_cavity_sliders", counts)
    review_mod.review_internal_door_apertures(
        robe_room(), [(150.0, 50.0, 160.0, 56.0, "CS")], (), page_index=0, expected_source_sha256=SHA,
    )
    assert counts == {"detect_source_internal_swing_room_barriers": 1, "match_source_native_cavity_sliders": 1}


def test_private_entry_equals_public_inventory_on_the_same_page():
    for rows in (room(), robe_room()):
        words = [(150.0, 50.0, 160.0, 56.0, "CS"), (150.0, 58.0, 170.0, 64.0, "820")]
        public = inspect_source_internal_door_completeness(rows, words, page_index=0)
        private = _inspect_with_detections(
            rows, words,
            detect_source_internal_swing_room_barriers(rows, words, page_index=0),
            tuple(match_source_native_cavity_sliders(rows, words, page_index=0)),
        )
        assert private == public
        assert private.to_dict() == public.to_dict()


def test_public_inventory_without_page_still_skips_cavity_geometry(monkeypatch):
    calls: list[int] = []
    monkeypatch.setattr(inv_mod, "match_source_native_cavity_sliders", lambda *a, **k: calls.append(1) or ())
    inspect_source_internal_door_completeness(room(), [(150.0, 50.0, 160.0, 56.0, "CS")])
    assert calls == []
