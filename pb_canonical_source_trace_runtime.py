"""Single production adapter for PlanReader's canonical source-native tracer.

The adapter validates route and source identity, then exposes the exact
candidate topology produced by ``source_native_trace_preview``.  It grants no
physical, metric, quantity or customer authority; downstream authorities must
still authenticate every object they publish.
"""
from __future__ import annotations

import hashlib
import math
import os
import copy
from contextlib import contextmanager
from contextvars import ContextVar
from collections.abc import Callable, Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pb_new_source_trace_preview as canonical_preview
from pb_migration_contracts import stable_contract_id, layered_room_ring_identity
from shapely.errors import GEOSException
from shapely.geometry import Polygon


CANONICAL_SOURCE_TRACE_MODEL_SCHEMA_VERSION = (
    canonical_preview.CANONICAL_SOURCE_TRACE_MODEL_SCHEMA_VERSION
)


CANONICAL_SOURCE_TRACE_RUNTIME_SCHEMA_VERSION = "1.0.0"
CANONICAL_SOURCE_TRACE_PRODUCER = (
    "pb_layered_wall_doorway_room_ring_shadow."
    "build_layered_wall_doorway_room_rings"
)
CANONICAL_SOURCE_TRACE_STAGE_ORDER = (
    "authenticated_nonstructural_exclusion",
    "external_footprint",
    "internal_wall_candidates",
    "source_opening_closures",
    "physical_room_ring_candidates",
)


_ACTIVE_TRACE_CACHE = ContextVar("canonical_source_run_trace_cache", default=None)


@contextmanager
def canonical_trace_reuse_scope():
    """Bounded candidate-only reuse inside one production/source run.

    Never persist quantities, customer rows or source-authority objects.
    Never share a scope across users, workspaces, processes or release runs.
    """
    from pb_shared_pdf_geometry_cache import SharedPdfGeometryCache
    if _ACTIVE_TRACE_CACHE.get() is not None:
        yield
        return
    cache = SharedPdfGeometryCache(max_entries=4, max_bytes=32 * 1024 * 1024)
    token = _ACTIVE_TRACE_CACHE.set(cache)
    from pb_shared_native_vector_inventory import shared_native_inventory_scope
    try:
        with shared_native_inventory_scope():
            yield
    finally:
        cache.release_source_runtime_memory()
        _ACTIVE_TRACE_CACHE.reset(token)


def _automatic_reuse_key(source_sha256, page_index):
    from pb_shared_pdf_geometry_cache import GeometryCacheKey
    # Within a single pinned process, only exact unchanged runtime options
    # may reuse the default automatic headless trace. No cross-run receipts.
    from pb_portable_raster_ocr_authority import RapidOCRBackend
    options = hashlib.sha256(repr((sorted(os.environ.items()),
        id(RapidOCRBackend._engine_cache)
    )).encode()).hexdigest()
    return GeometryCacheKey(source_sha256, page_index, "one-source-run", options,
                            "automatic-headless-canonical-v1")


class CanonicalSourceTraceRouteError(ValueError):
    """The requested run did not use the approved source-native route."""


def _require_native_page_frame(model: Mapping[str, Any]) -> Mapping[str, Any]:
    """Validate the exact native-PDF coordinate frame carried by the model."""
    frame = model.get("native_page_frame")
    expected_keys = {
        "rotation",
        "native_width",
        "native_height",
        "display_width",
        "display_height",
        "coordinate_space",
        "schema_version",
    }
    if not isinstance(frame, Mapping) or set(frame) != expected_keys:
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_native_page_frame_invalid"
        )
    rotation = frame.get("rotation")
    numeric_keys = (
        "native_width",
        "native_height",
        "display_width",
        "display_height",
    )
    if (
        type(rotation) is not int
        or rotation not in (0, 90)
        or frame.get("coordinate_space") != "native_page_user_space"
        or frame.get("schema_version") != "1.0.0"
        or any(
            type(frame.get(key)) not in (int, float)
            or not math.isfinite(float(frame[key]))
            or float(frame[key]) <= 0.0
            for key in numeric_keys
        )
    ):
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_native_page_frame_invalid"
        )
    native = (float(frame["native_width"]), float(frame["native_height"]))
    display = (float(frame["display_width"]), float(frame["display_height"]))
    expected_native = display if rotation == 0 else (display[1], display[0])
    if native != expected_native:
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_native_page_frame_inconsistent"
        )
    return frame


