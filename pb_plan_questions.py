"""What to ask when a plan set leaves something out, and how much of the house was read off the plan.

A floor plan on its own gives the walls, rooms, doors and windows. It gives no ceiling height, roof or eaves. Those are asked for once, kept with
the drawing, and used only where the drawings are silent. Every line that rests on an answer says so, and no answer counts as read from the plan.
"""
from __future__ import annotations

import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Iterator, Mapping, Optional, Sequence

from pb_residential_scale_unprinted import MM_PER_PT_LIMITS, width_on_the_sheet_pt

ENTERED = "entered_by_the_estimator"
ROOF_SHAPES = {"gable": "Gable (two slopes)", "hip": "Hip (slopes on every side)", "skillion": "Skillion (one slope)", "flat": "Flat"}
WALL_KINDS = {"brick_veneer": "Brick veneer", "fc_or_general_cladding": "Cladding on a timber frame", "rendered_masonry": "Block or masonry"}
FLAT_ROOF_FALL_DEG = 2.0                     # a flat roof still falls to its gutter; the area is a part in a thousand more than flat
# what each answer may be: lowest, highest, step and the usual figure shown beside it
SIZES: dict[str, tuple[float, float, float, str]] = {
    "house_width_m": (2.0, 200.0, 0.1, "Measure it on site, or use any size you know. Nothing can be measured until the scale is known"),
    "plan_page": (1.0, 2000.0, 1.0, "Count the pages of the PDF from 1"),
    "ceiling_mm": (2000.0, 6000.0, 10.0, "Usually 2,400, 2,550 or 2,700"),
    "roof_pitch_deg": (1.0, 60.0, 0.5, "Usually 22.5 for a pitched roof, 3 to 10 for a skillion"),
    "eaves_mm": (0.0, 1500.0, 10.0, "Usually 450 or 600. Leave it on Not sure if you do not know; 0 means no eaves"),
    "door_mm": (1800.0, 4000.0, 10.0, "2,040 is used until you say otherwise, or 2,340 under ceilings of 3,000 and over"),
    "garage_door_mm": (1800.0, 5000.0, 10.0, "2,400 is used until you say otherwise"),
    "window_mm": (300.0, 4000.0, 10.0, "1,500 is used until you say otherwise"),
    "open_passage_mm": (1800.0, 6000.0, 10.0, "The height of an opening with no door in it"),
}
CHOICES = {"roof_shape": ROOF_SHAPES, "outside_walls": WALL_KINDS}
ASKED = {
    "house_width_m": "How wide is the house, from outside wall to outside wall? (m)", "plan_page": "Which page is the floor plan?",
    "ceiling_mm": "What is the ceiling height? (mm)", "roof_shape": "What type of roof is it?", "roof_pitch_deg": "How steep is the roof? (degrees)",
    "eaves_mm": "How wide are the eaves? (mm)", "outside_walls": "What are the outside walls made of?", "door_mm": "How high are the doors? (mm)",
    "garage_door_mm": "How high is the garage door? (mm)", "window_mm": "How high are the windows? (mm)",
    "open_passage_mm": "How high are the openings with no door? (mm)",
}
_OPENING_OF = {"door_mm": "door", "garage_door_mm": "garage_door", "window_mm": "window", "open_passage_mm": "open_passage"}
_CEILING_ON = re.compile(r"ceiling_mm\.(\d{1,4})")             # one floor's own ceiling height, by PDF page
_BY_PAGE = re.compile(r"(ceiling_mm|house_width_m|mm_per_pt)\.(\d{1,4})")

_ANSWERS: ContextVar[Mapping[str, Any]] = ContextVar("answers_about_the_house", default={})


