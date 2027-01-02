"""The country an estimate is for: its money, tax, measurements, dates and paper.

Everything is measured, priced and saved in metric, and only shown or printed in feet where the country builds in feet, so a job never changes
when its country does. Australia is the default, and for Australia every function here gives back exactly what it was given.
"""
from __future__ import annotations

import re
import sys
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from functools import wraps
from typing import Any, Optional

from pb_imperial_sheets import feet_and_inches
from pb_overseas_room_names import on_the_plan


@dataclass(frozen=True)
class Region:
    code: str
    name: str
    currency: str
    symbol: str
    tax: str
    tax_percent: float            # where a new quote starts; 0 where only the company can know
    business_number: str
    feet: bool = False
    letter_paper: bool = False
    tax_note: str = ""


AUSTRALIA = Region("AU", "Australia", "AUD", "$", "GST", 10.0, "ABN")
REGIONS = {r.code: r for r in (
    AUSTRALIA,
    Region("NZ", "New Zealand", "NZD", "$", "GST", 15.0, "NZBN"),
    Region("GB", "United Kingdom", "GBP", "\u00a3", "VAT", 20.0, "Company number",
           tax_note="20% is the standard rate. New homes and some conversions can be 0% or 5%. Check the rate for each job."),
    Region("CA", "Canada", "CAD", "$", "GST/HST", 0.0, "Business number", feet=True, letter_paper=True,
           tax_note="Enter the rate for your province: for example 13 for Ontario, 15 for the Atlantic provinces except Nova Scotia at 14, 5 for Alberta."),
    Region("US", "United States", "USD", "$", "sales tax", 0.0, "EIN", feet=True, letter_paper=True,
           tax_note="Sales tax is different in every state and city. Enter your own rate if you add it to the price."))}

_REGION: ContextVar[Region] = ContextVar("region_of_the_job", default=AUSTRALIA)
_ROOMS: ContextVar[Mapping[str, str]] = ContextVar("room_names_on_the_plan", default={})


def region_for(code: Any, *, feet: Optional[bool] = None) -> Region:
    region = REGIONS.get(str(code or "").strip().upper(), AUSTRALIA)
    return region if feet is None or region.code == "AU" else replace(region, feet=feet)


def current() -> Region:
    return _REGION.get()


def set_region(region: Region) -> None:
    """For the rest of this screen. Every screen sets it again before it shows anything."""
    _REGION.set(region)
    _ROOMS.set({})


@contextmanager
def working_in(region: Region) -> Iterator[None]:
    token = _REGION.set(region)
    try:
        yield
    finally:
        _REGION.reset(token)


def region_of_costing(costing: Mapping[str, Any]) -> Region:
    """The country a saved price is for, by its money: no two share one."""
    return next((r for r in REGIONS.values() if r.currency == costing.get("currency")), AUSTRALIA)


def for_the_editor() -> Optional[dict[str, Any]]:
    """What a published house tells the 3D editor about its country. Nothing for Australia, which is what the editor starts from."""
    region = current()
    return None if region.code == "AU" else {"code": region.code, "feet": region.feet, "rooms": dict(_ROOMS.get())}


def show_rooms_of(report: Mapping[str, Any]) -> None:
    """Name the rooms as this report's plan does: the reading calls a closet a robe."""
    _ROOMS.set(dict(report.get("room_names_on_plan") or {}))


def company_region(bridge: Any, company: Optional[int]) -> Optional[Region]:
    """The country the company chose in JobHub, or None when it never did."""
    if company is None or not bridge or "organization_settings" not in set(bridge.table_names()):
        return None
    rows = bridge.query("SELECT setting_value FROM organization_settings WHERE organization_id=? AND setting_key='business_country'", (int(company),))
    code = str((rows[0]["setting_value"] if rows else "") or "").strip().upper()
    return REGIONS.get(code)


# ---- measurements ---------------------------------------------------------------------------------------------------------------------

SQ_FT, FEET, CU_YD = 10.763910417, 3.280839895, 1.307950619
_UNITS = {"m\u00b2": ("sq ft", SQ_FT), "m2": ("sq ft", SQ_FT), "sqm": ("sq ft", SQ_FT), "lm": ("lin ft", FEET), "m": ("ft", FEET), "m\u00b3": ("cu yd", CU_YD),
          "m3": ("cu yd", CU_YD), "kg": ("lb", 2.204622622), "l": ("gal", 0.264172052)}


def tax_rate(saved: Any) -> float:
    """The tax on a saved price. 0% is a real rate: only a missing one starts at the country's."""
    return float(saved) if _is_number(saved) else current().tax_percent


def starting_rate(known: Mapping[str, Any]) -> float:
    """PlanReader's own price for a line, which is an Australian one. Elsewhere a line has no price until the company gives it one."""
    return float(known.get("rate") or 0.0) if current().code == "AU" else 0.0