@dataclass(frozen=True)
class CanonicalSourceTracePage:
    source_sha256: str
    page_index: int
    trace_model_id: str
    model: Mapping[str, Any]
    summary: Mapping[str, Any]
    preview_png: bytes | None
    schema_version: str = CANONICAL_SOURCE_TRACE_RUNTIME_SCHEMA_VERSION

    def receipt(self) -> dict[str, Any]:
        """Small serializable lineage receipt; never includes source imagery."""
        return {
            "schema_version": self.schema_version,
            "source_sha256": self.source_sha256,
            "page_index": self.page_index,
            "trace_model_id": self.trace_model_id,
            "producer": self.model["producer"],
            "stage_order": list(self.model["stage_order"]),
            "external_wall_trace_status": self.summary.get(
                "external_wall_trace_status"
            ),
            "wall_candidate_count": len(self.model["walls"]),
            "opening_candidate_count": len(self.model["openings"]),
            "room_candidate_count": len(self.model["rooms"]),
            "quantity_authorized": False,
            "commercial_publishable": False,
        }


def _source_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require_candidate_only(rows: Sequence[Mapping[str, Any]], kind: str) -> None:
    authority_key_markers = (
        "authoriz",
        "authorit",
        "authenticat",
        "publishab",
        "eligib",
        "issued",
        "issuance",
    )
    ids = []
    id_key = {
        "walls": "trace_wall_id",
        "openings": "trace_opening_id",
        "rooms": "trace_room_id",
    }[kind]
    for row in rows:
        identity = str(row.get(id_key) or "")
        if not identity:
            raise CanonicalSourceTraceRouteError(
                f"canonical_trace_{kind}_identity_missing"
            )
        ids.append(identity)
        if (
            row.get("measurement_authorized") is not False
            or row.get("commercial_publishable") is not False
            or any(
                value is not False and value is not None
                for key, value in row.items()
                if any(marker in str(key).lower() for marker in authority_key_markers)
            )
        ):
            raise CanonicalSourceTraceRouteError(
                f"canonical_trace_{kind}_authority_leak"
            )
    if len(ids) != len(set(ids)):
        raise CanonicalSourceTraceRouteError(
            f"canonical_trace_{kind}_identity_collision"
        )


def _require_opening_identity(opening: Mapping[str, Any]) -> None:
    """Reprove one producer closure id from its exact source witnesses."""
    try:
        native = opening["native_path_indices"]
        word_refs = opening["native_word_refs"]
        bounds = opening["bounds_pdf_pts"]
        horizontal = opening["horizontal"]
        if (
            not isinstance(native, list)
            or any(type(value) is not int or value < 0 for value in native)
            or not isinstance(word_refs, list)
            or any(not isinstance(value, str) or not value for value in word_refs)
            or not isinstance(bounds, list)
            or len(bounds) != 4
            or any(
                type(value) not in (int, float) or not math.isfinite(value)
                for value in bounds
            )
            or type(horizontal) is not bool
        ):
            raise TypeError
        if horizontal:
            band = [round(float(bounds[1]), 3), round(float(bounds[3]), 3)]
            gap = [round(float(bounds[0]), 3), round(float(bounds[2]), 3)]
        else:
            band = [round(float(bounds[0]), 3), round(float(bounds[2]), 3)]
            gap = [round(float(bounds[1]), 3), round(float(bounds[3]), 3)]
    except (KeyError, TypeError, ValueError):
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_opening_identity_inputs_invalid"
        ) from None

    kind = str(opening.get("kind") or "")
    payload = {
        "source_sha256": opening.get("source_sha256"),
        "page_index": opening.get("page_index"),
        "kind": kind,
        "horizontal": horizontal,
        "band": band,
        "gap": gap,
        "native": native,
    }
    word_owned_kinds = {
        "cavity_slider_cs_closure",
        "panel_lift_door_topology_closure",
    }
    if kind in word_owned_kinds:
        if not word_refs:
            raise CanonicalSourceTraceRouteError(
                "canonical_trace_opening_word_witness_missing"
            )
        payload["native_word_refs"] = word_refs
    elif word_refs:
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_opening_word_witness_unexpected"
        )
    if "frame_host_paths" in opening:
        hosts = opening["frame_host_paths"]
        if (kind != "swing_doorway"
                or not isinstance(hosts, list) or len(hosts) < 2
                or any(type(v) is not int or v < 0 for v in hosts)
                or hosts != sorted(set(hosts))
                or hosts != opening.get("wall_path_indices")
                or set(hosts).intersection(native)):
            raise CanonicalSourceTraceRouteError(
                "canonical_trace_opening_frame_host_lineage_invalid"
            )
        payload["frame_host_paths"] = hosts
    if opening.get("trace_opening_id") != stable_contract_id(
        "layered_doorway_closure", payload, digest_chars=24,
    ):
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_opening_identity_mismatch"
        )