def clean_answers(given: Any) -> dict[str, Any]:
    """Only answers that could be true: a known choice, or a size inside its limits."""
    out: dict[str, Any] = {}
    for key, value in (given.items() if isinstance(given, Mapping) else ()):
        if key in CHOICES:
            if value in CHOICES[key]:
                out[key] = value
            continue
        per_page = _BY_PAGE.fullmatch(str(key))
        name = per_page.group(1) if per_page else key
        limits = MM_PER_PT_LIMITS if name == "mm_per_pt" else SIZES.get(name)
        if limits and isinstance(value, (int, float)) and not isinstance(value, bool) and limits[0] <= float(value) <= limits[1]:
            out[str(key)] = float(value)
    return out


@contextmanager
def house_answers(given: Optional[Mapping[str, Any]]) -> Iterator[Mapping[str, Any]]:
    token = _ANSWERS.set(clean_answers(given))
    try:
        yield _ANSWERS.get()
    finally:
        _ANSWERS.reset(token)


def entered_roof() -> dict[str, Any]:
    """The roof as answered: shape, slope and eaves width, whichever were given."""
    said = _ANSWERS.get()
    out = {name: said[key] for name, key in (("shape", "roof_shape"), ("pitch_deg", "roof_pitch_deg"), ("eaves_mm", "eaves_mm")) if key in said}
    if out.get("shape") == "flat":
        out["pitch_deg"] = FLAT_ROOF_FALL_DEG
    return out


def entered_outside_walls() -> Optional[str]:
    return _ANSWERS.get().get("outside_walls")


def wall_heights_from(answers: Mapping[str, Any], any_page: int) -> dict[int, float]:
    out = {any_page: answers["ceiling_mm"]} if "ceiling_mm" in answers else {}
    return {**out, **{int(m.group(1)): float(v) for k, v in answers.items() if (m := _CEILING_ON.fullmatch(k))}}


def scales_from(answers: Mapping[str, Any]) -> dict[int, float]:
    """Millimetres to a point on each sheet the estimator gave a house width for."""
    return {int(m.group(2)): float(v) for k, v in answers.items() if (m := _BY_PAGE.fullmatch(k)) and m.group(1) == "mm_per_pt"}


def _with_scales(new: dict[str, Any], before: Mapping[str, Any], report: Mapping[str, Any]) -> dict[str, Any]:
    """Each house width turned into the scale of its sheet, from how wide the house was traced there."""
    for page in report.get("pages") or ():
        i = int(page["page_index"])
        width = new.get(f"house_width_m.{i}")
        if width is None:
            new.pop(f"mm_per_pt.{i}", None)
        elif width != before.get(f"house_width_m.{i}") and (across := width_on_the_sheet_pt(page)):
            new[f"mm_per_pt.{i}"] = width * 1000.0 / across
    return new


def opening_heights_from(answers: Mapping[str, Any]) -> dict[str, float]:
    return {kind: answers[key] for key, kind in _OPENING_OF.items() if key in answers}


