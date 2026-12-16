"""Original-app automatic preview: new native wall+doorway ring producer, never legacy envelope.

All paths, candidate strips and closure polygons come from the same native-source
producer used by PlanReader Next. No accepted quantities or commercial wall roles
are created by this preview.
"""
from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from pathlib import Path

import fitz

from pb_layered_wall_doorway_room_ring_shadow import (
    _collect_dark_painted_source_wall_strips,
    _source_wall_ink_candidate_drawings,
)
from pb_native_page_frame import (
    NATIVE_PAGE_FRAME_UNRESOLVED,
    NativePageFrameUnresolved,
    native_page_frame,
)
from pb_new_exterior_wall_preflight import (
    SourceNativeOuterWallAttempt,
    attempt_source_native_outer_wall_first,
)
from pb_new_numbered_space_key import (
    NumberedSpaceKeyResult,
    detect_numbered_space_key,
)
from pb_new_raster_source_wall_trace import (
    RasterSourceSegmentTrace,
    trace_source_raster_wall_lines,
)
from pb_raster_perimeter_candidate import trace_source_raster_inside_face_candidate
from pb_new_source_annotation_layer_scope import blank_explicit_annotation_layers, blank_text_frame_strokes
from pb_new_source_dark_ink_scope import include_source_neutral_dark_strokes
from pb_new_source_modality_router import classify_source_page_modality
from pb_new_typed_vector_ink_scope import scope_outlined_vector_lettering
from pb_migration_contracts import stable_contract_id
from pb_next_wall_ring_preview import (
    KIND_SOURCE_OWNED_CHORD,
    LayeredPieceCache,
    LayeredBaseStripCache,
    REASON_PRIMITIVE_CAP,
    _clip_drawing_items,
    _collect_cavity_multi_face_strips,
    _collect_dark_fill_strips,
    _collect_monotonic_source_stroke_pairs,
    _collect_source_heavy_stroke_strips,
    _collect_source_wide_face_pairs,
    _collect_strips,
    _collect_stroke_pair_strips,
    build_layered_wall_doorway_room_rings,
)
from pb_source_ocr_glyph_fastpath import get_source_words_with_glyph_fastpath
from pb_shared_native_vector_inventory import (
    shared_native_drawings, shared_native_words, shared_native_inventory_scope,
)
from pb_user_assisted_review_topology import (
    BarrierRecorder,
    abstained_review_block,
    build_review_block,
    plan_review,
    read_review_packet,
)
from pb_source_internal_door_completeness_shadow import inspect_source_internal_door_completeness
from pb_source_native_figured_window_bridge_review import (
    inspect_original_window_figured_bridge_review,
)
from pb_source_owned_doorway_chord_preview_shadow import (
    source_owned_doorway_chord_shadow as _source_owned_doorway_chord_shadow_block,
)
from pb_wall_mounted_symbol_ink_shadow import without_wall_mounted_diagonal_boxes

# The summary key of the opt-in shadow block of source-owned doorway chords (read-only evidence, never applied to the rings).
_CHORD_SHADOW_KEY = "source_owned_doorway_chord_shadow"
_CHORD_CLOSURES_KEY = "source_owned_doorway_chord_closures"
CANONICAL_SOURCE_TRACE_MODEL_SCHEMA_VERSION = "1.3.0"


def canonical_trace_content_receipts(model: Mapping[str, object]) -> dict[str, str]:
    """Bind serialized candidate geometry and lineage to the exact page/model.

    These are content-integrity receipts, not signatures, source authentication,
    or permission to issue any physical or metric object.
    """
    context = {
        "schema_version": model["schema_version"],
        "source_sha256": model["source_sha256"],
        "page_index": model["page_index"],
        "trace_model_id": model["trace_model_id"],
    }
    return {
        kind: stable_contract_id(
            "canonical_trace_content",
            {**context, "kind": kind, "content": model[kind]},
            digest_chars=64,
        )
        for kind in ("exterior", "walls", "openings", "rooms")
    }


def _polygon_points(polygon) -> list[list[float]]:
    """Serialize one producer-owned barrier polygon in the native PDF frame."""
    if polygon is None or polygon.is_empty:
        return []
    try:
        coordinates = list(polygon.exterior.coords)
    except (AttributeError, TypeError, ValueError):
        return []
    if len(coordinates) > 1 and coordinates[0] == coordinates[-1]:
        coordinates.pop()
    return [
        [round(float(x), 6), round(float(y), 6)]
        for x, y in coordinates
    ]


def _canonical_source_trace_model(
    *,
    source_sha256: str,
    page_index: int,
    native_frame: Mapping[str, object],
    outer_wall: SourceNativeOuterWallAttempt,
    result,
    recorder: BarrierRecorder,
) -> dict:
    """Return the exact automatic trace model shared by UI, production and VR.

    This is a topology receipt, not physical or measurement authority. Stable
    ids derive only from immutable source/page/path geometry, so every entry
    point can correlate the same object without retracing the page.
    """
    wall_strips = []
    for key, polygon in sorted(recorder.strips.items(), key=lambda item: item[0]):
        path_index = int(key[0])
        bounds = [round(float(value), 6) for value in polygon.bounds]
        payload = {
            "source_sha256": source_sha256,
            "page_index": page_index,
            "native_path_indices": list(recorder.recovered_strip_paths.get(key, (path_index,))),
            "bounds_pdf_pts": bounds,
        }
        wall_strips.append({
            "trace_wall_id": stable_contract_id(
                "source_trace_wall", payload, digest_chars=32,
            ),
            **payload,
            "source_kind": "wall_strip",
            "polygon_pdf_pts": _polygon_points(polygon),
            "physical_wall_authenticated": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        })

    wall_fills = []
    for key, polygon in sorted(recorder.fills.items(), key=lambda item: item[0]):
        path_index = int(key[0])
        bounds = [round(float(value), 6) for value in polygon.bounds]
        payload = {
            "source_sha256": source_sha256,
            "page_index": page_index,
            "native_path_indices": [path_index],
            "bounds_pdf_pts": bounds,
        }
        wall_fills.append({
            "trace_wall_id": stable_contract_id(
                "source_trace_wall_fill", payload, digest_chars=32,
            ),
            **payload,
            "source_kind": "wall_fill",
            "polygon_pdf_pts": _polygon_points(polygon),
            "physical_wall_authenticated": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        })

    openings = []
    for closure in sorted(result.closures, key=lambda row: row.closure_id):
        low, high = (float(value) for value in closure.band)
        start, end = (float(value) for value in closure.gap_interval)
        bounds = (
            [start, low, end, high]
            if closure.horizontal
            else [low, start, high, end]
        )
        openings.append({
            "trace_opening_id": str(closure.closure_id),
            "source_sha256": source_sha256,
            "page_index": page_index,
            "kind": str(closure.kind),
            "horizontal": bool(closure.horizontal),
            "bounds_pdf_pts": [round(value, 6) for value in bounds],
            "native_path_indices": [
                int(value) for value in closure.native_path_indices
            ],
            # Some source-owned closure identities (CS and panel-lift) bind
            # original text witnesses as well as native drawing paths. Keep
            # those producer-owned refs so every consumer can independently
            # reprove the closure id instead of trusting a transported id.
            "native_word_refs": [
                str(value) for value in getattr(closure, "native_word_refs", ()) or ()
            ],
            "wall_path_indices": [
                int(value) for value in closure.wall_path_indices
            ],
            **({"frame_host_paths": list(closure.frame_host_paths)}
               if getattr(closure, "frame_host_paths", ()) else {}),
            "physical_opening_authenticated": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        })

    rooms = []
    for ring in sorted(result.rings, key=lambda row: row.record_id):
        hole_paths = getattr(ring, "bounding_wall_path_indices_per_hole", ())
        rooms.append({
            "trace_room_id": str(ring.record_id),
            "source_sha256": source_sha256,
            "page_index": page_index,
            "polygon_pdf_pts": [
                [round(float(x), 6), round(float(y), 6)]
                for x, y in ring.polygon_pdf_pts
            ],
            "interior_hole_rings_pdf_pts": [
                [
                    [float(x), float(y)] if hole_paths else [round(float(x), 6), round(float(y), 6)]
                    for x, y in hole
                ]
                for hole in getattr(ring, "interior_hole_rings_pdf_pts", ())
            ],
            **({"bounding_wall_path_indices_per_hole": [list(ids) for ids in hole_paths]}
               if hole_paths else {}),
            "area_pt2": round(float(ring.area_pt2), 6),
            "bbox_pdf_pts": [
                round(float(value), 6) for value in ring.bbox_pdf_pts
            ],
            "bounding_wall_path_indices": [
                int(value) for value in ring.bounding_wall_path_indices
            ],
            "bounding_closure_ids": [
                str(value) for value in ring.bounding_closure_ids
            ],
            "edge_owner_ids": [
                [str(value) for value in owners]
                for owners in ring.edge_owner_ids
            ],
            "status": ring.status.value,
            "reason_codes": [str(value) for value in ring.reason_codes],
            # This shared trace model is candidate topology only. Physical
            # room and metric authorities must independently consume/reprove
            # the source; they are never inherited from this diagnostic row.
            "physical_room_authenticated": False,
            "metric_area_issued": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        })

    exterior_payload = {
        "source_sha256": source_sha256,
        "page_index": page_index,
        "native_path_indices": [
            int(value) for value in outer_wall.source_wall_path_ids
        ],
        "polygon_pdf_pts": [
            [round(float(x), 6), round(float(y), 6)]
            for x, y in outer_wall.polygon_pdf_pts
        ],
    }
    producer = (
        "pb_layered_wall_doorway_room_ring_shadow."
        "build_layered_wall_doorway_room_rings"
    )
    model_payload = {
        "source_sha256": source_sha256,
        "page_index": page_index,
        "producer": producer,
        "native_page_frame": dict(native_frame),
        "exterior": exterior_payload,
        "wall_ids": [row["trace_wall_id"] for row in (*wall_strips, *wall_fills)],
        "opening_ids": [row["trace_opening_id"] for row in openings],
        "room_ids": [row["trace_room_id"] for row in rooms],
    }
    model = {
        "schema_version": CANONICAL_SOURCE_TRACE_MODEL_SCHEMA_VERSION,
        "trace_model_id": stable_contract_id(
            "canonical_source_trace", model_payload, digest_chars=32,
        ),
        "source_sha256": source_sha256,
        "page_index": page_index,
        "producer": producer,
        "native_page_frame": dict(native_frame),
        "stage_order": [
            "authenticated_nonstructural_exclusion",
            "external_footprint",
            "internal_wall_candidates",
            "source_opening_closures",
            "physical_room_ring_candidates",
        ],
        "exterior": {
            "status": str(outer_wall.status),
            "reason": str(outer_wall.reason),
            **exterior_payload,
            "physical_wall_authenticated": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        },
        "walls": [*wall_strips, *wall_fills],
        "openings": openings,
        "rooms": rooms,
        "quantity_authorized": False,
        "commercial_publishable": False,
        "diagnostic_only": True,
    }
    model["content_receipts"] = canonical_trace_content_receipts(model)
    return model