def _require_room_boundary_lineage(
    room: Mapping[str, Any],
    *,
    closure_ids: set[str],
    wall_fill_path_ids: set[int],
) -> None:
    """Require every serialized room edge to retain its producer-owned source owner."""

    polygon = room.get("polygon_pdf_pts")
    edge_owners = room.get("edge_owner_ids")
    wall_path_ids = room.get("bounding_wall_path_indices")
    room_closure_ids = room.get("bounding_closure_ids")
    if (
        not isinstance(room_closure_ids, list)
        or any(
            type(value) is not str or not value or value != value.strip()
            for value in room_closure_ids
        )
        or len(room_closure_ids) != len(set(room_closure_ids))
        or any(value not in closure_ids for value in room_closure_ids)
    ):
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_room_closure_lineage_mismatch"
        )
    if (
        not isinstance(polygon, list)
        or len(polygon) < 3
        or not isinstance(edge_owners, list)
        or len(edge_owners) != len(polygon)
    ):
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_room_boundary_shape_invalid"
        )
    if (
        not isinstance(wall_path_ids, list)
        or any(type(value) is not int or value < 0 for value in wall_path_ids)
        or len(wall_path_ids) != len(set(wall_path_ids))
    ):
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_room_wall_lineage_mismatch"
        )
    declared_wall_paths = set(wall_path_ids)
    declared_closures = set(room_closure_ids)
    for owners in edge_owners:
        if (
            not isinstance(owners, list)
            or any(
                type(owner) is not str or not owner or owner != owner.strip()
                for owner in owners
            )
            or (room.get("status") == "candidate" and not owners)
        ):
            raise CanonicalSourceTraceRouteError(
                "canonical_trace_room_edge_owner_invalid"
            )
        for owner in owners:
            prefix, separator, identity = owner.rpartition(":")
            if not separator or not identity:
                raise CanonicalSourceTraceRouteError(
                    "canonical_trace_room_edge_owner_invalid"
                )
            if prefix == "layered_wall_strip":
                if not identity.isascii() or not identity.isdecimal():
                    raise CanonicalSourceTraceRouteError(
                        "canonical_trace_room_edge_owner_invalid"
                    )
                if int(identity) not in declared_wall_paths:
                    raise CanonicalSourceTraceRouteError(
                        "canonical_trace_room_wall_lineage_mismatch"
                    )
            elif prefix == "layered_wall_fill":
                if not identity.isascii() or not identity.isdecimal():
                    raise CanonicalSourceTraceRouteError(
                        "canonical_trace_room_edge_owner_invalid"
                    )
                if int(identity) not in wall_fill_path_ids:
                    raise CanonicalSourceTraceRouteError(
                        "canonical_trace_room_wall_lineage_mismatch"
                    )
            elif prefix == "layered_doorway_closure":
                if identity not in declared_closures:
                    raise CanonicalSourceTraceRouteError(
                        "canonical_trace_room_closure_lineage_mismatch"
                    )
            else:
                raise CanonicalSourceTraceRouteError(
                    "canonical_trace_room_edge_owner_invalid"
                )


def _require_room_identity(room: Mapping[str, Any]) -> None:
    """Recompute the producer-owned room identity from exact boundary lineage."""

    reasons = room.get("reason_codes")
    if (
        not isinstance(reasons, list)
        or any(
            type(reason) is not str or not reason or reason != reason.strip()
            for reason in reasons
        )
    ):
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_room_identity_mismatch"
        )
    holes = room.get("interior_hole_rings_pdf_pts", [])
    hole_paths = room.get("bounding_wall_path_indices_per_hole")
    if "bounding_wall_path_indices_per_hole" in room:
        declared = set(room.get("bounding_wall_path_indices") or ())
        if (
            not isinstance(hole_paths, list) or not holes
            or len(hole_paths) != len(holes)
            or any(not isinstance(ids, list)
                   or any(type(i) is not int or i < 0 or i not in declared for i in ids)
                   or ids != sorted(set(ids)) for ids in hole_paths)
        ):
            raise CanonicalSourceTraceRouteError(
                "canonical_trace_room_hole_wall_lineage_mismatch"
            )
    expected_id = layered_room_ring_identity(
        source_sha256=room.get("source_sha256"),
        page_index=room.get("page_index"),
        polygon=room.get("polygon_pdf_pts"),
        closures=room.get("bounding_closure_ids") or (),
        reasons=reasons,
        owners=room.get("edge_owner_ids"),
        interior_hole_rings=holes,
        interior_wall_paths=hole_paths,
    )
    if room.get("trace_room_id") != expected_id:
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_room_identity_mismatch"
        )


