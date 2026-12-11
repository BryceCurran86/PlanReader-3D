"""Bind 3Laurel benchmark items to layered-plan production objects by their place on the drawing, and nothing else.

``collect`` (private: needs the original PDF and the new customer rows) writes ``location_evidence.json``.
``bind`` (public) turns that file into ``identity_map.json`` and ``unbound_items.json``. Values are never read.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
UNIVERSE = ROOT / "benchmarks/frozen_holdout/full_plan_v2/projects/au_qld_3laurel/object_universe.json"
SOURCE_SHA256 = "014e9f68b377bef4fb556de61b83a94388792dfa4bfb8ea981644f9c323e9e2e"
PROJECT = "au_qld_3laurel"
FAMILIES = ("opening_area", "floor_finish_area", "ceiling_lining", "wall_finish_area")
TOUCH = 1.0                                              # points; boxes that share an edge


def _mid(b):
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _holds(outer, inner) -> bool:
    x, y = _mid(inner)
    return outer[0] <= x <= outer[2] and outer[1] <= y <= outer[3]


def _axis(b) -> int:
    """0 when the gap runs across the page, 1 when it runs down it."""
    return 0 if b[2] - b[0] >= b[3] - b[1] else 1


def _apart(a, b, k) -> float:
    return max(a[k] - b[k + 2], b[k] - a[k + 2], 0.0)


def _overlap(a, b, k) -> float:
    return min(a[k + 2], b[k + 2]) - max(a[k], b[k])


# ---- one function per rule; each returns the ids of every object that fits
def callout(place, objects, _ctx):
    """A size is printed along its gap: same direction, its middle within the gap, no further off than its text height."""
    found = set()
    for label in place["boxes"]:
        size = min(label[2] - label[0], label[3] - label[1])
        for o in objects:
            k = _axis(o["box"])
            if _axis(label) == k and o["box"][k] <= _mid(label)[k] <= o["box"][k + 2] and _apart(label, o["box"], 1 - k) <= size:
                found.add(o["id"])
    return found


def faces_label(place, objects, ctx):
    """The first opening straight out from the label, without passing right through a room on the way."""
    (label,) = place["boxes"]
    mid, found = _mid(label), set()
    for k in (0, 1):                                     # k: the axis the opening runs along
        across = [(o["box"][1 - k] - mid[1 - k], o["id"]) for o in objects
                  if _axis(o["box"]) == k and o["box"][k] <= mid[k] <= o["box"][k + 2]]
        for side in ([d for d in across if d[0] > 0], [d for d in across if d[0] < 0]):
            if side:
                first = min((d for d, _i in side), key=abs)
                a, b = sorted((mid[1 - k], mid[1 - k] + first))
                through = any(r["box"][k] <= mid[k] <= r["box"][k + 2] and a <= r["box"][1 - k] and r["box"][3 - k] <= b
                              for r in ctx["rooms"])
                found |= set() if through else {i for d, i in side if d == first}
    return found


def outside_wall_of_room(place, objects, ctx):
    (label,) = place["boxes"]
    rooms = [r["box"] for r in ctx["rooms"]]
    own = [r for r in rooms if _holds(r, label)]
    if len(own) != 1:
        return set()
    wall, found = 3.0, set()                             # an opening's box is as deep as its wall

    def borders(o, room):
        k = _axis(o)
        return _overlap(o, room, k) > 0 and _apart(o, room, 1 - k) <= TOUCH and _overlap(o, room, 1 - k) < wall

    for o in objects:
        if borders(o["box"], own[0]) and not any(borders(o["box"], r) for r in rooms if r != own[0]):
            found.add(o["id"])
    return found - ctx["claimed"]


def room_label(place, objects, _ctx):
    return {o["id"] for o in objects for label in place["boxes"] if _holds(o["box"], label)}


def plan_markers(place, objects, _ctx):
    return {o["id"] for o in objects if all(_holds(o["box"], m) for m in place["boxes"])}


def elevation_view(place, objects, _ctx):
    """Titles stand under their view, so a zone belongs to the next title row down and the last title starting left of it."""
    def view(box):
        below = [t for t in place["titles"] if t[1] > box[3]]
        row = min((t[1] for t in below), default=None)
        left = [t for t in below if abs(t[1] - row) <= TOUCH and t[0] - place["title_indent"] <= _mid(box)[0]] if below else []
        return max(left, key=lambda t: t[0], default=None)

    found = set()
    for o in objects:
        if view(o["box"]) != place["title"]:
            continue
        tags = [t for t in place["tags"] if view(t) == place["title"]]
        x = _mid(tags[0])[0] if len(tags) == 1 else None
        if not place["tags"] or (x is not None and o["box"][0] <= x <= o["box"][2]):
            found.add(o["id"])
    return found


RULES = {f.__name__: f for f in (callout, faces_label, outside_wall_of_room, room_label, plan_markers, elevation_view)}


def bind(evidence) -> tuple[dict, list[dict]]:
    """(identity map, unbound items). An item is bound only to a single object that no other item claims."""
    by_family = {f: [o for o in evidence["production_objects"] if o["family"] == f] for f in FAMILIES}
    context = {"rooms": by_family["ceiling_lining"], "claimed": set()}
    fits: dict[str, set] = {}
    # the one rule that looks at other items runs last
    for item in sorted(evidence["items"], key=lambda i: i["rule"] == "outside_wall_of_room"):
        objects = [o for o in by_family[item["family"]] if o["page"] == item["page"]]
        fits[item["benchmark_item_id"]] = found = RULES[item["rule"]](item["place"], objects, context)
        if item["family"] == "opening_area":
            context["claimed"] |= found
    bindings, unbound = [], []
    for item in evidence["items"]:
        name = item["benchmark_item_id"]
        found = fits[name]
        rivals = sorted(other for other, theirs in fits.items() if other != name and found & theirs)
        if len(found) == 1 and not rivals:
            bindings.append({"benchmark_item_id": name, "production_family": item["family"],
                             "production_object_identity_refs": sorted(found)})
        else:
            unbound.append({"benchmark_item_id": name, "production_candidates": len(found), "shares_candidates_with": rivals,
                            "reason": item.get("if_unbound", "place_not_unique")})
    return ({"project_id": PROJECT, "schema_version": "1.0.0", "source_sha256s": [evidence["source_sha256"]],
             "bindings": sorted(bindings, key=lambda b: b["benchmark_item_id"])},
            sorted(unbound, key=lambda u: u["benchmark_item_id"]))


# ---- private: read the places off the drawing
def collect(pdf: Path, customer_rows: Path) -> dict:
    import fitz

    data = pdf.read_bytes()
    if sha256(data).hexdigest() != SOURCE_SHA256:
        raise SystemExit("not the 3Laurel original")
    lines: dict[int, list] = {}
    with fitz.open(stream=data, filetype="pdf") as doc:
        for n in (3, 11, 12, 13, 15):
            lines[n] = [("".join(s["text"] for s in ln["spans"]).strip(), [round(v, 1) for v in ln["bbox"]], ln["spans"][0]["size"])
                        for block in doc[n - 1].get_text("dict")["blocks"] for ln in block.get("lines", []) if ln["spans"]]

    def printed(n, text, size=None):
        return [b for t, b, s in lines[n] if t == text and (size is None or abs(s - size) < 0.3)]

    def two_line(first, second):                         # the size on one line, the window type on the next
        return [[a, b] for a in printed(3, first) for b in printed(3, second)
                if 0 <= b[1] - a[3] <= 1.0 and _overlap(a, b, 0) > 0]

    def label(text, pick=None):                          # a room name on the plan is set larger than the dimension strings
        found = printed(3, text, 9.7)
        if pick is not None:
            found = [b for b in found if pick(b)]
        if len(found) != 1:
            raise SystemExit(f"{text}: {len(found)} labels")
        return found[0]

    entry = label("ENTRY")
    main_porch = label("PORCH", lambda b: _overlap(b, entry, 1) > 0)        # "ENTRY PORCH": beside the entry
    flat_porch = label("PORCH", lambda b: b != main_porch)
    flat_side = label("BED 5")                                              # bed 5 is in the granny flat
    alfrescos = sorted(printed(3, "ALFRESCO", 9.7), key=lambda b: abs(b[0] - flat_side[0]))
    main_rooms = [label(t) for t in ("MEDIA", "BED 4", "WC", "BED 2", "BED 3", "LDY", "ENS", "MASTER BED")]
    flat_rooms = [label("BED 5"), min(printed(3, "BATH", 9.7), key=lambda b: abs(b[0] - flat_side[0]))]

    universe = json.loads(UNIVERSE.read_text(encoding="utf-8"))
    items = []

    def add(ref, family, page, rule, place, **more):
        items.append({"object_ref": ref, "family": family, "page": page, "rule": rule, "place": place, **more})

    unplaced = {
        "1800x610_asw_obs:01": ("callout", *two_line("1,800 - 610", "asw obs")),
        "1800x910_asw:01": ("callout", *two_line("1,800 -", "910 asw")),
        "2100x2700_assd:01": ("callout", printed(3, "21 - 27 - assd")),
        "600x1210_asw_obs:01": ("callout", *two_line("600 - 1,210", "asw obs")),
        "600x1210_asw_obs:02": ("callout", *two_line("600 - 1,210", "asw obs")),
        "1200_main_entry_hinged:01": ("faces_label", [main_porch]), "0870_gf_entry_hinged:01": ("faces_label", [flat_porch]),
        "0870_garage_personnel_hinged:01": ("outside_wall_of_room", [label("GARAGE")])}
    for group in ("external_openings", "internal_room_access_openings", "internal_sliding_joinery_openings"):
        for o in universe[group]:
            box = o["attributes"].get("source_bbox_pdf_pt")
            rule, *callouts = ("callout", [box]) if box else unplaced[o["object_ref"].split(":p3:")[1]]
            boxes = [b for c in callouts for b in c]
            more = {"if_unbound": "two_identical_callouts_and_the_item_does_not_say_which"} if len(callouts) > 1 else {}
            add(o["object_ref"], "opening_area", 3, rule,
                {"boxes": boxes, "from": "benchmark_object_universe" if box else "original_sheet"}, **more)

    surface = "3laurel:surface:"
    for name, boxes in (("media", [label("MEDIA")]), ("bed2", [label("BED 2")]), ("bed3", [label("BED 3")])):
        add(surface + "floor:" + name, "floor_finish_area", 3, "room_label", {"boxes": boxes, "from": "original_sheet"})
    for name, page, letters in (("bathroom", 11, "ABCD"), ("main_wc", 11, "EF"), ("laundry", 13, "ABCD"), ("gf_ensuite_laundry", 15, "ABCD")):
        add(surface + "floor:" + name, "floor_finish_area", page, "plan_markers",
            {"boxes": [b for c in letters for b in printed(page, c, 10.0)], "from": "original_sheet"})
    many, none = "one_benchmark_surface_is_many_production_rooms", "production_has_no_row_for_this_open_area"
    for name, boxes, why in (("garage", [label("GARAGE")], "place_not_unique"), ("main_living", main_rooms, many),
                             ("gf_living", flat_rooms, many), ("main_porch", [main_porch], none), ("gf_porch", [flat_porch], none),
                             ("gf_alfresco", alfrescos[:1], none), ("main_alfresco", alfrescos[1:], none)):
        add(surface + "ceiling:" + name, "ceiling_lining", 3, "room_label", {"boxes": boxes, "from": "original_sheet"}, if_unbound=why)
    for name, page, title, tag in (
            ("laundry_D_skirting", 13, "Laundry D", None), ("bathroom_C_shower_net", 11, "Bathroom C", "SHW"),
            ("ensuite_B_shower_return_net", 12, "Ensuite B", "SHW"), ("ensuite_D_shower_return_net", 12, "Ensuite D", "SHW"),
            ("gf_ensuite_B_shower_return_net", 15, "GF Ens/Ldry B", "SHW"), ("gf_ensuite_D_shower_return_net", 15, "GF Ens/Ldry D", "SHW"),
            ("ensuite_rear_flat_after_niche", 12, "Ensuite A", "NICHE"), ("gf_ensuite_rear_flat_after_niche", 15, "GF Ens/Ldry C", "NICHE")):
        titles = [b for _t, b, s in lines[page] if abs(s - 15.6) < 0.3]
        (own,) = printed(page, title, 15.6)
        # the NICHE tag on the niche itself is set smaller than the one on the dimension string
        tags = printed(page, tag, 6.9 if tag == "NICHE" else 7.8) if tag else []
        add(surface + "wall_tile:" + name, "wall_finish_area", page, "elevation_view",
            {"title": own, "titles": titles, "title_indent": 40.0, "tags": tags, "from": "original_sheet"})

    truth = json.loads((UNIVERSE.parent / "reference_takeoff.json").read_text(encoding="utf-8"))["items"]
    name_of = {i["expected_object_refs"][0]: i["item_id"] for i in truth if len(i["expected_object_refs"]) == 1}
    items = [{"benchmark_item_id": name_of[i.pop("object_ref")], **i} for i in items]
    objects = []
    for row in json.loads(customer_rows.read_text(encoding="utf-8")):
        proof = row["commercial_projection_provenance"]
        if proof["quantity"]["family"] in FAMILIES:
            (entity,) = proof["quantity"]["input_entity_ids"]
            objects.append({"id": entity, "family": proof["quantity"]["family"], "page": int(row["source_page"]),
                            "box": [round(v, 2) for v in proof["source_trace"]["source_bbox"]]})
    return {"source_sha256": SOURCE_SHA256, "units": "PDF points, origin top left",
            "items": sorted(items, key=lambda i: i["benchmark_item_id"]),
            "production_objects": sorted(objects, key=lambda o: (o["family"], o["page"], o["box"]))}


def _write(name: str, value) -> None:
    if name == "location_evidence.json":                 # one item or object per line
        body = ",\n".join(
            f" {json.dumps(k)}: " + ("[\n" + ",\n".join("  " + json.dumps(row) for row in v) + "\n ]" if isinstance(v, list) else json.dumps(v))
            for k, v in value.items())
        text = "{\n" + body + "\n}"
    else:
        text = json.dumps(value, indent=1)
    (HERE / name).write_text(text + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("bind")
    private = commands.add_parser("collect")
    private.add_argument("pdf", type=Path)
    private.add_argument("customer_rows", type=Path)
    args = parser.parse_args()
    if args.command == "collect":
        _write("location_evidence.json", collect(args.pdf, args.customer_rows))
    mapped, unbound = bind(json.loads((HERE / "location_evidence.json").read_text(encoding="utf-8")))
    _write("identity_map.json", mapped)
    _write("unbound_items.json", unbound)
    print(f"{len(mapped['bindings'])} bound, {len(unbound)} unbound")


if __name__ == "__main__":
    main()
