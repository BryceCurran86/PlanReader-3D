"""What each door and window needs besides itself: glass, reveals, sills, flashings, hinges and handles, and how the plan agrees with its schedule."""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

from pb_residential_opening_schedule import tag_key

SECTION = "Doors and windows"
GLASS_DOORS = {"sliding_door", "stacker", "corner_stacker", "bifold"}
DOOR_KINDS = {"door", "hinged_door", "cavity_slider", "robe_slider", "sliding_door", "stacker", "corner_stacker", "bifold", "garage_door"}
HINGES_TO_A_LEAF = 3
WIDEST_SINGLE_LEAF_MM = 1250.0
SILL_FROM_MM = 100.0                       # a window lower than this stands on the floor and has a threshold, not a sill
FULL_HEIGHT_MM = 2000.0
LOWEST_DOOR_MM = 1800.0
FRAMES_APART_MM = 150.0                    # no more than a jamb between a door and its sidelight
WALL_OF_GLASS_MM = (2400.0, 2100.0)        # at least this wide and this high
WET_ROOM_RE = re.compile(r"\b(?:WC|W\.C\.?|TOILET|POWDER|PDR|BATH|BATHROOM|ENS|ENSUITE)\b", re.IGNORECASE)
_OPENS_AS = {"sliding": "sliding_door", "cavity slider": "cavity_slider", "hinged": "door", "bi-fold": "bifold", "stacker": "stacker",
             "roller": "garage_door", "sectional": "garage_door"}


def _num(value: Any) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def _wide(o: Mapping[str, Any]) -> float:
    return _num(o.get("takeoff_width_mm")) or _num(o.get("measured_opening_width_mm")) or _num(o.get("opening_width_mm")) or _num(o.get("width_mm"))


def _high(o: Mapping[str, Any]) -> float:
    return _num(o.get("opening_height_mm")) or _num(o.get("height_mm"))


def _kind(o: Mapping[str, Any]) -> str:
    return str(o.get("opening_category") or o.get("category") or "").lower()