def _require_room_geometry_integrity(
    rooms: Sequence[Mapping[str, Any]],
) -> None:
    """Reject invalid room rings and overlapping candidate interiors."""

    def _ring_points(value: Any, reason: str) -> list[tuple[float, float]]:
        if not isinstance(value, list) or len(value) < 3:
            raise CanonicalSourceTraceRouteError(reason)
        points: list[tuple[float, float]] = []
        for point in value:
            if (
                not isinstance(point, (list, tuple))
                or len(point) != 2
                or any(type(coordinate) not in (int, float) for coordinate in point)
            ):
                raise CanonicalSourceTraceRouteError(reason)
            x, y = (float(coordinate) for coordinate in point)
            if not math.isfinite(x) or not math.isfinite(y):
                raise CanonicalSourceTraceRouteError(reason)
            points.append((x, y))
        if len(set(points)) < 3:
            raise CanonicalSourceTraceRouteError(reason)
        return points

    candidates: list[tuple[str, Polygon]] = []
    for room in rooms:
        shell = _ring_points(
            room.get("polygon_pdf_pts"),
            "canonical_trace_room_polygon_invalid",
        )
        raw_holes = room.get("interior_hole_rings_pdf_pts")
        if not isinstance(raw_holes, list):
            raise CanonicalSourceTraceRouteError(
                "canonical_trace_room_hole_invalid"
            )
        holes = [
            _ring_points(hole, "canonical_trace_room_hole_invalid")
            for hole in raw_holes
        ]
        try:
            shell_polygon = Polygon(shell)
            if (
                shell_polygon.is_empty
                or not shell_polygon.is_valid
                or shell_polygon.area <= 0.0
            ):
                raise CanonicalSourceTraceRouteError(
                    "canonical_trace_room_polygon_invalid"
                )
            for hole in holes:
                hole_polygon = Polygon(hole)
                if (
                    hole_polygon.is_empty
                    or not hole_polygon.is_valid
                    or hole_polygon.area <= 0.0
                    or not shell_polygon.contains(hole_polygon)
                ):
                    raise CanonicalSourceTraceRouteError(
                        "canonical_trace_room_hole_invalid"
                    )
            polygon = Polygon(shell, holes)
            if polygon.is_empty or not polygon.is_valid or polygon.area <= 0.0:
                raise CanonicalSourceTraceRouteError(
                    "canonical_trace_room_hole_invalid"
                    if holes
                    else "canonical_trace_room_polygon_invalid"
                )
        except GEOSException as exc:
            raise CanonicalSourceTraceRouteError(
                "canonical_trace_room_hole_invalid"
                if holes
                else "canonical_trace_room_polygon_invalid"
            ) from exc
        if room.get("status") == "candidate":
            candidates.append((str(room.get("trace_room_id") or ""), polygon))

    # Strictly separated bounds cannot have a positive-area intersection.
    # Retain exact GEOS overlay for all potentially overlapping pairs.
    bounded = [(room_id, polygon, polygon.bounds) for room_id, polygon in candidates]
    for index, (_left_id, left, (lx0, ly0, lx1, ly1)) in enumerate(bounded):
        for right_index in range(index + 1, len(bounded)):
            _right_id, right, (rx0, ry0, rx1, ry1) = bounded[right_index]
            if lx1 < rx0 or rx1 < lx0 or ly1 < ry0 or ry1 < ly0:
                continue
            try:
                if left.intersection(right).area > 0.0:
                    raise CanonicalSourceTraceRouteError(
                        "canonical_trace_room_candidate_overlap"
                    )
            except GEOSException as exc:
                raise CanonicalSourceTraceRouteError(
                    "canonical_trace_room_candidate_overlap"
                ) from exc