def _full_page_source_tiles(width: float, height: float, drawing_count: int):
    """Uniform bounded native-source viewports, not a heuristic footprint."""
    n = 3 if drawing_count <= 7000 else 4 if drawing_count <= 20000 else 5
    gap = 2.0  # overlap only for source-pane seams, not wall closure
    return tuple(
        (
            max(0.0, width * x / n - gap),
            max(0.0, height * y / n - gap),
            min(width, width * (x + 1) / n + gap),
            min(height, height * (y + 1) / n + gap),
        )
        for y in range(n) for x in range(n)
    )


def _mark_applied_doorway_chords(block: dict, closures: Sequence) -> None:
    """Say, in the chord block itself, which chords the tracer actually used as closures."""
    used = {
        (c.horizontal, tuple(c.band), tuple(c.gap_interval)) for c in closures if c.kind == KIND_SOURCE_OWNED_CHORD
    }
    for chord in block["chords"]:
        chord["applied_to_preview_topology"] = (
            chord["horizontal"], tuple(chord["wall_band_pdf_pts"]), tuple(chord["door_interval_pdf_pts"])
        ) in used
    applied = sum(1 for chord in block["chords"] if chord["applied_to_preview_topology"])
    block["applied_count"] = applied
    block["applied_to_preview_topology"] = applied > 0
    block["preview_rings_and_closures_unchanged"] = applied == 0


def _new_native_frame_canvas(preview, document, page_index, frame):
    """A canvas drawn on in the page's NATIVE frame that renders in the displayed orientation.

    Every row, strip, ring polygon and overlay coordinate of this preview is native, the frame of ``page.get_drawings()``.
    The canvas has the native extent and carries the page's /Rotate, so those coordinates draw upright and aligned. The
    background is the source page with its /Rotate reset on the in-memory copy (nothing is saved or written back), drawn
    1:1 into the same native rectangle. An upright page gets exactly the plain canvas the preview always used.
    """
    canvas = preview.new_page(width=frame.native_width, height=frame.native_height)
    if frame.rotation:
        canvas.set_rotation(frame.rotation)
        document[page_index].set_rotation(0)
    canvas.show_pdf_page(fitz.Rect(0, 0, frame.native_width, frame.native_height), document, page_index)
    return canvas


def _draw_unsealed_source_ring_preview(canvas, outside_walk) -> bool:
    """Dashed amber review aid only; never a physical/quantity footprint.

    The canonical walker may have two closed occupied source regions yet
    still reject outside page components. Keep authoritative ring fields
    empty, and make the unresolved shape visually unmistakable.
    """
    if (
        outside_walk is None
        or outside_walk.status != "ABSTAINED"
        or outside_walk.reason != "source_other_structural_walls_outside_candidate"
        or outside_walk.measurement_authorized
        or outside_walk.building_footprint_authenticated
    ):
        return False
    ring = outside_walk.diagnostic_unsealed_ring_pdf_pts
    if not 5 <= len(ring) <= 20_000 or ring[0] != ring[-1]:
        return False
    try:
        coords = [(float(x), float(y)) for x, y in ring]
    except (ValueError, TypeError, OverflowError):
        return False
    if not all(math.isfinite(x) and math.isfinite(y) for x, y in coords):
        return False
    points = [fitz.Point(x, y) for x, y in coords]
    canvas.draw_polyline(
        points, color=(0.92, 0.58, 0.08),
        dashes="[6 4] 0", width=2.2, stroke_opacity=0.88,
    )
    return True


def _draw_unsealed_preflight_ring(canvas, attempt) -> bool:
    """Expose a rejected commercial shell without granting footprint authority."""
    if (attempt.status != "ABSTAINED"
            or attempt.reason != "source_exterior_other_wall_ink_outside_candidate"
            or attempt.measurement_authorized or attempt.physical_wall_authenticated):
        return False
    ring = attempt.diagnostic_unsealed_ring_pdf_pts
    if not 5 <= len(ring) <= 20_000 or ring[0] != ring[-1]:
        return False
    if not all(math.isfinite(x) and math.isfinite(y) for x, y in ring):
        return False
    canvas.draw_polyline([fitz.Point(x, y) for x, y in ring],
                         color=(0.92, 0.58, 0.08), dashes="[6 4] 0",
                         width=2.2, stroke_opacity=0.88)
    return True


def _source_scope_progress_canvas(document, page_index, frame, rows, *, excluded=()):
    """Render exactly the surviving source-vector items, preserving native rotation.

    Red boxes mark proven removed path extents in the preceding review frame;
    they are not newly traced walls. Unrecognised ink remains visible.
    """
    output = fitz.open()
    canvas = output.new_page(width=frame.native_width, height=frame.native_height)
    canvas.set_rotation(frame.rotation)
    # A single PDF content stream avoids quadratic wrap_contents scans.
    batch = canvas.new_shape()
    contents = []
    # Shape construction re-reads the PDF page coordinate matrices. The
    # canvas/frame never changes here; reuse its Shape with fresh per-path
    # state, preserving separate paint operators and their original order.
    shape = canvas.new_shape()
    for row in rows:
        items = row.get("items") or ()
        if not items:
            continue
        shape.draw_cont = ""
        shape.text_cont = ""
        shape.totalcont = ""
        shape.last_point = None
        shape.rect = None
        try:
            for item in items:
                if item[0] == "l": shape.draw_line(*item[1:3])
                elif item[0] == "re": shape.draw_rect(item[1])
                elif item[0] == "qu": shape.draw_quad(item[1])
                elif item[0] == "c": shape.draw_bezier(*item[1:5])
                else: continue
            if not shape.draw_cont:
                continue
            shape.finish(color=row.get("color"), fill=row.get("fill"),
                         width=float(row.get("width") or .2),
                         closePath=bool(row.get("closePath")),
                         fill_opacity=float(row.get("fill_opacity") if row.get("fill_opacity") is not None else 1),
                         stroke_opacity=float(row.get("stroke_opacity") if row.get("stroke_opacity") is not None else 1),
                         dashes=row.get("dashes"), even_odd=bool(row.get("even_odd")))
            contents.append(shape.totalcont)
        except (TypeError, ValueError, RuntimeError, AttributeError):
            continue
    for row in excluded:
        bounds = row.get("rect")
        if bounds is not None and not fitz.Rect(bounds).is_empty:
            batch.draw_rect(fitz.Rect(bounds))
    if batch.draw_cont:
        batch.finish(color=(.9,.15,.12), width=.7, stroke_opacity=.8)
    batch.totalcont = "".join(contents) + batch.totalcont
    batch.commit()
    return output, canvas


