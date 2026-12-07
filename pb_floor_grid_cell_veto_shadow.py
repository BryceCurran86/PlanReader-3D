"""Source-evidenced floor-grid cell veto (historical MAX 29 Nov 00:09).

A room is a cell when at least 90% of its outline lies on lattice lines of ``pb_floor_grid_linework_shadow`` alone;
any stretch dark ink also draws never counts, so walls drawn over a grid keep their rooms. Withheld rooms are listed
with their share and the page's lattices (typed negative evidence); nothing is deleted from the source or from the
wall set, and every other room is returned unchanged.
"""
from __future__ import annotations

from dataclasses import replace
from contextlib import contextmanager
from contextvars import ContextVar
from collections import OrderedDict
import hashlib
from typing import Any

import fitz

from pb_floor_grid_linework_shadow import (
    floor_grid_boundary_shares,
    floor_grid_lattices,
    floor_grid_boundary_indexes,
    floor_grid_boundary_shares_from_indexes,
)
from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

FLOOR_GRID_CELL_MIN_SHARE = 0.9
REASON_FLOOR_GRID_CELL = "floor_grid_cell"
REASON_ROOMS_WITHHELD = "floor_grid_cell_rooms_withheld"


# Only compact derived evidence is retained, scoped to one source replay.
_GRID_CAPTURE = ContextVar("floor_grid_capture", default=None)
_MAX_INDEX_SEGMENTS = 100000


@contextmanager
def capture_floor_grid_evidence(source_bytes, page_indices):
    state = (hashlib.sha256(source_bytes).hexdigest(), frozenset(page_indices), OrderedDict())
    token = _GRID_CAPTURE.set(state)
    from pb_vector_geometry_v130 import observe_native_drawings
    try:
        with observe_native_drawings(capture_native_grid_drawings):
            yield state[2]
    finally:
        _GRID_CAPTURE.reset(token)


def capture_native_grid_drawings(page, drawings):
    state = _GRID_CAPTURE.get()
    if state is None:
        return
    # Only immutable in-memory PDFs explicitly bound by the ingestion caller.
    if _GRID_SOURCE.get() != state[0] or page.number not in state[1]:
        return
    key = str(page.number + 1)
    cache = state[2]
    if key in cache:
        return
    lattices = floor_grid_lattices(drawings)
    if not lattices:
        cache[key] = ((), {}, {})
        return
    grid, dark = floor_grid_boundary_indexes(drawings, lattices)
    size = sum(len(v) for idx in (grid, dark) for v in idx.values()) + sum(len(r['items']) for r in lattices)
    held = sum(sum(len(v) for idx in entry[1:] for v in idx.values()) + sum(len(r['items']) for r in entry[0]) for entry in cache.values())
    if size + held <= _MAX_INDEX_SEGMENTS:
        cache[key] = (lattices, grid, dark)


_GRID_SOURCE = ContextVar("floor_grid_source", default=None)


@contextmanager
def bind_grid_source(source_bytes):
    token = _GRID_SOURCE.set(hashlib.sha256(source_bytes).hexdigest())
    try:
        yield
    finally:
        _GRID_SOURCE.reset(token)


def veto_floor_grid_cell_rooms(composition: Any, source_bytes: bytes, *, captured=None) -> tuple[Any, tuple[dict[str, Any], ...]]:
    """(composition without floor-grid cells, one typed record per withheld room)."""
    by_page: dict[str, list] = {}
    for room in composition.rooms:
        by_page.setdefault(str(room.page_id), []).append(room)
    withheld: list[dict[str, Any]] = []
    removed: set[int] = set()
    with fitz.open(stream=source_bytes, filetype="pdf") as document:
        for page_id in sorted(by_page):
            if not page_id.isdigit() or not 1 <= int(page_id) <= len(document):
                continue
            rooms = by_page[page_id]
            polygons = [room.polygon_pdf_pts for room in rooms]
            entry = captured.get(page_id) if captured is not None else None
            if entry is not None:
                lattices, grid, dark = entry
                if not lattices:
                    continue
                shares = floor_grid_boundary_shares_from_indexes(polygons, grid, dark)
            else:
                drawings = document[int(page_id) - 1].get_drawings()
                lattices = floor_grid_lattices(drawings)
                if not lattices:
                    continue
                shares = floor_grid_boundary_shares(polygons, drawings, lattices)
            evidence = tuple(sorted(stable_contract_id(
                "floor_grid_lattice", {"page_id": page_id, "pen": list(r["pen"]), "items": [list(i) for i in r["items"]]})
                for r in lattices))
            for room, share in zip(rooms, shares):
                if share >= FLOOR_GRID_CELL_MIN_SHARE:
                    removed.add(id(room))
                    withheld.append({
                        "canonical_room_id": room.canonical_room_id, "page_id": page_id,
                        "source_room_face_record_id": str(getattr(room, "source_room_face_record_id", "") or ""),
                        "status": EvidenceResolutionStatus.ABSTAINED.value, "reason": REASON_FLOOR_GRID_CELL,
                        "floor_grid_outline_share": round(share, 4), "floor_grid_lattice_ids": evidence,
                    })
    if not removed:
        return composition, ()
    kept = tuple(room for room in composition.rooms if id(room) not in removed)
    reasons = (*composition.reason_codes, REASON_ROOMS_WITHHELD)
    changes: dict[str, Any] = {"rooms": kept, "reason_codes": reasons}
    if not kept:
        changes.update(status=EvidenceResolutionStatus.ABSTAINED, source_pages=())
    return replace(composition, **changes), tuple(sorted(withheld, key=lambda r: (r["page_id"], r["canonical_room_id"])))
