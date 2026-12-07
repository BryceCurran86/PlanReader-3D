from dataclasses import replace
from unittest.mock import Mock
from pb_new_exterior_wall_preflight import SourceNativeOuterWallAttempt
from pb_new_source_trace_preview import _draw_unsealed_preflight_ring


def test_rejected_closed_component_is_visible_without_measurement_authority():
    attempt = SourceNativeOuterWallAttempt('ABSTAINED', 'source_exterior_other_wall_ink_outside_candidate', diagnostic_unsealed_ring_pdf_pts=((0,0),(10,0),(10,10),(0,10),(0,0)))
    canvas = Mock()
    assert _draw_unsealed_preflight_ring(canvas, attempt)
    assert not attempt.polygon_pdf_pts and not attempt.measurement_authorized
    canvas.draw_polyline.assert_called_once()
    assert not _draw_unsealed_preflight_ring(canvas, replace(attempt, reason='source_party_wall_is_internal_not_building_outer_boundary'))
    assert not _draw_unsealed_preflight_ring(canvas, replace(attempt, measurement_authorized=True))