@shared_native_inventory_scope()
def source_native_trace_preview(
    pdf_path: str | Path,
    page_index: int,
    *,
    viewport_pdf_pts: tuple[float, float, float, float] | Sequence[tuple[float, float, float, float]] | None = None,
    progress_callback: Callable[[dict], None] | None = None,
    source_owned_doorway_chord_shadow: bool = False,
    source_owned_doorway_chord_closures: bool = False,
    admit_wall_joint_paint: bool = True,
    review_packet: Mapping | None = None,
    piece_cache: LayeredPieceCache | None = None,
    dimension_reference_stage: bool = True,
    include_preview_png: bool = True,
    hash_geometry_correction: bool = False,
    exterior_only: bool = False,
    require_exterior_checkpoint: bool = False,
    raster_ordered_review: bool = False,
    raster_review_progress: Callable[[str], None] | None = None,
) -> tuple[dict, bytes | None]:
    """Return actual native-source trace evidence + PNG on the original PDF page.

    The function DOES NOT call legacy auto_detect_building_envelope or generate
    measurement_lines, m²/lm takeoff quantities, exterior walls or footprint.
    Source-endpoint connectivity and identity remain candidate until verified.

    An optional callback receives bounded source-only stage updates, current
    page/total counts and progressive overlay PNGs. No source files are saved
    and callback errors cannot alter physical or commercial authority.

    Frames: the page's NATIVE frame, the one ``page.get_drawings()`` and every summary or overlay coordinate
    (including an optional ``viewport_pdf_pts``) use, comes from ``pb_native_page_frame.native_page_frame``. Tiles and
    canvas cover that native extent; on a rotated page the PNG is rendered in the displayed orientation and the summary
    carries a ``native_page_frame`` receipt. A /Rotate 180, 270 or unreadable frame is not promoted there, so the trace
    fails closed with ``ValueError("new_trace_native_page_frame_unresolved")`` instead of running in the wrong frame.

    ``source_owned_doorway_chord_shadow`` (default False, an explicit boolean) additionally reports the source-owned doorway chords
    that the layered dark-painted builder recovers on the rows this preview scoped, as ONE additive summary key of counts and
    topology-only receipts. It is read-only evidence: the rings, closures, strips, overlay and PNG are identical with it on or
    off, and with it off the whole output is byte-identical to what this function always returned.

    ``source_owned_doorway_chord_closures`` (default False, an explicit boolean) gives those same chords to the room tracer as
    topology-only doorway closures, wherever the tracer did not close that doorway itself. Rings, closures, overlay and PNG may then
    differ; no quantity, opening or wall authority follows. One additive summary key says which chords were applied. It cannot be
    combined with the read-only channel above, whose contract is that nothing was applied. With it off nothing changes.

    ``admit_wall_joint_paint`` (default True) lets the exterior outline step keep mitred or junction pieces of black paint on a
    named wall layer that sit flush against admitted walls on two sides, so a corner painted that way is not read as open. It
    changes only the review outline; no wall, length, area or quantity follows. The pieces used are counted in the summary.

    ``review_packet`` (default None: nothing changes) is a guided-review correction packet for this exact source, page and frame
    (``ReviewPacketError``, a ValueError, otherwise). The automatic result is traced as without it; a second, user-assisted trace
    applies the marks and is reported in ONE additive summary key, ``user_assisted_review`` (see
    ``pb_user_assisted_review_topology``). It never changes the automatic rooms, the PNG, or any authority.

    ``piece_cache`` (default None: nothing changes) is a ``LayeredPieceCache`` the caller keeps for one session. Both room traces
    use it, so a later call for the same page and options forms rooms again without reading the walls again. The output is the
    same with or without it. Only the room tracer is cached; the earlier steps on the page still run on every call.
    """
    if type(raster_ordered_review) is not bool:
        raise ValueError("raster_ordered_review_must_be_bool")
    pdf_path = Path(pdf_path)
    if pdf_path.suffix.lower() != ".pdf":
        raise ValueError("new_trace_original_pdf_required_no_legacy_fallback")
    if type(page_index) is not int or page_index < 0:
        raise ValueError("new_trace_page_index_invalid")
    if type(source_owned_doorway_chord_shadow) is not bool:
        raise ValueError("new_trace_source_owned_doorway_chord_shadow_must_be_bool")
    if type(source_owned_doorway_chord_closures) is not bool:
        raise ValueError("new_trace_source_owned_doorway_chord_closures_must_be_bool")
    if source_owned_doorway_chord_shadow and source_owned_doorway_chord_closures:
        raise ValueError("new_trace_doorway_chord_shadow_and_closures_are_exclusive")
    if type(admit_wall_joint_paint) is not bool:
        raise ValueError("new_trace_admit_wall_joint_paint_must_be_bool")
    if piece_cache is not None and not isinstance(piece_cache, LayeredPieceCache):
        raise ValueError("new_trace_piece_cache_must_be_a_layered_piece_cache")
    if type(include_preview_png) is not bool:
        raise ValueError("new_trace_include_preview_png_must_be_bool")
    render_overlay = include_preview_png or progress_callback is not None
    source_bytes = pdf_path.read_bytes()
    sha = hashlib.sha256(source_bytes).hexdigest()
    with fitz.open(stream=source_bytes, filetype="pdf") as document:
        if page_index >= len(document):
            raise ValueError("new_trace_original_page_index_invalid")
        page = document[page_index]
        try:
            frame = native_page_frame(page)
        except NativePageFrameUnresolved as exc:
            raise ValueError("new_trace_" + NATIVE_PAGE_FRAME_UNRESOLVED) from exc
        drawings = list(shared_native_drawings(page))
        rect = page.rect
        page_count = len(document)
        packet = None if review_packet is None else read_review_packet(
            review_packet, source_sha256=sha, page_index=page_index, coordinate_frame=asdict(frame),
        )

        last_progress_png = None

        def _report(stage: str, fraction: float, *,
                    snapshot=None, wall_candidates: int = 0) -> None:
            nonlocal last_progress_png
            if progress_callback is None:
                return
            payload = {
                "stage": stage,
                "fraction": max(0., min(1., float(fraction))),
                "page_index": page_index,
                "page_number": page_index + 1,
                "page_count": page_count,
                "source_only": True,
                "physical_wall_authenticated": False,
                "measurement_authorized": False,
                "wall_candidates_drawn": wall_candidates,
                "overlay_png": None,
            }
            try:
                if snapshot is not None:
                    zoom_progress = min(.95, 1500 / max(float(rect.width), float(rect.height)))
                    payload["overlay_png"] = snapshot.get_pixmap(
                        matrix=fitz.Matrix(zoom_progress, zoom_progress),
                        alpha=False,
                    ).tobytes("png")
                if payload["overlay_png"]:
                    last_progress_png = payload["overlay_png"]
                else:
                    payload["overlay_png"] = last_progress_png
                progress_callback(payload)
            except Exception:
                # A UI renderer error must not change source evidence/scoring.
                return

        _report("reading_original_page", .02, snapshot=page)
        # Source representation must be checked BEFORE choosing a physical
        # tracing lane. A full tiled raster architectural page does not gain
        # physical wall authority from its unrelated vector dimensions.
        source_modality = classify_source_page_modality(
            page, vector_path_count=len(drawings),
        )
        raster_trace = RasterSourceSegmentTrace(
            "ABSTAINED", "not_raster_source_page", page_index, 0.,
        )
        raster_inside_face = ()
        raster_boundary_evidence = {}
        raster_pixel_lattice = {}
        raster_inside_face_reason = "not_raster_source_page"
        fixture_restore_evidence = None
        cur_b01_review_census = None
        com06_08_evidence = None
        _report("classifying_page_ink", .12)
        # Preflight source hygiene is not a physical tracing stage:
        # remove only source-proven non-wall vector glyphs and green ink,
        # keeping native path IDs and original bytes unchanged.
        vector_scope = scope_outlined_vector_lettering(page, drawings)
        wall_drawings, source_wall_ink_count, green_path_exclusions = (
            _source_wall_ink_candidate_drawings(vector_scope.drawings)
        )
        # Preserve the immutable strict black source mask. Near-black paths
        # must ADD candidates, not erase earlier valid pair witnesses.
        strict_wall_drawings = wall_drawings
        wall_drawings, neutral_dark_added = include_source_neutral_dark_strokes(
            vector_scope.drawings, wall_drawings,
        )
        # Named annotation/dimension layers are drafting, not construction:
        # a black dimension chain must not become exterior-wall boundary.
        strict_wall_drawings, _ = blank_explicit_annotation_layers(
            vector_scope.drawings, strict_wall_drawings,
        )
        wall_drawings, annotation_layer_paths_blanked = blank_explicit_annotation_layers(
            vector_scope.drawings, wall_drawings,
        )
        # Hairline frames hugging a text label (tags, callouts) are drafting
        # on whatever layer they were drawn: never exterior-wall boundary.
        frame_words = list(shared_native_words(page))
        from pb_source_named_post_path_scope import mark_source_named_post_paths
        source_role_drawings, _ = mark_source_named_post_paths(
            drawings, drawings, frame_words,
        )
        strict_wall_drawings, _ = mark_source_named_post_paths(
            drawings, strict_wall_drawings, frame_words,
        )
        wall_drawings, source_named_post_paths_typed = mark_source_named_post_paths(
            drawings, wall_drawings, frame_words,
        )
        strict_wall_drawings, _ = blank_text_frame_strokes(
            vector_scope.drawings, strict_wall_drawings, frame_words,
        )
        wall_drawings, text_frame_paths_blanked = blank_text_frame_strokes(
            vector_scope.drawings, wall_drawings, frame_words,
        )
        from pb_source_fixture_wall_scope import blank_legend_fixture_paths
        legend_lines = page.get_text("text").splitlines()
        strict_wall_drawings, _ = blank_legend_fixture_paths(drawings, strict_wall_drawings, frame_words, legend_lines)
        wall_drawings, fixture_paths_blanked = blank_legend_fixture_paths(drawings, wall_drawings, frame_words, legend_lines)
        from pb_source_structural_cleanup import (
            anonymous_drafting_path_groups,
            blank_anonymous_drafting_paths,
            blank_named_nonstructural_paths,
        )
        strict_wall_drawings, _ = blank_named_nonstructural_paths(drawings, strict_wall_drawings)
        wall_drawings, named_nonstructural_count = blank_named_nonstructural_paths(drawings, wall_drawings)
        drafting_groups = anonymous_drafting_path_groups(drawings, frame_words)
        strict_wall_drawings, _ = blank_anonymous_drafting_paths(
            drawings, strict_wall_drawings, drafting_groups,
        )
        wall_drawings, drafting_paths_blanked = blank_anonymous_drafting_paths(
            drawings, wall_drawings, drafting_groups,
        )
        from pb_source_grouped_trace_filter import (
            blank_grouped_nonstructural_paths,
            grouped_nonstructural_review_census,
        )
        # CUR-B01: blank only source-authenticated nonstructural paths.
        # Uncorroborated hatch/color hints stay out of the live wall mask.
        # GPT owns physical room closure — this step never invents rings.
        strict_wall_drawings, wall_drawings, grouped_paths_blanked = blank_grouped_nonstructural_paths(
            drawings, strict_wall_drawings, wall_drawings, frame_words,
            legend_lines=legend_lines,
        )
        try:
            cur_b01_review_census = grouped_nonstructural_review_census(
                drawings,
                fixture_path_ids=fixture_paths_blanked,
                page_index=page_index,
                source_sha256=sha,
            )
        except Exception:
            cur_b01_review_census = {
                "lane": "cursor_cur_b01_nonstructural_review_census",
                "status": "ABSTAINED",
                "reason": "nonstructural_review_census_unavailable",
                "applies_to_live_wall_mask": False,
                "review_hints_apply_to_live_wall_mask": False,
                "wall_authority": False,
                "measurement_authorized": False,
                "commercial_publishable": False,
            }
        # Exact diagonal-box wall-mounted symbols are source annotation ink,
        # not a second wall face.  The existing generic recognizer requires a
        # complete, uncontested motif backed by one wall face and preserves
        # every native row/index while blanking only the motif-owned strokes.
        symbol_scoped = without_wall_mounted_diagonal_boxes(wall_drawings)
        wall_mounted_symbol_paths_blanked = sum(
            bool(before.get("items")) and not after.get("items")
            for before, after in zip(wall_drawings, symbol_scoped)
        )
        wall_drawings = symbol_scoped
        strict_wall_drawings = without_wall_mounted_diagonal_boxes(
            strict_wall_drawings
        )
        # FX01/FX02: retain blanked fixture identities for later reattach.
        # Additive summary only — never wall topology, host, or commercial.
        fixture_restore_evidence = None
        try:
            from pb_cursor_fixture_restore_evidence_shadow import (
                cursor_fixture_restore_evidence_packet,
            )

            fixture_restore_evidence = cursor_fixture_restore_evidence_packet(
                drawings,
                words=frame_words,
                legend_lines=legend_lines,
                page_index=page_index,
                source_sha256=sha,
            )
        except Exception:
            fixture_restore_evidence = {
                "lane": "cursor_fixture_restore_evidence",
                "status": "ABSTAINED",
                "reason": "fixture_restore_evidence_unavailable",
                "wall_authority": False,
                "measurement_authorized": False,
                "commercial_publishable": False,
                "introduces_fixture_into_wall_topology": False,
            }
        if progress_callback is not None and source_modality.route != "tiled_raster_underlay":
            # Actual path-index difference, not an invented fixture animation.
            removed = tuple(row for row, kept in zip(drawings, wall_drawings)
                            if row.get("items") and not kept.get("items"))
            try:
                # Bound rendering work on unusually complex drawings. No paths
                # are dropped from the recognition engine by this display cap.
                if len(drawings) <= 150_000:
                    before, view = _source_scope_progress_canvas(document, page_index, frame, drawings, excluded=removed)
                    try:
                        _report("highlighting_removed_source_ink", .16, snapshot=view)
                    finally:
                        before.close()
                    after, view = _source_scope_progress_canvas(document, page_index, frame, wall_drawings)
                    try:
                        _report("cleaned_source_ink_ready", .20, snapshot=view)
                    finally:
                        after.close()
            except (RuntimeError, ValueError, TypeError, AttributeError):
                pass  # display is never a prerequisite for source tracing
        _report("tracing_outer_boundary", .22)
        if source_modality.route == "tiled_raster_underlay":
            # First geometry is from raster SOURCE PIXELS. Do not silently
            # misclassify native dimension overlays as architectural walls.
            raster_trace = trace_source_raster_wall_lines(
                page,source_page_index=page_index,
                source_raster_xrefs=source_modality.raster_unique_xrefs,
            )
            raster_inside_face, raster_inside_face_reason = trace_source_raster_inside_face_candidate(
                page, source_raster_xrefs=source_modality.raster_unique_xrefs,
                boundary_evidence=raster_boundary_evidence,
                viewport_pdf_pts=viewport_pdf_pts,
                source_pixel_lattice=raster_pixel_lattice if dimension_reference_stage else None,
            )
            # Preserve every native path offset, but mask ALL native-vector
            # wall candidates for this image-backed plan page.
            blank = {"layer":"","fill":None,"color":None,"items":()}
            wall_drawings = tuple(blank for _ in wall_drawings)
            strict_wall_drawings = wall_drawings
            source_wall_ink_count = 0
            neutral_dark_added = 0
            annotation_layer_paths_blanked = 0
            text_frame_paths_blanked = 0
            outer_wall = SourceNativeOuterWallAttempt(
                "ABSTAINED", "source_raster_exterior_wall_not_authenticated",
            )
        else:
            source_words = get_source_words_with_glyph_fastpath(
                page, page_index=page_index,
            )
            # MANDATORY FIRST GEOMETRY on native-vector source: structural
            # wall-band outer attempt before internal wall/room work.
            outer_wall = attempt_source_native_outer_wall_first(
                wall_drawings,
                baseline_source_drawings=(
                    strict_wall_drawings if neutral_dark_added else None
                ),
                source_ink_already_scoped=True,
                source_words=source_words,
                # Keep every original native path and its ink for opening
                # evidence, while transporting source-proved semantic roles
                # to the exterior role audit as well as the cleaned wall set.
                window_source_drawings=source_role_drawings,
                source_page_index=page_index,
                viewport_pdf_pts=viewport_pdf_pts,
                admit_wall_joint_paint=admit_wall_joint_paint,
            )
        if progress_callback is not None:
            if source_modality.route == "tiled_raster_underlay":
                live_doc = fitz.open()
                live_page = live_doc.new_page(width=frame.native_width, height=frame.native_height)
                live_page.set_rotation(frame.rotation)
            else:
                live_doc, live_page = _source_scope_progress_canvas(document, page_index, frame, wall_drawings)
            try:
                if source_modality.route == "tiled_raster_underlay":
                    for x0,y0,x1,y1 in raster_trace.candidate_axis_segments_pdf_pts:
                        live_page.draw_line(fitz.Point(x0,y0),fitz.Point(x1,y1),color=(.32,.32,.32),width=.75)
                    _report("cleaned_source_ink_ready", .22, snapshot=live_page)
                    if raster_inside_face:
                        points=[fitz.Point(*p) for p in raster_inside_face]
                        live_page.draw_polyline(points+[points[0]],color=(.92,.58,.08),width=2.2,dashes="[6 4] 0")
                outline = outer_wall.polygon_pdf_pts
                if outline:
                    points = [fitz.Point(*pt) for pt in outline]
                    points.append(points[0])
                    stride = max(1, (len(points)-1+7)//8)
                    for end in range(1,len(points),stride):
                        last=min(end+stride,len(points))
                        live_page.draw_polyline(points[end-1:last], color=(.95,.07,.13), width=2.8)
                        _report("tracing_exterior_segments", .23+.14*last/len(points), snapshot=live_page)
                else:
                    _draw_unsealed_preflight_ring(live_page, outer_wall)
                    _draw_unsealed_source_ring_preview(live_page, outer_wall.source_outside_face_walk)
                _report("outer_boundary_evidence_ready", .38, snapshot=live_page if live_page.get_contents() else None)
            finally:
                live_doc.close()
        else:
            _report("outer_boundary_evidence_ready", .38)
        exterior_review = None
        if exterior_only or require_exterior_checkpoint:
            from pb_geometry_exterior_checkpoint import exterior_checkpoint, render_exterior_checkpoint
            exterior_review = exterior_checkpoint(page, outer_wall, page_index=page_index, source_sha256=sha)
            if exterior_only:
                return exterior_review, render_exterior_checkpoint(page, exterior_review) if include_preview_png else None
            if not exterior_review["interior_tracing_allowed"]:
                raise ValueError("exterior_checkpoint:" + exterior_review["reason"])
        # The same original-native preview also exposes independently paired
        # printed two-axis window figures ↔ native hosted aperture witnesses.
        # This stage is deliberately non-authoritative and cannot alter wall,
        # opening, room, source-seal or customer publication decisions.
        source_figured_window_review = None
        source_figured_window_reason = "raster_source_native_window_scope_unavailable"
        if source_modality.route != "tiled_raster_underlay":
            try:
                if len(drawings) > 20000:
                    source_figured_window_reason = "source_figured_window_review_over_path_limit"
                else:
                    source_figured_window_review = inspect_original_window_figured_bridge_review(
                        source_bytes,
                        page_index=page_index,
                        expected_source_sha256=sha,
                    )
                    source_figured_window_reason = "source_window_figures_review_only"
            except (TypeError, ValueError, RuntimeError, OSError, IndexError, AttributeError) as exc:
                source_figured_window_reason = (
                    "source_figured_window_review_unavailable:" + type(exc).__name__
                )
        # Source-only inventory of internal swing and cavity-slider witnesses.
        # This never upgrades a callout to a physical opening or quantity.
        internal_door_review = (
            inspect_source_internal_door_completeness(
                drawings, source_words, page_index=page_index,
            ) if source_modality.route != "tiled_raster_underlay" else None
        )
        # Room semantics are an automatic READ of source-printed numbered
        # key entries. This stage cannot draw walls, create areas, or override
        # a failed exterior trace. Missing key evidence is explicitly shown.
        try:
            space_key = detect_numbered_space_key(
                page, page_index=page_index, source_sha256=sha,
            )
        except (AttributeError, KeyError, IndexError, TypeError, ValueError, RuntimeError, OSError) as exc:
            space_key = NumberedSpaceKeyResult(
                "ABSTAINED",
                "numbered_source_key_reader_failed:" + type(exc).__name__,
                page_index, sha,
            )
        panes = _full_page_source_tiles(frame.native_width, frame.native_height, len(drawings))
        if outer_wall.viewport_pdf_pts:
            scoped_panes = []
            for pane in panes:
                for viewport in outer_wall.viewport_pdf_pts:
                    clipped = fitz.Rect(*pane) & fitz.Rect(*viewport)
                    if not clipped.is_empty:
                        scoped_panes.append(tuple(clipped))
            if scoped_panes:
                panes = tuple(dict.fromkeys(scoped_panes))
        # The new tracing producer reads the original native PDF paths, within
        # the unchanged 20,000 primitive cap per source-scope viewport.
        _report("resolving_wall_and_room_topology", .44)
        doorway_chords = None
        if source_owned_doorway_chord_closures:
            # Proven on the rows the preview scoped; a raster underlay page never reaches the layered builder.
            doorway_chords = _source_owned_doorway_chord_shadow_block(
                vector_scope.drawings,
                source_sha256=sha,
                page_index=page_index,
                viewport_pdf_pts=outer_wall.viewport_pdf_pts,
                native_vector_rows_architectural=source_modality.route != "tiled_raster_underlay",
            )
        tracer_kwargs = dict(
            source_sha256=sha,
            page_index=page_index,
            sliding_leaf_frame_closure=True,
            panel_lift_label_closure=True,
            source_words=tuple(
                {
                    "text": str(w[4]),
                    "bbox_pdf_pts": tuple(float(v) for v in w[:4]),
                    "source_ref": f"source-word:p{page_index}:w{i}",
                }
                for i, w in enumerate(
                    source_words
                    if source_modality.route != "tiled_raster_underlay"
                    else frame_words
                )
            ),
            stroke_pair_wall_faces=True,
            source_pair_baseline_drawings=(
                strict_wall_drawings if neutral_dark_added else None
            ),
            wall_end_stroke_closures=False,
            wall_outline_continuity=source_modality.route == "native_vector",
            viewport_pdf_pts=panes,
            # copies: the applied notes written into the block below must not change the tracer's inputs between traces
            source_owned_doorway_chords=() if doorway_chords is None else tuple(dict(c) for c in doorway_chords["chords"]),
        )
        # Dense native source may use multiple monotonic recovery hypotheses.
        # Their common source strips do not need re-extraction; each new
        # recovery still reconstructs its own barriers and passes all gates.
        if source_modality.route == "native_vector" and len(drawings) > 20000:
            tracer_kwargs["base_strip_cache"] = LayeredBaseStripCache()
        if piece_cache is not None:
            tracer_kwargs["piece_cache"] = piece_cache  # both room traces below; keyed by every tracer input
        # Always retain the exact automatic barrier pieces. Plan Mapper,
        # production replay and VR consume this one model instead of each
        # entry point reconstructing the page with different tracer options.
        recorder = BarrierRecorder()
        result = build_layered_wall_doorway_room_rings(
            wall_drawings, source_native_cs_jamb_closure=False, source_native_internal_swing_closure=False,
            **tracer_kwargs,
            barrier_view=recorder,
        )
        # Recover source-backed walls even when some rooms already exist.
        # A literal uncovered label is only a retry trigger; the existing
        # independent source viewport and monotonic topology gates still apply.
        # Read the existing dimension stage once for a possible recovery
        # trigger and reuse it if the final canonical topology is unchanged.
        dimension_reference_block = None
        dimension_page_role = None
        if dimension_reference_stage is True:
            from pb_source_floor_plan_page_scope import classify_source_floor_plan_pages
            from pb_dimension_referenced_room_stage import SCOPE_STRUCTURAL, dimension_page_scope
            try:
                scope = classify_source_floor_plan_pages(
                    document, (page_index,), allow_corroborated_ocr_titles=True,
                )
                dimension_page_role = next((d for d in scope.decisions
                                            if d.page_index == page_index), None)
            except Exception:
                dimension_page_role = None
        def read_dimension_stage():
            if dimension_page_role is None or dimension_page_scope(dimension_page_role) != SCOPE_STRUCTURAL:
                return None
            from pb_dimension_referenced_room_stage import stage_for_page
            return stage_for_page(page, page_index=page_index, strips=dict(recorder.strips),
                                    rings=result.rings, outer_polygon=outer_wall.polygon_pdf_pts or (),
                                    words=frame_words, source_sha256=sha, page_role=dimension_page_role,
                                    companion_plans="auto",
                                    raster_segments=(raster_trace.candidate_axis_segments_pdf_pts
                                        if source_modality.route == "tiled_raster_underlay"
                                        and raster_trace.status == "CANDIDATE" else ()))
        preliminary_dimension_stage = None
        preliminary_dimension_error = None
        preliminary_dimension_read = False
        preliminary_topology = (result, recorder)
        historical_wall_recovery = None
        historical_room_recorder = None
        retry_needed = False
        hash_gap_retry = False
        if source_modality.route == "native_vector":
            from pb_source_historical_wall_recovery_review import needs_historical_wall_retry
            if len(drawings) > 20000:
                retry_needed = needs_historical_wall_retry(
                    result, viewports=outer_wall.viewport_pdf_pts or (),
                    source_words=frame_words)
            # Hash evidence guides source recovery on every native plan,
            # not just dense drawings. Read once, reuse if topology survives.
            if outer_wall.viewport_pdf_pts and dimension_reference_stage:
                from pb_source_historical_wall_recovery_review import dimension_gap_requests_native_review
                preliminary_dimension_read = True
                try:
                    preliminary_dimension_stage = read_dimension_stage()
                    hash_gap_retry = dimension_gap_requests_native_review(preliminary_dimension_stage)
                    retry_needed = retry_needed or hash_gap_retry
                except Exception as exc:
                    preliminary_dimension_error = {"status": "ERROR", "error": type(exc).__name__,
                                                   "diagnostic_only": True, "takeoff_eligible": False}
        if retry_needed:
            from pb_source_historical_wall_recovery_review import recover_historical_wall_candidate_review
            try:
                historical_wall_recovery = recover_historical_wall_candidate_review(
                    source_bytes, strict_wall_drawings, source_sha256=sha,
                    page_index=page_index)
                if hash_gap_retry:
                    historical_wall_recovery["retry_trigger"] = "dimension_reference_gap_review"
            except (ValueError, TypeError, RuntimeError, OSError, AttributeError, IndexError):
                historical_wall_recovery = {
                    "status": "ABSTAINED", "reason": "historical_source_recovery_unavailable",
                    "applies_to_canonical_barriers": False,
                    "physical_wall_authenticated": False,
                    "measurement_authorized": False, "commercial_publishable": False,
                }
        # Try only independently paired jamb returns, never the entire
        # speculative merged-face inventory. The same canonical builder
        # consumes them before gap/room construction.
        if (historical_wall_recovery is not None
                and historical_wall_recovery.get("status") == "CANDIDATE"
                and (historical_wall_recovery.get("independent_paired_jamb_candidate_count", 0)
                     or historical_wall_recovery.get("double_outline_junction_candidate_count", 0)
                     or historical_wall_recovery.get("source_painted_body_candidate_count", 0))):
            from pb_source_historical_wall_recovery_review import accepts_paired_jamb_retry
            retry_viewport = tuple(historical_wall_recovery["viewport_pdf_pts"])
            # Preserve the independently accepted narrow recovery even if a
            # larger painted-body hypothesis competes with a retained opening.
            # Each stage compares against the most recent accepted topology.
            source_words_for_retry = frame_words
            retry_stages = [("paired_jamb_retry", False)]
            if historical_wall_recovery.get("source_painted_body_candidate_count", 0):
                retry_stages.append(("painted_body_retry", True))
            for retry_name, include_paint in retry_stages:
                retry_recorder = BarrierRecorder()
                retry_options = dict(tracer_kwargs, source_paired_jamb_returns=True,
                                     source_painted_body_recovery=include_paint,
                                     source_paired_jamb_viewport=retry_viewport)
                retried = build_layered_wall_doorway_room_rings(
                    wall_drawings, source_native_cs_jamb_closure=False,
                    source_native_internal_swing_closure=False,
                    **retry_options, barrier_view=retry_recorder)
                accepted = accepts_paired_jamb_retry(
                    result, retried, recorder, retry_recorder,
                    viewport=retry_viewport, source_words=source_words_for_retry)
                hash_split = False
                if not accepted and hash_gap_retry and result is preliminary_topology[0]:
                    from pb_source_historical_wall_recovery_review import accepts_dimension_gap_split
                    hash_split = accepts_dimension_gap_split(
                        result, retried, recorder, retry_recorder,
                        viewport=retry_viewport, source_words=source_words_for_retry,
                        dimension_stage=preliminary_dimension_stage)
                    accepted = hash_split
                historical_wall_recovery[retry_name] = {
                    "hash_supported_native_room_split": hash_split,
                    "accepted": accepted,
                    "wall_strip_count": retried.wall_strip_count,
                    "unresolved_gap_count": retried.unresolved_gap_count,
                    "room_candidate_count": sum(r.status.value == "candidate" for r in retried.rings),
                }
                if accepted:
                    result, recorder, tracer_kwargs = retried, retry_recorder, retry_options
                    historical_wall_recovery["applies_to_canonical_barriers"] = True
            # Next collector historically omitted the dark-painted face/jamb
            # pathway. Do not let one recovered room suppress all further
            # source-backed recovery. Preserve the original candidate objects
            # and retry only for a missing literal label inside this viewport.
            from pb_source_historical_wall_recovery_review import needs_labelled_dark_room_retry
            if needs_labelled_dark_room_retry(
                result, viewport=retry_viewport, source_words=source_words_for_retry,
            ):
                prior_room_ids = tuple(
                    r.record_id for r in result.rings if r.status.value == "candidate"
                )
                from pb_layered_wall_doorway_room_ring_shadow import (
                    build_layered_wall_doorway_room_rings as build_dark_painted_rings,
                )
                from pb_source_historical_wall_recovery_review import (
                    labelled_dark_painted_room_recovery, retain_recovered_room_barriers,
                )
                dark = None
                dark_barriers = []
                try:
                    dark = build_dark_painted_rings(
                        wall_drawings,
                        source_sha256=sha,
                        page_index=page_index,
                        dark_painted_wall_source=True,
                        door_jamb_returns=True,
                        barrier_observer=lambda strips, fills: dark_barriers.append((strips, fills)),
                    )
                    recovered, why = labelled_dark_painted_room_recovery(
                        result,
                        dark,
                        viewport=retry_viewport,
                        source_words=source_words_for_retry,
                    )
                    if recovered is not None:
                        historical_room_recorder = (
                            retain_recovered_room_barriers(
                                recorder, recovered, *dark_barriers[0],
                                prior_room_ids=prior_room_ids,
                            )
                            if len(dark_barriers) == 1 else None
                        )
                        if historical_room_recorder is None:
                            recovered, why = None, "historical_room_barrier_lineage_incomplete"
                except (ValueError, TypeError, RuntimeError, OSError, AttributeError, IndexError):
                    recovered, why = None, "dark_painted_room_recovery_unavailable"
                historical_wall_recovery["dark_painted_room_recovery"] = {
                    "accepted": recovered is not None,
                    "reason": why,
                    "wall_strip_count": getattr(dark, "wall_strip_count", None),
                    "raw_ring_count": len(getattr(dark, "rings", ()) or ()),
                    "labelled_room_candidate_count": (
                        len(recovered.rings) if recovered is not None else 0
                    ),
                }
                if recovered is not None:
                    result = recovered
                    historical_wall_recovery["retained_room_barrier_piece_count"] = len(
                        historical_room_recorder.recovered_strip_paths)
                    historical_wall_recovery["applies_to_canonical_barriers"] = True
                    historical_wall_recovery["canonical_room_source"] = (
                        "labelled_dark_painted_face_jamb_pathway"
                    )
        if doorway_chords is not None:
            _mark_applied_doorway_chords(doorway_chords, result.closures)
        doorway_chord_shadow = None
        if source_owned_doorway_chord_shadow:
            # Read-only: nothing below reads this block, so the rings, closures, strips and overlay cannot depend on it. The rows
            # are the ones the preview's own selector received; a raster underlay page never reaches the layered builder.
            doorway_chord_shadow = _source_owned_doorway_chord_shadow_block(
                vector_scope.drawings,
                source_sha256=sha,
                page_index=page_index,
                viewport_pdf_pts=outer_wall.viewport_pdf_pts,
                native_vector_rows_architectural=source_modality.route != "tiled_raster_underlay",
            )
        review_block = None
        if packet is not None:
            if REASON_PRIMITIVE_CAP in result.reason_codes:
                review_block = abstained_review_block(packet, source_sha256=sha, page_index=page_index,
                                                      reason="page_over_primitive_cap")
            elif historical_room_recorder is not None:
                # The editable Next barrier hook must not pretend to rerun
                # the independently recovered historical room producer.
                review_block = abstained_review_block(
                    packet, source_sha256=sha, page_index=page_index,
                    reason="historical_room_review_requires_matching_producer")
            elif not recorder.strips:
                review_block = abstained_review_block(packet, source_sha256=sha, page_index=page_index,
                                                      reason="no_traced_walls_on_this_page")
            else:
                plan = plan_review(packet, recorder)
                # Annotation-only changes and unbound rejects do not change
                # the barrier view. Reuse the exact automatic rings instead of
                # extracting wall/opening geometry a second time.
                assisted = result
                if (plan.removed_strips or plan.removed_fills
                        or plan.removed_closures or plan.extra_rects):
                    assisted = build_layered_wall_doorway_room_rings(
                        wall_drawings, source_native_cs_jamb_closure=False, source_native_internal_swing_closure=False,
                        **tracer_kwargs, barrier_view=plan,
                    )
                review_block = build_review_block(
                    packet, plan, source_sha256=sha, page_index=page_index,
                    automatic_rings=result.rings, user_rings=assisted.rings,
                    endpoint_reviews=outer_wall.source_wall_endpoint_aperture_review.to_dict().get("endpoint_reviews", ()),
                )
        if historical_room_recorder is not None:
            recorder = historical_room_recorder
        _report("wall_room_topology_ready", .56)
        dimension_reference_block = None
        try:
            if (preliminary_dimension_read and result is preliminary_topology[0]
                    and recorder is preliminary_topology[1]):
                staged = preliminary_dimension_stage
                if preliminary_dimension_error is not None:
                    dimension_reference_block = preliminary_dimension_error
            else:
                staged = read_dimension_stage()
            if staged is not None:
                dimension_reference_block = staged.to_dict()
                if raster_pixel_lattice:
                    from pb_raster_hash_short_wall_review import review_short_hash_bands
                    dimension_reference_block["short_raster_hash_band_review"] = review_short_hash_bands(
                        **raster_pixel_lattice, stage=dimension_reference_block,
                        segments=raster_trace.candidate_axis_segments_pdf_pts, outer_polygon=raster_inside_face)
                # DH03.2 review suggestions are nested under the existing diagnostic
                # stage; they must not alter signed or canonical geometry.
                try:
                    from pb_dimension_wall_position_review import propose_stage_wall_positions
                    dimension_reference_block["wall_position_review"] = propose_stage_wall_positions(
                        dimension_reference_block, dict(recorder.strips))
                except Exception as exc:
                    dimension_reference_block["wall_position_review"] = {
                        "status": "ERROR", "error": type(exc).__name__,
                        "diagnostic_only": True, "takeoff_eligible": False,
                        "tracer_geometry_changed": False}
                if progress_callback is not None:
                    from pb_dimension_referenced_room_stage import ANIMATION_FRAMES, draw_stage_frame
                    for stage_name, fraction in ANIMATION_FRAMES:
                        stage_doc = fitz.open()
                        try:
                            stage_canvas = _new_native_frame_canvas(stage_doc, document, page_index, frame)
                            draw_stage_frame(stage_canvas, staged, stage_name)
                            _report(stage_name, fraction, snapshot=stage_canvas)
                        finally:
                            stage_doc.close()
        except Exception as exc:
            dimension_reference_block = {"status": "ERROR", "error": type(exc).__name__,
                                         "diagnostic_only": True, "takeoff_eligible": False}
        raster_ordered_block = None
        if raster_ordered_review and source_modality.route == "tiled_raster_underlay":
            from pb_raster_ordered_geometry_review import review_raster_ordered_geometry
            if raster_pixel_lattice and dimension_reference_block:
                raster_ordered_block = review_raster_ordered_geometry(
                    page, **raster_pixel_lattice, stage=dimension_reference_block,
                    outer_polygon=raster_inside_face, boundary_evidence=raster_boundary_evidence,
                    progress=raster_review_progress or (lambda _: None))
            else:
                raster_ordered_block = {
                    "status": "ABSTAINED", "reason": "raster_source_lattice_or_hashes_unavailable",
                    "physical_exterior_authenticated": False, "quantity_authorized": False,
                    "commercial_publishable": False}
        hash_correction_block = None
        if hash_geometry_correction:
            hash_correction_block = {"status": "ABSTAINED", "reason": "source_geometry_correction_unavailable",
                                     "source_trace_unchanged": True, "takeoff_eligible": False}
            if (dimension_reference_block and source_modality.route == "native_vector"
                    and historical_room_recorder is None):
                try:
                    from pb_geometry_hash_correction import reconstruct_hash_geometry
                    def rerun_hash_barriers(hook):
                        return build_layered_wall_doorway_room_rings(
                            wall_drawings, source_native_cs_jamb_closure=False,
                            source_native_internal_swing_closure=False,
                            **tracer_kwargs, barrier_view=hook)
                    hash_correction_block = reconstruct_hash_geometry(
                        dimension_reference_block, result, recorder,
                        outer_wall.polygon_pdf_pts, rerun_hash_barriers)
                except (ValueError, TypeError, RuntimeError, AttributeError, KeyError, IndexError) as exc:
                    hash_correction_block["reason"] = "hash_geometry_correction_error:" + type(exc).__name__
        preview = fitz.open() if render_overlay else None
        canvas = _new_native_frame_canvas(preview, document, page_index, frame) if preview is not None else None
        clean_doc = fitz.open() if progress_callback is not None else None
        clean_canvas = None
        if clean_doc is not None:
            if source_modality.route == "tiled_raster_underlay":
                clean_canvas = clean_doc.new_page(width=frame.native_width, height=frame.native_height)
                clean_canvas.set_rotation(frame.rotation)
            else:
                clean_doc.close()
                clean_doc, clean_canvas = _source_scope_progress_canvas(document, page_index, frame, wall_drawings)
            if source_modality.route == "tiled_raster_underlay":
                for x0,y0,x1,y1 in raster_trace.candidate_axis_segments_pdf_pts:
                    clean_canvas.draw_line(fitz.Point(x0,y0),fitz.Point(x1,y1),color=(.32,.32,.32),width=.75)
                if raster_inside_face:
                    points=[fitz.Point(*p) for p in raster_inside_face]
                    clean_canvas.draw_polyline(points+[points[0]],color=(.92,.58,.08),width=2.2,dashes="[6 4] 0")
            else:
                if not _draw_unsealed_source_ring_preview(clean_canvas, outer_wall.source_outside_face_walk):
                    _draw_unsealed_preflight_ring(clean_canvas, outer_wall)
                if outer_wall.polygon_pdf_pts:
                    points=[fitz.Point(*p) for p in outer_wall.polygon_pdf_pts]
                    clean_canvas.draw_polyline(points+[points[0]],color=(.02,.42,.97),width=2.2)
        native_wall_counts = {}
        seen = set()
        for pane_number, pane in enumerate(panes, start=1):
            clipped = _clip_drawing_items(wall_drawings, pane)
            clipped_baseline = (
                _clip_drawing_items(strict_wall_drawings, pane)
                if neutral_dark_added else None
            )
            filled, _other = _collect_strips(clipped)
            candidates = (
                ("source_filled", filled, (0.18, 0.50, 0.94)),
                ("stroke_pair", _collect_monotonic_source_stroke_pairs(
                    clipped, clipped_baseline,
                ), (0.0, 0.73, 0.80)),
                ("dark_fill", (
                    _collect_dark_fill_strips(clipped)
                    + _collect_dark_painted_source_wall_strips(clipped)
                ), (0.75, 0.20, 0.80)),
                ("source_heavy_stroke", _collect_source_heavy_stroke_strips(clipped), (0.93,0.3,0.12)),
                ("source_cavity_multi_face", _collect_cavity_multi_face_strips(clipped), (0.46,0.29,0.87)),
                ("source_wide_face_pair", _collect_source_wide_face_pairs(clipped), (0.59,0.4,0.93)),
            )
            for kind, strips, color in candidates:
                for strip in strips:
                    path_ids = strip.native_path_indices()
                    polygon = strip.polygon
                    if polygon is None or polygon.is_empty:
                        continue
                    key = (kind, path_ids, tuple(round(float(v), 2) for v in polygon.bounds))
                    if key in seen:
                        continue
                    seen.add(key)
                    native_wall_counts[kind] = native_wall_counts.get(kind, 0) + 1
                    if canvas is None:
                        continue
                    try:
                        points = [fitz.Point(float(x), float(y)) for x, y in polygon.exterior.coords]
                        canvas.draw_polyline(points, color=color, width=1.7, stroke_opacity=0.78)
                        if clean_canvas is not None:
                            clean_canvas.draw_polyline(points, color=(.12,.12,.12), width=1.7)
                    except (ValueError, TypeError, AttributeError):
                        continue
            if progress_callback is not None and (
                pane_number == len(panes)
                or pane_number % max(1, (len(panes) + 4) // 5) == 0
            ):
                _report(
                    "drawing_wall_candidates",
                    .58 + .22 * pane_number / max(1, len(panes)),
                    snapshot=clean_canvas if clean_canvas is not None and clean_canvas.get_contents() else None,
                    wall_candidates=sum(native_wall_counts.values()),
                )
        if clean_canvas is not None:
            for bridge in outer_wall.window_footprint_bridges:
                clean_canvas.draw_rect(fitz.Rect(*bridge.bounds_pdf_pts), color=(.02,.43,.95), fill=(.15,.7,1.), fill_opacity=.3, width=2.2)
            for assembly in outer_wall.framed_shopfront_assemblies:
                for bay in assembly.bays:
                    clean_canvas.draw_rect(fitz.Rect(*bay.bounds_pdf_pts), color=(.02,.43,.95), width=2.2)
                    if bay.entrance_bounds_pdf_pts is not None:
                        clean_canvas.draw_rect(fitz.Rect(*bay.entrance_bounds_pdf_pts), color=(.85,.65,.02), width=2.2)
            for bridge in (*outer_wall.garage_door_footprint_bridges, *outer_wall.swing_door_footprint_bridges, *outer_wall.sliding_door_footprint_bridges):
                clean_canvas.draw_rect(fitz.Rect(*bridge.bounds_pdf_pts), color=(.85,.65,.02), fill=(1.,.85,.1), fill_opacity=.4, width=2.2)
            for closure in result.closures:
                lo,hi=closure.gap_interval; a,b=closure.band
                rect_gap=fitz.Rect(lo,a,hi,b) if closure.horizontal else fitz.Rect(a,lo,b,hi)
                if not rect_gap.is_empty:
                    clean_canvas.draw_rect(rect_gap,color=(.85,.65,.02),width=1.4)
            _report("clean_wall_opening_evidence", .81, snapshot=clean_canvas if clean_canvas is not None and clean_canvas.get_contents() else None, wall_candidates=sum(native_wall_counts.values()))
            clean_doc.close()
        png = None
        if canvas is not None:
            # Raster branch shows actual source image line-candidate geometry,
            # not any native-vector page furniture or old envelope contour.
            # The render is a diagnostic: magenta may include dimension lines.
            for x0,y0,x1,y1 in raster_trace.candidate_axis_segments_pdf_pts[:1200]:
                canvas.draw_line(
                    fitz.Point(x0,y0),fitz.Point(x1,y1),
                    color=(.88,.07,.55),width=.75,stroke_opacity=.68,
                )
            if raster_inside_face:
                points = [fitz.Point(*point) for point in raster_inside_face]
                canvas.draw_polyline(points + [points[0]], color=(.95,.40,.05), width=2.4, dashes="[5 2] 0")
            # Show an outer boundary ONLY if the source actually traces a joined
            # wall-band perimeter. A boxed drawing/landscape hull is never shown.
            if outer_wall.polygon_pdf_pts:
                outer_pts = [
                    fitz.Point(float(x), float(y))
                    for x, y in outer_wall.polygon_pdf_pts
                ]
                canvas.draw_polyline(
                    outer_pts + [outer_pts[0]],
                    color=(0.95, 0.07, 0.13),
                    width=2.8,
                )
            _report("drawing_outer_boundary", .83, snapshot=canvas,
                    wall_candidates=sum(native_wall_counts.values()))
            # Blue spans are native window aperture CONTINUITY of the footprint,
            # not solid walls or customer-measurable material.
            for bridge in outer_wall.window_footprint_bridges:
                canvas.draw_rect(
                    fitz.Rect(*bridge.bounds_pdf_pts),
                    color=(0.0, 0.43, 0.95), fill=(0.15, 0.7, 1.0),
                    fill_opacity=0.25, width=2.2,
                )
            for assembly in outer_wall.framed_shopfront_assemblies:
                for bay in assembly.bays:
                    canvas.draw_rect(fitz.Rect(*bay.bounds_pdf_pts), color=(.02,.43,.95), width=2.2)
                    if bay.entrance_bounds_pdf_pts is not None:
                        canvas.draw_rect(fitz.Rect(*bay.entrance_bounds_pdf_pts), color=(.85,.65,.02), width=2.2)
            # Orange denotes a hosted garage panel-lift aperture. Its 2D
            # boundary continues across the door, but it is never wall material.
            for bridge in outer_wall.garage_door_footprint_bridges:
                canvas.draw_rect(
                    fitz.Rect(*bridge.bounds_pdf_pts),
                    color=(0.96, 0.48, 0.02), fill=(1., 0.64, 0.08),
                    fill_opacity=0.17, width=2.2,
                )
            # Magenta is a native hosted swing DOOR aperture between real
            # exterior wall ends. Its arc and both jamb caps are source-owned.
            # It is not a full-depth physical wall or a billable wall face.
            for bridge in outer_wall.swing_door_footprint_bridges:
                canvas.draw_rect(
                    fitz.Rect(*bridge.bounds_pdf_pts),
                    color=(0.74, 0.05, 0.56), fill=(0.95, 0.31, 0.72),
                    fill_opacity=0.20, width=2.2,
                )
            # Indigo denotes native ASD/SGD SLIDING doors: verified jamb
            # caps + track path receipts, never billable wall/door quantities.
            for bridge in outer_wall.sliding_door_footprint_bridges:
                canvas.draw_rect(
                    fitz.Rect(*bridge.bounds_pdf_pts),
                    color=(0.30, 0.23, 0.87), fill=(0.48, 0.43, 0.99),
                    fill_opacity=0.19, width=2.2,
                )
            # Gold = actual original neutral-grey wall seam paint between
            # source-owned black exterior host faces; this is NOT a blind snap
            # or an authenticated/billable physical wall quantity.
            for seam in outer_wall.neutral_wall_seams:
                canvas.draw_rect(
                    fitz.Rect(*seam.bounds_pdf_pts),
                    color=(0.77, 0.50, 0.03), fill=(0.99, 0.79, 0.21),
                    fill_opacity=0.22, width=2.2,
                )
            # Purple identifies an original annotated PARTY wall candidate.
            # This can separate two dwelling rooms INSIDE ONE building envelope;
            # its inside-face loop MUST NOT become the outside footprint.
            # Native wall ink + nearby PARTY WALL annotation + occupied zones
            # on BOTH sides are required; still no authoritative building ring.
            for divider in outer_wall.shared_dwelling_divider_candidates:
                canvas.draw_rect(
                    fitz.Rect(*divider.wall_bounds_pdf_pts),
                    color=(0.55, 0.11, 0.77),
                    fill=(0.68, 0.34, 0.91),
                    fill_opacity=0.13,
                    width=2.8,
                )
            # The TRUE outside-facing walk can enclose multiple dwellings while
            # the internally shared PARTY wall remains purple. Draw blue only
            # after both source dwelling regions are demonstrably enclosed.
            outside_walk = outer_wall.source_outside_face_walk
            if outside_walk is not None and outside_walk.status == "CANDIDATE":
                polyline = [
                    fitz.Point(float(x), float(y))
                    for x, y in outside_walk.clockwise_pdf_pts
                ]
                if len(polyline) >= 5:
                    canvas.draw_polyline(
                        polyline, color=(0.02, 0.42, 0.97), width=3.0,
                    )
            # Do NOT turn unresolved components into a blue/firm footprint.
            # Amber dashed tracing is the exact-source unsealed review receipt.
            if not _draw_unsealed_source_ring_preview(canvas, outside_walk):
                _draw_unsealed_preflight_ring(canvas, outer_wall)
            # Proposed 0.5pt joins are SMALL CYAN dots/segments only; never
            # applied to native geometry and never counted as physical walls.
            for ax,ay,bx,by,distance in (
                outer_wall.graph.second_stage_05pt_join_proposals[:128]
            ):
                canvas.draw_line(
                    fitz.Point(ax,ay),fitz.Point(bx,by),
                    color=(0.,.95,.95),width=1.8,
                )
            # Native source-backed FREE ENDPOINTS from the connected wall network
            # are diagnostic only, not authenticated openings or outside walls.
            # Do NOT render a bounding rectangle as the external wall footprint.
            for x, y in outer_wall.graph.largest_component_open_endpoints_pdf_pts[:300]:
                canvas.draw_circle(
                    fitz.Point(x,y), radius=2.4,
                    color=(.98,.12,.17), fill=(1.,.88,.07), width=0.8,
                )
            # Magenta: separate native wall components whose ORIGINAL endpoints
            # are near each other; NEVER an inferred physical wall or doorway.
            for hit in outer_wall.graph.endpoint_near_misses:
                canvas.draw_circle(
                    fitz.Point(*hit.tip_pdf_pts), radius=4.0,
                    color=(0.70, 0.08, 0.72), width=1.5,
                )
            _report("drawing_openings_and_wall_ends", .91, snapshot=canvas,
                    wall_candidates=sum(native_wall_counts.values()))
            for closure in result.closures:
                lo, hi = closure.gap_interval
                a, b = closure.band
                box = fitz.Rect(lo, a, hi, b) if closure.horizontal else fitz.Rect(a, lo, b, hi)
                if not box.is_empty:
                    canvas.draw_rect(box, color=(1.0, 0.45, 0.0), fill=(1.0, 0.58, 0.0),
                                     fill_opacity=0.30, width=1.4)
            for ring in result.rings:
                if len(ring.polygon_pdf_pts) >= 3:
                    points = [fitz.Point(float(x), float(y)) for x, y in ring.polygon_pdf_pts]
                    canvas.draw_polyline(points + [points[0]], color=(0.01, 0.70, 0.15), width=3.0)
            if outer_wall.viewport_pdf_pts:
                for vp_box in outer_wall.viewport_pdf_pts:
                    canvas.draw_rect(
                        fitz.Rect(*vp_box),
                        color=(0.10, 0.75, 0.75),
                        dashes="[5 3] 0",
                        width=1.5,
                    )
            _report("drawing_enclosed_room_candidates", .97, snapshot=canvas,
                    wall_candidates=sum(native_wall_counts.values()))
            zoom = min(1.2, 1800 / max(float(rect.width), float(rect.height)))
            png = canvas.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False).tobytes("png") if include_preview_png else None
            preview.close()
        # Cursor MB05/MB06/MB07: exclusion classification + net-area candidate +
        # open-plan section grouping. Additive summary only — never FIRM.
        mb05_mb07_evidence = None
        try:
            from pb_cursor_mb_exclusion_net_openplan_shadow import (
                cursor_mb05_mb06_mb07_packet,
            )

            # Section labels must be typed open-plan evidence, not every page
            # word. Preview leaves this empty unless a caller/sidecar supplies
            # marked section rows; MB07 then ABSTAINS honestly without a parent.
            section_label_rows: list[dict] = []
            wall_seg_boxes = []
            for strip in getattr(recorder, "strips", ()) or ():
                box = getattr(strip, "bbox_pdf_pts", None) or getattr(strip, "bbox", None)
                if box is not None and len(box) >= 4:
                    wall_seg_boxes.append(tuple(float(v) for v in box[:4]))
            mb05_mb07_evidence = cursor_mb05_mb06_mb07_packet(
                rings=result.rings,
                fixture_restore_evidence=(
                    fixture_restore_evidence
                    if isinstance(fixture_restore_evidence, dict)
                    else None
                ),
                section_labels=section_label_rows,
                wall_segment_bboxes=wall_seg_boxes,
                page_index=page_index,
                source_sha256=sha,
            )
        except Exception:
            mb05_mb07_evidence = {
                "lane": "cursor_mb05_mb06_mb07",
                "status": "ABSTAINED",
                "reason": "mb05_mb06_mb07_evidence_unavailable",
                "wall_authority": False,
                "measurement_authorized": False,
                "commercial_publishable": False,
                "mutates_canonical_walls_openings_rooms": False,
            }
        # Cursor COM06/07/08: feature ceiling, flooring allowance, missing
        # measurement recovery — commercial review envelopes only.
        com06_08_evidence = None
        try:
            from pb_cursor_com06_08_commercial_integration_shadow import (
                build_com06_08_commercial_integration_packet,
            )
            # Actual chain/drawn opening publishers own COM08 recovery
            # records. Never run a second raster/door extractor here.
            com06_08_evidence = build_com06_08_commercial_integration_packet(
                source_sha256=sha,
                page_index=page_index,
                revision_id=f"preview:{sha[:12]}:p{page_index}",
            )
        except Exception:
            com06_08_evidence = {
                "lane": "cursor_com06_08_commercial_integration",
                "status": "ABSTAINED",
                "reason": "com06_08_commercial_integration_unavailable",
                "measurement_authorized": False,
                "commercial_publishable": False,
                "takeoff_eligible": False,
            }
        # Use the final canonical Next trace (which already ran outline
        # continuity and monotonic recovery), never adopt a legacy retry.
        grouped_room_closure = None
        try:
            from pb_cursor_grouped_physical_room_closure_shadow import (
                review_existing_canonical_grouped_rooms,
            )
            grouped_room_closure = review_existing_canonical_grouped_rooms(
                wall_drawings, result=result, page=page,
                page_role=dimension_page_role, source_route=source_modality.route,
                source_sha256=sha, page_index=page_index,
            )
        except (ValueError, TypeError, RuntimeError, AttributeError, OSError, KeyError, IndexError) as exc:
            grouped_room_closure = {
                "status": "ABSTAINED",
                "reason": f"canonical_grouped_room_review_unavailable:{type(exc).__name__}",
                "measurement_authorized": False,
                "commercial_publishable": False,
            }
        summary = {
            "source_sha256": sha,
            "page_index": page_index,
            "document_page_count": page_count,
            "producer": "pb_layered_wall_doorway_room_ring_shadow.build_layered_wall_doorway_room_rings",
            "legacy_envelope_used": False,
            "legacy_fallback_allowed": False,
            "source_modality": source_modality.to_dict(),
            "raster_source_trace": {
                **raster_trace.to_dict(),
                **({"inside_face_candidate": {
                    "status": "CANDIDATE" if raster_inside_face else "ABSTAINED",
                    "reason": raster_inside_face_reason,
                    "polygon_pdf_pts": [list(point) for point in raster_inside_face],
                    "boundary_source_evidence": ({
                        **raster_boundary_evidence, "source_sha256": sha,
                        "source_page_index": page_index,
                    } if raster_boundary_evidence else None),
                    "physical_exterior_authenticated": False,
                    "commercial_publishable": False,
                }} if source_modality.route == "tiled_raster_underlay" else {}),
            },
            "source_internal_door_completeness": (
                internal_door_review.to_dict() if internal_door_review else {
                    "status": "ABSTAINED",
                    "reason": "native_internal_door_source_unavailable",
                    "physical_openings_authenticated": False,
                    "measurement_authorized": False,
                }
            ),
            "stage_order": (
                "attempt_raster_source_walls_first"
                if source_modality.route == "tiled_raster_underlay"
                else "attempt_source_native_exterior_wall_trace_first",
                "trace_source_native_internal_wall_candidates",
                "temporarily_close_source_evidenced_doorways",
                "find_candidate_room_rings",
            ),
            "external_wall_trace_status": outer_wall.status,
            "external_wall_trace_reason": outer_wall.reason,
            "viewport_pdf_pts": (
                [list(vp) for vp in outer_wall.viewport_pdf_pts]
                if outer_wall.viewport_pdf_pts is not None
                else None
            ),
            "viewport_scoped_closure_enabled": outer_wall.viewport_pdf_pts is not None,
            # Diagnostic owner census only. A rejected small ring is NEVER
            # the physical building footprint or a customer quantity.
            "external_candidate_closed_wall_loop_count":
                outer_wall.diagnostic_closed_wall_loop_count,
            "external_rejected_loop_bbox_pdf_pts": (
                list(outer_wall.diagnostic_rejected_loop_bbox_pdf_pts)
                if outer_wall.diagnostic_rejected_loop_bbox_pdf_pts is not None
                else None
            ),
            "external_wall_bands_outside_rejected_loop":
                outer_wall.diagnostic_wall_bands_outside_loop,
            # One source building may contain multiple dwellings; a party
            # wall is NOT the outside boundary of the shared envelope.
            "building_scope": "one_building_multiple_dwelling_zones_candidate"
            if outer_wall.shared_dwelling_divider_candidates
            else "unresolved",
            "source_shared_dwelling_divider_candidate_count": len(
                outer_wall.shared_dwelling_divider_candidates
            ),
            "source_shared_dwelling_divider_candidates": [
                divider.to_dict()
                for divider in outer_wall.shared_dwelling_divider_candidates
            ],
            "source_party_wall_bounded_unit_loop_count": outer_wall.diagnostic_party_wall_bounded_unit_loops,
            "source_unbounded_outside_face_walk": (
                outer_wall.source_outside_face_walk.to_dict()
                if outer_wall.source_outside_face_walk is not None else None
            ),
            # Raw wall-ink graph endpoints are not necessarily missing
            # structural walls: windows/doors interrupt the painted ink.
            # This read-only ledger distinguishes source-hosted EXISTING
            # aperture terminals from residual unmatched/ambiguous tips.
            "source_wall_endpoint_aperture_review": (
                outer_wall.source_wall_endpoint_aperture_review.to_dict()
            ),
            "shared_dwelling_building_footprint_authenticated": False,
            "shared_dwelling_party_wall_billing_authorized": False,
            "external_source_path_ids_outside_rejected_loop_sample": list(
                outer_wall.diagnostic_outside_source_path_sample
            ),
            "external_outside_wall_band_census": [
                band.to_dict() for band in outer_wall.diagnostic_outside_wall_band_census
            ],
            "source_figured_window_review_status": source_figured_window_reason,
            "source_figured_window_unique_review_count": (
                len(source_figured_window_review.unique_source_figured_window_bridges)
                if source_figured_window_review is not None else 0
            ),
            "source_figured_window_ambiguous_count": (
                source_figured_window_review.ambiguous_lines_or_bridges
                if source_figured_window_review is not None else 0
            ),
            "source_figured_window_review_receipts": (
                [
                    {
                        "receipt_id": witness.receipt_id,
                        "source_host_native_path_ids": list(witness.native_host_path_ids),
                        "source_marker_path_ids": list(witness.native_window_marker_path_ids),
                        "figured_word_indices": list(witness.figured_word_indices),
                        "unordered_figured_axes_mm": list(witness.unordered_figured_axes_mm),
                        "provisional_product_m2": witness.provisional_product_m2,
                        "physical_wall_authenticated": False,
                        "measurement_authorized": False,
                        "customer_quantity_authorized": False,
                        "frozen_benchmark_scored": False,
                    }
                    for witness in source_figured_window_review.unique_source_figured_window_bridges
                ] if source_figured_window_review is not None else []
            ),
            "source_figured_window_review_commercial_authority": False,
            "source_window_footprint_continuity_count": len(outer_wall.window_footprint_bridges),
            "source_framed_shopfront_assembly_count": len(outer_wall.framed_shopfront_assemblies),
            "source_framed_shopfront_assemblies": [
                assembly.to_dict() for assembly in outer_wall.framed_shopfront_assemblies
            ],
            "source_garage_door_footprint_continuity_count": len(outer_wall.garage_door_footprint_bridges),
            "source_swing_door_footprint_continuity_count": len(outer_wall.swing_door_footprint_bridges),
            "source_sliding_door_footprint_continuity_count": len(
                outer_wall.sliding_door_footprint_bridges
            ),
            "source_sliding_door_footprint_continuity": [
                bridge.to_dict() for bridge in outer_wall.sliding_door_footprint_bridges
            ],
            "source_sliding_door_continuity_billing_authorized": False,
            "source_neutral_wall_seam_count": len(outer_wall.neutral_wall_seams),
            "source_neutral_grey_wall_seam_count": len(outer_wall.neutral_wall_seams),
            "source_neutral_wall_seams": [
                seam.to_dict() for seam in outer_wall.neutral_wall_seams
            ],
            "source_neutral_wall_seam_billing_authorized": False,
            "source_neutral_grey_wall_seam_billing_authorized": False,
            "source_swing_door_footprint_continuity": [
                bridge.to_dict() for bridge in outer_wall.swing_door_footprint_bridges
            ],
            "source_swing_door_continuity_billing_authorized": False,
            "source_garage_door_footprint_continuity": [
                bridge.to_dict() for bridge in outer_wall.garage_door_footprint_bridges
            ],
            "source_window_footprint_continuity": [
                bridge.to_dict() for bridge in outer_wall.window_footprint_bridges
            ],
            "window_continuity_billing_authorized": False,
            "external_wall_native_source_paths": list(
                outer_wall.source_wall_path_ids
            ),
            "external_wall_band_candidates": outer_wall.source_wall_band_count,
            "external_wall_stroke_pair_candidates":
                outer_wall.source_stroke_pair_band_count,
            "external_wall_heavy_native_stroke_candidates":
                outer_wall.source_heavy_stroke_band_count,
            "external_wall_cavity_multi_face_candidates":
                outer_wall.source_cavity_multi_face_band_count,
            "external_wall_wide_native_face_pair_candidates":
                outer_wall.source_wide_face_pair_band_count,
            "external_wall_source_path_candidates":
                outer_wall.source_wall_path_count,
            "numbered_space_key": space_key.to_dict(),
            "exterior_source_wall_network": {
                "status": outer_wall.graph.connectivity_status,
                "connected_components": outer_wall.graph.component_count,
                "largest_source_wall_band_count":
                    outer_wall.graph.largest_component_band_count,
                "largest_network_source_path_ids": list(
                    outer_wall.graph.largest_component_source_paths
                ),
                "unjoined_native_wall_endpoints_pdf_pts": [
                    list(pt) for pt in outer_wall.graph.largest_component_open_endpoints_pdf_pts
                ],
                "outside_ink_filter_authorized": False,
                "stage_two_0_5pt_join_proposals": [
                    list(pt) for pt in outer_wall.graph.second_stage_05pt_join_proposals
                ],
                "stage_two_join_source_paths": [
                    [list(a),list(b)]
                    for a,b in outer_wall.graph.second_stage_join_source_paths
                ],
                "stage_two_join_applied": False,
                "source_endpoint_near_miss_total": (
                    outer_wall.graph.endpoint_near_miss_total
                ),
                "source_endpoint_near_misses": [
                    {
                        "tip_pdf_pts": list(hit.tip_pdf_pts),
                        "native_path_ids": list(hit.native_path_ids),
                        "nearby_native_path_ids": list(hit.nearby_native_path_ids),
                        "separation_pdf_pts": hit.separation_pdf_pts,
                        "native_source_layers": list(hit.native_source_layers),
                        "nearby_source_layers": list(hit.nearby_source_layers),
                        "same_painted_exterior_layer_hint": (
                            hit.same_painted_exterior_layer_hint
                        ),
                        "physical_join_authenticated": False,
                        "measurement_authorized": False,
                    }
                    for hit in outer_wall.graph.endpoint_near_misses
                ],
            },
            "source_wall_ink_paths_retained": source_wall_ink_count,
            "green_source_paths_excluded": green_path_exclusions,
            "source_neutral_dark_stroke_paths_added": neutral_dark_added,
            "source_annotation_layer_paths_blanked": annotation_layer_paths_blanked,
            "source_text_frame_paths_blanked": text_frame_paths_blanked,
            "source_named_post_paths_typed": source_named_post_paths_typed,
            "source_stroke_pair_strict_count": (
                len(_collect_stroke_pair_strips(strict_wall_drawings))
                if neutral_dark_added else None
            ),
            "source_stroke_pair_expanded_count": (
                len(_collect_stroke_pair_strips(wall_drawings))
                if neutral_dark_added else None
            ),
            "external_wall_path_points": [
                list(p) for p in outer_wall.polygon_pdf_pts
            ],
            "named_nonstructural_paths_blanked": named_nonstructural_count,
            "anonymous_drafting_paths_blanked": drafting_paths_blanked,
            "source_grouped_nonstructural_paths_blanked": grouped_paths_blanked,
            "source_wall_mounted_symbol_paths_blanked": (
                wall_mounted_symbol_paths_blanked
            ),
            "vector_ink_filter_applied": vector_scope.applied,
            "vector_ink_filter_reason": vector_scope.reason,
            "vector_ink_original_path_count": vector_scope.original_paths,
            "vector_ink_rejected_stroke_only_paths":
                vector_scope.discarded_simple_stroke_paths,
            "vector_ink_native_segments": vector_scope.native_line_segments,
            "vector_ink_retained_segments": vector_scope.kept_line_segments,
            "outside_ink_excluded_from_internal_wall_measurement": (
                outer_wall.internal_wall_filter_authorized
            ),
            "source_tile_count": len(panes),
            "primitive_cap_per_tile": 20000,
            "status": result.status.value,
            "reason_codes": list(result.reason_codes),
            "wall_strip_count": result.wall_strip_count,
            "wall_gap_count": result.wall_gap_count,
            "unresolved_wall_gap_count": result.unresolved_gap_count,
            "source_path_candidate_counts": native_wall_counts,
            "candidate_enclosed_regions": len(result.rings),
            "temporary_opening_closures": len(result.closures),
            **({"historical_wall_recovery_review": historical_wall_recovery}
               if historical_wall_recovery is not None else {}),
            "canonical_source_trace_model": _canonical_source_trace_model(
                source_sha256=sha,
                page_index=page_index,
                native_frame=asdict(frame),
                outer_wall=outer_wall,
                result=result,
                recorder=recorder,
            ),
            "exterior_physical_wall_authenticated": False,
            "quantity_authorized": False,
            "commercial_publishable": False,
            # Cursor FX01/FX02 + MB05/MB06/MB07: before chord/review additives
            # so those keys stay last.
            **({
                "cursor_fixture_restore_evidence": fixture_restore_evidence,
            } if fixture_restore_evidence is not None else {}),
            **({
                "cursor_mb05_mb06_mb07_evidence": mb05_mb07_evidence,
            } if mb05_mb07_evidence is not None else {}),
            **({
                "cursor_cur_b01_nonstructural_review_census": cur_b01_review_census,
            } if cur_b01_review_census is not None else {}),
            **({
                "cursor_com06_08_commercial_integration": com06_08_evidence,
            } if com06_08_evidence is not None else {}),
            **({"cursor_grouped_physical_room_closure": grouped_room_closure}
               if grouped_room_closure is not None else {}),
            "legend": {
                "blue": "source-filled native wall candidates",
                "cyan": "stroke-pair wall candidates; may include dimensions",
                "purple": "dark-fill wall candidates",
                "red_orange": "source-heavy black stroke wall candidate, not verified",
                "magenta": "tiled raster original-source candidate ink, not physical wall",
                "violet": "three/four native CAD parallel-face wall candidates only",
                "lavender": "two isolated native faces 8–16 PDF pt apart; candidates only",
                "light_cyan": "proposed source 0.5pt CAD connection; not applied",
                "orange": "temporary topology-only doorway closures",
                "magenta_circle": "native wall endpoint near misses, not verified",
                "green": "candidate room enclosure",
            },
        }
        if frame.rotation:
            # additive and on a rotated page only, so an upright page's summary is unchanged
            summary["native_page_frame"] = asdict(frame)
            summary["preview_png_orientation"] = "displayed"
        if doorway_chord_shadow is not None:
            # additive and only when explicitly requested, so a default summary is unchanged
            summary[_CHORD_SHADOW_KEY] = doorway_chord_shadow
        if doorway_chords is not None:
            summary[_CHORD_CLOSURES_KEY] = doorway_chords
        if outer_wall.source_wall_joint_paint:
            # additive and only when corner paint was used, so a page without it keeps its summary
            summary["external_wall_joint_paint_count"] = len(outer_wall.source_wall_joint_paint)
        if review_block is not None:
            summary["user_assisted_review"] = review_block
        if exterior_review is not None:
            summary["exterior_checkpoint"] = exterior_review
        if dimension_reference_block is not None:
            summary["dimension_reference_stage"] = dimension_reference_block
        if raster_ordered_block is not None:
            summary["raster_ordered_geometry_review"] = raster_ordered_block
        if hash_correction_block is not None:
            summary["hash_corrected_geometry"] = hash_correction_block
        _report("trace_complete", 1.0, wall_candidates=sum(native_wall_counts.values()))
        return summary, png