def _file(folder: Path, digest: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Unknown drawing.")
    return Path(folder) / f"{digest}.house.json"


def saved_house_answers(folder: Path, digest: str) -> dict[str, Any]:
    try:
        return clean_answers(json.loads(_file(folder, digest).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


def save_house_answers(folder: Path, digest: str, answers: Mapping[str, Any]) -> None:
    path = _file(folder, digest)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps(clean_answers(answers), sort_keys=True), encoding="utf-8")
    part.replace(path)


def _plans(pages: Sequence[Mapping[str, Any]]) -> list[tuple[Mapping[str, Any], Mapping[str, Any]]]:
    return [(p, p["residential_review"]) for p in pages if p.get("status") == "CANDIDATE" and p.get("residential_review") and not p.get("already_drawn_on")]


def _roof(review: Mapping[str, Any]) -> Mapping[str, Any]:
    return (review.get("roof_and_exterior") or {}).get("roof_and_drainage") or {}


def _openings(review: Mapping[str, Any]) -> Sequence[Mapping[str, Any]]:
    return (review.get("unified_nine_trade_takeoff") or {}).get("openings") or ()


def _ceiling_from(page: Mapping[str, Any], review: Mapping[str, Any]) -> str:
    heights = review.get("heights_evidence") or {}
    if heights.get("ceiling_height_basis") == ENTERED:
        return "you"
    return "plan" if heights.get("ceiling_height_mm") or heights.get("plate_height_mm") or page.get("authenticated_ceiling_height_mm") else "standard"


def _height_from(opening: Mapping[str, Any]) -> str:
    from pb_residential_heights_ceilings import opening_height_is_assumed

    if not opening.get("opening_height_mm"):
        return "missing"
    if (opening.get("height_evidence") or {}).get("height_source") == ENTERED:
        return "you"
    return "standard" if opening_height_is_assumed(opening) else "plan"


def _under_the_roof(plans: Sequence[tuple[Mapping[str, Any], Mapping[str, Any]]]) -> list[Mapping[str, Any]]:
    """The roof reading of every floor with a roof of its own."""
    return [r for _p, review in plans if (r := _roof(review)) and r.get("roof_outline_basis") not in ("under_ground", "storey_above_not_traced")]


def _roof_from(roof: Mapping[str, Any]) -> dict[str, str]:
    """Where the shape, the slope and the eaves of one roof came from."""
    said = roof.get("roof_entered") or {}
    drawn = bool(roof.get("roof_plan_reading"))
    shape = "plan" if drawn or ((roof.get("gables") or {}).get("gable_evidenced") and "shape" not in said) else "you" if "shape" in said else \
        "standard" if roof.get("main_pitch_degrees") else "missing"
    pitch = "you" if "pitch_deg" in said else "plan" if drawn or roof.get("main_pitch_degrees") else "missing"
    eaves = "you" if "eaves_mm" in said else "plan" if drawn or roof.get("eave_overhang_mm") else "missing"
    return {"shape": shape, "pitch": pitch, "eaves": eaves}


def questions_for(report: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Only what this set does not say, in the order a builder would ask it. A question stays on the list once answered, so it can be changed."""
    from pb_residential_heights_ceilings import opening_height_kind

    plans = _plans(report.get("pages") or ())
    asked: list[dict[str, Any]] = []

    def ask(key: str, why: str, **more: Any) -> None:
        base = key.split(".")[0]
        asked.append({"key": key, "question": ASKED[base], "why": why, "choices": CHOICES.get(base), "limits": SIZES.get(base), **more})

    sheets = report.get("page_selection") or ()
    if len(sheets) > 1 and all(s.get("classification") != "floor_plan" or s.get("reason_code") == "floor_plan_named_by_the_estimator" for s in sheets):
        ask("plan_page", "No sheet in this set says it is a floor plan")
    if not plans:
        return asked
    for page, _review in plans:
        if "scale_confirmed_by" in page and page["scale_confirmed_by"] in (None, ENTERED) and (across := width_on_the_sheet_pt(page)):
            i = int(page["page_index"])
            now = f". It is taken as {across * float(page['mm_per_pt']) / 1000.0:.1f} m for now" if page["scale_confirmed_by"] is None and page.get("mm_per_pt") else ""
            ask(f"house_width_m.{i}", f"Nothing on PDF page {i + 1} confirms its scale{now}. Measure left to right, as the plan lies on the sheet",
                question=ASKED["house_width_m"] + (f" PDF page {i + 1}" if len(plans) > 1 else ""))
    bare = [int(p["page_index"]) for p, review in plans if _ceiling_from(p, review) != "plan"]
    if bare:
        ask("ceiling_mm", "No ceiling height is printed" + ("" if len(bare) == len(plans) else " on PDF page " + ", ".join(str(i + 1) for i in bare)))
        if len(set(bare)) > 1:
            for i in sorted(set(bare)):
                ask(f"ceiling_mm.{i}", f"Only if PDF page {i + 1} is different", question=f"Ceiling height on PDF page {i + 1}, if different (mm)", extra=True)
    roofs = [_roof_from(r) for r in _under_the_roof(plans)]
    if roofs and not any(r["shape"] == "plan" for r in roofs):
        ask("roof_shape", "No roof plan was found")
    if roofs and not any(r["pitch"] == "plan" for r in roofs):
        ask("roof_pitch_deg", "No roof slope is printed")
    if roofs and not any(r["eaves"] == "plan" for r in roofs):
        ask("eaves_mm", "No eaves width is given")
    clad = [(review.get("roof_and_exterior") or {}).get("external_finishes") or {} for _p, review in plans]
    if clad and all(c.get("primary_cladding_system") in (None, "unspecified_external_cladding") or c.get("cladding_basis") == ENTERED for c in clad):
        ask("outside_walls", "The plans do not name the outside wall")
    short: dict[str, int] = {}
    for _p, review in plans:
        for o in _openings(review):
            if _height_from(o) != "plan":
                kind = opening_height_kind(o.get("opening_category"))
                short[kind] = short.get(kind, 0) + 1
    for key, kind in _OPENING_OF.items():
        if kind in short:
            ask(key, f"{short[kind]} {'has' if short[kind] == 1 else 'have'} no height on the plans")
    return asked


# What the finished house rests on, and how much each part counts for.
PARTS = (("outline", "Outside walls", 20), ("rooms", "Rooms and inside walls", 15), ("openings", "Where the doors and windows are", 15),
         ("opening_heights", "Door and window heights", 15), ("ceiling", "Ceiling height", 15), ("roof_shape", "Roof shape", 10),
         ("pitch", "Roof slope", 5), ("eaves", "Eaves width", 5))
SOURCES = ("plan", "you", "standard", "missing")
ROOMS_COVER_AT_LEAST = 0.85                  # the rest of a floor is the thickness of its walls
_NOT_DOORWAYS = ("cupboard_door", "no_leaf_drawn", "pivot_screen", "small_part_open_leaf", "shower_screen", "opening_already_read", "curve_of_a_wall", "gate", "mark_of_an_angle", "a_whole_circle")


def _split(found: Sequence[str]) -> Optional[dict[str, float]]:
    return {s: found.count(s) / len(found) for s in SOURCES} if found else None


def _average(each: Sequence[float]) -> Optional[dict[str, float]]:
    if not each:
        return None
    share = sum(each) / len(each)
    return {"plan": share, "you": 0.0, "standard": 0.0, "missing": 1.0 - share}


def share_from_the_plan(pages: Sequence[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    """How much of the house was read off the drawings, how much was answered, how much is a standard size and how much is still unknown."""
    plans = _plans(pages)
    if not plans:
        return None
    outline, rooms, placed = [], [], []
    for page, review in plans:
        traced = page.get("exterior_wall_envelope") or {}
        ring = bool(traced.get("outer_ring_pdf_pts"))
        outline.append(1.0 if ring else 0.0)
        inside = sum(float(r.get("area_m2") or 0.0) for r in page.get("regions") or ())
        floor = float(traced.get("footprint_area_m2") or 0.0) if ring else 0.0
        rooms.append(min(1.0, inside / (ROOMS_COVER_AT_LEAST * floor)) if floor else 0.5 if inside else 0.0)
        audit = review.get("drawn_opening_audit") or {}
        seen = len(_openings(review))
        lost = sum(a.get("reason") not in _NOT_DOORWAYS for a in audit.get("abstained_arcs") or ()) + len(audit.get("printed_tags_exceed_openings") or ())
        placed.append(seen / (seen + lost) if seen + lost else 0.0)
    roofs = [_roof_from(r) for r in _under_the_roof(plans)]
    shares = {"outline": _average(outline), "rooms": _average(rooms), "openings": _average(placed),
              "opening_heights": _split([_height_from(o) for _p, review in plans for o in _openings(review)]),
              "ceiling": _split([_ceiling_from(p, review) for p, review in plans]),
              "roof_shape": _split([r["shape"] for r in roofs]), "pitch": _split([r["pitch"] for r in roofs]), "eaves": _split([r["eaves"] for r in roofs])}
    counted = [(key, name, weight, shares[key]) for key, name, weight in PARTS if shares[key]]
    whole = sum(weight for _k, _n, weight, _s in counted)
    total = {s: 100.0 * sum(weight * share[s] for _k, _n, weight, share in counted) / whole for s in SOURCES}
    return {"percent": int(total["plan"]),                # rounded down, so 100 means all of it
            "from_you": round(total["you"]), "standard": round(total["standard"]), "missing": round(total["missing"]),
            "parts": [{"key": key, "part": name, **{s: round(100.0 * share[s]) for s in SOURCES}} for key, name, _w, share in counted]}


def share_in_words(share: Mapping[str, Any]) -> str:
    rest = [f"{share[k]}% {words}" for k, words in (("from_you", "from your answers"), ("standard", "standard sizes"), ("missing", "not known yet")) if share[k]]
    return f"{share['percent']}% of this house came from the plan" + (". The rest: " + ", ".join(rest) if rest else "") + "."


NOT_SURE = "Not sure"


def render_questions(st: Any, report: Mapping[str, Any], answers: Mapping[str, Any], key: str) -> Optional[dict[str, Any]]:
    """The questions, with what was answered before. Gives the new answers once the button is pressed."""
    asked = questions_for(report)
    if not asked or not all(hasattr(st, n) for n in ("expander", "number_input", "selectbox", "button")):
        return None
    left = [q for q in asked if q["key"] not in answers and not q.get("extra")]
    title = f"{len(left)} question{'s' if len(left) != 1 else ''} about this house the plans do not answer" if left else "Your answers about this house"
    new = {k: v for k, v in answers.items() if k not in {q["key"] for q in asked}}
    with st.expander(title, expanded=bool(left)):
        st.caption("Answer what you know and leave the rest. Your answers fill in the 3D house and the take-off, marked as yours. Anything printed on the plans always wins.")
        shape = answers.get("roof_shape")
        for q in asked:
            if q["choices"]:
                names = [NOT_SURE, *q["choices"].values()]
                now = names.index(q["choices"][answers[q["key"]]]) if q["key"] in answers else 0
                picked = st.selectbox(q["question"], names, index=now, help=q["why"], key=f"house_{q['key']}_{key}")
                value = next((k for k, name in q["choices"].items() if name == picked), None)
                shape = value if q["key"] == "roof_shape" else shape
            else:
                if q["key"] == "roof_pitch_deg" and shape == "flat":
                    continue
                low, high, step, usual = q["limits"]
                typed = st.number_input(q["question"], min_value=low, max_value=high, value=answers.get(q["key"]), step=step, placeholder=NOT_SURE,
                                        help=f"{q['why']}. {usual}.", key=f"house_{q['key']}_{key}")
                value = float(typed) if isinstance(typed, (int, float)) and not isinstance(typed, bool) else None
            if value is not None:
                new[q["key"]] = value
        new = clean_answers(_with_scales(new, answers, report))
        if new != dict(answers) and st.button("Use these answers", type="primary", key=f"house_use_{key}"):
            return new
    return None


def render_share(st: Any, pages: Sequence[Mapping[str, Any]]) -> None:
    share = share_from_the_plan(pages)
    if not share or not hasattr(st, "metric"):
        return
    st.metric("Read from the plan", f"{share['percent']}%")
    st.caption(share_in_words(share))
    if hasattr(st, "expander"):
        with st.expander("Where each part of the house came from"):
            st.dataframe([{"Part": p["part"], "From the plan": f"{p['plan']}%", "Your answers": f"{p['you']}%", "Standard size": f"{p['standard']}%",
                           "Not known": f"{p['missing']}%"} for p in share["parts"]], use_container_width=True, hide_index=True)


__all__ = ["clean_answers", "entered_outside_walls", "entered_roof", "house_answers", "opening_heights_from", "questions_for", "render_questions", "render_share",
           "save_house_answers", "saved_house_answers", "scales_from", "share_from_the_plan", "share_in_words", "wall_heights_from"]