def validate_canonical_source_trace_model(
    model: Mapping[str, Any],
    *,
    source_sha256: str,
    page_index: int,
) -> Mapping[str, Any]:
    """Revalidate a model at every production boundary that consumes it."""
    if not isinstance(model, Mapping):
        raise CanonicalSourceTraceRouteError("canonical_trace_model_missing")
    if model.get("schema_version") != CANONICAL_SOURCE_TRACE_MODEL_SCHEMA_VERSION:
        raise CanonicalSourceTraceRouteError("canonical_trace_model_schema_mismatch")
    if model.get("source_sha256") != source_sha256:
        raise CanonicalSourceTraceRouteError("canonical_trace_model_source_mismatch")
    if model.get("page_index") != page_index:
        raise CanonicalSourceTraceRouteError("canonical_trace_model_page_mismatch")
    if model.get("producer") != CANONICAL_SOURCE_TRACE_PRODUCER:
        raise CanonicalSourceTraceRouteError("canonical_trace_model_producer_mismatch")
    if tuple(model.get("stage_order") or ()) != CANONICAL_SOURCE_TRACE_STAGE_ORDER:
        raise CanonicalSourceTraceRouteError("canonical_trace_stage_order_mismatch")
    if (
        model.get("quantity_authorized") is not False
        or model.get("commercial_publishable") is not False
        or model.get("diagnostic_only") is not True
    ):
        raise CanonicalSourceTraceRouteError("canonical_trace_model_authority_leak")

    native_frame = _require_native_page_frame(model)

    exterior = model.get("exterior")
    if not isinstance(exterior, Mapping):
        raise CanonicalSourceTraceRouteError("canonical_trace_exterior_invalid")
    if (
        exterior.get("physical_wall_authenticated") is not False
        or exterior.get("measurement_authorized") is not False
        or exterior.get("commercial_publishable") is not False
    ):
        raise CanonicalSourceTraceRouteError("canonical_trace_exterior_authority_leak")

    identity_keys = {
        "walls": "trace_wall_id",
        "openings": "trace_opening_id",
        "rooms": "trace_room_id",
    }
    rows_by_kind: dict[str, Sequence[Mapping[str, Any]]] = {}
    for kind in ("walls", "openings", "rooms"):
        rows = model.get(kind)
        if not isinstance(rows, list) or any(
            not isinstance(row, Mapping) for row in rows
        ):
            raise CanonicalSourceTraceRouteError(
                f"canonical_trace_{kind}_invalid"
            )
        _require_candidate_only(rows, kind)
        physical_flag = {
            "walls": "physical_wall_authenticated",
            "openings": "physical_opening_authenticated",
            "rooms": "physical_room_authenticated",
        }[kind]
        for row in rows:
            if row.get("source_sha256") != source_sha256 or row.get("page_index") != page_index:
                raise CanonicalSourceTraceRouteError(f"canonical_trace_{kind}_lineage_mismatch")
            if row.get(physical_flag) is not False or (
                kind == "rooms" and row.get("metric_area_issued") is not False
            ):
                raise CanonicalSourceTraceRouteError(f"canonical_trace_{kind}_authority_leak")
        rows_by_kind[kind] = rows

    for wall in rows_by_kind["walls"]:
        wall_kind = wall.get("source_kind")
        identity_kind = {
            "wall_strip": "source_trace_wall",
            "wall_fill": "source_trace_wall_fill",
        }.get(wall_kind)
        if identity_kind is None:
            raise CanonicalSourceTraceRouteError(
                "canonical_trace_wall_source_kind_invalid"
            )
        wall_payload = {
            "source_sha256": wall.get("source_sha256"),
            "page_index": wall.get("page_index"),
            "native_path_indices": wall.get("native_path_indices"),
            "bounds_pdf_pts": wall.get("bounds_pdf_pts"),
        }
        if (
            wall_payload["source_sha256"] != source_sha256
            or wall_payload["page_index"] != page_index
            or wall.get("trace_wall_id")
            != stable_contract_id(
                identity_kind, wall_payload, digest_chars=32,
            )
        ):
            raise CanonicalSourceTraceRouteError(
                "canonical_trace_wall_identity_mismatch"
            )

    for opening in rows_by_kind["openings"]:
        _require_opening_identity(opening)

    closure_ids = {row["trace_opening_id"] for row in rows_by_kind["openings"]}
    wall_fill_path_ids = {
        path_id
        for wall in rows_by_kind["walls"]
        if wall.get("source_kind") == "wall_fill"
        for path_id in (wall.get("native_path_indices") or ())
        if type(path_id) is int and path_id >= 0
    }
    for room in rows_by_kind["rooms"]:
        _require_room_boundary_lineage(
            room,
            closure_ids=closure_ids,
            wall_fill_path_ids=wall_fill_path_ids,
        )
    if exterior.get("source_sha256") != source_sha256 or exterior.get("page_index") != page_index:
        raise CanonicalSourceTraceRouteError("canonical_trace_exterior_lineage_mismatch")
    exterior_identity = {
        "source_sha256": exterior.get("source_sha256"),
        "page_index": exterior.get("page_index"),
        "native_path_indices": exterior.get("native_path_indices"),
        "polygon_pdf_pts": exterior.get("polygon_pdf_pts"),
    }
    expected_id = stable_contract_id(
        "canonical_source_trace",
        {
            "source_sha256": source_sha256,
            "page_index": page_index,
            "producer": CANONICAL_SOURCE_TRACE_PRODUCER,
            "native_page_frame": native_frame,
            "exterior": exterior_identity,
            **{
                f"{kind[:-1]}_ids": [
                    row[identity_keys[kind]] for row in rows_by_kind[kind]
                ]
                for kind in ("walls", "openings", "rooms")
            },
        },
        digest_chars=32,
    )
    if model.get("trace_model_id") != expected_id:
        raise CanonicalSourceTraceRouteError("canonical_trace_model_identity_mismatch")
    # Stable physical-candidate IDs do not bind every serialized field. In
    # particular, closure host paths and room hole rings are not inputs to the
    # existing IDs. Reject corrupted cached or transferred payloads without
    # changing those IDs or mistaking a checksum for source authority.
    receipts = model.get("content_receipts")
    expected_receipts = canonical_preview.canonical_trace_content_receipts(model)
    if not isinstance(receipts, Mapping) or set(receipts) != set(expected_receipts):
        raise CanonicalSourceTraceRouteError("canonical_trace_content_receipts_missing")
    for kind, expected in expected_receipts.items():
        if receipts.get(kind) != expected:
            raise CanonicalSourceTraceRouteError(
                f"canonical_trace_{kind}_content_mismatch"
            )
    _require_room_geometry_integrity(rows_by_kind["rooms"])
    for room in rows_by_kind["rooms"]:
        _require_room_identity(room)
    return model


