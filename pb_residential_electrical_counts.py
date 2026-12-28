"""Points on an electrical plan whose symbols the app could not tell apart, counted by the estimator.

The app names each legend item it could not count and shows the plan with everything it did count ringed. A number typed for each (nought is a
number) settles the electrical lines. Nothing is added until every named item has one.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping, Sequence

from pb_residential_electrical_legend import group_of

NOT_IN_THE_LEGEND = "Any other light or point the legend does not list"


def _nine(page: Mapping[str, Any]) -> Mapping[str, Any]:
    return (page.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}


def _electrical(page: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The electrical reading, wherever the report carries a copy of it."""
    review = page.get("residential_review") or {}
    found = [((t.get("complete_trades") or {}).get("electrical_and_plumbing") or {}).get("electrical") for t in (_nine(page), review)]
    return [e for e in found if e]


def _place(page: Mapping[str, Any]) -> str:
    from pb_residential_review_questions import _place as place

    return place(page)


def to_be_counted(report: Mapping[str, Any]) -> list[dict[str, Any]]:
    """For each floor plan, the legend items a person has to count."""
    out = []
    for page in report.get("pages") or ():
        schedule = _nine(page).get("schedule") or {}
        read = _electrical(page)
        names = list((read[0].get("symbols_not_told_apart") if read else None) or ())
        whole = next((r for r in schedule.get("rows") or () if r["key"] == "electrical"), None)
        if whole is None or "listed again on each floor plan" in str(whole.get("note")):       # whose floor the points are on is the open question there
            continue
        if not names or page.get("already_drawn_on") or len(schedule.get("levels_on_this_plan") or ()) > 1:
            continue
        out.append({"place": _place(page), "page_index": page["page_index"], "names": [*names, NOT_IN_THE_LEGEND],
                    "symbol_pages": list(read[0].get("symbol_pages") or ()),
                    "drawn_symbols": [s for s in read[0].get("drawn_symbols") or () if group_of(s["item"]) in read[0]["counts_by_type"]]})
    return out


def _words_of(name: str) -> str:
    return " ".join(name.split()).capitalize()


def with_counts(report: dict[str, Any], counts: Mapping[str, Mapping[str, int]]) -> dict[str, Any]:
    """Add what the estimator counted to the rows, their total and the price."""
    from pb_residential_review_questions import CONFIRMED
    from pb_residential_takeoff_schedule import ESTIMATE, REVIEW, _words

    pages = {_place(p): p for p in report.get("pages") or ()}
    for wanted in to_be_counted(report):
        given = counts.get(wanted["place"]) or {}
        if any(not isinstance(given.get(n), int) or given[n] < 0 for n in wanted["names"]):
            continue
        page = pages[wanted["place"]]
        added: dict[str, dict[str, int]] = {}
        for name in wanted["names"]:
            added.setdefault("other_light" if name == NOT_IN_THE_LEGEND else group_of(name), {})[name] = given[name]
        for read in _electrical(page):
            by_type = read["counts_by_type"]
            for group, items in added.items():
                if sum(items.values()):
                    by_type[group] = by_type.get(group, 0) + sum(items.values())
            read["total_fixture_count"] = sum(by_type.values())
            read["symbols_not_told_apart"], read["counted_by_the_estimator"] = [], dict(given)
        schedule = _nine(page)["schedule"]
        rows = schedule["rows"]
        whole = next(r for r in rows if r["key"] == "electrical")
        for group, items in added.items():
            row = next((r for r in rows if r["key"] == f"electrical.{group}"), None)
            said = "Counted by you: " + ", ".join(f"{n} {_words_of(name)}" for name, n in items.items() if n)
            if row is None and sum(items.values()):
                rows.insert(max(i for i, r in enumerate(rows) if r["key"].startswith("electrical")) + 1,
                            {**whole, "key": f"electrical.{group}", "item": _words(group).capitalize(), "quantity": float(sum(items.values())), "trades": ["Electrical"],
                             "kind": "part", "of": "electrical", "status": CONFIRMED, "note": said})
            elif row is not None:
                had = row["quantity"]
                row["quantity"] = float(had + sum(items.values()))
                if sum(items.values()):
                    row["note"] = f"{had:g} counted from the symbols drawn on the plan. {said}"
                elif row["status"] == REVIEW:
                    row["note"] = "Counted from the symbols drawn on the plan. You counted no more"
                if row["status"] == REVIEW:
                    row["status"] = CONFIRMED
        parts = [r for r in rows if r["of"] == "electrical"]
        whole["quantity"] = float(sum(r["quantity"] for r in parts))
        whole["status"] = REVIEW if any(r["status"] == REVIEW for r in parts) else ESTIMATE if any(r["status"] == ESTIMATE for r in parts) else CONFIRMED
        whole["note"] = "The lines below, added up, with the points you counted"
        for check in schedule.get("checks") or ():
            if check.get("check") == "Electrical points add up":
                check.update(total=whole["quantity"], sum_of_parts=whole["quantity"], difference=0.0, passed=True)
        schedule["rows_needing_review"] = sum(r["status"] == REVIEW for r in rows)
        _reprice(page, whole["quantity"], None if whole["status"] != REVIEW else whole["note"])
    return report


