"""Shadow only: room width and depth from dimension chains that print the room name beside them (12 December 2026).

Finish and partition plans often print a room's name right beside its part of the outside dimension chain
(Maryborough A140: "WC & SHOWER" beside each 1620, "OFFICE" beside 2536, "PWD" beside 2200,
"OFFICE / AMENITIES" beside 3570). This module reads a room's two figured dimensions from such a sheet:

* a chain label is a whole-line room name lying beside exactly one figured dimension line: parallel to it, its
  centre inside the dimension's span, and no further from the line than the text's own thickness;
* every other whole-line room name on the sheet is a plan label (the room itself);
* for each axis, a room's candidates are the dimensions whose span contains its plan label's centre and that
  are not labelled with a different room's name;
* a dimension that also spans another plan label lying in line with this room along that axis (a room before or
  after it) runs across two rooms and is not this room's: an overall figure never measures a single room. Two
  rooms side by side between the same two walls may share one figure (the 3570 of OFFICE and PWD);
* the remaining candidates must agree on one millimetre value; the two axes must imply one drawing ratio.

Different values conflict, none abstains. Diagnostic only: nothing reaches a customer row.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Optional, Sequence

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "labelled_chain_room_dimension_shadow/1.0.0"
REASON_MEASURED = "labelled_chain_width_and_depth"
REASON_AXIS_MISSING = "labelled_chain_axis_dimension_missing"
REASON_AXIS_CONFLICT = "labelled_chain_axis_values_disagree"
REASON_SCALE_INCONSISTENT = "labelled_chain_pair_scale_inconsistent"


@dataclass(frozen=True)
class ChainRoomDimension:
    record_id: str
    page_index: int
    room_name: str
    label_bbox: tuple[float, float, float, float]
    status: EvidenceResolutionStatus
    reason_code: str
    width_mm: Optional[float]      # along the page x axis
    depth_mm: Optional[float]      # along the page y axis
    area_m2: Optional[float]
    width_named: bool = False      # the chosen x figure carries this room's printed name
    depth_named: bool = False
    schema_version: str = SCHEMA_VERSION
    diagnostic_only: bool = True
    takeoff_eligible: bool = False
    commercial_projection_allowed: bool = False

    def to_dict(self) -> dict:
        return {k: (v.value if isinstance(v, EvidenceResolutionStatus) else v) for k, v in self.__dict__.items()}


def _span(dimension) -> tuple[float, float, float]:
    """(low, high, rail) of a dimension along its own axis."""
    (ax, ay), (bx, by) = dimension.endpoints_pt
    if dimension.orientation == "horizontal":
        return min(ax, bx), max(ax, bx), (ay + by) / 2.0
    return min(ay, by), max(ay, by), (ax + bx) / 2.0


def _along(bbox, orientation) -> tuple[float, float]:
    return (bbox[0], bbox[2]) if orientation == "horizontal" else (bbox[1], bbox[3])


def _across(bbox, orientation) -> tuple[float, float]:
    return (bbox[1], bbox[3]) if orientation == "horizontal" else (bbox[0], bbox[2])


def chain_labels(names: Sequence[Any], dimensions: Sequence[Any]) -> dict[int, int]:
    """name index -> dimension index, for names lying beside exactly one dimension line."""
    out = {}
    for n, name in enumerate(names):
        beside = []
        for d, dimension in enumerate(dimensions):
            lo, hi, rail = _span(dimension)
            a0, a1 = _along(name.bbox, dimension.orientation)
            c0, c1 = _across(name.bbox, dimension.orientation)
            thickness = c1 - c0
            centre = (a0 + a1) / 2.0
            # parallel text: longer along the dimension than across it, or a single short word
            if not (lo <= centre <= hi) or thickness <= 0:
                continue
            gap = max(c0 - rail, rail - c1, 0.0)
            if gap <= thickness and not (c0 < rail < c1):
                beside.append(d)
        if len(beside) == 1:
            out[n] = beside[0]
    return out


RATIO_TOLERANCE = 0.01   # a figure drawn at the sheet's ratio agrees with the named chain figures to 1%
RAIL_TOLERANCE_PT = 0.5


def _ratio(dimension) -> float:
    lo, hi, _rail = _span(dimension)
    return float(dimension.value_mm) / (hi - lo) if hi > lo else float("nan")


def _overall(d: int, dimensions, usable) -> bool:
    """A figure whose span holds two or more figures of one other chain sums that chain: it measures across rooms."""
    lo, hi, rail = _span(dimensions[d])
    rails: dict[float, int] = {}
    for e in usable:
        if e == d or dimensions[e].orientation != dimensions[d].orientation:
            continue
        a, b, r = _span(dimensions[e])
        if abs(r - rail) > RAIL_TOLERANCE_PT and a >= lo - RAIL_TOLERANCE_PT and b <= hi + RAIL_TOLERANCE_PT:
            key = round(r / RAIL_TOLERANCE_PT) * RAIL_TOLERANCE_PT
            rails[key] = rails.get(key, 0) + 1
    return any(count >= 2 for count in rails.values())


def measure_rooms(names: Sequence[Any], dimensions: Sequence[Any], *, page_id: str, page_index: int,
                  source_sha256: str) -> tuple[ChainRoomDimension, ...]:
    """Every room label on a sheet whose chains print room names, with its width and depth or why not."""
    from pb_cross_view_room_area_authority import _figured_pair_scale_consistent

    labelled = chain_labels(names, dimensions)
    if not labelled:
        return ()
    ratios = [_ratio(dimensions[d]) for d in labelled.values()]
    if not all(r > 0 for r in ratios) or max(ratios) > min(ratios) * (1 + RATIO_TOLERANCE):
        return ()
    low, high = min(ratios) / (1 + RATIO_TOLERANCE), max(ratios) * (1 + RATIO_TOLERANCE)
    usable = [d for d, dimension in enumerate(dimensions) if low <= _ratio(dimension) <= high]
    name_of_dimension: dict[int, set] = {}
    for n, d in labelled.items():
        name_of_dimension.setdefault(d, set()).add(names[n].text)
    plan = [n for n in range(len(names)) if n not in labelled]

    def centre(bbox, orientation):
        a0, a1 = _along(bbox, orientation)
        return (a0 + a1) / 2.0

    out = []
    for n in plan:
        room = names[n]
        chosen, reason, named_axes = {}, None, {}
        for orientation in ("horizontal", "vertical"):
            c = centre(room.bbox, orientation)
            spanning = [d for d in usable if dimensions[d].orientation == orientation
                        and _span(dimensions[d])[0] <= c <= _span(dimensions[d])[1]
                        and not _overall(d, dimensions, usable)]
            named = [d for d in spanning if room.text in name_of_dimension.get(d, set())]
            if named:
                picked = named
            else:
                picked = []
                for d in spanning:
                    if name_of_dimension.get(d):
                        continue          # printed for another room
                    lo, hi, _rail = _span(dimensions[d])
                    others = {names[m].text for m in plan if lo <= centre(names[m].bbox, orientation) <= hi}
                    if others == {room.text}:   # rooms of one name side by side may share one figure
                        picked.append(d)
            values = sorted({round(float(dimensions[d].value_mm), 3) for d in picked})
            if not values:
                reason = reason or REASON_AXIS_MISSING
            elif len(values) > 1:
                reason = REASON_AXIS_CONFLICT
            else:
                chosen[orientation] = (values[0], dimensions[picked[0]])
                named_axes[orientation] = bool(named)
        width = chosen.get("horizontal", (None, None))
        depth = chosen.get("vertical", (None, None))
        area = None
        if reason is None and not _figured_pair_scale_consistent(page_id=page_id, horizontal=width[1],
                                                                 vertical=depth[1]):
            reason = REASON_SCALE_INCONSISTENT
        if reason is None:
            area = round(width[0] * depth[0] / 1_000_000.0, 6)
            status, reason = EvidenceResolutionStatus.CANDIDATE, REASON_MEASURED
        elif reason == REASON_AXIS_CONFLICT:
            status = EvidenceResolutionStatus.CONFLICT
        else:
            status = EvidenceResolutionStatus.ABSTAINED
        record_id = stable_contract_id("labelled_chain_room_dimension", {
            "source_sha256": source_sha256, "page_index": page_index, "name": room.text,
            "label": [round(v, 3) for v in room.bbox], "width": width[0], "depth": depth[0], "reason": reason})
        out.append(ChainRoomDimension(record_id, page_index, room.text, tuple(room.bbox), status, reason, width[0],
                                      depth[0], area, named_axes.get("horizontal", False),
                                      named_axes.get("vertical", False)))
    return tuple(sorted(out, key=lambda r: (r.room_name, r.label_bbox)))


def measure_page(source_bytes: bytes, *, source_sha256: str, page_index: int) -> tuple[ChainRoomDimension, ...]:
    import hashlib

    if hashlib.sha256(source_bytes).hexdigest() != source_sha256:
        return ()
    import fitz
    from pb_cross_view_room_area_authority import _trusted_native_dimensions_for_page
    from pb_layered_ring_room_label_binding_shadow import source_room_names
    from pb_source_visibility_authority import SourceVisibilityProducer

    page_id = str(page_index + 1)
    source = SourceVisibilityProducer(producer_method="labelled-chain-room-dimension-shadow", producer_version="1")
    published = source.ingest_native_pdf_bytes(document_id=f"sha256:{source_sha256}", source_bytes=source_bytes,
                                               source_locator=f"sha256:{source_sha256}", page_ids=(page_id,))
    with fitz.open(stream=source_bytes, filetype="pdf") as document:
        names = source_room_names(document[page_index].get_text("words"))
    dimensions = sorted(_trusted_native_dimensions_for_page(source, revision_id=published.revision.revision_id,
                                                            page_id=page_id),
                        key=lambda d: (d.orientation, d.endpoints_pt, d.value_mm))
    return measure_rooms(names, dimensions, page_id=page_id, page_index=page_index, source_sha256=source_sha256)


# ---- rooms of the general plan read on a registered finish / partition sheet ------------------------------------
TICK_TOLERANCE_PT = 2.5     # a wall face meets a chain tick; under half the narrowest wall segment these sheets print
ADJACENT_PT = 0.5
REASON_RUN_MEASURED = "registered_room_chain_run_width_and_depth"
REASON_RUN_MISSING = "registered_room_no_chain_run_between_its_walls"
REASON_RUN_CONFLICT = "registered_room_chain_runs_disagree"
REASON_REGISTRATION = "registered_room_sheet_registration_not_unique"


@dataclass(frozen=True)
class RegisteredRoomDimension:
    record_id: str
    room_name: str
    general_page_index: int
    sheet_page_index: int
    general_ring_bbox: tuple[float, float, float, float]
    sheet_translation_pt: tuple[float, float]
    status: EvidenceResolutionStatus
    reason_code: str
    width_mm: Optional[float]
    depth_mm: Optional[float]
    width_dimension_ids: tuple[str, ...] = ()
    depth_dimension_ids: tuple[str, ...] = ()
    rectangle_area_m2: Optional[float] = None
    outline_area_m2: Optional[float] = None   # the ring's own shape at the pair's two ratios
    chain_mm_per_point: Optional[float] = None  # the bound figures' own value over drawn length, averaged
    schema_version: str = SCHEMA_VERSION
    diagnostic_only: bool = True
    takeoff_eligible: bool = False
    commercial_projection_allowed: bool = False

    def to_dict(self) -> dict:
        return {k: (v.value if isinstance(v, EvidenceResolutionStatus) else v) for k, v in self.__dict__.items()}


GAP_LENGTH_TOLERANCE_PT = 1.0


@dataclass(frozen=True)
class GapFigure:
    """A printed figure the dimension reader left unbound (too short to own a line by itself)."""
    figure_id: str
    value_mm: float
    bbox: tuple[float, float, float, float]
    witness: Optional[int] = None   # the bound figure whose ratio laid it out


def _gap_pieces(start: float, end: float, rail: float, orientation: str, ratio: float,
                gap_figures: Sequence[GapFigure], witness: Optional[int] = None,
                ) -> Optional[list[tuple[float, float, float, Any]]]:
    """The unbound figures printed inside a gap of a chain, laid end to end in reading order, when together they are
    exactly the gap's length at the chain's ratio. Their ticks then fall where each figure's length ends. Anything
    else leaves the chain broken there."""
    inside = []
    for figure in gap_figures:
        a0, a1 = _along(figure.bbox, orientation)
        c0, c1 = _across(figure.bbox, orientation)
        reach = (c1 - c0) * 1.5
        if start - ADJACENT_PT <= (a0 + a1) / 2.0 <= end + ADJACENT_PT and min(abs(c0 - rail), abs(c1 - rail)) <= reach:
            inside.append(figure)
    if not inside or not ratio > 0:
        return None
    inside.sort(key=lambda f: (sum(_along(f.bbox, orientation)), f.figure_id))
    if abs(sum(f.value_mm for f in inside) / ratio - (end - start)) > GAP_LENGTH_TOLERANCE_PT:
        return None
    pieces, at = [], start
    for figure in inside:
        nxt = at + figure.value_mm / ratio
        pieces.append((at, nxt, figure.value_mm, replace(figure, witness=witness)))
        at = nxt
    pieces[-1] = (pieces[-1][0], end, pieces[-1][2], pieces[-1][3])
    return pieces


def chain_runs(low: float, high: float, orientation: str, dimensions: Sequence[Any],
               tolerance: float = TICK_TOLERANCE_PT,
               gap_figures: Sequence[GapFigure] = (),
               inside: Optional[tuple[float, float]] = None) -> list[tuple[float, tuple[Any, ...]]]:
    """Every run of figures on one dimension line from a tick at ``low`` to a tick at ``high``, added together.

    A line is its bound figures plus, in each gap between two of them, the unbound figures printed there when they add
    up to the gap (the short wall figures of a chain). A line with two ticks near one face is ambiguous there.
    ``inside`` is the room's own extent across the line: a room's dimension line is drawn outside the room, so a line
    lying within it (a wall face carrying a stray figure) is not one of its chains."""
    rails: dict[float, list[int]] = {}
    for d, dimension in enumerate(dimensions):
        if dimension.orientation == orientation:
            rails.setdefault(round(_span(dimension)[2] / ADJACENT_PT) * ADJACENT_PT, []).append(d)
    runs = []
    for rail in sorted(rails):
        if inside is not None and inside[0] < rail < inside[1]:
            continue
        bound = sorted(rails[rail], key=lambda d: _span(dimensions[d])[:2])
        pieces = [(*_span(dimensions[d])[:2], float(dimensions[d].value_mm), d) for d in bound]
        for left, right in zip(bound, bound[1:]):
            gap = (_span(dimensions[left])[1], _span(dimensions[right])[0])
            if gap[1] - gap[0] > ADJACENT_PT:
                filled = _gap_pieces(gap[0], gap[1], rail, orientation, _ratio(dimensions[left]), gap_figures,
                                     witness=left)
                pieces.extend(filled or ())
        pieces.sort(key=lambda p: (p[0], p[1]))
        ticks = sorted({round(v, 3) for p in pieces for v in p[:2]})
        if sum(abs(t - low) <= tolerance for t in ticks) != 1 or sum(abs(t - high) <= tolerance for t in ticks) != 1:
            continue
        for first in pieces:
            if abs(first[0] - low) > tolerance:
                continue
            run, end, total = [first[3]], first[1], first[2]
            while abs(end - high) > tolerance:
                following = [p for p in pieces if abs(p[0] - end) <= ADJACENT_PT]
                if len(following) != 1 or following[0][1] > high + tolerance:
                    run = None
                    break
                run.append(following[0][3])
                total += following[0][2]
                end = following[0][1]
            if run:
                runs.append((round(total, 3), tuple(run)))
    return runs


def measure_registered_rooms(rings: Sequence[Any], dimensions: Sequence[Any], names: Sequence[Any], *,
                             translation: tuple[float, float], page_id: str, general_page_index: int,
                             sheet_page_index: int, source_sha256: str,
                             gap_figures: Sequence[GapFigure] = ()) -> tuple[RegisteredRoomDimension, ...]:
    """Width and depth of each named general-plan room from the sheet's chains, wall face to wall face.

    ``rings`` are layered-ring bindings with one source room name. A run of one figure printed beside another room's
    name is that room's, not this one's; a run of several figures may cross rooms printed inside it."""
    from pb_cross_view_room_area_authority import _figured_pair_scale_consistent

    printed = {}
    for n, d in chain_labels(names, dimensions).items():
        printed.setdefault(d, set()).add(names[n].text)
    dx, dy = translation
    out = []
    for ring in rings:
        if ring.status is not EvidenceResolutionStatus.CANDIDATE or len(ring.room_names) != 1:
            continue
        name = ring.room_names[0]
        x0, y0, x1, y1 = ring.ring_bbox_pdf_pts
        picked, reason = {}, None
        across = {"horizontal": (y0 + dy, y1 + dy), "vertical": (x0 + dx, x1 + dx)}
        for orientation, low, high in (("horizontal", x0 + dx, x1 + dx), ("vertical", y0 + dy, y1 + dy)):
            runs = [(v, r) for v, r in chain_runs(low, high, orientation, dimensions, gap_figures=gap_figures,
                                                  inside=across[orientation])
                    if not (len(r) == 1 and printed.get(r[0]) and name not in printed[r[0]])]
            values = sorted({v for v, _r in runs})
            if not values:
                reason = reason or REASON_RUN_MISSING
            elif len(values) > 1:
                reason = REASON_RUN_CONFLICT
            else:
                # equal runs from duplicate figures: one fixed choice, so input order never changes the record
                picked[orientation] = min(((v, r) for v, r in runs if v == values[0]), key=lambda run: tuple(
                    x.figure_id if isinstance(x, GapFigure) else str(dimensions[x].dimension_id) for x in run[1]))
        width, depth = picked.get("horizontal"), picked.get("vertical")
        bound_of = lambda pick: next((d.witness if isinstance(d, GapFigure) else d for d in pick[1]), None)
        if reason is None and (bound_of(width) is None or bound_of(depth) is None):
            reason = REASON_RUN_MISSING
        if reason is None and not _figured_pair_scale_consistent(
                page_id=page_id, horizontal=dimensions[bound_of(width)], vertical=dimensions[bound_of(depth)]):
            reason = REASON_SCALE_INCONSISTENT
        rect = outline = ratio = None
        if reason is None:
            bound = [d for pick in (width, depth) for d in pick[1] if not isinstance(d, GapFigure)]
            ratio = round(sum(_ratio(dimensions[d]) for d in bound) / len(bound), 6) if bound else None
            rect = round(width[0] * depth[0] / 1_000_000.0, 6)
            box_area = (x1 - x0) * (y1 - y0)
            outline = round(rect * float(ring.ring_area_pt2) / box_area, 6) if box_area > 0 else None
            status, reason = EvidenceResolutionStatus.CANDIDATE, REASON_RUN_MEASURED
        else:
            status = (EvidenceResolutionStatus.CONFLICT if reason == REASON_RUN_CONFLICT
                      else EvidenceResolutionStatus.ABSTAINED)
        ids = lambda pick: tuple(d.figure_id if isinstance(d, GapFigure) else str(dimensions[d].dimension_id)
                                 for d in pick[1]) if pick else ()
        record_id = stable_contract_id("registered_room_chain_dimension", {
            "source_sha256": source_sha256, "general_page_index": general_page_index,
            "sheet_page_index": sheet_page_index, "name": name, "ring": [round(v, 3) for v in ring.ring_bbox_pdf_pts],
            "translation": [round(v, 3) for v in translation], "reason": reason,
            "width": width[0] if width else None, "depth": depth[0] if depth else None})
        out.append(RegisteredRoomDimension(
            record_id, name, general_page_index, sheet_page_index, tuple(ring.ring_bbox_pdf_pts),
            (float(dx), float(dy)), status, reason, width[0] if width else None, depth[0] if depth else None,
            ids(width), ids(depth), rect, outline, ratio))
    return tuple(sorted(out, key=lambda r: (r.room_name, r.general_ring_bbox)))


def measure_registered_sheet(source_bytes: bytes, *, source_sha256: str, general_page_index: int,
                             sheet_page_index: int) -> tuple[RegisteredRoomDimension, ...]:
    """The general plan's named rooms measured on one finish / partition sheet, once the two sheets register uniquely."""
    import hashlib

    if hashlib.sha256(source_bytes).hexdigest() != source_sha256:
        return ()
    import fitz
    import pb_source_cross_view_floor_correspondence_shadow as correspondence
    from pb_cross_view_room_area_authority import _trusted_native_dimensions_for_page
    from pb_layered_ring_room_label_binding_shadow import bind_page, source_room_names
    from pb_source_visibility_authority import SourceVisibilityProducer

    with fitz.open(stream=source_bytes, filetype="pdf") as document:
        general = correspondence.build_lines(correspondence._extract_segments_from_drawings(
            document[general_page_index].get_drawings()))
        sheet = correspondence.build_lines(correspondence._extract_segments_from_drawings(
            document[sheet_page_index].get_drawings()))
        names = source_room_names(document[sheet_page_index].get_text("words"))
    verdict = correspondence.registration_uniqueness(
        correspondence.rank_registrations(general, sheet, identity_only=True),
        correspondence.null_support(general, sheet))
    top = verdict.get("top")
    if not verdict.get("is_unique") or not top or top.get("orientation") != "identity" or top.get("scale") != 1.0:
        return ()
    page_id = str(sheet_page_index + 1)
    source = SourceVisibilityProducer(producer_method="registered-room-chain-dimension-shadow", producer_version="1")
    published = source.ingest_native_pdf_bytes(document_id=f"sha256:{source_sha256}", source_bytes=source_bytes,
                                               source_locator=f"sha256:{source_sha256}", page_ids=(page_id,))
    dimensions = sorted(_trusted_native_dimensions_for_page(source, revision_id=published.revision.revision_id,
                                                            page_id=page_id),
                        key=lambda d: (d.orientation, d.endpoints_pt, d.value_mm))
    gaps = unbound_figures(source_bytes, sheet_page_index)
    rings = bind_page(source_bytes, source_sha256=source_sha256, page_index=general_page_index)
    return measure_registered_rooms(rings, dimensions, names, translation=(float(top["dx"]), float(top["dy"])),
                                    page_id=page_id, general_page_index=general_page_index,
                                    sheet_page_index=sheet_page_index, source_sha256=source_sha256,
                                    gap_figures=gaps)


def unbound_figures(source_bytes: bytes, page_index: int) -> tuple[GapFigure, ...]:
    """Figures the dimension reader read but could not tie to one line by themselves."""
    import fitz
    from pb_figured_dimension_evidence import extract_dimension_evidence_bundle

    with fitz.open(stream=source_bytes, filetype="pdf") as document:
        bundle = extract_dimension_evidence_bundle(document[page_index], page_num=page_index + 1, view_type="unknown")
    return tuple(sorted((GapFigure(str(o.dimension_id), float(o.value), tuple(float(v) for v in o.bbox))
                         for o in bundle.observations
                         if o.endpoints is None and o.unit == "mm" and o.value and float(o.value) > 0),
                        key=lambda f: (f.bbox, f.figure_id)))


__all__ = ["ChainRoomDimension", "RegisteredRoomDimension", "chain_labels", "chain_runs", "measure_page",
           "measure_registered_rooms", "measure_registered_sheet", "measure_rooms"]
