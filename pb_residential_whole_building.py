"""What an estimator takes away from a whole set: what to check first, what changed, each room, the marked-up plan, the quote's scope, orders and one job pack."""
from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping, Optional, Sequence

import fitz

from pb_region import local_rows, tax_rate

REVIEW, ESTIMATE = "Needs review", "Estimate"
KEPT_VERSIONS = 20


def _takeoff(page: Mapping[str, Any]) -> Mapping[str, Any]:
    return (page.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}


def storeys(report: Mapping[str, Any]) -> Iterator[tuple[Mapping[str, Any], Mapping[str, Any], int]]:
    """Each measured plan that belongs in the building totals, its schedule, and how many levels it is drawn for."""
    for page in report.get("pages") or ():
        schedule = _takeoff(page).get("schedule")
        if schedule and not page.get("already_drawn_on"):
            yield page, schedule, max(1, len(schedule.get("levels_on_this_plan") or ()))


def _csv(rows: Sequence[Mapping[str, Any]]) -> bytes:
    out, rows = io.StringIO(), local_rows(rows)
    if rows:
        names = list(dict.fromkeys(k for r in rows for k in r))
        w = csv.DictWriter(out, names)
        w.writeheader()
        # a cell that starts like a formula is written as text
        w.writerows({k: f"'{v}" if isinstance(v, str) and v[:1] in "=+-@\t\r" else v for k, v in r.items()} for r in rows)
    return out.getvalue().encode("utf-8-sig")


def at_company_rates(report: Mapping[str, Any], book: Mapping[str, Any]) -> Mapping[str, Any]:
    """The same take-off priced at the company's own saved rates, margin and GST."""
    if not book:
        return report
    from pb_residential_roof_exterior_costing import compute_live_trade_costing

    pages = []
    for page in report.get("pages") or ():
        take = _takeoff(page)
        if take.get("live_trade_costing"):
            cost = compute_live_trade_costing(take, roof_exterior=take.get("roof_and_exterior") or page["residential_review"].get("roof_and_exterior"),
                                              complete_trades=take.get("complete_trades") or page["residential_review"].get("complete_trades"),
                                              rate_overrides=dict(book.get("rate_overrides") or {}), lms_splits=book.get("lms_splits"),
                                              margin_pct=float(book.get("margin_pct") or 0.0), gst_pct=book.get("gst_pct"))
            page = {**page, "residential_review": {**page["residential_review"], "unified_nine_trade_takeoff": {**take, "live_trade_costing": cost}}}
        pages.append(page)
    return {**report, "pages": pages}


def whole_cost(report: Mapping[str, Any]) -> dict[str, Any]:
    """One price for the building: the same line on two storeys is one line, and what waits on a check still says so."""
    from pb_residential_roof_exterior_costing import cost_for_levels

    lines: dict[tuple[Any, ...], dict[str, Any]] = {}
    margin, gst = 0.0, None
    for page, schedule, _n in storeys(report):
        cost = _takeoff(page).get("live_trade_costing") or (page.get("residential_review") or {}).get("live_trade_costing")
        if not cost:
            continue
        cost = cost_for_levels(cost, schedule.get("levels_on_this_plan") or ())
        margin, gst = float(cost.get("margin_pct") or margin), tax_rate(cost.get("gst_pct") if cost.get("gst_pct") is not None else gst)
        for line in cost.get("lines") or ():
            key = (line.get("rate_key"), line.get("unit"), line.get("unit_rate"))
            whole = lines.get(key)
            if whole is None:
                lines[key] = dict(line)
                continue
            for field in ("quantity", "effective_quantity", "line_total"):
                whole[field] = round(float(whole.get(field) or 0.0) + float(line.get(field) or 0.0), 3 if field != "line_total" else 2)
            if line.get("check_first") and line["check_first"] not in str(whole.get("check_first") or ""):
                whole["check_first"] = ". ".join(filter(None, (whole.get("check_first"), line["check_first"])))
    gst = tax_rate(gst)
    sub = round(sum(float(x.get("line_total") or 0.0) for x in lines.values()), 2)
    up = round(sub * margin / 100.0, 2)
    tax = round((sub + up) * gst / 100.0, 2)
    return {"lines": list(lines.values()), "subtotal_ex_gst": sub, "margin_pct": margin, "margin_amount": up, "total_ex_gst": round(sub + up, 2),
            "gst_pct": gst, "gst_amount": tax, "grand_total_inc_gst": round(sub + up + tax, 2)}


