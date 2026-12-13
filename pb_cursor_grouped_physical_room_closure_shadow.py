"""Cursor CUR-B02: grouped physical room closure assist — never invents walls.

Calls the existing layered ring producer (MAX retains producer file edits).
When ordinary topology is open_to_exterior / empty, retries with
wall_outline_continuity (same contract as acceptance runtime).
Authenticates section boundaries and connects independent metric review
receipts for GPT Commercial. Never FIRM / commercial publish.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping, Sequence

from pb_migration_contracts import EvidenceResolutionStatus
from pb_layered_wall_doorway_room_ring_shadow import (
    REASON_OPEN_EXTERIOR,
    build_layered_wall_doorway_room_rings,
)

_DENY = {
    "physical_room_authenticated": False,
    "wall_authority": False,
    "measurement_authorized": False,
    "commercial_publishable": False,
    "takeoff_eligible": False,
    "prediction_input": False,
    "invents_walls": False,
    "invents_room_boundaries": False,
}


def _deny(**extra: Any) -> dict[str, Any]:
    out = dict(_DENY)
    out.update(extra)
    return out


def candidate_room_rings(result: Any) -> tuple[Any, ...]:
    rings = tuple(getattr(result, "rings", ()) or ())
    return tuple(
        r for r in rings
        if getattr(r, "status", None) is EvidenceResolutionStatus.CANDIDATE
    )


def needs_outline_continuity_retry(result: Any) -> bool:
    """True when ordinary rings are open_to_exterior or have no candidates."""
    if result is None:
        return True
    reasons = tuple(getattr(result, "reason_codes", ()) or ())
    if REASON_OPEN_EXTERIOR in reasons:
        return True
    return not candidate_room_rings(result)


def build_outline_continuity_room_rings(
    drawings: Sequence[Mapping[str, Any]],
    *,
    source_sha256: str,
    page_index: int,
    source_opening_words: Sequence[Any] = (),
    viewport_pdf_pts: Sequence[Any] | None = None,
    barrier_view: Any = None,
    base_kwargs: Mapping[str, Any] | None = None,
    **extra: Any,
) -> Any:
    """Retry producer with outline continuity.

    When ``base_kwargs`` is supplied (live preview tracer kwargs), those are
    preserved and only the outline/dark-painted flags are forced on — same
    producer instance the caller already used.
    """
    if base_kwargs or viewport_pdf_pts is not None or barrier_view is not None:
        raise ValueError("legacy outline retry cannot consume canonical preview scope; pass existing canonical result")
    kwargs: dict[str, Any] = {}
    kwargs.update(
        {
            "source_sha256": source_sha256,
            "page_index": page_index,
            "dark_painted_wall_source": True,
            "wall_outline_continuity": True,
        }
    )
    if not base_kwargs:
        kwargs.update(
            {
                "door_jamb_returns": True,
                "jamb_caps_must_be_wall_ends": True,
                "wall_mounted_symbol_exclusion": True,
                "sliding_leaf_frame_closure": True,
                "aperture_complete_closures": True,
                "wall_end_stroke_closures": True,
                "source_opening_words": source_opening_words,
            }
        )
    if viewport_pdf_pts is not None:
        kwargs["viewport_pdf_pts"] = viewport_pdf_pts
    if barrier_view is not None:
        kwargs["barrier_view"] = barrier_view
    kwargs.update(extra)
    return build_layered_wall_doorway_room_rings(drawings, **kwargs)


def _connect_independent_metric_for_parent(
    *,
    parent: Any,
    ownership: Mapping[str, Any],
    drawings: Sequence[Mapping[str, Any]],
    native_words: Sequence[Any],
    legend_lines: Sequence[str],
    source_sha256: str,
    page_index: int,
    family: str,
    page: Any,
) -> dict[str, Any]:
    """Attach closed parent to independent metric review — never FIRM."""
    blocked = {
        "status": "ABSTAINED",
        "measurement_authorized": False,
        "commercial_publishable": False,
        "source_ring_id": getattr(parent, "record_id", None),
        "physical_room_id": ownership.get("physical_room_id"),
        "family": family,
        "source_sha256": source_sha256,
        "page_index": page_index,
    }
    # Prefer the selected-parent net review when #5299 is present.
    try:
        from pb_source_grouped_room_net_review import review_selected_grouped_room_net

        return review_selected_grouped_room_net(
            parent=parent,
            ownership=ownership,
            drawings=drawings,
            words=native_words,
            legend_lines=legend_lines,
            source_sha256=source_sha256,
            page_index=page_index,
            family=family,
            page=page,
        )
    except ImportError:
        # Compatibility fallback is only for floor review. A ceiling must
        # own independent RCP geometry and its own source scale.
        if family != "floor":
            return {**blocked, "reason": "independent_rcp_metric_producer_unavailable"}
    except (AttributeError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        return {**blocked, "reason": f"independent_grouped_metric_rejected:{type(exc).__name__}"}

    # Mainline independent figured / same-page scale path (review only).
    try:
        from pb_source_same_page_figured_scale_shadow import (
            measure_polygon_from_same_page_scale_shadow,
            recover_native_ticked_scale_witnesses,
            corroborate_same_page_figured_scale_shadow,
        )

        ring = tuple(getattr(parent, "polygon_pdf_pts", ()) or ())
        holes = tuple(getattr(parent, "interior_hole_rings_pdf_pts", ()) or ())
        if len(ring) < 4:
            return {**blocked, "reason": "parent_polygon_unresolved"}
        page_rect = None
        if page is not None and hasattr(page, "rect"):
            r = page.rect
            page_rect = (float(r.x0), float(r.y0), float(r.x1), float(r.y1))
        if page_rect is None:
            return {**blocked, "reason": "page_rect_unavailable_for_metric_review"}
        page_number = int(page_index) + 1
        viewport_bbox = page_rect
        viewport_id = f"page:{page_index}:full"
        witnesses = recover_native_ticked_scale_witnesses(
            drawings,
            native_words,
            source_sha256=source_sha256,
            page_number=page_number,
            viewport_id=viewport_id,
            viewport_bbox=viewport_bbox,
        )
        scale = corroborate_same_page_figured_scale_shadow(
            source_sha256=source_sha256,
            page_number=page_number,
            target_viewport_id=viewport_id,
            page_rect_pts=page_rect,
            target_viewport_bbox_pdf_pts=viewport_bbox,
            target_room_bbox_pdf_pts=(
                min(p[0] for p in ring),
                min(p[1] for p in ring),
                max(p[0] for p in ring),
                max(p[1] for p in ring),
            ),
            witnesses=witnesses,
        )
        gross = measure_polygon_from_same_page_scale_shadow(
            scale_report=scale,
            polygon_pdf_pts=ring,
            source_sha256=source_sha256,
            page_number=page_number,
            viewport_id=viewport_id,
        )
        net = None
        if gross is not None and holes:
            net = measure_polygon_from_same_page_scale_shadow(
                scale_report=scale,
                polygon_pdf_pts=ring,
                interior_holes_pdf_pts=holes,
                source_sha256=source_sha256,
                page_number=page_number,
                viewport_id=viewport_id,
            )
        from dataclasses import asdict

        return {
            **blocked,
            "status": "CANDIDATE" if gross is not None else "ABSTAINED",
            "reason": (
                "independent_same_page_figured_scale_metric_review"
                if gross is not None
                else "independent_metric_scale_unresolved"
            ),
            "independent_metric_review": {
                "status": "METRIC_REVIEW_COMPUTED" if gross else "ABSTAIN",
                "scale": asdict(scale) if hasattr(scale, "__dataclass_fields__") else scale,
                "gross_metric": gross,
                "net_metric": net,
                "commercial_publishable": False,
                "measurement_authorized": False,
            },
            "interior_hole_count": len(holes),
        }
    except Exception as exc:
        return {
            **blocked,
            "reason": f"independent_metric_connection_unavailable:{type(exc).__name__}",
        }


def _select_grouped_review_parents(connected, ownership_rows, unresolved):
    """Keep exact source-parent ownership; never restore an unresolved owner."""
    import math

    def key(row):
        if not isinstance(row, Mapping):
            return None
        pid = row.get("source_ring_id") or row.get("physical_room_id")
        return pid if type(pid) is str and pid and pid == pid.strip() else None

    def signature(row, pid):
        if row.get("physical_room_id") != pid:
            return None
        sections = row.get("sections", ())
        if not isinstance(sections, (list, tuple)) or not sections:
            return None
        result = []
        for section in sections:
            if not isinstance(section, Mapping):
                return None
            label, bounds = section.get("label"), section.get("label_bounds_pdf_pts")
            if (type(label) is not str or not label.strip()
                    or not isinstance(bounds, (tuple, list)) or len(bounds) != 4
                    or any(type(v) not in (int, float) or not math.isfinite(v) for v in bounds)
                    or bounds[0] >= bounds[2] or bounds[1] >= bounds[3]
                    or section.get("physical_room_id", pid) != pid):
                return None
            sid = section.get("section_id") or ""
            if type(sid) is not str:
                return None
            result.append((label.strip().casefold(), tuple(bounds), sid))
        if len({r[0] for r in result}) != len(result):
            return None
        return tuple(sorted(result))

    denied = {pid for row in unresolved if (pid := key(row)) is not None}
    accepted = {}
    signatures = {}
    for row in (*connected, *ownership_rows):
        pid = key(row)
        if pid is None or pid in denied:
            continue
        sig = signature(row, pid)
        if sig is None or (pid in signatures and signatures[pid] != sig):
            denied.add(pid)
            accepted.pop(pid, None)
            signatures.pop(pid, None)
            continue
        signatures[pid] = sig
        # The actual parent polygon is subsequently resolved by this exact
        # original ring ID; matching semantic inventories are not quantities.
        accepted.setdefault(pid, dict(row))
    return list(accepted.values()), tuple(sorted(denied))


def resolve_grouped_physical_room_closure(
    drawings: Sequence[Mapping[str, Any]],
    *,
    source_sha256: str,
    page_index: int,
    native_words: Sequence[Any] = (),
    open_section_labels: Sequence[str] | None = None,
    ordinary_result: Any = None,
    outline_ring_result: Any = None,
    outline_builder: Callable[[Sequence[Mapping[str, Any]]], Any] | None = None,
    legend_lines: Sequence[str] = (),
    page: Any = None,
    family: str = "floor",
    source_opening_words: Sequence[Any] = (),
    viewport_pdf_pts: Sequence[Any] | None = None,
    base_kwargs: Mapping[str, Any] | None = None,
    allow_outline_retry: bool = True,
) -> dict[str, Any]:
    """Close grouped rooms when source outline evidence allows; connect metrics.

    Returns a packet plus optional ``ring_result`` for live preview adoption when
    outline continuity recovers candidates the ordinary pass missed.
    """
    from pb_source_interior_face_open_plan_runtime import _open_section_labels_present
    from pb_source_open_plan_room_ring_shadow import audit_open_plan_room_rings
    from pb_source_room_trace_acceptance_runtime import authenticate_marked_section_boundaries

    labels = tuple(open_section_labels or ())
    if not labels and native_words:
        try:
            labels = tuple(_open_section_labels_present(native_words))
        except Exception:
            labels = ()

    ring_result = ordinary_result
    used_outline = False
    if allow_outline_retry and needs_outline_continuity_retry(ordinary_result):
        outlined = outline_ring_result
        if outlined is None and outline_builder is not None:
            try:
                outlined = outline_builder(drawings)
            except (TypeError, ValueError, RuntimeError):
                outlined = None
        if outlined is None:
            try:
                outlined = build_outline_continuity_room_rings(
                    drawings,
                    source_sha256=source_sha256,
                    page_index=page_index,
                    source_opening_words=source_opening_words,
                    viewport_pdf_pts=viewport_pdf_pts,
                    base_kwargs=base_kwargs,
                )
            except (TypeError, ValueError, RuntimeError):
                outlined = None
        if outlined is not None and candidate_room_rings(outlined):
            ring_result = outlined
            used_outline = True
        elif ordinary_result is None and outlined is not None:
            ring_result = outlined
            used_outline = True

    if ring_result is None:
        return _deny(
            lane="cursor_grouped_physical_room_closure",
            status="ABSTAINED",
            reason="room_ring_producer_unavailable",
            ring_result=None,
            used_outline_continuity=False,
            adopt_ring_result_for_live_preview=False,
        )

    audit = audit_open_plan_room_rings(
        drawings,
        source_sha256=source_sha256,
        page_index=page_index,
        open_section_labels=labels,
        ring_result=ring_result,
        native_words=native_words,
    )

    connected = list(audit.connected_physical_rooms or ())
    ownership_rows = list(audit.source_section_ownership or ())
    parents, ownership_conflicts = _select_grouped_review_parents(
        connected, ownership_rows, audit.unresolved_connected_components or (),
    )

    boundary_packets: list[dict[str, Any]] = [
        {"status": "ABSTAINED", "reason": "grouped_parent_ownership_unresolved",
         "physical_room_id": pid, "measurement_authorized": False,
         "commercial_publishable": False}
        for pid in ownership_conflicts
    ]
    metric_packets: list[dict[str, Any]] = []
    commercial_receipts: list[dict[str, Any]] = []

    for owner in parents:
        parent_id = owner.get("source_ring_id", owner.get("physical_room_id"))
        matches = [r for r in ring_result.rings if r.record_id == parent_id]
        if len(matches) != 1:
            boundary_packets.append(
                {
                    "status": "ABSTAINED",
                    "reason": "parent_ring_unresolved",
                    "physical_room_id": owner.get("physical_room_id"),
                    "measurement_authorized": False,
                    "commercial_publishable": False,
                }
            )
            continue
        parent = matches[0]
        holes = tuple(getattr(parent, "interior_hole_rings_pdf_pts", ()) or ())
        try:
            sections = authenticate_marked_section_boundaries(
                drawings, owner, parent.polygon_pdf_pts, family=family,
                interior_holes=holes,
            )
        except Exception:
            sections = ()
        boundary_packets.append(
            {
                "status": "CANDIDATE",
                "reason": (
                    "authenticated_section_boundaries"
                    if sections
                    else "shared_physical_room_measure_once"
                ),
                "physical_room_id": owner.get("physical_room_id"),
                "source_ring_id": parent.record_id,
                "section_count": len(sections),
                "interior_hole_count": len(holes),
                "section_label_is_measurement_boundary": bool(sections),
                "measurement_authorized": False,
                "commercial_publishable": False,
                "section_boundaries": tuple(
                    {
                        "section_id": s.source_section_id,
                        "polygon_pdf_pts": s.source_pdf_ring,
                        "boundary_receipt_ids": s.source_section_boundary_ids,
                    }
                    for s in sections
                ),
            }
        )

        metric_packets.append(
            _connect_independent_metric_for_parent(
                parent=parent,
                ownership=owner,
                drawings=drawings,
                native_words=native_words,
                legend_lines=legend_lines,
                source_sha256=source_sha256,
                page_index=page_index,
                family=family,
                page=page,
            )
        )
        try:
            from pb_cursor_commercial_parent_room_receipt_shadow import (
                build_commercial_parent_room_receipt_shadow,
            )

            commercial_receipts.append(
                build_commercial_parent_room_receipt_shadow(metric_packets[-1])
            )
        except Exception:
            commercial_receipts.append(
                {
                    "lane": "cursor_commercial_parent_room_receipt",
                    "status": "ABSTAINED",
                    "reason": "commercial_receipt_module_unavailable",
                    "measurement_authorized": False,
                    "commercial_publishable": False,
                    "source_ring_id": parent.record_id,
                }
            )

    candidates = candidate_room_rings(ring_result)
    status = "CANDIDATE" if candidates else "ABSTAINED"
    reason = (
        "grouped_physical_rooms_closed_via_outline_continuity"
        if used_outline and candidates
        else (
            "grouped_physical_rooms_from_ordinary_topology"
            if candidates
            else ";".join(getattr(ring_result, "reason_codes", ()) or ())
            or "grouped_physical_rooms_unresolved"
        )
    )
    packet = _deny(
        lane="cursor_grouped_physical_room_closure",
        status=status,
        reason=reason,
        used_outline_continuity=used_outline,
        adopt_ring_result_for_live_preview=bool(used_outline and candidates),
        candidate_ring_count=len(candidates),
        open_section_labels=list(labels),
        open_plan_audit=audit.to_dict(),
        connected_physical_room_count=len(connected),
        ownership_count=len(ownership_rows),
        boundary_packets=tuple(boundary_packets),
        metric_packets=tuple(metric_packets),
        commercial_parent_room_receipts=tuple(commercial_receipts),
        first_failing_gate=(
            None
            if candidates
            else (
                "open_to_exterior"
                if REASON_OPEN_EXTERIOR in (getattr(ring_result, "reason_codes", ()) or ())
                else "no_candidate_room_rings"
            )
        ),
    )
    # Keep ring_result off the serializable summary path; callers use the key.
    packet["ring_result"] = ring_result
    return packet


def public_summary_packet(closure: Mapping[str, Any]) -> dict[str, Any]:
    """Drop non-JSON ring_result before attaching to preview summary."""
    out = {k: v for k, v in dict(closure).items() if k != "ring_result"}
    return out


def review_existing_canonical_grouped_rooms(
    drawings, *, result, page, page_role, source_route, source_sha256, page_index,
):
    """Review the exact accepted native trace, without a second ring extraction."""
    from pb_source_floor_plan_page_scope import FLOOR_PLAN
    from pb_source_interior_face_open_plan_runtime import _open_section_labels_present

    if (source_route != "native_vector" or result is None
            or getattr(page_role, "classification", None) != FLOOR_PLAN
            or getattr(page_role, "is_mixed_sheet", False)
            or getattr(page_role, "page_index", None) != page_index):
        return None
    if not candidate_room_rings(result):
        return None
    words = page.get_text("words")
    labels = tuple(_open_section_labels_present(words))
    if len(labels) < 2:
        return None
    return public_summary_packet(resolve_grouped_physical_room_closure(
        drawings, source_sha256=source_sha256, page_index=page_index,
        native_words=words, open_section_labels=labels,
        ordinary_result=result, page=page, family="floor",
        allow_outline_retry=False,
    ))