def doors_by_their_schedule(openings: Sequence[Mapping[str, Any]], schedule: Mapping[str, Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """An opening with nothing seen in it, whose own tag is a door on the schedule, is the door the schedule says."""
    out: list[Mapping[str, Any]] = []
    for o in openings:
        tag = tag_key(o.get("label"))
        said = schedule.get(tag) if _kind(o) == "open_passage" and re.match(r"[A-Z]*D\d", tag) else None
        kind = _OPENS_AS.get(str((said or {}).get("opens") or ""))
        out.append(dict(o, opening_category=kind, named_by="its_entry_on_the_door_schedule") if kind else o)
    return out


def is_glazed(o: Mapping[str, Any]) -> bool:
    """A door that slides between two rooms is a robe's, a laundry's or an ensuite's panel: glass only where the plans say so."""
    kind, said = _kind(o), o.get("schedule") or {}
    if kind == "sliding_door" and o.get("wall_location") == "internal" and not _on_the_shared_lobby(o):
        return bool(said.get("leaf") == "glazed" or said.get("glass") or o.get("glazing_type"))
    return kind == "window" or kind in GLASS_DOORS or kind in ("door", "hinged_door") and (o.get("schedule") or {}).get("leaf") == "glazed"


def glass_of(o: Mapping[str, Any]) -> str:
    """clear, obscure, or empty when neither the schedule nor the label says."""
    said = str((o.get("schedule") or {}).get("glass") or "")
    if said:
        return said
    words = f"{o.get('glazing_type') or ''} {o.get('label') or ''}".upper().replace("_", " ")
    return "obscure" if re.search(r"\bOBS(?:CURED?)?\b|\bOPAQUE\b|\bFROSTED\b", words) else ""


def _on_the_shared_lobby(o: Mapping[str, Any]) -> bool:
    """Whether the opening is between the lobby flats share and a flat or a stair: indoors, but still somebody's front door."""
    from pb_residential_planted_ground import NO_NAME_LOBBY

    return NO_NAME_LOBBY in (o.get("adjacent_room_names") or ())


def note_frames_side_by_side(openings: Sequence[dict[str, Any]], mm_per_pt: Any) -> None:
    """Put ``frames_beside`` on each outside opening that stands in one line with another, a jamb apart: a door and its sidelight, or windows joined."""
    mm = _num(mm_per_pt)
    placed = [o for o in openings if (o.get("wall_location") == "external" or _on_the_shared_lobby(o)) and (_kind(o) == "window" or _kind(o) in DOOR_KINDS - {"garage_door", "robe_slider", "cavity_slider"})
              and len(o.get("bounds_pdf_pts") or ()) == 4]
    if not mm:
        return
    for i, a in enumerate(placed):
        for b in placed[i + 1:]:
            p, q = a["bounds_pdf_pts"], b["bounds_pdf_pts"]
            for along in (0, 1):
                other = 1 - along
                deep = [v[other + 2] - v[other] for v in (p, q)]
                level = min(p[other + 2], q[other + 2]) - max(p[other], q[other])
                gap = (max(p[along], q[along]) - min(p[along + 2], q[along + 2])) * mm
                if level >= 0.5 * min(deep) and -100.0 <= gap <= FRAMES_APART_MM and all(v[along + 2] - v[along] >= 1.5 * d or _kind(o) in ("door", "hinged_door")
                                                                                          for v, d, o in zip((p, q), deep, (a, b))):
                    a.setdefault("frames_beside", []).append(str(b.get("opening_id")))
                    b.setdefault("frames_beside", []).append(str(a.get("opening_id")))
                    break


def frames_joined(openings: Sequence[Mapping[str, Any]]) -> tuple[list[Mapping[str, Any]], int]:
    """(the windows that are a sidelight to a door, how many windows are joined to other windows)."""
    by_id = {str(o.get("opening_id")): o for o in openings}
    lights, joined = [], 0
    for o in openings:
        beside = [_kind(by_id[i]) for i in o.get("frames_beside") or () if i in by_id]
        if _kind(o) == "window" and beside:
            if set(beside) & {"door", "hinged_door"}:
                lights.append(o)
            elif "window" in beside:
                joined += 1
    return lights, joined


def hardware(openings: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Counts and lengths that follow from what each opening is, how big it is and where it stands."""
    n = dict.fromkeys(("butt_hinges", "lift_off_hinges", "entrance_sets", "privacy_sets", "passage_sets", "cavity_kits", "door_stops", "door_seals", "opening_windows"), 0)
    lm = dict.fromkeys(("reveals", "sills", "flashing"), 0.0)
    no_height = 0
    for o in openings:
        kind, wide, high = _kind(o), _wide(o) / 1000.0, _high(o) / 1000.0
        # glass is taken as in an outside wall unless the plan is read otherwise
        outside = o.get("wall_location") == "external" or (kind == "window" or kind in GLASS_DOORS) and o.get("wall_location") != "internal"
        front = outside or _on_the_shared_lobby(o)
        wet = any(WET_ROOM_RE.search(str(r)) for r in o.get("adjacent_room_names") or ())
        if kind in ("door", "hinged_door"):
            leaves = 2 if _wide(o) > WIDEST_SINGLE_LEAF_MM and (o.get("schedule") or {}).get("opens") != "pivot" else 1
            n["lift_off_hinges" if wet else "butt_hinges"] += HINGES_TO_A_LEAF * leaves
            n["entrance_sets" if front else "privacy_sets" if wet else "passage_sets"] += 1
            n["door_stops"] += leaves
        elif kind == "cavity_slider":
            n["cavity_kits"] += 1
            n["privacy_sets" if wet else "passage_sets"] += 1
        if front and (kind in ("door", "hinged_door") or kind in GLASS_DOORS):
            n["door_seals"] += 1
        if kind == "window":
            n["opening_windows"] += (o.get("schedule") or {}).get("opens") != "fixed" and "fixed" not in str(o.get("glazing_type") or "")
        if outside and (kind == "window" or kind in GLASS_DOORS):
            if not high:
                no_height += 1
                continue
            sill = o.get("sill_height_mm")
            on_floor = kind != "window" or (_num(sill) < SILL_FROM_MM if sill is not None else high * 1000.0 >= FULL_HEIGHT_MM)
            lm["reveals"] += 2.0 * high + (1.0 if kind in GLASS_DOORS else 2.0) * wide
            lm["sills"] += 0.0 if on_floor else wide
        if outside and (kind in ("window", "door", "hinged_door") or kind in GLASS_DOORS):
            lm["flashing"] += (2.0 if kind == "window" else 1.0) * wide
    return {**n, **{f"{k}_lm": round(v, 3) for k, v in lm.items()}, "outside_glass_with_no_height": no_height}


_LISTED_TOTAL_RE = re.compile(r"\bGRAND TOTAL\s*:?\s*(\d{1,3})\b", re.IGNORECASE)


def windows_listed_and_not_read(openings: Sequence[Mapping[str, Any]], text: str) -> tuple[int, int]:
    """(listed, short): the total under the one window schedule printed on this plan's own sheet, and how many fewer windows and glass doors were read."""
    text = " ".join(str(text or "").split())
    totals = _LISTED_TOTAL_RE.findall(text)
    if len(totals) != 1 or len(re.findall(r"\bWINDOW SCHEDULE\b", text, re.IGNORECASE)) != 1 or re.search(r"\bDOOR (?:AND WINDOW )?SCHEDULE\b", text, re.IGNORECASE):
        return 0, 0
    return int(totals[0]), max(0, int(totals[0]) - sum(1 for o in openings if is_glazed(o)))


def schedule_against_plan(openings: Sequence[Mapping[str, Any]], listed: Sequence[str], printed_on_plans: Sequence[str]) -> dict[str, list[str]]:
    """Tags the schedule lists that no plan prints, and tags on this plan's openings that the schedule leaves out."""
    on_list, printed = {tag_key(t) for t in listed} - {""}, {tag_key(t) for t in printed_on_plans} - {""}
    letters = {re.sub(r"\d+[A-Z]?$", "", t) for t in on_list}
    tags = {tag_key(o.get("label")) for o in openings} - {""}

    def order(found: set[str]) -> list[str]:
        return sorted(found, key=lambda t: (re.sub(r"\d.*", "", t), int(re.search(r"\d+", t).group()), t))

    return {"listed_not_drawn": order(on_list - printed - tags) if len(on_list & (printed | tags)) >= 0.5 * len(on_list) else [],
            "drawn_not_listed": order({t for t in tags - on_list if re.sub(r"\d+[A-Z]?$", "", t) in letters})}


def add_opening_rows(add, openings: Sequence[Mapping[str, Any]], *, measured: str, estimate: str, review: str) -> list[dict[str, Any]]:
    """The rows for glass, what the schedules say, reveals, sills, flashings and hardware. Returns the sums to check."""
    if not openings:
        return []
    checks: list[dict[str, Any]] = []
    glazed = [o for o in openings if is_glazed(o)]
    sized = [o for o in glazed if _num(o.get("opening_area_m2"))]
    bare = len(glazed) - len(sized)
    if sized:
        total = round(sum(_num(o["opening_area_m2"]) for o in sized), 3)
        by_glass: dict[str, float] = {}
        for o in sized:
            by_glass[glass_of(o)] = by_glass.get(glass_of(o), 0.0) + _num(o["opening_area_m2"])
        add("glass", SECTION, "Glazed area, windows and glass doors", total, "m²", ("Glazing",), status=review if bare else measured,
            note=(f"{bare} more {'have' if bare > 1 else 'has'} no height on the plans and {'are' if bare > 1 else 'is'} not in this. " if bare else "")
                 + "To the size of each opening, so the panes are a little smaller")
        if set(by_glass) - {""}:
            for name, area in sorted(by_glass.items(), key=lambda g: (not g[0], -g[1])):
                add(f"glass.{name or 'not_stated'}", SECTION, f"{name.capitalize()} glass" if name else "Glass type not given on the plans", area, "m²", (),
                    kind="part", of="glass", status=review if bare else measured)
            gap = round(sum(by_glass.values()) - total, 3)
            checks.append({"check": "Glass types add up", "total": total, "sum_of_parts": round(sum(by_glass.values()), 3), "difference": gap, "unit": "m²", "passed": abs(gap) <= 0.02})
    walls = [o for o in sized if _wide(o) >= WALL_OF_GLASS_MM[0] and _high(o) >= WALL_OF_GLASS_MM[1]]
    if walls:
        add("walls_of_glass", SECTION, "Full-height glass, 2.4 m wide or more", sum(_num(o["opening_area_m2"]) for o in walls), "m²", ("Glazing",),
            note=f"{len(walls)} opening{'s' if len(walls) > 1 else ''}. Already in the glazed area above")
    lights, joined = frames_joined(openings)
    add("sidelights", SECTION, "Sidelights beside doors", len(lights), "No.", (), note="Already in the windows above. Order with the door frame")
    add("joined_windows", SECTION, "Windows joined to the window beside them", joined, "No.", (), note="Already in the windows above. Allow for a joining mullion")
    for key, title, said, of_kind in (("listed_windows", "Windows with a type on the schedule", "opens", lambda o: _kind(o) == "window"),
                                      ("listed_doors", "Doors with a leaf type on the schedule", "leaf", lambda o: _kind(o) in DOOR_KINDS)):
        named: dict[str, int] = {}
        for o in openings:
            if of_kind(o) and (o.get("schedule") or {}).get(said):
                named[o["schedule"][said]] = named.get(o["schedule"][said], 0) + 1
        if named:
            add(key, SECTION, title, sum(named.values()), "No.", (), note="Already in the total openings above")
            for name, count in sorted(named.items(), key=lambda g: -g[1]):
                add(f"{key}.{name.replace(' ', '_').replace('-', '_')}", SECTION, name.capitalize(), count, "No.", (), kind="part", of=key)
    fire: dict[str, int] = {}
    for o in openings:
        if (o.get("schedule") or {}).get("fire_rating"):
            fire[o["schedule"]["fire_rating"]] = fire.get(o["schedule"]["fire_rating"], 0) + 1
    if fire:
        add("fire_doors", SECTION, "Fire rated openings", sum(fire.values()), "No.", ("Carpentry",), note="Already in the total openings above. "
            + ", ".join(f"{n} at {rating}" for rating, n in sorted(fire.items())))
    h = hardware(openings)
    short = f"{h['outside_glass_with_no_height']} with no height left out. " if h["outside_glass_with_no_height"] else ""
    status = review if short else estimate
    add("reveals", SECTION, "Reveals, windows and glass doors", h["reveals_lm"], "lm", ("Carpentry",), status=status,
        note=f"{short}Four sides of each window and three of each glass door. Leave out where the wall lining returns to the frame")
    add("sills", SECTION, "Outside sills under windows", h["sills_lm"], "lm", (), status=status, note=f"{short}Windows that reach the floor are not in this")
    add("opening_flashing", SECTION, "Flashing at heads and sills", h["flashing_lm"], "lm", (), status=estimate,
        note="Outside doors and windows, to the width of each opening. No laps allowed for")
    add("hinges", SECTION, "Door hinges", h["butt_hinges"] + h["lift_off_hinges"], "No.", ("Carpentry",), status=estimate,
        note=f"{HINGES_TO_A_LEAF} to each hinged leaf" + (f". {h['lift_off_hinges']} are on bathroom and toilet doors, where lift-off hinges are used" if h["lift_off_hinges"] else ""))
    sets = h["entrance_sets"] + h["privacy_sets"] + h["passage_sets"]
    add("handle_sets", SECTION, "Door handle sets", sets, "No.", ("Carpentry",), status=estimate, note="One to each hinged and cavity door")
    if sets:
        for key, item in (("entrance_sets", "Entrance sets, outside doors"), ("privacy_sets", "Privacy sets, bathrooms and toilets"), ("passage_sets", "Passage sets")):
            add(f"handle_sets.{key[:-5]}", SECTION, item, h[key], "No.", (), kind="part", of="handle_sets", status=estimate)
    add("cavity_kits", SECTION, "Cavity door kits", h["cavity_kits"], "No.", ("Carpentry",), status=estimate)
    add("door_seals", SECTION, "Weather seals, outside doors", h["door_seals"], "No.", ("Carpentry",), status=estimate)
    return checks


def note_the_schedule_check(rows: Sequence[dict[str, Any]], found: Mapping[str, Sequence[str]]) -> None:
    """Say on the openings total where the plans and the schedule do not agree."""
    said = [f"{what}: {', '.join(found[key][:8])}{' and more' if len(found[key]) > 8 else ''}"
            for key, what in (("listed_not_drawn", "On the schedule and on no floor plan"), ("drawn_not_listed", "On this plan and not on the schedule")) if found.get(key)]
    row = next((r for r in rows if r["key"] == "openings"), None)
    if said and row is not None:
        row["note"] = ". ".join([p for p in (row["note"],) if p] + said)


__all__ = ["add_opening_rows", "doors_by_their_schedule", "frames_joined", "glass_of", "hardware", "is_glazed", "note_frames_side_by_side", "note_the_schedule_check", "schedule_against_plan", "windows_listed_and_not_read"]