def measure(quantity: Any, unit: Any) -> tuple[Any, Any]:
    """A metric quantity and its unit as the country measures them. "12 No." is twelve everywhere."""
    to = _UNITS.get(str(unit or "").strip().lower()) if current().feet else None
    if not to:
        return quantity, unit
    return (round(float(quantity) * to[1], 4) if _is_number(quantity) else quantity), to[0]


def rate(amount: Any, unit: Any) -> Any:
    """A price for one metric unit as a price for one local unit."""
    to = _UNITS.get(str(unit or "").strip().lower()) if current().feet else None
    return amount / to[1] if to and _is_number(amount) else amount


def metric_rate(amount: float, unit: Any) -> float:
    """A price typed for one local unit, as it is saved."""
    to = _UNITS.get(str(unit or "").strip().lower()) if current().feet else None
    return amount * to[1] if to else amount


def costing_in_local_units(costing: Mapping[str, Any]) -> dict[str, Any]:
    """The priced lines with quantities and rates in local units. What each line comes to is unchanged."""
    if not current().feet:
        return dict(costing)
    lines = []
    for line in costing.get("lines") or ():
        unit, new = line.get("unit"), dict(line)
        for key in ("quantity", "effective_quantity"):
            if key in line:
                new[key], new["unit"] = measure(line[key], unit)
        for key in ("unit_rate", "labour_rate", "material_rate", "subcontract_rate"):
            if key in line:
                new[key] = rate(line[key], unit)
        lines.append(new)
    return {**costing, "lines": lines}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


# ---- wording --------------------------------------------------------------------------------------------------------------------------

_GST_RE, _ABN_RE = re.compile(r"\bGST\b(?! on Income)"), re.compile(r"\bABN\b")
_DOLLAR_RE, _AUD_RE = re.compile(r"(?<!A)\$(?=\s?-?[\d%#])"), re.compile(r"\bAUD\b")
_CODE_RE = re.compile(r"\s*\((?:NCC|BCA)(?: 20\d\d)?\)|(?<!Australian )\b(?:AS(?:/NZS)?\s?\d{4}(?:\.\d+)*(?:[:-]\d{4})?|NCC(?: 20\d\d)?)\b")
_NUMBER = r"(?<![\d.,#])(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?)"
_SIZE_RE = re.compile(_NUMBER + r"(\s?)(m\u00b2|m\u00b3|mm|lm|m2|sqm|m)(?![\w\u00b2\u00b3/])")
_TWO_SIZES_RE = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d{2,5})\s*([x\u00d7])\s*(\d{1,3}(?:,\d{3})+|\d{2,5})\s?mm\b")
_UNIT_HEADING_RE = re.compile(r"(?<![\w$])(m\u00b2|m\u00b3|lm)(?![\w\u00b2\u00b3])|(?<=[(/])\s*(mm|m)(?=\))")


def _size(match: re.Match) -> str:
    number, unit = float(match[1].replace(",", "")), match[3]
    if unit == "mm":
        return feet_and_inches(number)
    quantity, local = measure(number, unit)
    return f"{quantity:,.1f} {local}"


def say(text: Any) -> Any:
    """PlanReader's wording as the country says it. Anything but text comes back as it is."""
    region = current()
    if not isinstance(text, str) or region.code == "AU":
        return text
    if region.tax != "GST":
        text = _GST_RE.sub(region.tax, text)
    text = _AUD_RE.sub(region.currency, _ABN_RE.sub(region.business_number, text))
    if region.symbol != "$":
        text = _DOLLAR_RE.sub(region.symbol, text)
    if region.code != "NZ":
        text = _CODE_RE.sub(lambda m: "" if m[0].lstrip().startswith("(") else f"Australian {m[0]}", text)
    if region.feet:
        text = _TWO_SIZES_RE.sub(lambda m: f"{feet_and_inches(float(m[1].replace(',', '')))} {m[2]} {feet_and_inches(float(m[3].replace(',', '')))}", text)
        text = _SIZE_RE.sub(_size, text)
    return on_the_plan(text, _ROOMS.get()) if _ROOMS.get() else text


def heading(text: Any) -> Any:
    """A column heading: "Floor m\u00b2" is "Floor sq ft" where the column is in square feet."""
    said = say(text)
    if not isinstance(said, str) or not current().feet:
        return said
    return _UNIT_HEADING_RE.sub(lambda m: "ft-in" if m[2] == "mm" else _UNITS[(m[1] or m[2]).lower()][0], said)


# the take-off's own column names: what each holds, and what it is called in feet
_COLUMNS = {"m2": ("m\u00b2", "sq_ft"), "floor_m2": ("m\u00b2", "floor_sq_ft"), "wall_m2": ("m\u00b2", "wall_sq_ft"), "area_m2": ("m\u00b2", "area_sq_ft"), "lm": ("lm", "lin_ft"),
            "paint_litres": ("l", "paint_gallons")}