def _validate_trace(
    summary: Mapping[str, Any],
    *,
    source_sha256: str,
    page_index: int,
) -> Mapping[str, Any]:
    if summary.get("source_sha256") != source_sha256:
        raise CanonicalSourceTraceRouteError("canonical_trace_source_mismatch")
    if summary.get("page_index") != page_index:
        raise CanonicalSourceTraceRouteError("canonical_trace_page_mismatch")
    if summary.get("producer") != CANONICAL_SOURCE_TRACE_PRODUCER:
        raise CanonicalSourceTraceRouteError("canonical_trace_producer_mismatch")
    if summary.get("legacy_envelope_used") is not False:
        raise CanonicalSourceTraceRouteError("canonical_trace_legacy_fallback_used")
    if summary.get("legacy_fallback_allowed") is not False:
        raise CanonicalSourceTraceRouteError("canonical_trace_legacy_fallback_allowed")
    if summary.get("quantity_authorized") is not False:
        raise CanonicalSourceTraceRouteError("canonical_trace_quantity_authority_leak")
    if summary.get("commercial_publishable") is not False:
        raise CanonicalSourceTraceRouteError("canonical_trace_commercial_authority_leak")

    return validate_canonical_source_trace_model(
        summary.get("canonical_source_trace_model"),
        source_sha256=source_sha256,
        page_index=page_index,
    )


def trace_canonical_source_page(
    pdf_path: str | Path,
    page_index: int,
    *,
    expected_source_sha256: str | None = None,
    viewport_pdf_pts=None,
    progress_callback: Callable[[dict], None] | None = None,
    source_owned_doorway_chord_shadow: bool = False,
    source_owned_doorway_chord_closures: bool = True,
    include_preview_png: bool = True,
    review_packet: Mapping | None = None,
    piece_cache=None,
    preview_callable: Callable | None = None,
) -> CanonicalSourceTracePage:
    """Run and validate the one approved tracer for a source PDF page."""
    path = Path(pdf_path)
    if path.suffix.lower() != ".pdf" or not path.is_file():
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_original_pdf_required"
        )
    if type(page_index) is not int or page_index < 0:
        raise CanonicalSourceTraceRouteError("canonical_trace_page_invalid")
    if type(source_owned_doorway_chord_closures) is not bool:
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_doorway_closures_must_be_bool"
        )
    if type(source_owned_doorway_chord_shadow) is not bool:
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_doorway_shadow_must_be_bool"
        )
    if source_owned_doorway_chord_shadow and source_owned_doorway_chord_closures:
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_doorway_shadow_and_closures_are_exclusive"
        )
    if type(include_preview_png) is not bool:
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_include_preview_png_must_be_bool"
        )
    source_sha256 = _source_digest(path)
    if (
        expected_source_sha256 is not None
        and expected_source_sha256 != source_sha256
    ):
        raise CanonicalSourceTraceRouteError("canonical_trace_expected_source_mismatch")

    cache = _ACTIVE_TRACE_CACHE.get()
    reuse_key = None
    if (cache is not None and viewport_pdf_pts is None and progress_callback is None
            and not include_preview_png and not source_owned_doorway_chord_shadow
            and source_owned_doorway_chord_closures and review_packet is None
            and piece_cache is None and preview_callable is None):
        reuse_key = _automatic_reuse_key(source_sha256, page_index)
        cached = cache.get(reuse_key)
        if cached is not None:
            summary = copy.deepcopy(cached)
            model = _validate_trace(summary, source_sha256=source_sha256, page_index=page_index)
            return CanonicalSourceTracePage(
                source_sha256=source_sha256, page_index=page_index,
                trace_model_id=str(model["trace_model_id"]), model=model,
                summary=summary, preview_png=None,
            )

    preview_kwargs = {
        "dimension_reference_stage": True,
        "viewport_pdf_pts": viewport_pdf_pts,
        "progress_callback": progress_callback,
        "source_owned_doorway_chord_shadow": source_owned_doorway_chord_shadow,
        "source_owned_doorway_chord_closures": (
            source_owned_doorway_chord_closures
        ),
        "review_packet": review_packet,
        "piece_cache": piece_cache,
    }
    if preview_callable is None:
        summary, png = canonical_preview.source_native_trace_preview(
            path, page_index, include_preview_png=include_preview_png, **preview_kwargs,
        )
    else:
        summary, png = preview_callable(path, page_index, **preview_kwargs)
    model = _validate_trace(
        summary,
        source_sha256=source_sha256,
        page_index=page_index,
    )
    if reuse_key is not None:
        # Caller mutations must never contaminate a later consumer.
        cache.put(_automatic_reuse_key(source_sha256, page_index), copy.deepcopy(summary))
    return CanonicalSourceTracePage(
        source_sha256=source_sha256,
        page_index=page_index,
        trace_model_id=str(model["trace_model_id"]),
        model=model,
        summary=summary,
        preview_png=png if include_preview_png else None,
    )


