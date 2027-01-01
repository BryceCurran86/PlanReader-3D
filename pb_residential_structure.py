"""Framing, steel, footings, reinforcement and masonry: from schedules and marks where a set has them, else worked out from the walls, slab and openings measured."""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Mapping, Optional, Sequence

from pb_shared_native_vector_inventory import page_text
from pb_page_lettering import page_lettering

NOGGING_CENTRES_MM = 1350.0            # AS 1684.2: studs are held at no more than this
BRICKS_PER_M2, BLOCKS_PER_M2 = 48.5, 12.5
MESH_LAP = 1.15
_SCHEDULE_RE = re.compile(r"\b(?:MEMBER|BEAM|STEEL|STRUCTURAL|FOOTING|PIER|COLUMN|POST|LINTEL|PAD)S?\s+SCHEDULE\b", re.IGNORECASE)
_MARK_RE = re.compile(r"^(?:SB|TB|RB|FB|SL|PF|SF|BP|MB|[BCFLP])\d{1,2}[A-Z]?$")
_SIZE_RE = re.compile(r"\b\d\s*(?:TIMBER\s+)?STUDS?\s+\d{2,3}\s*[xX]\s*\d{2}\b|\b\d{2,3}\s*(?:PFC|UB|UC|WB|WC)\s*\d*(?:\.\d+)?|\b\d{2,3}\s*[xX\u00d7]\s*\d{2,3}(?:\s*[xX\u00d7]\s*\d+(?:\.\d+)?)?\s*(?:SHS|RHS|CHS|EA|UA|LVL|MGP\s?\d\d|F\d\d|HWD|GL\d*|HYSPAN)\b"
                      r"|\b\d{2,4}\s*(?:MM)?\s*(?:DIA|\u00d8|\u00f8)[^,;]{0,20}(?:PIER|FOOTING)?|\b\d{3,4}\s*[xX\u00d7]\s*\d{3,4}(?:\s*[xX\u00d7]\s*\d{3,4})?\b", re.IGNORECASE)
_POST_RE = re.compile(r"\b(\d{2,3})\s*[xX\u00d7]\s*(\d{2,3})(?:\s*[xX\u00d7]\s*\d+(?:\.\d+)?)?\s*(?:MM)?\s*(?:(SHS|RHS)\b(?:\s+POSTS?)?|((?:RENDERED\s+BRICK|TIMBER|STEEL|TREATED\s+PINE|HWD|HARDWOOD|BRICK|MASONRY)\s+)?(POSTS?|COLUMNS?|PIERS?)\b)", re.IGNORECASE)
_BRACING_RE = re.compile(r"\bBRACING\s+SCHEDULE\s+([A-Z])\b[^=]{0,40}=\s*(\d+(?:\.\d+)?)\s*KN", re.IGNORECASE)
_SLAB_MESH_RE = re.compile(r"\bSL\s?(\d{2,3})\b(?!\s*MM)")
_TRENCH_RE = re.compile(r"\b(\d)[- ]L(\d{1,2})\s?TM\b", re.IGNORECASE)


def _lines(page: Any) -> list[tuple[str, tuple[float, float, float, float]]]:
    return [(" ".join(" ".join(s["text"] for s in ln["spans"]).split()), tuple(ln["bbox"])) for b in page_lettering(page).get("blocks", ()) for ln in b.get("lines", ()) if ln["spans"]]


