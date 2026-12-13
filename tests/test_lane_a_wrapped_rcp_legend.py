"""Unexecuted Lane A regression cases: original legend layout, not quantity proof."""
from pb_source_rcp_closed_ceiling_region_producer import defined_codes


def _word(text, x, y, block, line, ordinal):
    return (x, y, x + max(8, len(text)*5), y+8, text, block, line, ordinal)


def _legend(*, description_block=2, description_line=1):
    return [
        _word("LEGEND", 20, 10, 1, 0, 0),
        _word("ABCD", 20, 25, 2, 0, 0),
        _word("WET", 20, 40, description_block, description_line, 0),
        _word("AREA", 42, 40, description_block, description_line, 1),
        _word("PLASTERBOARD", 72, 40, description_block, description_line, 2),
    ]


def test_wrapped_native_ceiling_legend_definition():
    codes = defined_codes(_legend())
    assert codes["ABCD"] == "WET AREA PLASTERBOARD"
    assert "WET" not in codes


def test_unrelated_native_block_cannot_supply_description():
    assert "ABCD" not in defined_codes(_legend(description_block=3))


def test_missing_original_line_cannot_supply_description():
    assert "ABCD" not in defined_codes(_legend(description_line=2))


def test_competing_wrapped_material_definitions_abstain():
    words = _legend() + [
        _word("ABCD", 20, 55, 3, 0, 0),
        _word("FIBRE", 20, 70, 3, 1, 0),
        _word("CEMENT", 52, 70, 3, 1, 1),
    ]
    assert "ABCD" not in defined_codes(words)
