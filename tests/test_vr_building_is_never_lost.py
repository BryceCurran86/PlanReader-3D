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


def overlay(p):
    m = E.build_vr_scene_manifest_from_ordered_geometry(p, for_editable_overlay=True)
    return m, E.build_vr_editable_design_from_ordered_geometry(p, m)


def test_no_second_set_of_thin_walls_stands_beside_the_framed_ones():
    m, d = overlay(page())
    assert not [o for o in m["objects"] if o["objectType"] == "wall"] and [o for o in m["objects"] if o["objectType"] == "room"]
    assert d["geometry"]["walls"]


def test_a_door_leaf_drawn_in_a_room_cuts_neither_its_floor_nor_its_ceiling():
    p = page()
    p["residential_review"]["resolved_regions"][0]["polygon_pdf_pts"] = [[0, 0], [100, 0], [100, 100], [52, 100], [52, 60], [48, 60], [48, 100], [0, 100]]
    rooms, *_ = E._extract_rooms_and_origin(p)
    assert len(rooms[0]["poly_m"].simplify(0.001).exterior.coords) == 5
    ceilings = [E.Polygon(c["polygon"]) for c in overlay(p)[1]["geometry"]["ceilings"]]
    assert ceilings[0].area >= 0.97 * 3.5 * 3.5
    assert all(a.intersection(b).area < 0.01 for i, a in enumerate(ceilings) for b in ceilings[i + 1:])


def test_a_sink_sits_on_its_own_bench_whichever_way_the_bench_faces():
    bench = {"kind": "vanity", "item_id": "cabinets-double-vanity-1200-mm-polar-white", "cx_pt": 300, "cy_pt": 50,
             "width_m": 2.0, "depth_m": 0.6, "height_m": 0.9, "turn": 1}
    sink = {"kind": "sink", "item_id": "bathroom-double-bowl-kitchen-sink-white", "host_kind": "vanity", "cx_pt": 300, "cy_pt": 40,
            "width_m": 0.76, "depth_m": 0.39, "height_m": 0.085, "turn": 1}
    top = next(i for i in overlay(page(fixtures=[bench, sink]))[1]["catalogue"]["items"] if i["target"] == "worktop")
    # a bench turned to face +x runs along z: 0.35 m up the page is 0.35 m towards its +x end
    assert [round(v, 2) for v in top["point"]] == [0.35, 0.02, 0.0] and top["turn"] == 0


def test_nothing_is_guessed_into_a_room_or_left_out_in_the_yard():
    toilet = {"kind": "toilet", "item_id": "bathroom-close-coupled-toilet-white", "cx_pt": 900, "cy_pt": 50, "width_m": 0.39, "depth_m": 0.66,
              "height_m": 0.79, "turn": 0}
    _, d = overlay(page(fixtures=[toilet]))
    assert not [i for i in d["catalogue"]["items"] if i["target"] != "ceiling"]
    assert d["orderedGeometrySummary"]["fixturesOutsideHouse"] == 1


def test_a_door_opens_from_its_drawn_hinge_whichever_way_the_wall_runs():
    op = {"hinge_pdf_pts": [[10, 0]], "open_leaf_end_pdf_pts": [[10, 24]]}
    at = dict(scale_m=0.035, ox=0.0, oy=0.0)
    assert E._drawn_swing(op, {"start": [0, 0], "end": [3, 0]}, mid=0.77, **at) == ("start", "left")
    assert E._drawn_swing(op, {"start": [3, 0], "end": [0, 0]}, mid=3 - 0.77, **at) == ("end", "right")
    assert E._drawn_swing({}, {"start": [0, 0], "end": [3, 0]}, mid=1, **at) is None


def test_a_wall_is_carried_over_an_opening_drawn_at_its_end():
    walls = [{"start": [1.0, 2.0], "end": [3.0, 2.0], "assembly": {"sourceRole": "internal"}}]
    op = {"bounds_pdf_pts": [100, 1990, 1000, 2010], "wall_location": "internal"}
    assert E._carry_walls_across_end_openings(walls, [op], scale_m=0.001, ox=0.0, oy=0.0) == 1
    assert walls[0]["start"] == [0.1, 2.0] and walls[0]["end"] == [3.0, 2.0]
    assert E._carry_walls_across_end_openings(walls, [op], scale_m=0.001, ox=0.0, oy=0.0) == 0


def test_an_outline_made_from_rooms_is_set_square():
    from shapely.geometry import Polygon
    from pb_vr_ordered_geometry_exporter import _squared_up

    skew = _squared_up(Polygon([(0, 0), (10, 0.2), (10.1, 8), (0, 8)]))
    assert all(a[0] == b[0] or a[1] == b[1] for a, b in zip(skew.exterior.coords, list(skew.exterior.coords)[1:]))
    splay = Polygon([(0, 1), (1, 0), (6, 0), (6, 6), (0, 6)])
    assert _squared_up(splay).symmetric_difference(splay).area < 1e-6


def test_an_empty_model_never_replaces_a_saved_building(tmp_path):
    import json
    import pytest
    from pb_vr_local_suite_server import publish_workspace_to_local_vr

    scope = {k: "x" for k in ("projectId", "documentId", "revisionId", "snapshotId", "sourceSha256")} | {"modelRevision": 1}
    full = {"source": {}, "geometry": {"walls": [{"proposalId": "w"}], "ceilings": []}}
    publish_workspace_to_local_vr("house", manifest={"scope": scope, "objects": []}, design_draft=full, workspaces_root=tmp_path)
    with pytest.raises(ValueError):
        publish_workspace_to_local_vr("house", manifest={"scope": scope, "objects": []}, design_draft={"geometry": {"walls": []}}, workspaces_root=tmp_path)
    assert json.loads((tmp_path / "house" / "editable_design_copy.json").read_text(encoding="utf-8"))["geometry"]["walls"]


def test_an_upper_storey_stands_where_the_shared_stair_puts_it():
    from pb_vr_ordered_geometry_exporter import build_multistorey_vr_design_from_ordered_geometry, build_vr_scene_manifest_from_ordered_geometry

    def page(index, x0, stair_x):
        ring = [[x0, 100], [400, 100], [400, 400], [x0, 400]]
        return {"status": "CANDIDATE", "page_index": index, "mm_per_pt": 35.277778, "source_sha256": "a" * 64,
                "regions": [{"region_id": "r1", "role": "named_region", "display_name": "LIVING", "labels": ["LIVING"], "area_m2": 50.0, "polygon_pdf_pts": ring}],
                "stair_wells": [{"width_mm": 2000.0, "going_mm": 250.0, "bbox_pdf_pts": [stair_x, 200, stair_x + 57, 300]}],
                "residential_review": {"dimension_authority": {"mm_per_pt": 35.277778}}}

    ground, upper = page(0, 100, 300), page(1, 200, 300)                                  # the upper floor covers only the right-hand part
    m = build_vr_scene_manifest_from_ordered_geometry(ground, for_editable_overlay=True)
    g = build_multistorey_vr_design_from_ordered_geometry({"pages": [ground, upper]}, m, user_confirmed_wall_height_mm=2400)
    left = {lvl: min(min(w["start"][0], w["end"][0]) for w in g["geometry"]["walls"] if w["levelId"] == lvl) for lvl in {w["levelId"] for w in g["geometry"]["walls"]}}
    ground_left = left.pop("level-1")
    assert len(left) == 1 and abs(next(iter(left.values())) - ground_left - 3.528) < 0.05