def trace_canonical_source_bytes(
    pdf_bytes: bytes,
    page_index: int,
    *,
    expected_source_sha256: str,
    include_preview_png: bool = False,
) -> CanonicalSourceTracePage:
    """Run the canonical path for an immutable in-memory original PDF.

    A private temporary file is only an adapter for the preview's existing
    path contract. Source identity is checked before and during that run.
    """
    if not isinstance(pdf_bytes, bytes) or not pdf_bytes:
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_original_pdf_bytes_required"
        )
    source_sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    if source_sha256 != expected_source_sha256:
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_expected_source_mismatch"
        )
    with TemporaryDirectory(prefix="planreader-canonical-trace-") as directory:
        path = Path(directory) / "original.pdf"
        path.write_bytes(pdf_bytes)
        return trace_canonical_source_page(
            path,
            page_index,
            expected_source_sha256=source_sha256,
            include_preview_png=include_preview_png,
        )


def canonical_external_footprint_trace(
    trace: CanonicalSourceTracePage,
):
    """Adapt only the model's native exterior candidate for bounded scoping."""
    from pb_external_footprint_first_trace import ExternalFootprintTrace

    model = validate_canonical_source_trace_model(
        trace.model,
        source_sha256=trace.source_sha256,
        page_index=trace.page_index,
    )
    exterior = model["exterior"]
    polygon = tuple(
        (float(point[0]), float(point[1]))
        for point in (exterior.get("polygon_pdf_pts") or ())
    )
    bbox = None
    if polygon:
        xs = [point[0] for point in polygon]
        ys = [point[1] for point in polygon]
        bbox = (min(xs), min(ys), max(xs), max(ys))
    return ExternalFootprintTrace(
        source_sha256=trace.source_sha256,
        page_index=trace.page_index,
        status=str(exterior.get("status") or "ABSTAINED"),
        reason=str(exterior.get("reason") or "canonical_exterior_unavailable"),
        polygon_pdf_pts=polygon,
        bbox_pdf_pts=bbox,
        candidate_count=1 if polygon else 0,
        commercial_publishable=False,
        measurement_authorized=False,
        # Canonical model coordinates are already in get_drawings() native
        # page space, so no display-to-native transform is permitted here.
        page_derotation_matrix=None,
    )


def canonical_spatial_review_report(
    summary: Mapping[str, Any],
    *,
    source_sha256: str,
    page_index: int,
) -> dict[str, Any]:
    """Adapt the validated room candidates for the live read-only review.

    The live app used to run a second exterior/room tracer when a user opened
    its spatial-review expander.  That could display geometry with identities
    different from the trace already shown for the same source page.  This
    adapter reuses only the canonical model and deliberately emits the narrow
    report shape consumed by the overlay.  It does not authenticate a room or
    grant metric, material, quantity, or customer authority.
    """
    model = _validate_trace(
        summary,
        source_sha256=source_sha256,
        page_index=page_index,
    )
    regions = []
    for room in model["rooms"]:
        # _validate_trace already requires a valid shell, valid interior rings,
        # exact candidate identity and the original owner/content receipts.
        # Account for every validated record without inventing missing walls.
        polygon = [
            [float(point[0]), float(point[1])]
            for point in room["polygon_pdf_pts"]
        ]
        holes = [
            [[float(point[0]), float(point[1])] for point in hole]
            for hole in room["interior_hole_rings_pdf_pts"]
        ]
        owners = list(room["bounding_wall_path_indices"])
        hole_owners = room.get("bounding_wall_path_indices_per_hole")
        canonical_status = room.get("status")
        unresolved = not owners or canonical_status != "candidate"
        bounds = room.get("bbox_pdf_pts") or ()
        if len(bounds) != 4:
            xs = [point[0] for point in polygon]
            ys = [point[1] for point in polygon]
            bounds = [min(xs), min(ys), max(xs), max(ys)]
        regions.append({
            "region_id": str(room["trace_room_id"]),
            "kind": ("unresolved_space_candidate" if unresolved
                     else "unverified_enclosed_candidate"),
            "bounds_pdf_pts": [float(value) for value in bounds],
            "polygon_pdf_pts": polygon,
            "interior_hole_rings_pdf_pts": holes,
            "interior_hole_ring_count": len(holes),
            # Absence of per-hole receipts is not evidence of ownerless or
            # authenticated holes. Keep the distinction explicitly.
            **({"bounding_wall_path_indices_per_hole": [list(ids) for ids in hole_owners]}
               if hole_owners is not None else {}),
            "unresolved_interior_hole_ring_count": (
                len(holes) if hole_owners is None
                else sum(not ids for ids in hole_owners)
            ),
            "area_pdf_pts": float(room.get("area_pt2") or 0.0),
            "label": ("UNRESOLVED CANONICAL SPACE" if unresolved
                      else "CANONICAL ROOM CANDIDATE"),
            "semantic_role": ("canonical_source_space_unresolved_not_authority"
                              if unresolved else "canonical_source_room_candidate_not_authority"),
            "bounding_wall_body_ids": [],
            "bounding_native_path_ids": owners,
            "bounding_closure_ids": list(room["bounding_closure_ids"]),
            "edge_owner_ids": [list(ids) for ids in room["edge_owner_ids"]],
            # A hole in a candidate room must not be confused with an
            # independently authenticated courtyard/outside building face.
            "is_hole_in_building": False,
            "is_conditioned_living": False,
            "canonical_room_status": canonical_status,
            "canonical_room_reason_codes": list(room["reason_codes"]),
            "status": "abstained" if unresolved else "candidate",
            "reason": (
                "canonical_source_space_wall_owners_missing" if not owners
                else "canonical_source_space_status_unresolved" if unresolved
                else "canonical_source_trace_room_candidate"
            ),
            "physical_space_authenticated": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        })
    unresolved_count = sum(row["status"] == "abstained" for row in regions)
    unowned_count = sum(not row["bounding_native_path_ids"] for row in regions)
    enclosed_count = len(regions) - unresolved_count
    return {
        "status": "candidate" if enclosed_count else "abstained",
        "reason": (
            "canonical_source_trace_room_candidates" if enclosed_count
            else "canonical_source_trace_spaces_unresolved" if regions
            else "canonical_source_trace_room_candidate_unavailable"
        ),
        "canonical_trace_model_id": str(model["trace_model_id"]),
        "canonical_room_content_receipt": model["content_receipts"]["rooms"],
        "source_sha256": source_sha256,
        "page_index": page_index,
        "total_region_count": len(regions),
        "canonical_room_record_count": len(model["rooms"]),
        "unresolved_space_count": unresolved_count,
        "unowned_space_count": unowned_count,
        "interior_hole_ring_count": sum(row["interior_hole_ring_count"] for row in regions),
        "unresolved_interior_hole_ring_count": sum(
            row["unresolved_interior_hole_ring_count"] for row in regions
        ),
        "interior_room_count": 0,
        "courtyard_hole_count": 0,
        "attached_outdoor_count": 0,
        "disconnected_decoy_count": 0,
        "unverified_enclosed_count": enclosed_count,
        "source_topology_barrier_count": len(model["openings"]),
        "regions": regions,
        "boundary_faces": [],
        "physical_space_authenticated": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "official_frozen120_score_change": 0,
    }