def member_schedule(doc: Any) -> list[dict[str, Any]]:
    """Each mark in a member, beam, footing or lintel schedule with its size, and how many times the set's plans carry that mark."""
    marks: dict[str, dict[str, Any]] = {}
    on: dict[int, tuple[float, float, float, float]] = {}
    for page in doc:
        if not _SCHEDULE_RE.search(" ".join((page_text(page, "text") or "").split())):
            continue
        rows = _lines(page)
        heads = [b for t, b in rows if _SCHEDULE_RE.search(t) and len(t) <= 60]
        if not heads:
            continue
        for head in heads:
            for t, b in rows:
                first = re.sub(r"\(\d\)$", "", t.split(" ")[0].strip(".:"))
                if not _MARK_RE.match(first) or b[1] < head[1] - 2 or first in marks:
                    continue
                beside = " ".join(q for q, c in sorted(rows, key=lambda r: r[1][0]) if abs((c[1] + c[3]) - (b[1] + b[3])) / 2.0 <= 4.0 and c[0] >= b[0] - 1 and c[0] - b[2] <= 260.0)
                size = _SIZE_RE.search(beside[len(first):])
                if size:
                    marks[first] = {"mark": first, "size": " ".join(size.group(0).split()), "says": beside[:120], "page_index": page.number, "count": 0}
                    x = on.get(page.number, b)
                    on[page.number] = (min(x[0], b[0]), min(x[1], b[1]), max(x[2], b[2]), max(x[3], b[3]))
    anywhere = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, marks)) + r")(?!\w)") if marks else None
    for page in doc if marks else ():
        if not anywhere.search(page_text(page, "text") or ""):
            continue
        table = on.get(page.number)
        for t, b in _lines(page):
            if table and table[0] - 5 <= b[0] <= table[2] + 5 and table[1] - 5 <= b[1] <= table[3] + 5:
                continue
            for part in re.split(r"[ ,/+&()]+", t) if len(t) <= 24 else ():
                if part in marks:
                    marks[part]["count"] += 1
    return sorted(marks.values(), key=lambda m: m["mark"])


def posts_on_the_plan(page: Any, house: Optional[Sequence[float]], reach_pt: float = 90.0) -> dict[str, int]:
    """Posts and piers lettered with their size at the house on this plan: one for each label."""
    out: Counter[str] = Counter()
    for t, b in _lines(page):
        if len(t) > 48:
            continue
        x, y = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
        if house and not (house[0] - reach_pt <= x <= house[2] + reach_pt and house[1] - reach_pt <= y <= house[3] + reach_pt):
            continue
        if m := _POST_RE.search(t):
            kind = (m.group(3) or f"{m.group(4) or ''}{m.group(5)}").strip().rstrip("sS" if not m.group(3) else "").lower()
            out[f"{m.group(1)} x {m.group(2)} {kind.upper() if m.group(3) else kind}"] += 1
    return dict(out)


def structure_said(doc: Any, page_index: int, regions: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    texts = [" ".join((page_text(p, "text") or "").split()) for p in doc]
    read = list(dict.fromkeys((i, m.group(1).upper(), float(m.group(2))) for i, t in enumerate(texts) for m in _BRACING_RE.finditer(t)))
    pages = {i for i, _s, _kn in read}
    # two buildings, or two storeys, each have a schedule A on a plan of their own
    bracing = {s if len(pages) == 1 else f"{s} on PDF page {i + 1}": kn for i, s, kn in read}
    slab = {f"SL{m}" for t in texts if re.search(r"\bSLAB\b", t, re.IGNORECASE) for m in _SLAB_MESH_RE.findall(t) if m in ("52", "62", "72", "81", "82", "92", "102")}
    trench = {(int(n), int(d)) for t in texts for n, d in _TRENCH_RE.findall(t)}
    pts = [p for r in regions or () for p in r.get("polygon_pdf_pts") or ()]
    house = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)) if pts else None
    joists = {(m.group(1) or "").strip().upper() + "|" + m.group(2) for t in texts for m in re.finditer(r"((?:\d{2,3}\s*[xX]\s*\d{2,3}\s+)?(?:[A-Z0-9]+\s+)?)FLOOR\s+JOISTS?\s*(?:@|AT)\s*(\d{3})\b", t, re.IGNORECASE)}
    from pb_residential_footings import footings_said

    footings = footings_said(doc)
    return {"footings": footings, "joists_mm": int(joists.pop().split("|")[1]) if len({j.split("|")[1] for j in joists}) == 1 else None, "members": [m for m in member_schedule(doc) if m["mark"] not in {f["mark"] for f in footings}], "posts": posts_on_the_plan(doc[page_index], house), "bracing_kn": bracing,
            "slab_mesh": slab.pop() if len(slab) == 1 else None, "trench_mesh": sorted(trench)}


_BANDS_MM = (1200, 1800, 2400, 3000, 3600)


