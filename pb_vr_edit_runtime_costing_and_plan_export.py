"""VR drag frame-time governor, edit-mode toolbox suppression, deterministic
undo/redo & save/reopen store, multi-trade live edit costing, and two-way
synchronised architectural plan generation.

Implements AG61-AG65 with zero project-specific rules.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# AG61: Drag frame-time spike governor (< 11 ms VR frame budget)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DragRebuildPlan:
    immediate_regions: Tuple[str, ...]
    deferred_regions: Tuple[str, ...]
    estimated_frame_ms: float
    within_vr_budget: bool


class DragFrameTimeGovernor:
    """Schedules dirty-region rebuilds during VR drags to prevent frame-time spikes."""

    def __init__(self, *, frame_budget_ms: float = 11.0) -> None:
        self.frame_budget_ms = float(frame_budget_ms)
        self._deferred: List[str] = []

    def schedule_drag_frame(
        self,
        dirty_tasks: Sequence[Dict[str, Any]],
    ) -> DragRebuildPlan:
        """Select highest-priority dirty regions that fit within the VR frame budget."""
        ordered = sorted(
            dirty_tasks,
            key=lambda t: (int(t.get("priority", 5)), float(t.get("cost_ms", 1.0)), str(t.get("region_id", ""))),
        )
        immediate: List[str] = []
        deferred: List[str] = []
        elapsed = 0.0
        for task in ordered:
            rid = str(task.get("region_id", "region"))
            cost = max(0.0, float(task.get("cost_ms", 1.0)))
            if elapsed + cost <= self.frame_budget_ms:
                immediate.append(rid)
                elapsed += cost
            else:
                deferred.append(rid)
                if rid not in self._deferred:
                    self._deferred.append(rid)

        return DragRebuildPlan(
            immediate_regions=tuple(immediate),
            deferred_regions=tuple(deferred),
            estimated_frame_ms=round(elapsed, 3),
            within_vr_budget=(elapsed <= self.frame_budget_ms),
        )

    def flush_on_drag_commit(self) -> Tuple[str, ...]:
        """Return and clear all deferred heavy rebuilds once the drag ends."""
        flushed = tuple(self._deferred)
        self._deferred.clear()
        return flushed


# ---------------------------------------------------------------------------
# AG62: Edit-mode toolbox suppression state machine
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ToolboxTriggerDecision:
    allowed: bool
    active_mode: str
    reason: str


class EditModeToolboxGuard:
    """Prevents unintended toolbox/radial-menu opens during active VR geometry edits."""

    _SUPPRESSING_MODES = frozenset({"dragging", "resizing", "placing_handle", "editing_perimeter"})

    def __init__(self) -> None:
        self._mode = "idle"
        self._suppressed_count = 0

    @property
    def active_mode(self) -> str:
        return self._mode

    @property
    def suppressed_count(self) -> int:
        return self._suppressed_count

    def set_mode(self, mode: str) -> None:
        self._mode = str(mode).strip().lower() or "idle"

    def request_toolbox_open(self, *, explicit_override: bool = False) -> ToolboxTriggerDecision:
        if self._mode in self._SUPPRESSING_MODES and not explicit_override:
            self._suppressed_count += 1
            return ToolboxTriggerDecision(
                allowed=False,
                active_mode=self._mode,
                reason="suppressed_during_active_edit",
            )
        return ToolboxTriggerDecision(
            allowed=True,
            active_mode=self._mode,
            reason="explicit_override" if explicit_override else "idle_allowed",
        )


# ---------------------------------------------------------------------------
# AG63: Deterministic undo/redo & schema-verified save/reopen store
# ---------------------------------------------------------------------------


_SAVE_SCHEMA_VERSION = "vr_editable_scene_v1"


class EditableSceneHistoryStore:
    """Deterministic undo/redo command stack with JSON save/reopen round-trip integrity."""

    def __init__(self, initial_scene: Dict[str, Any], *, source_sha256: str) -> None:
        self.source_sha256 = str(source_sha256)
        self._snapshots: List[Dict[str, Any]] = [copy.deepcopy(initial_scene)]
        self._labels: List[str] = ["initial"]
        self._cursor: int = 0

    @property
    def current_scene(self) -> Dict[str, Any]:
        return copy.deepcopy(self._snapshots[self._cursor])

    @property
    def can_undo(self) -> bool:
        return self._cursor > 0

    @property
    def can_redo(self) -> bool:
        return self._cursor < len(self._snapshots) - 1

    def commit_edit(self, new_scene: Dict[str, Any], label: str) -> None:
        # Discard redo branch on new edit.
        self._snapshots = self._snapshots[: self._cursor + 1]
        self._labels = self._labels[: self._cursor + 1]
        self._snapshots.append(copy.deepcopy(new_scene))
        self._labels.append(str(label))
        self._cursor += 1

    def undo(self) -> Dict[str, Any]:
        if self.can_undo:
            self._cursor -= 1
        return self.current_scene

    def redo(self) -> Dict[str, Any]:
        if self.can_redo:
            self._cursor += 1
        return self.current_scene

    def serialize(self) -> str:
        payload = {
            "schema_version": _SAVE_SCHEMA_VERSION,
            "source_sha256": self.source_sha256,
            "cursor": self._cursor,
            "labels": self._labels,
            "snapshots": self._snapshots,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        envelope = {"checksum_sha256": digest, "payload": payload}
        return json.dumps(envelope, sort_keys=True)

    @classmethod
    def reopen(cls, serialized: str) -> "EditableSceneHistoryStore":
        envelope = json.loads(serialized)
        payload = envelope["payload"]
        if payload.get("schema_version") != _SAVE_SCHEMA_VERSION:
            raise ValueError("Unsupported editable scene schema version")
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        expected = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        if envelope.get("checksum_sha256") != expected:
            raise ValueError("Editable scene save checksum mismatch")
        snapshots = payload["snapshots"]
        store = cls(snapshots[0], source_sha256=payload["source_sha256"])
        store._snapshots = [copy.deepcopy(s) for s in snapshots]
        store._labels = list(payload["labels"])
        store._cursor = int(payload["cursor"])
        return store


# ---------------------------------------------------------------------------
# AG64: Multi-trade live costing engine after edits
# ---------------------------------------------------------------------------


_DEFAULT_TRADE_RATES: Dict[str, Tuple[str, float]] = {
    "framing": ("wall_area_m2", 68.0),
    "linings": ("wall_area_m2", 42.0),
    "flooring": ("floor_area_m2", 85.0),
    "roofing": ("roof_area_m2", 95.0),
    "electrical": ("electrical_points", 145.0),
    "plumbing": ("plumbing_fixtures", 620.0),
}


@dataclass(frozen=True)
class TradeCostDelta:
    trade: str
    quantity_key: str
    baseline_qty: float
    edited_qty: float
    delta_qty: float
    unit_rate: float
    baseline_cost: float
    edited_cost: float
    delta_cost: float


@dataclass(frozen=True)
class MultiTradeCostingReport:
    trades: Tuple[TradeCostDelta, ...]
    baseline_total_cost: float
    edited_total_cost: float
    total_delta_cost: float
    sealed_baseline_preserved: bool


def compute_multi_trade_edit_costing(
    sealed_baseline_quantities: Dict[str, float],
    edited_quantities: Dict[str, float],
    *,
    rate_overrides: Optional[Dict[str, float]] = None,
) -> MultiTradeCostingReport:
    """Compute multi-trade live cost deltas without mutating sealed baseline quantities."""
    baseline_snapshot = dict(sealed_baseline_quantities)
    overrides = rate_overrides or {}
    rows: List[TradeCostDelta] = []
    base_total = 0.0
    edit_total = 0.0

    for trade, (qty_key, default_rate) in sorted(_DEFAULT_TRADE_RATES.items()):
        rate = float(overrides.get(trade, default_rate))
        b_qty = float(baseline_snapshot.get(qty_key, 0.0))
        e_qty = float(edited_quantities.get(qty_key, b_qty))
        d_qty = e_qty - b_qty
        b_cost = b_qty * rate
        e_cost = e_qty * rate
        d_cost = e_cost - b_cost
        base_total += b_cost
        edit_total += e_cost
        rows.append(
            TradeCostDelta(
                trade=trade,
                quantity_key=qty_key,
                baseline_qty=round(b_qty, 4),
                edited_qty=round(e_qty, 4),
                delta_qty=round(d_qty, 4),
                unit_rate=round(rate, 2),
                baseline_cost=round(b_cost, 2),
                edited_cost=round(e_cost, 2),
                delta_cost=round(d_cost, 2),
            )
        )

    return MultiTradeCostingReport(
        trades=tuple(rows),
        baseline_total_cost=round(base_total, 2),
        edited_total_cost=round(edit_total, 2),
        total_delta_cost=round(edit_total - base_total, 2),
        sealed_baseline_preserved=(sealed_baseline_quantities == baseline_snapshot),
    )


# ---------------------------------------------------------------------------
# AG65: Two-way synchronised architectural plan generator (JSON + SVG)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TwoWayArchitecturalPlanExport:
    plan_json: Dict[str, Any]
    plan_svg: str
    wall_count: int
    opening_count: int
    dimension_count: int


def generate_two_way_architectural_plan(
    walls: Sequence[Dict[str, Any]],
    openings: Sequence[Dict[str, Any]] = (),
    rooms: Sequence[Dict[str, Any]] = (),
    *,
    scale_px_per_m: float = 50.0,
) -> TwoWayArchitecturalPlanExport:
    """Generate a synchronised 2D dimensioned architectural plan JSON + SVG from 3D geometry."""
    wall_entries: List[Dict[str, Any]] = []
    dim_entries: List[Dict[str, Any]] = []
    svg_lines: List[str] = []

    xs: List[float] = []
    ys: List[float] = []
    for w in walls:
        s = (float(w["start"][0]), float(w["start"][1]))
        e = (float(w["end"][0]), float(w["end"][1]))
        xs.extend([s[0], e[0]])
        ys.extend([s[1], e[1]])
        length_m = math.hypot(e[0] - s[0], e[1] - s[1])
        wid = str(w.get("id", "wall"))
        wall_entries.append(
            {
                "id": wid,
                "start": [round(s[0], 4), round(s[1], 4)],
                "end": [round(e[0], 4), round(e[1], 4)],
                "length_mm": int(round(length_m * 1000.0)),
            }
        )
        mid = ((s[0] + e[0]) * 0.5, (s[1] + e[1]) * 0.5)
        dim_entries.append(
            {
                "wall_id": wid,
                "midpoint": [round(mid[0], 4), round(mid[1], 4)],
                "label_mm": f"{int(round(length_m * 1000.0))}",
            }
        )

    min_x = min(xs) if xs else 0.0
    max_x = max(xs) if xs else 10.0
    min_y = min(ys) if ys else 0.0
    max_y = max(ys) if ys else 10.0
    pad = 1.0
    width_px = max(200.0, (max_x - min_x + 2 * pad) * scale_px_per_m)
    height_px = max(200.0, (max_y - min_y + 2 * pad) * scale_px_per_m)

    def _tx(x: float) -> float:
        return round((x - min_x + pad) * scale_px_per_m, 2)

    def _ty(y: float) -> float:
        return round((max_y - y + pad) * scale_px_per_m, 2)

    svg_lines.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width_px:.0f}" height="{height_px:.0f}" '
        f'viewBox="0 0 {width_px:.0f} {height_px:.0f}">'
    )
    for we, de in zip(wall_entries, dim_entries):
        x1, y1 = _tx(we["start"][0]), _ty(we["start"][1])
        x2, y2 = _tx(we["end"][0]), _ty(we["end"][1])
        mx, my = _tx(de["midpoint"][0]), _ty(de["midpoint"][1])
        svg_lines.append(
            f'  <line id="{we["id"]}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
            f'stroke="#111111" stroke-width="4" />'
        )
        svg_lines.append(
            f'  <text x="{mx}" y="{my - 6:.2f}" font-size="11" fill="#333333" text-anchor="middle">'
            f'{de["label_mm"]}</text>'
        )

    opening_entries: List[Dict[str, Any]] = []
    for op in openings:
        oid = str(op.get("id", "opening"))
        s = (float(op["start"][0]), float(op["start"][1]))
        e = (float(op["end"][0]), float(op["end"][1]))
        opening_entries.append(
            {
                "id": oid,
                "kind": str(op.get("kind", "opening")),
                "start": [round(s[0], 4), round(s[1], 4)],
                "end": [round(e[0], 4), round(e[1], 4)],
            }
        )
        svg_lines.append(
            f'  <line id="{oid}" x1="{_tx(s[0])}" y1="{_ty(s[1])}" x2="{_tx(e[0])}" y2="{_ty(e[1])}" '
            f'stroke="#ffffff" stroke-width="5" />'
        )

    room_entries = [{"id": str(r.get("id", "room")), "name": str(r.get("name", "Room"))} for r in rooms]
    svg_lines.append("</svg>")

    plan_json = {
        "schema_version": "two_way_plan_v1",
        "walls": wall_entries,
        "openings": opening_entries,
        "rooms": room_entries,
        "dimensions": dim_entries,
    }
    return TwoWayArchitecturalPlanExport(
        plan_json=plan_json,
        plan_svg="\n".join(svg_lines),
        wall_count=len(wall_entries),
        opening_count=len(opening_entries),
        dimension_count=len(dim_entries),
    )