def trace_canonical_source_pages(
    pdf_path: str | Path,
    page_indices: Sequence[int],
    *,
    expected_source_sha256: str | None = None,
    include_preview_png: bool = False,
    cache: MutableMapping[tuple, CanonicalSourceTracePage] | None = None,
) -> tuple[CanonicalSourceTracePage, ...]:
    """Run the canonical tracer once per requested page in deterministic order."""
    if type(page_indices) not in (tuple, list) or not page_indices:
        raise CanonicalSourceTraceRouteError(
            "canonical_trace_pages_nonempty_sequence_required"
        )
    if any(type(page) is not int or page < 0 for page in page_indices):
        raise CanonicalSourceTraceRouteError("canonical_trace_pages_invalid")
    ordered = tuple(sorted(set(page_indices)))
    path = Path(pdf_path)
    source_sha256 = _source_digest(path)
    if (
        expected_source_sha256 is not None
        and expected_source_sha256 != source_sha256
    ):
        raise CanonicalSourceTraceRouteError("canonical_trace_expected_source_mismatch")
    results = []
    for page_index in ordered:
        key = (
            source_sha256,
            page_index,
            CANONICAL_SOURCE_TRACE_MODEL_SCHEMA_VERSION,
            True,
            include_preview_png,
        )
        cached = cache.get(key) if cache is not None else None
        if cached is None:
            cached = trace_canonical_source_page(
                path,
                page_index,
                expected_source_sha256=source_sha256,
                include_preview_png=include_preview_png,
            )
            if cache is not None:
                cache[key] = cached
        else:
            if (
                cached.source_sha256 != source_sha256
                or cached.page_index != page_index
            ):
                raise CanonicalSourceTraceRouteError(
                    "canonical_trace_cache_identity_mismatch"
                )
            validate_canonical_source_trace_model(
                cached.model,
                source_sha256=source_sha256,
                page_index=page_index,
            )
        results.append(cached)
    return tuple(results)


__all__ = [
    "CANONICAL_SOURCE_TRACE_PRODUCER",
    "CANONICAL_SOURCE_TRACE_RUNTIME_SCHEMA_VERSION",
    "CANONICAL_SOURCE_TRACE_STAGE_ORDER",
    "CanonicalSourceTracePage",
    "CanonicalSourceTraceRouteError",
    "canonical_external_footprint_trace",
    "canonical_spatial_review_report",
    "trace_canonical_source_bytes",
    "trace_canonical_source_page",
    "trace_canonical_source_pages",
    "validate_canonical_source_trace_model",
]
