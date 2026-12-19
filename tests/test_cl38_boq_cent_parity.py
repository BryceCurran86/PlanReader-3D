"""CL38: every BOQ line's printed quantity x unit rate equals its total to the cent."""
from __future__ import annotations

import csv
import io
from decimal import ROUND_HALF_UP, Decimal

from pb_residential_roof_exterior_costing import (
    compute_live_trade_costing,
    export_priced_boq_csv,
)


def _cents(x) -> Decimal:
    return Decimal(str(x)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def test_printed_quantity_times_rate_is_the_line_total_including_waste():
    roof_ext = {
        "roof_and_drainage": {
            # Quantities with a 4th decimal and a waste allowance, where the old
            # 4-dp pricing drifted from the printed 3-dp quantity.
            "sloped_main_roof_sheeting_area_m2": 123.4567,
            "eaves_soffit_area_m2": 7.8049,
            "fascia_lm": 18.4449,
            "gutter_lm": 18.4451,
            "downpipe_count": 2,
        }
    }
    cost = compute_live_trade_costing(
        {}, roof_exterior=roof_ext,
        rate_overrides={"fascia": 25.37, "gutters": 22.19},
        lms_splits={"gutters": {"waste_pct": 7.5}},
    )
    assert cost["lines"]
    for ln in cost["lines"]:
        assert _cents(Decimal(str(ln["effective_quantity"])) * Decimal(str(ln["unit_rate"]))) == _cents(ln["line_total"])
    assert sum(_cents(ln["line_total"]) for ln in cost["lines"]) == _cents(cost["subtotal_ex_gst"])
    rows = [r for r in csv.reader(io.StringIO(export_priced_boq_csv(cost))) if r and r[0]][1:]
    for r in rows:
        assert _cents(Decimal(str(r[2])) * Decimal(r[4])) == _cents(r[5]), r
    gutters = next(r for r in rows if r[0] == "gutters")
    assert Decimal(gutters[2]) == Decimal("19.828")  # 18.4451 m + 7.5 % waste, priced quantity
