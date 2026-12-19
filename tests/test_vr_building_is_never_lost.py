"""The VR house keeps its inside walls and is exported in sizes the editor accepts."""
import re
from pathlib import Path

import pb_vr_ordered_geometry_exporter as E

MM = 35.0


def room(rid, name, x0, x1):
    return {"region_id": rid, "display_name": name, "role": "named_region", "area_m2": round((x1 - x0) * 100 * (MM / 1000) ** 2, 3),
            "polygon_pdf_pts": [[x0, 0], [x1, 0], [x1, 100], [x0, 100]]}


def page(segments=(), fixtures=()):
    rooms = [room("r1", "BED 1", 0, 100), room("r2", "BED 2", 103, 203), room("r3", "KITCHEN", 206, 406)]
    return {"page_index": 0, "source_sha256": "a" * 64, "mm_per_pt": MM, "regions": rooms, "structural_wall_segments_pdf_pts": list(segments),
            "source_fixtures_and_electrical": {"floor_fixtures": list(fixtures), "ceiling_fixtures": []},
            "residential_review": {"heights_evidence": {"ceiling_height_mm": 2400}, "resolved_regions": rooms}}


def design(p):
    return E.build_vr_editable_design_from_ordered_geometry(p, E.build_vr_scene_manifest_from_ordered_geometry(p))


def inside_m(d):
    return sum(abs(w["end"][0] - w["start"][0]) + abs(w["end"][1] - w["start"][1]) for w in d["geometry"]["walls"]
               if w["assembly"]["sourceRole"] == "internal")


def test_a_few_drawn_wall_bars_do_not_replace_the_walls_around_the_rooms():
    whole = inside_m(design(page()))
    assert whole > 6.0
    stub = [{"start": [101.5, 0], "end": [101.5, 20], "thickness_mm": 90}]
    assert inside_m(design(page(stub))) == whole
    full = [{"start": [x, 0], "end": [x, 100], "thickness_mm": 90} for x in (101.5, 204.5)]
    assert design(page(full))["orderedGeometrySummary"]["internalWalls"] == 2


def test_fittings_are_sent_in_sizes_the_editor_accepts():
    def fx(kind, item, w, d, h, **more):
        return {"kind": kind, "item_id": item, "cx_pt": 300, "cy_pt": 50, "width_m": w, "depth_m": d, "height_m": h, "turn": 0, **more}

    items = design(page(fixtures=[
        fx("kitchen_bench", "cabinets-drawer-base-cabinet-900-mm-polar-white", 4.092, 0.6, 0.9),
        fx("shower", "bathroom-walk-in-shower-screen-1200-mm-white", 1.372, 0.045, 2.0),
        fx("cooktop", "cabinets-induction-cooktop-600-mm-matte-black", 0.9, 0.529, 0.045, host_kind="kitchen_bench"),
    ]))["catalogue"]["items"]
    by = {i["id"]: i for i in items if i["id"].startswith("src-")}
    benches = [i for i in by.values() if "drawer-base" in i["itemId"]]
    assert [b["cabinet"]["widthM"] for b in benches] == [2.046, 2.046] and not any("fixtureSize" in b for b in benches)
    assert round(benches[1]["point"][0] - benches[0]["point"][0], 3) == 2.046
    shower = next(i for i in by.values() if "shower" in i["itemId"])
    assert min(shower["fixtureSize"].values()) >= 0.05
    cooktop = next(i for i in by.values() if "cooktop" in i["itemId"])
    assert "fixtureSize" not in cooktop and cooktop["hostId"] in {f"worktop:{b['id']}" for b in benches}


def test_the_limits_are_the_editors_own():
    src = (Path(E.__file__).parent / "vr-editor/src/itemPlacement.ts").read_text(encoding="utf-8")
    assert re.search(r"validFixtureSize.*v>=\.05&&v<=10", src) and "o.widthM>=.25&&o.widthM<=3&&" in src
    assert "o.heightM>=.35&&o.heightM<=2.5&&o.depthM>=.25&&o.depthM<=1.2" in src