def lintels_by_width(lintels: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The lintels sorted by how wide an opening they cross."""
    out: dict[str, list[float]] = {}
    for one in lintels or ():
        top = next((b for b in _BANDS_MM if round(one["clear_span_lm"] * 1000.0) <= b), None)
        out.setdefault(f"up to {top:,} mm" if top else f"over {_BANDS_MM[-1]:,} mm", []).append(float(one["order_length_lm"]))
    order = [f"up to {b:,} mm" for b in _BANDS_MM] + [f"over {_BANDS_MM[-1]:,} mm"]
    return [{"width": k, "count": len(out[k]), "length_lm": round(sum(out[k]), 3)} for k in order if k in out]


def add_structure_rows(add: Any, takeoff: Mapping[str, Any], trades: Mapping[str, Any], *, wall_height_mm: Optional[float], outer_wall_m2: Optional[float],
                       cladding: Sequence[str], slab_m2: Optional[float], slab_edge_lm: Optional[float], on_ground: bool, estimate: str, measured: str, above_ground: bool = False, floors: Sequence[Mapping[str, Any]] = ()) -> None:
    said, frame = trades.get("structure") or {}, takeoff.get("framing") or {}
    run = frame.get("estimated_wall_frame_run_lm")
    if run and wall_height_mm:
        rows = max(0, math.ceil(float(wall_height_mm) / NOGGING_CENTRES_MM - 1e-6) - 1)
        if rows:
            add("noggings", "Framing", "Noggings between studs", float(run) * rows, "lm", ("Carpentry",), status=estimate,
                note=f"{rows} {'row' if rows == 1 else 'rows'} in walls {wall_height_mm:,.0f} mm high, so no stud is held further apart than 1,350 mm. Openings are not taken out")
    upper = next((r["quantity"] for r in floors if r["key"] == "floor" and r["status"] != "Needs review"), None)
    if said.get("joists_mm") and above_ground and upper:
        add("floor_joists", "Structural members", f"Floor joists at {said['joists_mm']} mm centres", float(upper) * 1000.0 / said["joists_mm"], "lm", ("Carpentry",), status=estimate,
            note="The floor area over the joist centres printed on the plans. Trimmers and blocking are not in it")
    for schedule, kn in sorted((said.get("bracing_kn") or {}).items()):
        add("bracing." + re.sub(r"\W+", "_", schedule.lower()), "Framing", f"Bracing strength needed, schedule {schedule}", kn, "kN", ("Carpentry",), status=measured, note="As printed on the bracing plan")
    for m in said.get("members") or ():
        if m["count"]:
            add(f"member.{m['mark'].lower()}", "Structural members", f"{m['mark']}: {m['size']}", m["count"], "No.", ("Carpentry",), status=estimate,
                note=f"One for each {m['mark']} on the plans, sized by the schedule on PDF page {m['page_index'] + 1}. Lengths are on the engineer's drawings")
    for size, n in sorted((said.get("posts") or {}).items()):
        add("post." + re.sub(r"\W+", "_", size.lower()), "Structural members", f"Posts and piers, {size}", n, "No.", ("Carpentry",), status=estimate, note="One for each label on this floor plan. A label may stand for a pair")
    if set(cladding) == {"brick_veneer"} and outer_wall_m2:
        add("bricks", "Masonry", "Face bricks, before waste", round(float(outer_wall_m2) * BRICKS_PER_M2), "No.", ("Bricklaying",), status=estimate,
            note=f"{BRICKS_PER_M2:g} standard bricks to a square metre of outside wall. Check the brick size chosen")
    elif cladding and all("block" in c for c in cladding) and outer_wall_m2:
        add("blocks", "Masonry", "Blocks, before waste", round(float(outer_wall_m2) * BLOCKS_PER_M2), "No.", ("Bricklaying",), status=estimate, note="12.5 standard 390 x 190 blocks to a square metre")
    if on_ground and slab_m2 and said.get("slab_mesh"):
        add("slab_mesh", "Slab", f"Slab mesh, {said['slab_mesh']}", float(slab_m2) * MESH_LAP, "m²", ("Concreting",), status=estimate, note="The slab area with 15% for laps")
    if on_ground and said.get("footings"):
        from pb_residential_footings import add_footing_rows

        add_footing_rows(add, said["footings"], outside_lm=slab_edge_lm, estimate=estimate, measured=measured)
    trench = said.get("trench_mesh") or ()
    if on_ground and slab_edge_lm and len(trench) == 1:
        n, dia = trench[0]
        add("trench_mesh", "Slab", f"Edge beam trench mesh, {n}-L{dia}TM", float(slab_edge_lm) * 1.1, "lm", ("Concreting",), status=estimate,
            note="One layer round the slab edge with 10% for laps. Inside beams are on the engineer's plan")


__all__ = ["member_schedule", "posts_on_the_plan", "structure_said", "lintels_by_width", "add_structure_rows"]