def work_queue(report: Mapping[str, Any]) -> list[dict[str, Any]]:
    """What to put right first: the priced lines that wait on a check, dearest first, then the held quantities no price depends on."""
    priced = [{"What to check": str(x.get("item") or x.get("rate_key")), "Priced at ($)": round(float(x.get("line_total") or 0.0), 2), "Why": str(x["check_first"])}
              for x in whole_cost(report)["lines"] if x.get("check_first") and float(x.get("line_total") or 0.0) > 0]
    said = " ".join(p["Why"] for p in priced)
    rest = []
    for page, schedule, _n in storeys(report):
        for r in schedule.get("rows") or ():
            note = str(r.get("note") or "Quantity requires review")
            if r["status"] == REVIEW and r["kind"] == "total" and note not in said:
                rest.append({"What to check": f"{r['item']}, PDF page {page['page_index'] + 1}", "Priced at ($)": None, "Why": note})
    out = sorted(priced, key=lambda p: -p["Priced at ($)"]) + rest
    return [{"Order": n, **p} for n, p in enumerate(out, 1)]


def takeoff_by_room(page: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every room with its own floor, ceiling, walls, skirting, doors, windows and fittings."""
    from pb_residential_outside_works import finishes_by_room

    take = _takeoff(page)
    m, trades = take.get("measurements") or {}, take.get("complete_trades") or {}
    skirt = {str(r.get("region_id")): r for r in (take.get("skirting") or {}).get("rooms") or ()}
    fitted = {str(r.get("region_id")): r for r in (trades.get("fitted_rooms") or {}).get("rooms") or ()}
    ids = [str(r.get("region_id")) for r in m.get("floor_measurements") or ()]
    out = []
    for rid, r in zip(ids, finishes_by_room(m)):
        own = [o for o in take.get("openings") or () if rid in map(str, o.get("adjacent_room_ids") or ())]
        windows = sum("window" in str(o.get("opening_category")) for o in own)
        f, s = fitted.get(rid) or {}, skirt.get(rid) or {}
        out.append({"Room": r["room"], "Floor finish": r["floor_finish"], "Floor m²": r["floor_m2"], "Ceiling m²": r["ceiling_m2"], "Wall m²": r["wall_m2"],
                    "Skirting m": s.get("net_skirting_lm"), "Tile skirting m": s.get("wet_area_tile_skirting_lm"), "Doors and openings": len(own) - windows, "Windows": windows,
                    "Benches m": round(sum(b["length_m"] for b in f.get("benches") or ()), 2) or None, "Toilets": f.get("toilets") or None,
                    "Showers": len(f.get("showers") or ()) or None, "Baths": len(f.get("baths") or ()) or None})
    return out


def _versions(folder: Path, job: str) -> Path:
    return Path(folder) / (re.sub(r"\W+", "_", str(job))[:80] or "job")


def framing_by_wall(page: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Plates, noggings, studs, bricks and blocks for each outside wall and for the inside walls. The walls of one column add up to its line in the take-off."""
    takeoff = (page.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}
    rows = {r["key"]: r for r in (takeoff.get("schedule") or {}).get("rows") or ()}
    outer, inner = rows.get("frame.outer"), rows.get("frame.inner")
    walls = [(r["item"], float(m.group(1)), float(r["quantity"])) for k, r in rows.items() if k.startswith("outer_wall.") and r["quantity"] and (m := re.match(r"([\d.]+) m of wall", r["note"]))]
    if not walls or not outer or not outer["quantity"]:
        return []
    round_house, area = sum(w[1] for w in walls), sum(w[2] for w in walls)
    apart = ((takeoff.get("complete_trades") or {}).get("bracing_and_steel") or {}).get("stud_spacing_by_wall_mm") or {}
    lines = [[name, outer["quantity"] * lm / round_house, m2, float(apart.get("external") or 1.0)] for name, lm, m2 in walls]
    if inner and inner["quantity"]:
        lines.append(["Inside walls", float(inner["quantity"]), 0.0, float(apart.get("internal") or 1.0)])
    out = [{"Wall": name, "Length (m)": round(lm, 2)} for name, lm, _m2, _gap in lines]
    for key, label, share in (("plates", "Wall plates (lm)", lambda x: x[1]), ("noggings", "Noggings (lm)", lambda x: x[1]), ("studs", "Studs (No.)", lambda x: x[1] / x[3]),
                              ("bricks", "Bricks (No.)", lambda x: x[2] / area), ("blocks", "Blocks (No.)", lambda x: x[2] / area)):
        whole = rows.get(key)
        if not whole or not whole["quantity"]:
            continue
        count, parts = whole["unit"] == "No.", [share(x) for x in lines]
        run = given = 0.0
        for row, part in zip(out, parts):                    # rounded on the running total, so nothing is lost between walls
            run += part * float(whole["quantity"]) / sum(parts)
            row[label] = round(run - given) if count else round(run - given, 2)
            given += row[label]
    return out


def keep_version(folder: Path, job: str, report: Mapping[str, Any], digest: str, name: str = "") -> None:
    """The totals of this reading, kept so that a later issue of the plans can be set beside it. The same drawing read again replaces its own."""
    rows = [{"plan": n, "page": p["page_index"] + 1, "key": r["key"], "section": r["section"], "item": r["item"], "quantity": r["quantity"], "unit": r["unit"], "status": r["status"], "levels": k}
            for n, (p, s, k) in enumerate(storeys(report), 1) for r in s.get("rows") or ()]
    if not rows:
        return
    where = _versions(folder, job)
    where.mkdir(parents=True, exist_ok=True)
    path = where / f"{re.sub(r'[^0-9a-f]', '', digest)[:40]}.json"
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_text(json.dumps({"digest": digest, "name": str(name)[:120], "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "rows": rows}), encoding="utf-8")
    os.replace(part, path)
    for old in sorted(where.glob("*.json"), key=lambda q: q.stat().st_mtime, reverse=True)[KEPT_VERSIONS:]:
        old.unlink(missing_ok=True)


def versions_kept(folder: Path, job: str) -> list[dict[str, Any]]:
    out = []
    for path in _versions(folder, job).glob("*.json") if _versions(folder, job).is_dir() else ():
        try:
            found = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(found, dict) and found.get("rows"):
            out.append(found)
    return sorted(out, key=lambda v: str(v.get("read_at")))


def what_changed(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The building totals that differ between two issues of the plans, largest change first."""
    def totals(version: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for r in version.get("rows") or ():
            t = out.setdefault(r["key"], {**r, "quantity": 0.0, "open": False})
            if r["quantity"] is None:
                t["open"] = True
            else:
                t["quantity"] += float(r["quantity"]) * r.get("levels", 1)
            t["status"] = REVIEW if REVIEW in (t["status"], r["status"]) else t["status"]
        return out

    a, b, out = totals(before), totals(after), []
    for key in dict.fromkeys([*a, *b]):
        x, y = a.get(key), b.get(key)
        one = y or x
        old, new = (None if not v or v["open"] else round(v["quantity"], 2) for v in (x, y))
        if old == new and x and y:
            continue
        if old is not None and new is not None and abs(new - old) <= max(0.05, 0.002 * abs(old)):
            continue                                              # rounding
        share = abs(new - old) / abs(old) if old and new is not None else math.inf
        out.append({"Section": one["section"], "Item": one["item"], "Before": old, "After": new, "Change": round((new or 0.0) - (old or 0.0), 2) if old is not None and new is not None else None,
                    "Unit": one["unit"], "What happened": "New" if x is None else "Gone" if y is None else "Not measured now" if new is None else "Now measured" if old is None else "Changed",
                    "Status": one["status"], "_": share})
    out.sort(key=lambda r: -r["_"])
    return [{k: v for k, v in r.items() if k != "_"} for r in out]


_COLOURS = {"Floors": (0.20, 0.65, 0.35), "Outside wall": (0.80, 0.10, 0.10), "Doors and windows": (0.95, 0.55, 0.05)}


def marked_up_plans(pdf: bytes, report: Mapping[str, Any]) -> bytes:
    """The measured plans with each room, the outside wall and every opening drawn on them, and the room's floor area written in it."""
    from pb_residential_audit_view import audit_items
    from pb_sheet_orientation import drawn_upright

    with fitz.open(stream=drawn_upright(pdf, report), filetype="pdf") as source, fitz.open() as out:
        for page, schedule, _n in storeys(report):
            sheet_in = source[page["page_index"]]
            turn = sheet_in.rotation_matrix
            sheet = out.new_page(width=sheet_in.rect.width, height=sheet_in.rect.height)
            sheet.show_pdf_page(sheet.rect, source, sheet_in.number)
            for item in audit_items(page):
                colour = _COLOURS.get(item["kind"])
                if not colour or item["id"].startswith("Outside wall:") and item["id"] != "Outside wall:all":
                    continue
                rings = [[fitz.Point(*p) * turn for p in ring] for ring in item["rings"]]
                shape = sheet.new_shape()
                for ring in rings:
                    shape.draw_polyline(ring)
                shape.finish(color=colour, fill=colour if item["filled"] else None, fill_opacity=0.16 if item["filled"] else 1.0, width=0.7 if item["filled"] else 2.0, even_odd=True, closePath=item["filled"])
                shape.commit()
                if item["kind"] == "Floors" and len(rings[0]) >= 3:
                    from shapely.geometry import Polygon
                    at = Polygon([(p.x, p.y) for p in rings[0]]).buffer(0).representative_point()
                    said = item["measured"].replace("²", "2")
                    sheet.insert_text((at.x - 1.9 * len(said), at.y + 12.0), said, fontsize=7.5, color=(0.05, 0.35, 0.15))
            totals = {r["key"]: r for r in schedule["rows"]}
            said = [f"{label}: {r['quantity']:,.1f} {r['unit'].replace('²', '2')} ({r['status']})" for key, label in (("floor", "Floor"), ("ceiling", "Ceiling"), ("inner_wall", "Inside walls"), ("outer_wall", "Outside walls"), ("outer_run", "Outside wall length"))
                    if (r := totals.get(key)) and r["quantity"] is not None]
            box = fitz.Rect(12, 12, 250, 30 + 11 * len(said))
            sheet.draw_rect(box, color=(0.1, 0.17, 0.22), fill=(1, 1, 1), fill_opacity=0.9, width=0.6)
            sheet.insert_text((18, 25), "Measured by PlanReader 3D. Green rooms, red outside wall, orange openings.", fontsize=6.0)
            for n, line in enumerate(said):
                sheet.insert_text((18, 37 + 11 * n), line, fontsize=7.5)
        if not out.page_count:
            raise ValueError("No measured floor plan to mark up.")
        return out.tobytes(garbage=3, deflate=True)


def scope_of(report: Mapping[str, Any]) -> dict[str, list[str]]:
    """What the quote covers, what it leaves out, and what is an allowance: all from the take-off's own lines."""
    lines = whole_cost(report)["lines"]
    said = lambda x: str(x.get("item") or x.get("rate_key"))
    inside = [f"{said(x)}: {float(x['quantity']):,.1f} {x.get('unit') or ''}".strip() for x in lines if float(x.get("line_total") or 0.0) > 0 and not x.get("check_first")]
    unsure = [f"{said(x)}: {float(x['quantity']):,.1f} {x.get('unit') or ''}, to be confirmed" for x in lines if float(x.get("line_total") or 0.0) > 0 and x.get("check_first")]
    out, allowed = [], list(unsure)
    from pb_residential_takeoff_schedule import ALL_TRADES
    seen: set[str] = set()
    for _page, schedule, _n in storeys(report):
        for r in schedule.get("rows") or ():
            if r["quantity"] is not None and r["quantity"] > 0:
                seen.update(r.get("trades") or ())
            if r["kind"] != "total":
                continue
            if r["quantity"] is None:
                out.append(f"{r['item']}: not measured from the plans")
            elif re.search(r"\ballowance$", r["item"], re.IGNORECASE):
                allowed.append(f"{r['item'].removesuffix(', allowance')}: {r['quantity']:,.1f} {r['unit']} allowed")
    out += [f"{t}: nothing found on these plans" for t in ALL_TRADES if t not in seen]
    out += ["Council, certifier and connection fees", "Rock, contaminated soil and work below what the plans show"]
    return {"inclusions": list(dict.fromkeys(inside)), "allowances": list(dict.fromkeys(allowed)), "exclusions": list(dict.fromkeys(out))}


def whole_orders(report: Mapping[str, Any]) -> dict[str, Any]:
    """One buying list for the building. The storeys are added up before anything is rounded to a pack."""
    from pb_residential_deep_trades import compute_material_purchasing_packs

    rows: dict[str, dict[str, Any]] = {}
    cladding: dict[str, int] = {}
    for page, schedule, n in storeys(report):
        for r in schedule.get("rows") or ():
            whole = rows.setdefault(r["key"], {**r, "quantity": 0.0})
            whole["quantity"] = None if whole["quantity"] is None or r["quantity"] is None else whole["quantity"] + float(r["quantity"]) * n
            if r["status"] == REVIEW or whole["status"] == REVIEW:
                whole["status"] = REVIEW
            elif ESTIMATE in (r["status"], whole["status"]):
                whole["status"] = ESTIMATE
        cladding.update(((_takeoff(page).get("roof_and_exterior") or {}).get("external_finishes") or {}).get("all_detected_cladding_systems") or {})
    return compute_material_purchasing_packs({"schedule": {"rows": list(rows.values())}, "roof_and_exterior": {"external_finishes": {"all_detected_cladding_systems": cladding}}}, {})


def order_lists(report: Mapping[str, Any]) -> dict[str, bytes]:
    """A list for each supplier: what to order, in packs and lengths, and what could not be ordered."""
    packs = whole_orders(report)
    out: dict[str, list[dict[str, Any]]] = {}
    for p in packs.get("packs") or ():
        out.setdefault(p["trade"], []).append({"Product": p["product"], "Order": p["order_packs"], "In": p["pack_unit"], "Measured": p["net_qty"], "Waste %": p["waste_pct"], "How sure": p.get("status")})
    for p in packs.get("not_ordered") or ():
        out.setdefault(p["trade"], []).append({"Product": p["product"], "Order": None, "In": None, "Measured": None, "Waste %": None, "How sure": f"Not ordered. {p['why']}"})
    return {f"{re.sub(r'[^A-Za-z0-9]+', '_', t)}_order.csv": _csv(rows) for t, rows in sorted(out.items())}


def price_requests(report: Mapping[str, Any]) -> dict[str, bytes]:
    """What each trade is asked to price: its quantities and room for its own rate, and none of ours."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    asked: dict[str, dict[tuple[str, str], dict[str, Any]]] = {}
    for page, schedule, n in storeys(report):
        for r in schedule.get("rows") or ():
            for trade in r.get("trades") or ():
                whole = asked.setdefault(trade, {}).setdefault((r["key"], r["unit"]), {"Item": r["item"], "Quantity": 0.0, "Unit": r["unit"], "Check": "", "Plan pages": []})
                if r["quantity"] is None or whole["Quantity"] is None:
                    whole["Quantity"], whole["Check"] = None, "Measure from the plans"
                else:
                    whole["Quantity"] = round(whole["Quantity"] + float(r["quantity"]) * n, 3)
                    if r["status"] == REVIEW:
                        whole["Check"] = "Check on the plans"
                whole["Plan pages"].append(page["page_index"] + 1)
    out, styles = {}, getSampleStyleSheet()
    for trade, items in sorted(asked.items()):
        rows = [{**x, "Plan pages": ", ".join(map(str, sorted(set(x["Plan pages"])))), "Your rate": "", "Your total": ""} for x in items.values()]
        name = re.sub(r"[^A-Za-z0-9]+", "_", trade)
        out[f"{name}.csv"] = _csv(rows)
        buf = io.BytesIO()
        cells = [["Item", "Qty", "Unit", "Plan page", "Your rate", "Your total"]]
        for x in rows:
            cells.append([Paragraph(escape(x["Item"] + (f" ({x['Check']})" if x["Check"] else "")), styles["BodyText"]), "" if x["Quantity"] is None else f"{x['Quantity']:,.2f}", x["Unit"], x["Plan pages"], "", ""])
        table = Table(cells, colWidths=[78 * mm, 20 * mm, 13 * mm, 20 * mm, 22 * mm, 25 * mm], repeatRows=1)
        table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1b2a38")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                                   ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d8dee4")), ("ALIGN", (1, 1), (1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
        SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=16 * mm).build(
            [Paragraph(f"Request for price: {escape(trade)}", styles["Heading1"]), Paragraph("Quantities are measured from the plans, without waste. Please check them, fill in your rates and send this back.", styles["BodyText"]), Spacer(1, 4 * mm), table])
        out[f"{name}.pdf"] = buf.getvalue()
    return out


def job_pack(pdf: bytes, report: Mapping[str, Any], *, project_meta: Mapping[str, Any], company_profile: Optional[Mapping[str, Any]] = None, signoff: Optional[Mapping[str, Any]] = None) -> bytes:
    """Quote, a price request for each trade, supplier orders, the marked-up plans, the take-off by trade and by room, and what to check, in one download."""
    from pb_residential_commercial_outputs import generate_client_quote_pdf

    cost, out = whole_cost(report), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as pack:
        if cost["lines"]:
            pack.writestr("1_client_quote.pdf", generate_client_quote_pdf(cost, project_meta=project_meta, company_profile=company_profile, signoff=signoff, scope=scope_of(report),
                                                                             unresolved=sum(int(s.get("rows_needing_review") or 0) for _p, s, _n in storeys(report))))
        for name, data in price_requests(report).items():
            pack.writestr(f"2_trade_price_requests/{name}", data)
        for name, data in order_lists(report).items():
            pack.writestr(f"3_supplier_orders/{name}", data)
        pack.writestr("4_marked_up_plans.pdf", marked_up_plans(pdf, report))
        pack.writestr("5_take_off_by_trade.csv", _csv([{"PDF page": p["page_index"] + 1, "Section": r["section"], "Item": r["item"], "Quantity": r["quantity"], "Unit": r["unit"], "Status": r["status"],
                                                        "Levels": n, "Note": r["note"]} for p, s, n in storeys(report) for r in s["rows"]]))
        pack.writestr("6_take_off_by_room.csv", _csv([{"PDF page": p["page_index"] + 1, **r} for p, _s, _n in storeys(report) for r in takeoff_by_room(p)]))
        by_wall = [{"PDF page": p["page_index"] + 1, **r} for p, _s, _n in storeys(report) for r in framing_by_wall(p)]
        if by_wall:
            pack.writestr("9_framing_and_masonry_by_wall.csv", _csv(by_wall))
        pack.writestr("7_what_to_check_first.csv", _csv(work_queue(report)))
        from pb_residential_line_places import places_table
        from pb_residential_sheet_overlays import coloured_sheets

        pack.writestr("11_colour_coded_sheets.pdf", coloured_sheets(pdf, report))
        pack.writestr("10_where_each_figure_comes_from.csv", _csv([r for p, _s, _n in storeys(report) for r in places_table(p)]))
        from pb_residential_site_and_accuracy import accuracy_report

        pack.writestr("8_how_sure_each_plan_is.csv", _csv(accuracy_report(report)))
    return out.getvalue()


__all__ = ["storeys", "at_company_rates", "whole_cost", "work_queue", "takeoff_by_room", "framing_by_wall", "keep_version", "versions_kept", "what_changed", "marked_up_plans", "scope_of", "price_requests", "whole_orders", "order_lists", "job_pack"]
