"""Historical shared-room candidate recovery on the reviewed exterior.

Reuse the existing dark-painted room builder and native shared-section
producer. The newer tracer remains immutable; overlapping ring IDs are
reported explicitly so the two geometries cannot be added together.
"""
from collections import Counter
from types import SimpleNamespace

from shapely.geometry import Polygon, box
from pb_layered_wall_doorway_room_ring_shadow import (
    build_layered_wall_doorway_room_rings, source_opening_words_from_page,
)
from pb_source_open_passage_connection_shadow import group_native_connected_space_sections

# Literal architectural labels only. KIT is an existing drawing abbreviation;
# retain the native text in the section receipt rather than relabel the source.
OPEN_SECTIONS = ("LIVING", "DINING", "KIT", "KITCHEN", "MEALS", "FAMILY",
                 "LOUNGE", "BREAKFAST", "ENTRY", "HALL", "HALLWAY")
CORE_SECTIONS = frozenset(OPEN_SECTIONS) - {"ENTRY", "HALL", "HALLWAY"}


def group_scoped_native_sections(rings, words, exterior, *, source_sha256, page_index):
    """Scope repeated labels per actual source enclosure, not per sheet."""
    accepted, unresolved = [], []
    rings = tuple(rings)
    for ring in rings:
        poly = Polygon(ring.polygon_pdf_pts, ring.interior_hole_rings_pdf_pts)
        if not poly.is_valid or poly.is_empty or not exterior.buffer(.01).covers(poly):
            continue
        groups, pending = group_native_connected_space_sections(
            SimpleNamespace(rings=(ring,)), words, OPEN_SECTIONS,
            source_sha256=source_sha256, page_index=page_index)
        for row in (*groups, *pending):
            if len(CORE_SECTIONS.intersection(row["section_labels"])) < 2:
                continue
            # Literal source glyphs must not belong to competing polygons.
            competing = False
            for section in row["sections"]:
                label = box(*section["label_bounds_pdf_pts"])
                for other in rings:
                    if other.record_id == ring.record_id:
                        continue
                    alternative = Polygon(other.polygon_pdf_pts, other.interior_hole_rings_pdf_pts)
                    if alternative.is_valid and alternative.contains(label):
                        competing = True
                        break
            if competing:
                unresolved.append(dict(row, perimeter_status="ambiguous_label_ownership",
                    physical_room_count=None, quantity_owner_count=None))
            elif row["perimeter_status"] == "source_candidate":
                accepted.append(row)
            else:
                unresolved.append(row)
    return accepted, unresolved


def recover_historical_shared_rooms(page, rows, words, outer, current, *, source_sha256, page_index):
    """Use historical source opening text, jamb and aperture continuity.

    This is an additive comparison receipt; do not silently replace any
    current geometry, door identity or commercial quantity.
    """
    native_scope = outer.buffer(3)
    inert = {"items": (), "layer": "", "fill": None, "color": None}
    scoped = tuple(row if row.get("rect") is not None and
                   native_scope.intersects(box(*row["rect"]).buffer(.01))
                   else inert for row in rows)
    current_groups, current_unresolved = group_scoped_native_sections(
        current.rings, words, outer, source_sha256=source_sha256, page_index=page_index)
    old = build_layered_wall_doorway_room_rings(scoped,
        source_sha256=source_sha256, page_index=page_index,
        sliding_leaf_frame_closure=True, stacker_leaf_frame_closure=True,
        dark_painted_wall_source=True, door_jamb_returns=True,
        jamb_caps_must_be_wall_ends=True, wall_end_stroke_closures=True,
        wall_mounted_symbol_exclusion=True, aperture_complete_closures=True,
        source_opening_words=source_opening_words_from_page(page,
            source_sha256=source_sha256, page_index=page_index),
        complete_gap_inventory=True, wall_outline_continuity=True)
    recovered, unresolved = group_scoped_native_sections(old.rings, words, outer,
        source_sha256=source_sha256, page_index=page_index)
    for row in recovered:
        parent = Polygon(row["parent_polygon_pdf_pts"], row["interior_holes_pdf_pts"])
        overlaps = []
        for ring in current.rings:
            p = Polygon(ring.polygon_pdf_pts, ring.interior_hole_rings_pdf_pts)
            if not p.is_valid or p.is_empty:
                continue
            area = parent.intersection(p).area
            if area > .05:
                overlaps.append({"current_ring_id":ring.record_id,
                    "current_status":ring.status.value,
                    "fraction_of_current_ring":round(area/p.area,6)})
        row["overlapping_current_rings"] = overlaps
        row["combine_with_current_inventory"] = False
        row["parent_geometry_source"] = "historical_native_shared_room_builder"
    return {"status":"CANDIDATE" if recovered or current_groups else "ABSTAINED",
            "current_shared_candidates":current_groups,
            "current_unresolved_shared_regions":current_unresolved,
            "historical_shared_candidates":recovered,
            "historical_unresolved_shared_regions":unresolved,
            "historical_ring_status_counts":dict(Counter(r.status.value for r in old.rings)),
            "shared_geometry_is_alternative_not_additive":True,
            "physical_room_authenticated":False, "quantity_authorized":False,
            "commercial_publishable":False}


def review_hash_polygons(stage, rings):
    """Distinguish actual hash polygons from a reference-coverage status."""
    by_id = {str(r.record_id):r for r in rings}
    records = []
    for row in stage.get("rings", ()):
        ring = by_id.get(row["ring_record_id"])
        points = row.get("reference_polygon_pdf_pts")
        poly = Polygon(points) if points and len(points)>=3 else None
        valid = bool(poly is not None and poly.is_valid and not poly.is_empty and poly.area>0)
        status = row["status"]
        if status=="REFERENCE_CLOSED" and valid:
            if ring is None or ring.status.value!="candidate":
                outcome="hash_polygon_native_room_unresolved"
            elif getattr(ring,"interior_hole_rings_pdf_pts",()):
                outcome="hash_polygon_hole_geometry_not_reconstructed"
            else:
                outcome="hash_polygon_native_candidate"
        elif status=="REFERENCE_CLOSED":
            outcome="reference_closed_without_valid_polygon"
        else:
            outcome="reference_partial_or_unmatched"
        records.append({"ring_record_id":row["ring_record_id"],
                        "room_names":row["room_names"],"outcome":outcome,
                        "reference_status":status,"valid_reference_polygon":valid,
                        "referenced_perimeter_fraction":row["referenced_perimeter_fraction"],
                        "reference_polygon_pdf_pts":points if valid else None,
                        "independent_room_closure_proven":False})
    return {"counts":dict(Counter(r["outcome"] for r in records)),
            "records":records,"takeoff_eligible":False}