def listed_once_for_the_building(pages: Sequence[Mapping[str, Any]]) -> list[int]:
    """One set of electrical sheets counted on several floor plans is the building's count: it stays on the first of them, said to be for all, and leaves
    the others. Returns the plans it was taken off."""
    groups: dict[tuple[int, ...], list[Mapping[str, Any]]] = {}
    for page in pages:
        found = ((_nine(page).get("complete_trades") or {}).get("electrical_and_plumbing") or {}).get("electrical") or {}
        if found.get("total_fixture_count") and _nine(page).get("schedule") and not page.get("already_drawn_on"):
            groups.setdefault(tuple(sorted(int(p) for p in found.get("source_pages") or ())), []).append(page)
    off = []
    for sheets, plans in groups.items():
        if not sheets or len(plans) < 2:
            continue
        first, others = plans[0], plans[1:]
        for r in _nine(first)["schedule"]["rows"]:
            if r["key"] == "electrical":
                r["note"] = (f"For the whole building, listed here once: the electrical sheets are not split by floor. It is not on PDF page"
                             f"{'s' if len(others) > 1 else ''} {', '.join(str(int(p['page_index']) + 1) for p in others)}. {r['note']}").strip()
        for page in others:
            for read in _electrical(page):
                read.update(total_fixture_count=None, counts_by_type={}, symbols_not_told_apart=[], counted_with_pdf_page=int(first["page_index"]) + 1)
            for row in _nine(page).get("trade_ledger") or ():
                if row.get("trade") == "16_electrical_fixtures":
                    row["primary_quantity"], row["notes"] = None, f"counted once for the building, with PDF page {int(first['page_index']) + 1}"
            schedule = _nine(page)["schedule"]
            schedule["rows"] = [r for r in schedule["rows"] if r["key"] != "electrical" and r["of"] != "electrical"]
            schedule["checks"] = [c for c in schedule.get("checks") or () if c.get("check") != "Electrical points add up"]
            schedule["rows_needing_review"] = sum(r["status"] == "Needs review" for r in schedule["rows"])
            _reprice(page, 0.0, None)
            for costing in (_nine(page).get("live_trade_costing"), (page.get("residential_review") or {}).get("live_trade_costing")):
                if costing and costing.get("lines"):
                    costing["lines"] = [ln for ln in costing["lines"] if ln.get("rate_key") != "electrical_fixtures"]
            off.append(int(page["page_index"]))
    return off