_RATES = ("rate", "unit_rate", "rate_ex_gst", "rate_per_unit", "Rate")


def _column(name: str) -> str:
    tax = current().tax.lower().replace(" ", "_").replace("/", "_")
    return re.sub(r"(^|_)gst$", lambda m: m[1] + tax, name)


_QUANTITIES, _A_UNIT = ("Quantity", "Qty", "quantity", "qty", "Net Qty", "Order Qty", "priced_quantity", "ai_baseline_quantity", "pre_map_quantity"), ("Unit", "unit", "UOM")


def local_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """One line of a table: its headings, words, sizes and quantities."""
    if current().code == "AU":
        return dict(row)
    unit_key = next((k for k in _A_UNIT if k in row), None)
    out = {}
    for key, value in row.items():
        if current().feet and key in _COLUMNS:
            out[_COLUMNS[key][1]] = measure(value, _COLUMNS[key][0])[0]
            continue
        named = re.search(r"m\u00b2|m\u00b3|\blm\b|(?<=\()mm(?=\))|(?<=\()m(?=\))", key) if isinstance(key, str) else None
        if unit_key and key in _QUANTITIES:
            value = measure(value, row[unit_key])[0]
        elif unit_key and key in _RATES:
            value = rate(value, row[unit_key])
        elif key == unit_key:
            value = measure(0, value)[1]
        elif named and _is_number(value) and current().feet and not unit_key:
            value = feet_and_inches(value) if named[0] == "mm" else measure(value, named[0])[0]
        out[_column(heading(key)) if isinstance(key, str) else key] = say(value)
    return out


def local_rows(data: Any) -> Any:
    """A table as it is shown. A table that is not a plain list of lines, or a data frame, comes back as it is."""
    if current().code == "AU":
        return data
    if hasattr(data, "to_dict") and hasattr(data, "columns"):
        import pandas as pd
        return pd.DataFrame([local_row(r) for r in data.to_dict("records")], columns=list(local_row(dict.fromkeys(data.columns)))) if len(data) else data
    if isinstance(data, Sequence) and not isinstance(data, str) and data and all(isinstance(r, Mapping) for r in data):
        return [local_row(r) for r in data]
    return data


def page_size() -> tuple[float, float]:
    from reportlab.lib.pagesizes import A4, LETTER
    return LETTER if current().letter_paper else A4


# ---- screens --------------------------------------------------------------------------------------------------------------------------

_SAYS = ("button", "caption", "checkbox", "download_button", "error", "expander", "header", "info", "markdown", "metric", "number_input", "radio", "selectbox",
         "subheader", "success", "table", "tabs", "text", "text_input", "title", "toggle", "warning", "write", "dataframe")
_SAID_IN = ("label", "body", "help", "placeholder", "delta")


def _wrap(owner: Any, name: str, is_method: bool) -> None:
    original = getattr(owner, name, None)
    if original is None or getattr(original, "_pb_region", False):
        return

    @wraps(original)
    def shown(*args: Any, **kwargs: Any) -> Any:
        if current().code == "AU":
            return original(*args, **kwargs)
        me, rest = (args[:1], list(args[1:])) if is_method else ((), list(args))
        if name in ("dataframe", "table"):
            if rest:
                rest[0] = local_rows(rest[0])
        elif name == "tabs" and rest:
            rest[0] = [say(t) for t in rest[0]]
        else:
            for i in range(len(rest) if name in ("write", "metric") else min(1, len(rest))):
                rest[i] = say(rest[i])
        for key in _SAID_IN:
            if key in kwargs:
                kwargs[key] = say(kwargs[key])
        if name in ("radio", "selectbox") and len(rest) < 4:
            named = kwargs.get("format_func") or str
            kwargs["format_func"] = lambda choice: say(named(choice))
        return original(*me, *rest, **kwargs)

    shown._pb_region = True  # type: ignore[attr-defined]
    setattr(owner, name, shown)


def install_wording(st: Any) -> None:
    """Every screen says things the country's way. Done once; what a choice or a box gives back is unchanged."""
    delta = getattr(sys.modules.get("streamlit.delta_generator"), "DeltaGenerator", None)
    for name in _SAYS:
        _wrap(st, name, False)
        if delta is not None:
            _wrap(delta, name, True)


__all__ = ["AUSTRALIA", "REGIONS", "Region", "company_region", "costing_in_local_units", "current", "for_the_editor", "heading", "install_wording", "local_row", "local_rows", "measure",
           "metric_rate", "page_size", "rate", "region_for", "region_of_costing", "say", "set_region", "show_rooms_of", "starting_rate", "tax_rate", "working_in"]
