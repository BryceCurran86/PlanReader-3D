"""T-junction extension requires source-positive transverse wall faces."""
import pytest
from pb_next_wall_ring_preview import _opposing_t_junction_span


@pytest.mark.parametrize("horiz", [True, False])
@pytest.mark.parametrize("sign", [-1, 1])
def test_two_perpendicular_native_termination_faces_prove_t_junction(horiz, sign):
    ext = (0, horiz, 100., 0., 100.)
    opp = 100. + sign * 10
    a, b = sorted((opp, opp + sign * 40))
    strokes = [ext, (1, horiz, opp, 0., 45.), (2, horiz, opp, 55., 100.),
               (3, not horiz, 45., a, b), (4, not horiz, 55., a, b)]
    assert _opposing_t_junction_span(ext, opp, strokes, horiz) == (0., 100., (1, 2, 3, 4))
    assert _opposing_t_junction_span(ext, opp, strokes[:3], horiz) is None
    assert _opposing_t_junction_span(ext, opp, strokes[:4], horiz) is None
    wrong_a, wrong_b = sorted((opp, opp - sign * 40))
    wrong_side = strokes[:3] + [(3, not horiz, 45., wrong_a, wrong_b),
                                (4, not horiz, 55., wrong_a, wrong_b)]
    assert _opposing_t_junction_span(ext, opp, wrong_side, horiz) is None


def test_no_terminal_extrapolation_without_opposing_native_face():
    ext = (0, True, 100., 0., 100.)
    assert _opposing_t_junction_span(ext, 110., [ext, (1, True, 110., 0., 94.)], True) is None


def test_contiguous_opposing_faces_preserve_source_path_ids():
    ext = (0, True, 100., 0., 100.)
    strokes = [ext, (1, True, 110., 0., 50.), (2, True, 110., 50., 100.)]
    assert _opposing_t_junction_span(ext, 110., strokes, True) == (0., 100., (1, 2))