def _reprice(page: Mapping[str, Any], quantity: float, check_first: str | None) -> None:
    from pb_residential_roof_exterior_costing import _money

    review, seen = page.get("residential_review") or {}, set()
    for costing in (_nine(page).get("live_trade_costing"), review.get("live_trade_costing")):
        if not costing or id(costing) in seen:
            continue
        seen.add(id(costing))
        for line in costing.get("lines") or ():
            if line.get("rate_key") != "electrical_fixtures":
                continue
            was = Decimal(str(line["effective_quantity"]))
            now = Decimal(str(round(quantity * (1.0 + float(line.get("waste_pct") or 0.0) / 100.0), 3)))
            line["quantity"], line["effective_quantity"] = quantity, float(now)
            line["line_total"] = float(_money(now * Decimal(str(line["unit_rate"]))))
            for rate, subtotal in (("labour_rate", "labour_subtotal_ex_gst"), ("material_rate", "material_subtotal_ex_gst"), ("subcontract_rate", "subcontract_subtotal_ex_gst")):
                r = Decimal(str(line.get(rate) or 0.0))
                costing[subtotal] = float(_money(Decimal(str(costing.get(subtotal) or 0.0)) + _money(now * r) - _money(was * r)))
            line.pop("check_first", None)
            if check_first:
                line["check_first"] = check_first
        cost = sum((Decimal(str(ln["line_total"])) for ln in costing.get("lines") or ()), Decimal("0.00"))
        margin = _money(cost * Decimal(str(costing.get("margin_pct") or 0.0)) / 100)
        gst = _money((cost + margin) * Decimal(str(costing.get("gst_pct") or 0.0)) / 100)
        costing.update(subtotal_ex_gst=float(cost), margin_amount=float(margin), total_ex_gst=float(cost + margin), gst_amount=float(gst),
                       grand_total_inc_gst=float(cost + margin + gst))


def plan_with_the_counted_points(pdf_path: str | Path, wanted: Mapping[str, Any], page_number: int, *, zoom: float = 2.0) -> bytes:
    """The electrical plan as a picture, with everything already counted ringed."""
    import fitz

    with fitz.open(pdf_path) as doc:
        page = doc[page_number - 1]
        for s in wanted["drawn_symbols"]:
            if s.get("page_index") == page_number - 1:
                for x, y in s.get("points_pdf_pts") or ():
                    page.draw_circle(fitz.Point(x, y), 9, color=(0, 0.55, 0.2), width=1.6)
        return page.get_pixmap(matrix=fitz.Matrix(zoom, zoom)).tobytes("png")


def _file(folder: Path, digest: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Unknown drawing.")
    return Path(folder) / f"{digest}.electrical_counts.json"


def saved_counts(folder: Path, digest: str) -> dict[str, dict[str, int]]:
    try:
        read = json.loads(_file(folder, digest).read_text(encoding="utf-8"))
        return {str(p): {str(n): int(c) for n, c in v.items() if int(c) >= 0} for p, v in read.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def save_counts(folder: Path, digest: str, place: str, counts: Mapping[str, int]) -> None:
    path = _file(folder, digest)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps({**saved_counts(folder, digest), place: {n: int(c) for n, c in counts.items()}}), encoding="utf-8")
    part.replace(path)


def offer_to_count_again(st: Any, folder: Path, digest: str, key: str) -> None:
    """Counts already given can be taken back and typed again."""
    if saved_counts(folder, digest) and hasattr(st, "button") and st.button("Change the electrical points I counted", key=f"electrical_counts_again_{key}"):
        _file(folder, digest).unlink(missing_ok=True)
        if hasattr(st, "rerun"):
            st.rerun()


def render_counts_to_add(st: Any, report: Mapping[str, Any], pdf_path: Path, folder: Path, digest: str, key: str) -> bool:
    """A box for each item to count. True while any is still waiting."""
    waiting: Sequence[Mapping[str, Any]] = to_be_counted(report)
    if not waiting or not hasattr(st, "number_input"):
        return bool(waiting)
    for w in waiting:
        pages = ", ".join(str(p) for p in w["symbol_pages"])
        st.write(f"**Count these on the electrical plan (PDF page {pages})**. The app could not tell their symbols apart. Leave 0 where there are none.")
        if w["symbol_pages"] and hasattr(st, "checkbox") and hasattr(st, "image") and st.checkbox(
                "Show the plan with everything already counted ringed in green", key=f"electrical_plan_{key}_{w['place']}"):
            for number in w["symbol_pages"]:
                st.image(plan_with_the_counted_points(pdf_path, w, number), use_container_width=True)
        given = {n: int(st.number_input(_words_of(n), min_value=0, max_value=2000, value=0, step=1, key=f"electrical_count_{key}_{w['place']}_{n}")) for n in w["names"]}
        if st.button("Use these counts", key=f"electrical_counts_use_{key}_{w['place']}"):
            save_counts(folder, digest, w["place"], given)
            if hasattr(st, "rerun"):
                st.rerun()
    return True


__all__ = ["NOT_IN_THE_LEGEND", "offer_to_count_again", "plan_with_the_counted_points", "render_counts_to_add", "save_counts", "saved_counts", "to_be_counted", "with_counts"]
