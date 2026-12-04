"""pb_editable_3d_inspector_panel.py — Editable 3D Inspector Panel (PR D.11A-G).

A Streamlit panel that surfaces the real editable-3D correction/approval/
quantity backend (D.1-D.10) inside the PlanReader app. No new authority
logic — every state shown or produced here comes from the actual backend
functions:

  pb_editable_3d_correction_model.Editable3DCorrectionLedger / EditableGeometryObject
  pb_editable_3d_quantity_recalculation.recalculate_quantities_for_correction
  pb_takeoff_output_authority.TakeoffOutputRow / create_takeoff_output_row / approve_takeoff_output_row
  pb_editable_3d_workspace_hydration.hydrate_masses_to_wall_models (D.11B)
  pb_editable_3d_workspace_viewer.build_workspace_3d_figure (D.11C)
  pb_editable_3d_correction_persistence.replay_persisted_corrections (D.11F)

Through D.11D this panel was purely read-only. D.11E added one mutation
control — a length/height correction on a single real wall — kept
session-only at first. D.11F persists it for real (see "Persisted
corrections" below), and D.11F.1 made the corrected object's own geometry
canonically self-consistent before D.11G's approval workflow could safely
build on it. D.11G adds the second and final mutation control: an explicit,
single-object, exact-revision approval (see "Persisted approvals" below).

The panel offers two data sources, switchable at the top of the page:

  - "Demo scenario" (D.11A): an in-session scenario built entirely from real
    backend calls (not fabricated data, not new logic), used to prove the
    four authority distinctions with objects nothing in the app persists yet.
  - "Real workspace objects" (D.11B/D.11C/D.11D): the current workspace's
    actual `model_masses`/`model_openings`/`mapped_zones` rows, hydrated
    fresh on every render via pb_editable_3d_workspace_hydration — no
    caching, no DB writes, always reflecting the live database state —
    rendered as an interactive, read-only 3D scene (orbit/pan/zoom,
    hover-to-identify, real room/floor footprints) alongside the same
    inspector detail view D.11A introduced. Object selection is via the
    dropdown, not by clicking inside the 3D canvas: Plotly.js does not fire
    click/selection events for 3D scatter traces (confirmed empirically —
    hover works reliably, click never reaches Streamlit's on_select), so
    building the "click a wall to select it" flow on top of it would be
    presenting a control that silently does nothing. The dropdown's current
    selection is instead drawn highlighted in the 3D scene itself (D.11D),
    so the selected object is obvious in both places at once.

A "Legend" expander (D.11D) at the top of the page explains what every
color/badge means across both the 3D view and the detail sections below.

Persisted corrections (D.11F): "Real workspace objects" mode has a "Correct
{wall_id}" expander for whichever wall is currently selected. It calls
Editable3DCorrectionLedger.apply_correction() verbatim — no new authority
logic — to correct that one wall's length or height, then writes the
resulting event to `editable_3d_correction_events` (append-only) and upserts
`editable_3d_object_state` (a fast-lookup snapshot, never the thing replay
trusts blindly — see pb_editable_3d_correction_persistence). The original
`model_masses`/`model_openings` rows are only ever read, never written.

On every render, every persisted event for the workspace is replayed — in
the order it was originally recorded — through the exact same
apply_correction() pipeline a live correction uses
(replay_persisted_corrections()), so a correction genuinely survives a page
reload, navigating away and back, and a server restart. A correction always
lands the object at REVIEW_REQUIRED (the ledger's own invariant, not
re-derived here) with its dependent quantities staled/recalculated exactly
like the D.11A demo scenario already proves — the new quantity is real,
current, and explicitly NOT publishable until it is explicitly approved.
Correction is never approval.

Persisted approvals (D.11G): "Real workspace objects" mode also has an
"Approve {object_id}" expander for the selected object. It calls
approve_corrected_geometry() (D.1/D.2) verbatim, targeting the object's
*exact current* revision_hash and nothing else — approving a superseded
revision fails closed, the same as it always has. On success the result is
written to `editable_3d_approval_events` (append-only, a third table
alongside the two D.11F introduced) and `editable_3d_object_state` is
upserted the same way a correction upserts it. Every persisted event for
the workspace — corrections, then approvals — is replayed on every render
(replay_persisted_corrections() then replay_persisted_approvals()), so an
approval genuinely survives a page reload and a server restart exactly like
a correction does. A later correction on the same object clears
approved_by/approved_at and resets authority_status to REVIEW_REQUIRED
automatically (apply_correction()'s own unchanged invariant) — replay never
restores an approval whose revision_hash no longer matches the object's
current, corrected state. Once approved, the object's current dependent
quantity row is promoted through approve_takeoff_output_row() (D.1,
unchanged) and becomes publishable; the old/baseline row stays exactly as
stale and non-publishable as it already was.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any, Dict, List, Optional

import streamlit as st

from pb_geometry_takeoff_model import AuthorityStatus
from pb_editable_3d_correction_model import (
    CorrectionField,
    CorrectionSource,
    Editable3DCorrectionLedger,
    EditableGeometryObject,
    EditableObjectType,
    approve_corrected_geometry,
)
from pb_editable_3d_model import WallModel
from pb_editable_3d_quantity_recalculation import (
    RecalculationTarget,
    get_affected_targets,
    recalculate_quantities_for_correction,
)
from pb_editable_3d_model_bridge import wall_model_to_editable_geometry_object
from pb_editable_3d_correction_persistence import (
    ReplayWarning,
    approval_result_to_row,
    correction_event_to_row,
    object_state_row,
    replay_persisted_approvals,
    replay_persisted_corrections,
    row_to_correction_event,
    verify_object_state_consistency,
)
from pb_editable_3d_workspace_hydration import HydrationSkip, hydrate_masses_to_wall_models
from pb_editable_3d_workspace_viewer import build_workspace_3d_figure
from pb_editable_3d_commercial_sync import build_model_surface_row_candidate, check_sync_eligibility
from pb_takeoff_authority_v164 import (
    AUTHORITY_FINGERPRINT_FIELD,
    AUTHORITY_REVIEWED_AT_FIELD,
    AUTHORITY_REVIEWED_BY_FIELD,
    AUTHORITY_SOURCE_FIELD,
    AUTHORITY_STATUS_FIELD,
    approve_model_surface_row,
    is_jobhub_eligible_row,
    takeoff_row_publishability,
)
from pb_takeoff_output_authority import (
    TakeoffOutputRow,
    TakeoffSourceType,
    approve_takeoff_output_row,
    create_takeoff_output_row,
)

_SELECTED_REAL_OBJECT_KEY = "_editable_3d_inspector_selected_real"

_SESSION_LEDGER_KEY = "_editable_3d_inspector_ledger"
_SESSION_ROWS_KEY = "_editable_3d_inspector_rows"
_SESSION_BLOCK_REASON_KEY = "_editable_3d_inspector_block_reason"

# The ledger has no public "list all registered object ids" accessor (only
# events_for_object/corrected_object_ids, which only cover objects with at
# least one correction). These are exactly the ids this module registers in
# _build_demo_scenario, kept here rather than reaching into the ledger's
# private _objects field.
_DEMO_OBJECT_IDS: List[str] = ["WALL-DEMO-1", "WALL-DEMO-2", "WALL-DEMO-3"]


# ---------------------------------------------------------------------------
# Demo scenario — built entirely from real backend calls
# ---------------------------------------------------------------------------

def _build_demo_scenario() -> tuple[Editable3DCorrectionLedger, Dict[str, TakeoffOutputRow], str]:
    """Exercise the real D.1-D.10 pipeline once to produce inspectable state:
    one object corrected-but-unapproved, one object corrected-and-approved,
    and one untraceable object whose real approval attempt is captured and
    shown verbatim. Nothing here is fabricated data — every field shown in
    the panel comes from an actual EditableGeometryObject/TakeoffOutputRow
    produced by calling the real backend functions.
    """
    ledger = Editable3DCorrectionLedger()
    rows: Dict[str, TakeoffOutputRow] = {}

    # --- Object 1: traceable, corrected, NOT yet approved ------------------
    ledger.register_object(EditableGeometryObject(
        object_id="WALL-DEMO-1", object_type=EditableObjectType.WALL.value,
        source_file_id="FILE-DEMO-001", source_page=4, source_sheet="WD-04",
        source_region="B2:D6", geometry_ref="VEC-WALL-DEMO-1",
        scale_id="SCALE-P4-1_100", dimension_text_ids=["DIM-DEMO-1-LENGTH", "DIM-DEMO-1-HEIGHT"],
        confidence=0.92,
        coordinates_or_measurements={"length": 5.8, "height": 2.7, "openings": []},
        authority_status=AuthorityStatus.PROVISIONAL.value, revision_hash="GENESIS-1",
    ))
    old_row_1 = create_takeoff_output_row(
        quantity_id="QTY-DEMO-1-GROSS", description="Demo Wall 1 — Gross Area", value=15.66,
        unit="m²", trade="painting", source_type=TakeoffSourceType.PDF_SCALED,
        source_page=4, source_sheet="WD-04", geometry_ref="WALL-DEMO-1", scale_id="SCALE-P4-1_100",
        revision_hash="GENESIS-1",
    )
    old_row_1 = approve_takeoff_output_row(old_row_1, approved_by="Estimator A", current_revision_hash="GENESIS-1")
    rows[old_row_1.quantity_id] = old_row_1

    outcome1 = ledger.apply_correction(
        correction_id="CORR-DEMO-1", object_id="WALL-DEMO-1",
        field=CorrectionField.LENGTH.value, new_value=6.0,
        reason="Corrected against site remeasure", actor="Field Estimator Jones",
        source=CorrectionSource.EDITOR_3D.value,
    )
    obj1_after = ledger.get_object("WALL-DEMO-1")
    results1 = recalculate_quantities_for_correction(
        outcome1.event, obj1_after, existing_rows=[old_row_1], ledger=ledger,
    )
    for r in results1:
        if r.old_row is not None:
            rows[r.old_row.quantity_id] = r.old_row
        if r.new_row is not None:
            rows[r.new_row.quantity_id] = r.new_row

    # --- Object 2: traceable, corrected AND approved ------------------------
    ledger.register_object(EditableGeometryObject(
        object_id="WALL-DEMO-2", object_type=EditableObjectType.WALL.value,
        source_file_id="FILE-DEMO-001", source_page=5, source_sheet="WD-05",
        source_region="A1:C5", geometry_ref="VEC-WALL-DEMO-2",
        scale_id="SCALE-P5-1_100", dimension_text_ids=["DIM-DEMO-2-LENGTH"],
        confidence=0.95,
        coordinates_or_measurements={"length": 4.5, "height": 2.7, "openings": []},
        authority_status=AuthorityStatus.PROVISIONAL.value, revision_hash="GENESIS-2",
    ))
    old_row_2 = create_takeoff_output_row(
        quantity_id="QTY-DEMO-2-GROSS", description="Demo Wall 2 — Gross Area", value=12.15,
        unit="m²", trade="painting", source_type=TakeoffSourceType.PDF_SCALED,
        source_page=5, source_sheet="WD-05", geometry_ref="WALL-DEMO-2", scale_id="SCALE-P5-1_100",
        revision_hash="GENESIS-2",
    )
    old_row_2 = approve_takeoff_output_row(old_row_2, approved_by="Estimator A", current_revision_hash="GENESIS-2")
    rows[old_row_2.quantity_id] = old_row_2

    outcome2 = ledger.apply_correction(
        correction_id="CORR-DEMO-2", object_id="WALL-DEMO-2",
        field=CorrectionField.LENGTH.value, new_value=5.0,
        reason="Corrected against site remeasure", actor="Field Estimator Jones",
        source=CorrectionSource.EDITOR_3D.value,
    )
    obj2_after = ledger.get_object("WALL-DEMO-2")
    results2 = recalculate_quantities_for_correction(
        outcome2.event, obj2_after, existing_rows=[old_row_2], ledger=ledger,
    )
    for r in results2:
        if r.old_row is not None:
            rows[r.old_row.quantity_id] = r.old_row
        if r.new_row is not None:
            rows[r.new_row.quantity_id] = r.new_row

    approve_corrected_geometry(
        ledger, object_id="WALL-DEMO-2", approved_by="Lead Estimator Bryce",
        current_revision_hash=obj2_after.revision_hash,
    )
    gross2 = next(r for r in results2 if r.target == RecalculationTarget.WALL_GROSS_AREA.value)
    approved_new_row_2 = approve_takeoff_output_row(
        gross2.new_row, approved_by="Lead Estimator Bryce",
        current_revision_hash=obj2_after.revision_hash,
    )
    rows[approved_new_row_2.quantity_id] = approved_new_row_2

    # --- Object 3: untraceable — approval is attempted and its real failure
    #     message is captured verbatim, not fabricated. --------------------
    ledger.register_object(EditableGeometryObject(
        object_id="WALL-DEMO-3", object_type=EditableObjectType.WALL.value,
        source_file_id=None, source_page=None, source_sheet=None,
        geometry_ref="VEC-WALL-DEMO-3",
        coordinates_or_measurements={"length": 4.0, "height": 2.7, "openings": []},
        authority_status=AuthorityStatus.PROVISIONAL.value, revision_hash="GENESIS-3",
    ))
    block_reason = ""
    try:
        approve_corrected_geometry(
            ledger, object_id="WALL-DEMO-3", approved_by="Estimator A",
            current_revision_hash="GENESIS-3",
        )
    except ValueError as exc:
        block_reason = str(exc)

    return ledger, rows, block_reason


def _ensure_demo_scenario_loaded() -> None:
    if _SESSION_LEDGER_KEY not in st.session_state:
        ledger, rows, block_reason = _build_demo_scenario()
        st.session_state[_SESSION_LEDGER_KEY] = ledger
        st.session_state[_SESSION_ROWS_KEY] = rows
        st.session_state[_SESSION_BLOCK_REASON_KEY] = block_reason


# ---------------------------------------------------------------------------
# Real workspace objects (D.11B) — hydrated fresh from model_masses/model_openings
# on every render, never cached, never written back to the database.
# ---------------------------------------------------------------------------

def _load_real_workspace_objects(
    workspace: Dict[str, Any],
) -> tuple[Editable3DCorrectionLedger, List[WallModel], List[Dict[str, Any]], List[str], List[HydrationSkip]]:
    """Hydrate the current workspace's real `model_masses`/`model_openings` rows
    into WallModel -> EditableGeometryObject and register them into a fresh
    ledger; also fetch `mapped_zones` for the 3D viewer's optional floor/room
    footprints. A local import of `lquery` avoids a circular import at module
    load time (pb_planreader_3d_app imports this module; this function only
    needs pb_planreader_3d_app back once it is already fully loaded and
    running)."""
    from pb_planreader_3d_app import lquery

    workspace_id = int(workspace["id"])
    mass_rows = lquery("SELECT * FROM model_masses WHERE workspace_id=? ORDER BY id", (workspace_id,))
    opening_rows = lquery("SELECT * FROM model_openings WHERE workspace_id=? ORDER BY id", (workspace_id,))
    zone_rows = lquery("SELECT * FROM mapped_zones WHERE workspace_id=? ORDER BY id", (workspace_id,))
    result = hydrate_masses_to_wall_models(mass_rows, opening_rows)

    ledger = Editable3DCorrectionLedger()
    object_ids: List[str] = []
    for wall in result.walls:
        ledger.register_object(wall_model_to_editable_geometry_object(wall))
        object_ids.append(wall.wall_id)

    return ledger, result.walls, zone_rows, object_ids, result.skipped


# ---------------------------------------------------------------------------
# Persisted corrections (D.11F) — real, append-only history in
# editable_3d_correction_events/editable_3d_object_state. Replayed fresh on
# top of live-hydrated geometry on every render (never trusted as a cached
# snapshot); survives reload, navigation, and a server restart. The original
# model_masses/model_openings rows are only ever read, never written.
# ---------------------------------------------------------------------------

_BASELINE_TARGET_INFO = {
    RecalculationTarget.WALL_LENGTH.value: ("length_m", "m", "Length"),
    RecalculationTarget.WALL_GROSS_AREA.value: ("gross_area_m2", "m²", "Gross Area"),
    RecalculationTarget.WALL_NET_AREA.value: ("net_area_m2", "m²", "Net Area"),
}


def _build_baseline_rows(wall: WallModel, targets: List[str]) -> List[TakeoffOutputRow]:
    """Real, currently-hydrated quantity values for the wall, expressed as
    TakeoffOutputRow so recalculate_quantities_for_correction() has something
    real to stale/replace. Never claiming authority the wall doesn't
    actually have: MODEL_DERIVED, unapproved — exactly what such a row would
    be if the app tracked take-off quantities for real workspace geometry
    today (it doesn't yet — there's still no schema link from model_masses
    to takeoff_rows)."""
    rows: List[TakeoffOutputRow] = []
    for target in targets:
        info = _BASELINE_TARGET_INFO.get(target)
        if info is None:
            continue
        attr, unit, label = info
        rows.append(create_takeoff_output_row(
            quantity_id=f"{wall.wall_id}-{target}-BASELINE",
            description=f"Wall {wall.wall_id} — {label}",
            value=getattr(wall, attr), unit=unit, trade="general",
            source_type=TakeoffSourceType.MODEL_DERIVED,
            source_page=wall.source_page_no or None, source_sheet=wall.source_sheet_label or None,
            geometry_ref=wall.wall_id, revision_hash=wall.revision_hash,
        ))
    return rows


def _load_persisted_correction_state(
    workspace_id: int,
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Fetch this workspace's persisted correction history. A local import of
    `lquery` avoids a circular import at module load time (see
    _load_real_workspace_objects for the same pattern)."""
    from pb_planreader_3d_app import lquery

    event_rows = lquery(
        "SELECT * FROM editable_3d_correction_events WHERE workspace_id=? ORDER BY id",
        (workspace_id,),
    )
    state_rows = lquery(
        "SELECT * FROM editable_3d_object_state WHERE workspace_id=?",
        (workspace_id,),
    )
    return event_rows, state_rows


def _upsert_object_state(workspace_id: int, obj: EditableGeometryObject) -> None:
    """Upsert the object's current-state snapshot — a fast-lookup cache the
    ledger's own replay always double-checks (see
    verify_object_state_consistency), never a thing hydration trusts
    blindly. Shared by both correction and approval persistence, since both
    actions change this same row."""
    from pb_planreader_3d_app import lexecute

    state = object_state_row(workspace_id, obj)
    lexecute(
        """INSERT INTO editable_3d_object_state(
            workspace_id, object_id, authority_status, approved_by, approved_at,
            revision_hash, correction_ids_json, updated_at
        ) VALUES(?,?,?,?,?,?,?,?)
        ON CONFLICT(workspace_id, object_id) DO UPDATE SET
            authority_status=excluded.authority_status,
            approved_by=excluded.approved_by,
            approved_at=excluded.approved_at,
            revision_hash=excluded.revision_hash,
            correction_ids_json=excluded.correction_ids_json,
            updated_at=excluded.updated_at""",
        (
            state["workspace_id"], state["object_id"], state["authority_status"],
            state["approved_by"], state["approved_at"], state["revision_hash"],
            state["correction_ids_json"], state["updated_at"],
        ),
    )


def _save_correction(workspace_id: int, event, obj: EditableGeometryObject) -> None:
    """Append the new correction event and upsert the object's current-state
    snapshot. Two writes, both additive: the event log is genuinely
    append-only (no UPDATE/DELETE), and the object-state row is a fast-lookup
    cache (see _upsert_object_state). Neither statement touches
    model_masses/model_openings."""
    from pb_planreader_3d_app import lexecute

    row = correction_event_to_row(workspace_id, event)
    lexecute(
        """INSERT INTO editable_3d_correction_events(
            workspace_id, correction_id, object_id, object_type, field,
            old_value_json, new_value_json, reason, actor, source,
            previous_revision_hash, new_revision_hash, created_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            row["workspace_id"], row["correction_id"], row["object_id"], row["object_type"],
            row["field"], row["old_value_json"], row["new_value_json"], row["reason"],
            row["actor"], row["source"], row["previous_revision_hash"], row["new_revision_hash"],
            row["created_at"],
        ),
    )
    _upsert_object_state(workspace_id, obj)


def _load_persisted_approval_state(workspace_id: int) -> List[Dict[str, Any]]:
    """Fetch this workspace's persisted approval history, in append-only
    (id) order — see _load_persisted_correction_state for the same
    pattern."""
    from pb_planreader_3d_app import lquery

    return lquery(
        "SELECT * FROM editable_3d_approval_events WHERE workspace_id=? ORDER BY id",
        (workspace_id,),
    )


def _save_approval(workspace_id: int, object_type: str, result, obj: EditableGeometryObject) -> None:
    """Append the new approval event and upsert the object's current-state
    snapshot. The approval event log is append-only, exactly like the
    correction event log — an approval is never edited or deleted, only
    ever superseded by a later correction or a later approval event."""
    from pb_planreader_3d_app import lexecute

    row = approval_result_to_row(workspace_id, object_type, result)
    lexecute(
        """INSERT INTO editable_3d_approval_events(
            workspace_id, object_id, object_type, revision_hash,
            approved_by, approved_at, created_at
        ) VALUES(?,?,?,?,?,?,?)""",
        (
            row["workspace_id"], row["object_id"], row["object_type"], row["revision_hash"],
            row["approved_by"], row["approved_at"], row["created_at"],
        ),
    )
    _upsert_object_state(workspace_id, obj)


def _build_dependent_quantity_rows(
    ledger: Editable3DCorrectionLedger,
    original_walls_by_id: Dict[str, WallModel],
    event_rows: List[Dict[str, Any]],
) -> Dict[str, TakeoffOutputRow]:
    """For every object with at least one persisted correction, build the
    baseline (real, original, pre-any-correction) quantity rows and
    recalculate them against the object's final replayed state — the same
    stale-old/current-new pair D.11E already proved, now driven by the real
    persisted correction history instead of session state. Scoped to the
    single-wall-at-a-time acceptance criteria this series has kept to: the
    most recent persisted event's field decides which targets get
    recalculated, not the full cross-product of every field ever corrected.

    Approval (D.11G): if the object is currently approved — obj_after.approved_by
    is set — that approval is, by construction, always for obj_after's exact
    current revision_hash: apply_correction() clears approved_by/approved_at
    on every new correction (D.1's own invariant, unchanged), so a non-None
    approved_by here can never be stale. The newly-recalculated *current* row
    is promoted through approve_takeoff_output_row() (D.1, unchanged) so it
    becomes commercially eligible; the old/baseline row is never touched and
    stays exactly as stale/non-publishable as it already was."""
    rows: Dict[str, TakeoffOutputRow] = {}
    events_by_object: Dict[str, List[Dict[str, Any]]] = {}
    for row in event_rows:
        events_by_object.setdefault(row["object_id"], []).append(row)

    for object_id, db_rows in events_by_object.items():
        original_wall = original_walls_by_id.get(object_id)
        obj_after = ledger.get_object(object_id)
        if original_wall is None or obj_after is None or not db_rows:
            continue

        fields_corrected = {row["field"] for row in db_rows}
        targets: List[str] = []
        for field in fields_corrected:
            for t in get_affected_targets(EditableObjectType.WALL.value, field):
                if t not in targets:
                    targets.append(t)

        baseline_rows = _build_baseline_rows(original_wall, targets)
        for r in baseline_rows:
            rows[r.quantity_id] = r
        # Pre-link the baseline so it's still visible (now stale) after the
        # correction — recalculate_quantities_for_correction() only
        # auto-links the *new* row it produces, never the old one it replaces.
        ledger.link_dependent_quantities(object_id, [r.quantity_id for r in baseline_rows])

        latest_event = row_to_correction_event(db_rows[-1])
        results = recalculate_quantities_for_correction(
            latest_event, obj_after, existing_rows=baseline_rows, ledger=ledger,
        )
        for r in results:
            if r.old_row is not None:
                rows[r.old_row.quantity_id] = r.old_row
            if r.new_row is not None:
                new_row = r.new_row
                if obj_after.approved_by:
                    new_row = approve_takeoff_output_row(
                        new_row, approved_by=obj_after.approved_by,
                        approved_at=obj_after.approved_at,
                        current_revision_hash=obj_after.revision_hash,
                    )
                rows[new_row.quantity_id] = new_row

    return rows


def _render_correction_form(
    workspace_id: int, ledger: Editable3DCorrectionLedger, wall_id: str, wall: Optional[WallModel],
) -> None:
    """The one mutation control in this panel, deliberately narrow: one
    wall, one field (length or height) per submission, reusing
    Editable3DCorrectionLedger.apply_correction() verbatim — no new
    authority logic. A correction always lands REVIEW_REQUIRED (the
    ledger's own invariant, unchanged); there is no approval control here,
    on purpose — correction is never approval. Persisted for real (D.11F):
    written to this workspace's database, appended to a real audit trail
    (correction_id, actor, reason, both revision hashes, timestamp), never
    touching the original model_masses/model_openings rows."""
    existing_count = len(ledger.events_for_object(wall_id))
    label = f"\U0001F527 Correct {wall_id}" + (f" — {existing_count} persisted" if existing_count else "")
    with st.expander(label):
        st.info(
            "**Persisted.** This correction is written to this workspace's "
            "database and stays there — it survives a page reload and a "
            "server restart, unlike D.11E's earlier session-only demo. The "
            "original `model_masses`/`model_openings` rows are never "
            "modified, only read; every correction is an additional, "
            "append-only entry in this object's real correction history."
        )
        if wall is None:
            st.caption("Select a wall above first.")
            return

        field_choice = st.radio(
            "Field to correct", ["Length (m)", "Height (m)"],
            horizontal=True, key=f"_correction_field_{wall_id}",
        )
        field = CorrectionField.LENGTH.value if field_choice.startswith("Length") else CorrectionField.HEIGHT.value
        current_value = wall.length_m if field == CorrectionField.LENGTH.value else wall.height_m
        st.caption(f"Current {field}: {current_value:.2f} m")

        new_value = st.number_input(
            f"New {field_choice}", min_value=0.01, value=max(current_value, 0.01),
            step=0.05, key=f"_correction_value_{wall_id}",
        )
        reason = st.text_input(
            "Reason for this correction", key=f"_correction_reason_{wall_id}",
            placeholder="e.g. corrected against site remeasure",
        )
        actor = st.text_input("Your name", value="Estimator", key=f"_correction_actor_{wall_id}")

        if st.button("Apply correction", key=f"_correction_apply_{wall_id}"):
            if not reason.strip():
                st.error("A reason is required.")
            else:
                outcome = ledger.apply_correction(
                    correction_id=f"CORR-{wall_id}-{uuid.uuid4().hex[:10]}", object_id=wall_id,
                    field=field, new_value=float(new_value),
                    reason=reason.strip(), actor=actor.strip() or "Estimator",
                    source=CorrectionSource.EDITOR_3D.value,
                )
                if not outcome.ok:
                    st.error(f"Correction failed closed: {'; '.join(outcome.blocking_reasons)}")
                else:
                    obj_after = ledger.get_object(wall_id)
                    _save_correction(workspace_id, outcome.event, obj_after)
                    st.success(f"Correction saved to the database ({outcome.event.correction_id}).")
                    st.rerun()


def _render_approval_form(
    workspace_id: int, ledger: Editable3DCorrectionLedger, object_id: str, obj: EditableGeometryObject,
) -> None:
    """The one approval control in this panel (D.11G): explicit, single-object,
    exact-revision approval, reusing approve_corrected_geometry() (D.1/D.2)
    verbatim — no new authority logic. Approval always targets obj's exact
    current revision_hash as of the moment the button is clicked; there is
    no bulk approval, and there is no way to approve a past revision (the
    backend itself rejects a mismatched hash). A subsequent correction
    immediately invalidates this approval — apply_correction() already
    clears approved_by/approved_at and resets authority_status to
    REVIEW_REQUIRED on every new correction (D.1's own invariant, unchanged
    here), so nothing extra is needed to make re-approval mandatory after a
    later correction."""
    label = f"✅ Approve {object_id}"
    if obj.approved_by:
        label += f" — approved by {obj.approved_by}"
    with st.expander(label):
        st.info(
            f"Approves this object at its exact **current revision** only "
            f"(`{obj.revision_hash}`). If it is corrected again afterwards, "
            f"this approval no longer applies — the object automatically "
            f"returns to REVIEW_REQUIRED and must be approved again."
        )
        st.caption(f"Revision being approved: `{obj.revision_hash}`")
        actor = st.text_input(
            "Your name (required)", key=f"_approval_actor_{object_id}",
            placeholder="e.g. Lead Estimator",
        )
        if st.button("Approve current revision", key=f"_approval_apply_{object_id}"):
            if not actor.strip():
                st.error("An actor name is required to approve.")
            else:
                try:
                    result = approve_corrected_geometry(
                        ledger, object_id=object_id, approved_by=actor.strip(),
                        current_revision_hash=obj.revision_hash,
                    )
                except ValueError as exc:
                    st.error(f"Approval failed closed: {exc}")
                else:
                    obj_after = ledger.get_object(object_id)
                    _save_approval(workspace_id, obj.object_type, result, obj_after)
                    st.success(
                        f"Approved by {result.approved_by} at {result.approved_at} "
                        f"(revision `{result.revision_hash}`)."
                    )
                    st.rerun()


# ---------------------------------------------------------------------------
# Commercial sync (D.11H) — one-way bridge into the real takeoff_rows table,
# reusing pb_takeoff_authority_v164's existing model-surface commercial-
# authority mechanism verbatim. See pb_editable_3d_commercial_sync.py for the
# pure eligibility/candidate-building logic; everything here is Streamlit UI
# and the DB glue (INSERT into takeoff_rows, INSERT into the append-only
# editable_3d_commercial_sync_events audit table). Never UPDATEs or DELETEs
# an existing takeoff_rows row.
# ---------------------------------------------------------------------------

def _current_quantity_rows_for_object(
    obj: EditableGeometryObject, rows: Dict[str, TakeoffOutputRow],
) -> List[TakeoffOutputRow]:
    """The object's current (non-stale) dependent quantity rows — the only
    ones that can ever be sync-eligible, since a stale row's revision_hash
    can never match obj.revision_hash (see check_sync_eligibility)."""
    result: List[TakeoffOutputRow] = []
    for qid in obj.dependent_quantity_ids:
        row = rows.get(qid)
        if row is not None and row.revision_hash == obj.revision_hash:
            result.append(row)
    return result


def _load_commercial_sync_state(workspace_id: int, object_id: str) -> List[Dict[str, Any]]:
    """Fetch this object's full, append-only commercial-sync audit history,
    in recorded order — see _load_persisted_correction_state for the same
    local-import pattern."""
    from pb_planreader_3d_app import lquery

    return lquery(
        "SELECT * FROM editable_3d_commercial_sync_events WHERE workspace_id=? AND object_id=? ORDER BY id",
        (workspace_id, object_id),
    )


def _perform_commercial_sync(
    workspace_id: int, obj: EditableGeometryObject, row: TakeoffOutputRow, synced_by: str, synced_at: str,
) -> tuple[int, Dict[str, Any]]:
    """Create exactly one new takeoff_rows row for this object's current,
    approved quantity, granted real commercial authority via
    approve_model_surface_row() (pb_takeoff_authority_v164, unchanged) — the
    same mechanism the existing "3D surface commercial authority" review on
    the 3D Building Model page already uses. Records the append-only sync
    audit event in the same call so the two writes always land together.
    Never touches any other takeoff_rows row. Returns (new row id, the
    approved row dict) so a caller can prove eligibility against the real,
    just-approved row instead of reconstructing one and guessing its
    fingerprint."""
    from pb_planreader_3d_app import lexecute

    candidate = build_model_surface_row_candidate(workspace_id, obj, row)
    approved = approve_model_surface_row(
        candidate,
        source=(
            f"Editable 3D approval — revision {obj.revision_hash}, "
            f"approved by {obj.approved_by} at {obj.approved_at}"
        ),
        reviewed_by=synced_by,
        reviewed_at=synced_at,
    )
    takeoff_row_id = lexecute(
        """INSERT INTO takeoff_rows(
            workspace_id,section,element,location,substrate,finish_system,quantity,unit,
            quantity_status,source_page,source_reference,inclusion_status,coats,
            coverage_m2_per_litre,productivity_m2_per_hour,rate_per_unit,confidence,notes,
            row_role,commercial_authority_status,commercial_authority_source,
            commercial_authority_reviewed_by,commercial_authority_reviewed_at,
            commercial_authority_fingerprint,ai_baseline_quantity,
            pre_map_quantity,pre_map_quantity_status,origin,created_at,updated_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            approved["workspace_id"], approved["section"], approved["element"], approved["location"],
            approved["substrate"], approved["finish_system"], approved["quantity"], approved["unit"],
            approved["quantity_status"], approved["source_page"], approved["source_reference"],
            approved["inclusion_status"], approved["coats"], approved["coverage_m2_per_litre"],
            approved["productivity_m2_per_hour"], approved["rate_per_unit"], approved["confidence"],
            approved["notes"], approved["row_role"], approved[AUTHORITY_STATUS_FIELD],
            approved[AUTHORITY_SOURCE_FIELD], approved[AUTHORITY_REVIEWED_BY_FIELD],
            approved[AUTHORITY_REVIEWED_AT_FIELD], approved[AUTHORITY_FINGERPRINT_FIELD],
            approved["ai_baseline_quantity"], approved["pre_map_quantity"],
            approved["pre_map_quantity_status"], approved["origin"], synced_at, synced_at,
        ),
    )
    lexecute(
        """INSERT INTO editable_3d_commercial_sync_events(
            workspace_id, object_id, object_type, quantity_id, revision_hash, takeoff_row_id,
            approval_approved_by, approval_approved_at, synced_by, synced_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (
            workspace_id, obj.object_id, obj.object_type, row.quantity_id, obj.revision_hash,
            takeoff_row_id, obj.approved_by, obj.approved_at, synced_by, synced_at,
        ),
    )
    return takeoff_row_id, approved


def _render_commercial_sync_form(
    workspace_id: int, obj: EditableGeometryObject, rows: Dict[str, TakeoffOutputRow],
) -> None:
    """The one commercial-sync control in this panel (D.11H): explicit,
    single-quantity, exact-current-revision-only copy of an already D.11G-
    approved dependent quantity into the real takeoff_rows table. Every
    existing commercial-publish gate (pb_takeoff_authority_v164) is what
    actually decides whether the resulting row is eligible — this panel
    only decides whether the *sync action itself* is allowed to run."""
    current_rows = _current_quantity_rows_for_object(obj, rows)
    if not current_rows:
        return

    label = f"\U0001F4E4 Sync {obj.object_id} to commercial take-off"
    with st.expander(label):
        st.info(
            "Copies one approved, currently-eligible quantity into this "
            "workspace's real commercial take-off (`takeoff_rows`) as a "
            "**new** row, once — reusing the existing 3D model-surface "
            "commercial-authority mechanism (the same one the \"3D Building "
            "Model\" page's surface review already uses) verbatim. This "
            "never edits or deletes an existing take-off row, and syncing "
            "the same object/revision/quantity twice never creates a "
            "duplicate."
        )

        options = {f"{r.quantity_id} — {r.value:g} {r.unit}": r for r in current_rows}
        selected_label = st.selectbox(
            "Quantity to sync", list(options), key=f"_sync_target_{obj.object_id}",
        )
        selected_row = options[selected_label]

        sync_history = _load_commercial_sync_state(workspace_id, obj.object_id)
        existing = next(
            (
                s for s in sync_history
                if s["quantity_id"] == selected_row.quantity_id and s["revision_hash"] == obj.revision_hash
            ),
            None,
        )
        # _build_new_row() suffixes every recalculated quantity_id with its
        # own -REV-{correction_id}, so a later correction always produces a
        # brand-new quantity_id — comparing full quantity_id here would
        # never find an older, superseded sync. Compare on the stable
        # target root (the same suffix strip _build_new_row's own naming
        # convention uses) instead, so "the same quantity, an earlier
        # revision" is actually detected.
        selected_target_root = selected_row.quantity_id.rsplit("-REV-", 1)[0]
        superseded = [
            s for s in sync_history
            if s["quantity_id"].rsplit("-REV-", 1)[0] == selected_target_root
            and s["revision_hash"] != obj.revision_hash
        ]
        for s in superseded:
            st.warning(
                f"An earlier revision (`{s['revision_hash']}`) of this exact "
                f"quantity was already synced as takeoff_row #{s['takeoff_row_id']} "
                f"on {s['synced_at']} — that record was **not modified**. It is "
                f"now superseded by this newer approved revision; sync again "
                f"below to publish the current one."
            )

        if existing is not None:
            st.success(
                f"Already synced at this exact revision — takeoff_row "
                f"#{existing['takeoff_row_id']} (by {existing['synced_by']} "
                f"at {existing['synced_at']}). Pressing sync again will not "
                f"create a duplicate."
            )
            return

        blocking = check_sync_eligibility(obj, selected_row)
        if blocking:
            st.error("Cannot sync: " + "; ".join(blocking))
            return

        session_reviewer = dict(st.session_state.get("planreader_user") or {})
        reviewer_username = str(session_reviewer.get("username") or "").strip()
        reviewer_role = str(session_reviewer.get("role") or "").strip()
        reviewer_authorised = reviewer_role.lower() in {
            "admin", "developer", "estimator", "senior estimator",
        }
        reviewer_name = (
            f"{reviewer_username} ({reviewer_role})"
            if reviewer_username and reviewer_role else reviewer_username
        )
        st.text_input(
            "Syncing estimator", value=reviewer_name, disabled=True,
            help="Reviewer identity is taken from the authenticated PlanReader session — same as the 3D Building Model page's commercial-authority review.",
            key=f"_sync_reviewer_{obj.object_id}_{selected_row.quantity_id}",
        )
        if not reviewer_authorised:
            st.error(
                "Commercial sync requires an authenticated estimator, "
                "senior estimator, admin, or developer role."
            )

        confirmed = st.checkbox(
            f"I confirm approved revision `{obj.revision_hash}` is ready to "
            f"enter the commercial take-off",
            key=f"_sync_confirm_{obj.object_id}_{selected_row.quantity_id}",
        )
        if st.button(
            "Sync to commercial take-off", type="primary",
            disabled=not (confirmed and reviewer_authorised),
            key=f"_sync_apply_{obj.object_id}_{selected_row.quantity_id}",
        ):
            from pb_planreader_3d_app import now_stamp

            synced_at = now_stamp()
            takeoff_row_id, approved_row = _perform_commercial_sync(
                workspace_id, obj, selected_row, synced_by=reviewer_name, synced_at=synced_at,
            )
            # Prove the freshly-approved row is genuinely recognized by the
            # real commercial pipeline — never asserted, always checked
            # against the actual pb_takeoff_authority_v164 functions.
            publishable, publishable_reason = takeoff_row_publishability(approved_row)
            eligible, eligible_reason = is_jobhub_eligible_row(approved_row)
            st.success(
                f"Synced — created takeoff_row #{takeoff_row_id}. "
                f"Commercial pipeline recognition: publishable="
                f"{publishable} ({publishable_reason}), JobHub-eligible="
                f"{eligible} ({eligible_reason})."
            )
            st.rerun()


# ---------------------------------------------------------------------------
# Display helpers
# ---------------------------------------------------------------------------

def _authority_badge(status: str) -> str:
    if status == AuthorityStatus.FIRM.value:
        return "\U0001F7E2 FIRM"
    if status == AuthorityStatus.USER_APPROVED.value:
        return "\U0001F7E2 USER_APPROVED"
    if status == AuthorityStatus.PROVISIONAL.value:
        return "\U0001F7E1 PROVISIONAL"
    if status == AuthorityStatus.REVIEW_REQUIRED.value:
        return "\U0001F7E1 REVIEW_REQUIRED"
    if status == AuthorityStatus.BLOCKED.value:
        return "\U0001F534 BLOCKED"
    return f"⚪ {status}"


def _publishable_badge(is_publishable: bool) -> str:
    return "✅ PUBLISHABLE" if is_publishable else "⛔ NOT PUBLISHABLE (provisional/blocked)"


def _render_trust_legend() -> None:
    with st.expander("Legend — what the colors and statuses mean"):
        st.markdown(
            "**Authority status** (wall panels, markers, badges)\n"
            "- 🟢 FIRM / USER_APPROVED — explicitly approved at this exact "
            "revision (only `approve_corrected_geometry()` grants this, via "
            "the \"Approve {object_id}\" control)\n"
            "- 🟡 PROVISIONAL / REVIEW_REQUIRED — not yet approved; a "
            "correction always resets an object to REVIEW_REQUIRED, never "
            "straight to approved\n"
            "- 🔴 BLOCKED — height (or other authority) isn't known or "
            "trusted; drawn as a footprint outline only in the 3D view, "
            "never extruded to a guessed height\n\n"
            "**Quantity status** (dependent take-off rows — always present "
            "in demo mode; in real workspace objects, only once you've "
            "corrected that wall, since there's still no schema link from "
            "un-corrected building masses to real take-off rows)\n"
            "- 🟢 CURRENT — reflects the object's latest geometry\n"
            "- 🔴 STALE — a correction landed on the object since this "
            "quantity was computed\n"
            "- ✅ PUBLISHABLE / ⛔ NOT PUBLISHABLE — whether the row can "
            "enter commercial pricing right now\n\n"
            "**Room/floor footprints** (3D view, real workspace objects)\n"
            "- 🟢 filled green — an evidence-backed exact rectangle "
            "(Measured)\n"
            "- 🟡 filled amber — a real recorded shape, not yet proven "
            "exact (Provisional or a flagged approximation) — the real "
            "vertices are shown, never straightened into a rectangle they "
            "aren't\n"
            "- ⚪ dotted outline only — the zone has a real internal void; "
            "filling it solid would fabricate over a hole that genuinely "
            "exists\n"
        )


def _render_quick_summary(obj: EditableGeometryObject) -> None:
    """A one-line, at-a-glance summary shown right next to the selection
    control — the full breakdown (source trace, geometry, correction
    history, linked quantities) stays in the detailed sections below."""
    height = obj.coordinates_or_measurements.get("height")
    height_str = f"{height:.2f} m" if isinstance(height, (int, float)) else "—"
    if obj.source_page is not None:
        source = f"{obj.source_sheet or '—'} / p{obj.source_page}"
    else:
        source = obj.source_sheet or "—"
    st.info(
        f"**Selected: {obj.object_id}** ({obj.object_type}) — "
        f"{_authority_badge(obj.authority_status)} · height {height_str} · "
        f"source {source}"
    )


def _render_object_summary(obj: EditableGeometryObject) -> None:
    st.subheader(f"{obj.object_id}  ({obj.object_type})")

    col1, col2, col3 = st.columns(3)
    with col1:
        st.caption("Source file")
        st.write(obj.source_file_id or "—")
        st.caption("Source page")
        st.write(obj.source_page if obj.source_page is not None else "—")
        st.caption("Source sheet")
        st.write(obj.source_sheet or "—")
    with col2:
        st.caption("Geometry ref (current)")
        st.write(obj.geometry_ref or "—")
        st.caption("Geometry ref (original)")
        st.write(obj.original_geometry_ref or "—")
        st.caption("Scale ID")
        st.write(obj.scale_id or "—")
    with col3:
        st.caption("Dimension text ID(s)")
        st.write(", ".join(obj.dimension_text_ids) if obj.dimension_text_ids else "—")
        st.caption("Confidence")
        st.write(f"{obj.confidence:.2f}")

    is_traceable = bool(obj.source_page is not None and obj.source_sheet)
    if is_traceable:
        st.success("TRACEABLE — source page and sheet are recorded.")
    else:
        st.error("UNTRACEABLE — missing source page/sheet. This object cannot be approved.")

    st.markdown("**Current geometry values**")
    st.json({k: v for k, v in obj.coordinates_or_measurements.items() if k != "openings"})

    st.markdown("**Revision & authority**")
    rcol1, rcol2, rcol3 = st.columns(3)
    with rcol1:
        st.caption("Current revision hash")
        st.code(obj.revision_hash or "—")
    with rcol2:
        st.caption("Authority status")
        st.write(_authority_badge(obj.authority_status))
    with rcol3:
        is_approved = bool(obj.approved_by)
        st.caption("Approval status")
        if is_approved:
            st.success(f"APPROVED by {obj.approved_by}\n\n{obj.approved_at}")
        else:
            corrected = bool(obj.correction_ids)
            if corrected:
                st.warning("CORRECTED ≠ APPROVED — this object has been corrected but has no approver.")
            else:
                st.info("Not yet corrected or approved.")

    st.markdown("**Correction history** (append-only, from the real ledger)")
    if obj.correction_ids:
        st.write(f"correction_ids: {obj.correction_ids}")
    else:
        st.caption("No corrections recorded.")


def _render_correction_events(ledger: Editable3DCorrectionLedger, object_id: str) -> None:
    events = ledger.events_for_object(object_id)
    if not events:
        st.caption("No correction events for this object.")
        return
    for e in events:
        with st.expander(f"{e.correction_id} — {e.field}: {e.old_value} → {e.new_value}"):
            st.write(f"**Reason:** {e.reason}")
            st.write(f"**Actor:** {e.actor}")
            st.write(f"**Source:** {e.source}")
            st.write(f"**Created at:** {e.created_at}")
            st.write(f"**Previous revision hash:** `{e.previous_revision_hash}`")
            st.write(f"**New revision hash:** `{e.new_revision_hash}`")


def _render_linked_quantities(obj: EditableGeometryObject, rows: Dict[str, TakeoffOutputRow]) -> None:
    st.markdown("**Dependent quantities**")
    if not obj.dependent_quantity_ids:
        st.caption("No linked quantities.")
        return
    for qid in obj.dependent_quantity_ids:
        row = rows.get(qid)
        if row is None:
            st.warning(f"{qid} — not found among known rows (would not resolve)")
            continue
        with st.expander(f"{qid} — {row.value} {row.unit} — {_publishable_badge(row.is_publishable)}"):
            c1, c2 = st.columns(2)
            with c1:
                st.caption("Authority status")
                st.write(_authority_badge(row.authority_status))
                st.caption("Revision hash")
                st.code(row.revision_hash or "—")
                st.caption("Correction ID")
                st.write(row.correction_id or "—")
            with c2:
                st.caption("Approved by / at")
                st.write(f"{row.approved_by or '—'} / {row.approved_at or '—'}")
                stale = "stale_after_geometry_correction" in row.blocking_reasons
                st.caption("Current vs stale")
                st.write("\U0001F534 STALE" if stale else "\U0001F7E2 CURRENT")

            st.caption("Blocking reasons")
            st.write(row.blocking_reasons if row.blocking_reasons else "None")
            st.caption("Warnings")
            st.write(row.warnings if row.warnings else "None")


# ---------------------------------------------------------------------------
# Panel entry point
# ---------------------------------------------------------------------------

def _render_vr_review_scene_export(
    workspace: Dict[str, Any],
    ledger: Editable3DCorrectionLedger,
    object_ids: List[str],
    correction_count: int,
) -> None:
    """Explicit user download into the separate VR viewer; no source authority.

    A PDF uploaded into the same workspace as a mass does NOT establish a
    native source path/host/canonical ID for that mass. The scene compiler
    therefore marks every rendered object REVIEW and forbids edits/quantities.
    """
    from pb_planreader_3d_app import lquery
    from pb_vr_editor_workspace_review_export import export_workspace_review_scene

    workspace_id = int(workspace["id"])
    docs = lquery(
        "SELECT id, workspace_id, file_name, mime_type, sha256, path FROM documents "
        "WHERE workspace_id=? ORDER BY id",
        (workspace_id,),
    )
    candidates = [
        d for d in docs
        if (str(d.get("mime_type") or "").lower().strip() == "application/pdf"
            or str(d.get("file_name") or "").lower().endswith(".pdf"))
        and isinstance(d.get("sha256"), str)
        and len(d["sha256"]) == 64
    ]
    with st.expander("Download a 3D / VR review scene (unverified source)"):
        st.caption(
            "Uses the selected PDF's recorded document hash for *document identity "
            "only*. Existing model masses lack authenticated native PDF wall paths; "
            "all exported walls remain REVIEW, with no editable or billable authority. "
            "Import the JSON in PlanReader's separate VR viewer."
        )
        if not candidates:
            st.info("No source-hashed PDF is recorded for this workspace.")
            return
        indexed = {int(d["id"]): d for d in candidates}
        chosen_id = st.selectbox(
            "Document to identify this review",
            sorted(indexed),
            format_func=lambda doc_id: (
                f"{indexed[doc_id].get('file_name') or 'PDF'} (document {doc_id})"
            ),
            key=f"_vr_review_document_{workspace_id}",
        )
        objects = [ledger.get_object(oid) for oid in object_ids]
        if any(obj is None for obj in objects):
            st.warning("Some workspace objects disappeared during hydration; export blocked.")
            return
        try:
            original_pdf_bytes = None
            try:
                from pathlib import Path
                source_path = Path(indexed[chosen_id]["path"])
                if source_path.is_file() and source_path.stat().st_size <= 100 * 1024 * 1024:
                    with source_path.open("rb") as source_file:
                        original_pdf_bytes = source_file.read(100 * 1024 * 1024 + 1)
                    if len(original_pdf_bytes) > 100 * 1024 * 1024:
                        original_pdf_bytes = None
            except (OSError, KeyError, TypeError, ValueError):
                pass
            manifest = export_workspace_review_scene(
                original_pdf_bytes=original_pdf_bytes,
                workspace=workspace,
                document=indexed[chosen_id],
                objects=objects,
                correction_count=correction_count,
            )
            data = json.dumps(manifest, sort_keys=True, allow_nan=False).encode("utf-8")
            if len(data) > 10 * 1024 * 1024:
                st.warning("Review scene exceeds the 10 MB browser export limit.")
                return
        except (TypeError, ValueError) as exc:
            st.warning(f"Cannot export unverified scene: {exc}")
            return
        st.download_button(
            "Download read-only VR review JSON",
            data=data,
            file_name=f"planreader_workspace_{workspace_id}_review_scene.json",
            mime="application/json",
            key=f"_vr_review_export_{workspace_id}",
        )


def _source_pdf_design_copy(
    review_scene: dict, extracted: Any, building: Any, nominal_height: Optional[float],
) -> dict:
    from pb_vr_source_plan_scene_builder import (
        build_building_editable_vr_design_copy, build_editable_vr_design_copy,
    )

    heights = dict(
        user_confirmed_nominal_wall_height_m=nominal_height,
        user_confirmed_nominal_ceiling_height_m=nominal_height,
    )
    if building is not None:
        return build_building_editable_vr_design_copy(review_scene, building, **heights)
    return build_editable_vr_design_copy(review_scene, extracted, **heights)


def _prepare_source_pdf_vr_export_bundle(
    source_path: Any,
    *,
    workspace_id: int,
    document_id: int,
    project_id: str,
    page_index: Optional[int] = None,
    scale_ratio: Optional[float] = None,
    confirmed_nominal_height_m: Optional[float] = None,
    all_storeys: bool = False,
    expected_source_sha256: Optional[str] = None,
    overlay_dpi: int = 120,
    git_head: str = "",
) -> Dict[str, Any]:
    """Pure, Streamlit-free backend helper for actual uploaded PDF -> VR export.

    Strictly separates the immutable read-only ``SceneManifest`` from the
    optional user-confirmed local editable VR design copy (never fabricates
    wall/ceiling heights or grants commercial takeoff authority).
    """
    import tempfile
    from pathlib import Path

    from pb_vr_source_plan_scene_builder import (
        export_building_review_scene, export_source_plan_review_scene,
        extract_building_source_plan, extract_source_plan_geometry, render_source_plan_overlay_png,
    )

    path = Path(source_path)
    if not path.is_file():
        raise FileNotFoundError(f"source_pdf_missing:{path}")
    if all_storeys and page_index is not None:
        raise ValueError("Choose either a single sheet or all storeys.")
    pdf_bytes = path.read_bytes()
    if expected_source_sha256 is not None and hashlib.sha256(pdf_bytes).hexdigest() != expected_source_sha256.lower():
        raise ValueError("The PDF on disk differs from the uploaded document revision.")
    scope = {
        "workspace_id": int(workspace_id),
        "document_id": int(document_id),
        "project_id": str(project_id),
        "original_pdf_bytes": pdf_bytes,
    }
    # Extraction and overlay rendering both reopen the path. Pin both to the same upload bytes.
    with tempfile.TemporaryDirectory() as directory:
        snapshot = Path(directory) / path.name
        snapshot.write_bytes(pdf_bytes)
        building = None
        if all_storeys:
            building = extract_building_source_plan(snapshot, scale_ratio=scale_ratio)
            storeys = building.storeys
            review_scene = export_building_review_scene(building, **scope)
        else:
            extracted = extract_source_plan_geometry(snapshot, page_index=page_index, scale_ratio=scale_ratio)
            storeys = (extracted,)
            review_scene = export_source_plan_review_scene(extracted, **scope)
        source_height_ok = all(
            level.vertical_evidence.wall_height_m is not None
            and level.vertical_evidence.wall_height_authority != "unknown_height"
            for level in storeys
        )
        design_copy = None
        hosted_by_level = {}
        if source_height_ok or confirmed_nominal_height_m is not None:
            design_copy = _source_pdf_design_copy(review_scene, storeys[0], building, confirmed_nominal_height_m)
            for wall in design_copy["geometry"]["walls"]:
                hosted_by_level.setdefault(wall["levelId"], set()).update(
                    op["openingId"] for op in wall.get("openings", [])
                )
        previews = {}
        overlay_dir = Path(directory) / "previews"
        overlay_dir.mkdir()
        for level in storeys:
            output = overlay_dir / f"sheet-{level.page_index + 1}.png"
            render_source_plan_overlay_png(
                snapshot, level, output, dpi=overlay_dpi, git_head=git_head,
                hosted_opening_ids=hosted_by_level.get(level.level_id, set()) if design_copy is not None else None,
            )
            previews[level.level_id] = {
                "inventory": level.inventory_summary(), "overlay_bytes": output.read_bytes(),
            }
    first = storeys[0]
    return {
        "extracted": first, "building": building, "previews": previews,
        "review_scene": review_scene, "design_copy": design_copy,
        "source_height_authenticated": source_height_ok, **previews[first.level_id],
    }


def _render_source_pdf_vr_house_export(workspace: Dict[str, Any]) -> None:
    """Actual uploaded PDF -> VR house export (immutable review scene + opt-in local design copy).

    Extracts consolidated walls, openings, and hole-aware closed rooms directly
    from the workspace's uploaded PDF without substituting a demo/starter house.
    """
    from pathlib import Path

    from pb_planreader_3d_app import lquery

    workspace_id = int(workspace["id"])
    docs = lquery(
        "SELECT id, workspace_id, file_name, mime_type, sha256, path FROM documents "
        "WHERE workspace_id=? ORDER BY id",
        (workspace_id,),
    )
    candidates = [
        d for d in docs
        if (str(d.get("mime_type") or "").lower().strip() == "application/pdf"
            or str(d.get("file_name") or "").lower().endswith(".pdf"))
        and isinstance(d.get("sha256"), str)
        and len(d["sha256"]) == 64
        and d.get("path")
    ]
    with st.expander("Export actual uploaded PDF house to VR (walls, rooms & openings)"):
        st.caption(
            "Traces actual walls, openings, and closed rooms directly from your uploaded "
            "PDF. Exports an immutable read-only SceneManifest and (only when explicitly "
            "confirmed) a non-authoritative local editable VR design copy."
        )
        if not candidates:
            st.info("Upload a PDF architectural plan to this workspace first.")
            return
        indexed = {int(d["id"]): d for d in candidates}
        chosen_id = st.selectbox(
            "Uploaded PDF floor plan",
            sorted(indexed),
            format_func=lambda doc_id: (
                f"{indexed[doc_id].get('file_name') or 'PDF'} (document {doc_id})"
            ),
            key=f"_vr_pdf_house_doc_{workspace_id}",
        )
        chosen = indexed[chosen_id]
        source_path = Path(str(chosen["path"]))
        selection = st.radio(
            "Sheets to export", ["Primary floor plan", "All discovered storeys", "Choose a sheet"],
            key=f"_vr_pdf_selection_{workspace_id}_{chosen_id}",
        )
        all_storeys = selection == "All discovered storeys"
        page_index = None
        if selection == "Choose a sheet":
            page_index = int(st.number_input(
                "PDF sheet number (first sheet is 1)", min_value=1, step=1,
                key=f"_vr_pdf_sheet_{workspace_id}_{chosen_id}",
            )) - 1
        scale_override_on = st.checkbox(
            "Override printed scale (required only for outlined-text PDFs with unauthenticated scale)",
            value=False,
            key=f"_vr_pdf_scale_override_on_{workspace_id}_{chosen_id}",
        )
        scale_override: Optional[float] = None
        if scale_override_on:
            scale_override = float(
                st.number_input(
                    "Confirmed scale denominator (1:N) for every selected sheet",
                    min_value=10.0,
                    max_value=500.0,
                    value=100.0,
                    step=10.0,
                    key=f"_vr_pdf_scale_ratio_{workspace_id}_{chosen_id}",
                )
            )
        cache_key = (
            f"_vr_pdf_house_extract_{workspace_id}_{chosen_id}_{chosen['sha256']}"
            f"_{scale_override}_{all_storeys}_{page_index}"
        )

        if st.button("Extract actual house geometry from PDF", key=f"_vr_pdf_extract_btn_{workspace_id}"):
            st.session_state.pop(cache_key, None)
            if not source_path.is_file():
                st.error("Recorded PDF file is missing on disk; cannot extract.")
                return
            try:
                bundle = _prepare_source_pdf_vr_export_bundle(
                    source_path,
                    workspace_id=workspace_id,
                    document_id=int(chosen_id),
                    project_id=str(workspace.get("job_no") or f"WS-{workspace_id}"),
                    scale_ratio=scale_override,
                    overlay_dpi=120,
                    page_index=page_index,
                    all_storeys=all_storeys,
                    expected_source_sha256=chosen["sha256"],
                )
                st.session_state[cache_key] = bundle
            except (OSError, RuntimeError, TypeError, ValueError) as exc:
                st.error(f"PDF house extraction failed: {exc}")
                return

        cached = st.session_state.get(cache_key)
        if not cached:
            return
        extracted = cached["extracted"]
        review_scene = cached["review_scene"]
        building = cached["building"]
        selected_level = extracted.level_id
        if building is not None:
            levels = {level.level_id: level for level in building.storeys}
            selected_level = st.selectbox(
                "Preview a storey", list(levels),
                format_func=lambda key: f"{levels[key].storey_label or key} · PDF sheet {levels[key].page_index + 1}",
                key=f"{cache_key}_preview",
            )
            extracted = levels[selected_level]
        preview = cached["previews"][selected_level]
        inv = preview["inventory"]
        ve = extracted.vertical_evidence

        st.markdown(
            f"**Recovered geometry (page {extracted.page_index + 1}, scale 1:{extracted.scale_ratio:g}):** "
            f"`{inv['internal_room_area_m2']:.2f} m²` internal ({inv['internal_room_count']} rooms) · "
            f"`{inv['exterior_covered_area_m2']:.2f} m²` exterior covered · "
            f"`{inv.get('exterior_uncovered_area_m2', 0.0):.2f} m²` open-sky uncovered · "
            f"`{inv['wall_count']}` walls · `{inv['opening_count']}` openings · "
            f"`{inv['rejected_room_count']}` rejected"
        )
        if preview["overlay_bytes"]:
            st.image(preview["overlay_bytes"], caption="Actual-plan geometry overlay", width="stretch")

        review_bytes = json.dumps(review_scene, sort_keys=True, allow_nan=False).encode("utf-8")
        st.download_button(
            "Download immutable read-only VR SceneManifest JSON",
            data=review_bytes,
            file_name=f"planreader_ws{workspace_id}_doc{chosen_id}_review_scene.json",
            mime="application/json",
            key=f"_vr_pdf_review_dl_{workspace_id}_{chosen_id}",
        )

        source_h_ok = cached["source_height_authenticated"]
        if source_h_ok:
            if ve.ceiling_height_m is not None:
                st.success(f"Documented clear ceiling/wall height: {ve.ceiling_height_m:.2f} m ({ve.ceiling_height_authority})")
            else:
                st.info(
                    f"Documented nominal standard wall/flat-ceiling height: {ve.wall_height_m:.2f} m "
                    f"({ve.wall_height_authority}; exact finished clear ceiling height FCL not stated)"
                )
            confirmed = True
            nominal_h = None
        else:
            st.warning("A documented wall height is unavailable for one or more selected storeys.")
            confirmed = st.checkbox(
                "Confirm nominal wall/ceiling height for local editable design copy (preview only; not commercial authority)",
                value=False,
                key=f"{cache_key}_confirm_height",
            )
            nominal_h = st.number_input(
                "Nominal wall/ceiling height (m)",
                min_value=2.0,
                max_value=6.0,
                value=2.4,
                step=0.05,
                key=f"{cache_key}_nominal_height",
            )

        if confirmed:
            try:
                design_copy = (
                    cached["design_copy"]
                    if (nominal_h is None and cached.get("design_copy") is not None)
                    else _source_pdf_design_copy(review_scene, extracted, building, nominal_h)
                )
                assumptions = design_copy["nominalAssumptions"]
                ohs = (assumptions.get("openingHostingByLevel", {}).get(selected_level)
                       if building is not None else assumptions.get("openingHostingSummary"))
                if ohs:
                    st.caption(
                        f"Opening hosting: `{ohs.get('hostedCount', 0)}/{ohs.get('tracedCount', 0)}` hosted "
                        f"(`{ohs.get('unhostedCount', 0)}` unhosted)"
                    )
                design_bytes = json.dumps(design_copy, sort_keys=True, allow_nan=False).encode("utf-8")
                st.download_button(
                    "Download editable VR local design copy JSON",
                    data=design_bytes,
                    file_name=f"planreader_ws{workspace_id}_doc{chosen_id}_editable_vr_design.json",
                    mime="application/json",
                    key=f"_vr_pdf_design_dl_{workspace_id}_{chosen_id}",
                )
            except (TypeError, ValueError) as exc:
                st.warning(f"Cannot build local editable design copy: {exc}")


def render_editable_3d_inspector_panel(workspace: Optional[Dict[str, Any]] = None) -> None:
    """Inspector for the editable-3D correction/approval/quantity backend
    (D.1-D.10). Two mutation controls, both persisted: a length/height
    correction (D.11F) and an explicit, exact-revision approval (D.11G) on
    a single real wall at a time — see the module docstring.

    Offers two data sources (see module docstring): the D.11A demo scenario,
    cached once per session in st.session_state, and the D.11B real workspace
    objects, hydrated fresh from the database on every render, with any
    persisted corrections and approvals replayed on top.
    """
    st.title("Editable 3D Inspector")
    st.caption(
        "Correction/approval/quantity backend (D.1–D.10). Real workspace "
        "objects support a real, persisted correction and an explicit, "
        "exact-revision approval per wall."
    )

    mode = st.radio(
        "Data source", ["Demo scenario", "Real workspace objects"],
        horizontal=True, key="_editable_3d_inspector_mode",
    )
    _render_trust_legend()

    skipped: List[HydrationSkip] = []
    block_reason = ""

    if mode == "Demo scenario":
        st.info(
            "This is an in-session demo scenario built from real backend calls "
            "(Editable3DCorrectionLedger, recalculate_quantities_for_correction, "
            "approve_corrected_geometry, create_takeoff_output_row) — not real "
            "workspace geometry. Switch to \"Real workspace objects\" to inspect "
            "the current workspace's actual building masses."
        )
        _ensure_demo_scenario_loaded()
        ledger: Editable3DCorrectionLedger = st.session_state[_SESSION_LEDGER_KEY]
        rows: Dict[str, TakeoffOutputRow] = st.session_state[_SESSION_ROWS_KEY]
        block_reason = st.session_state[_SESSION_BLOCK_REASON_KEY]
        object_ids = _DEMO_OBJECT_IDS
    else:
        st.info(
            "Real building masses for this workspace, hydrated fresh from "
            "model_masses/model_openings on every load, with any persisted "
            "corrections and approvals (editable_3d_correction_events, "
            "editable_3d_approval_events) replayed on top, in that order — "
            "model_masses/model_openings themselves are only ever read, never "
            "written. Hydration never grants approval: every object starts "
            "REVIEW_REQUIRED (or BLOCKED if its height isn't actually known — "
            "see the skip/authority notes below), and stays that way until "
            "explicitly approved via \"Approve {object_id}\" below. There is "
            "still no schema link from building masses to real take-off "
            "rows, so a wall only shows dependent quantities once you "
            "correct it — see \"Correct {wall_id}\" below."
        )
        if workspace is None:
            st.warning("Open or create a workspace first.")
            return
        workspace_id = int(workspace["id"])
        ledger, walls, zone_rows, object_ids, skipped = _load_real_workspace_objects(workspace)
        original_walls_by_id = {w.wall_id: w for w in walls}
        event_rows, state_rows = _load_persisted_correction_state(workspace_id)
        walls, replay_warnings = replay_persisted_corrections(ledger, walls, event_rows)
        replay_warnings = replay_warnings + verify_object_state_consistency(ledger, state_rows)
        approval_rows = _load_persisted_approval_state(workspace_id)
        replay_warnings = replay_warnings + replay_persisted_approvals(ledger, approval_rows)
        rows = _build_dependent_quantity_rows(ledger, original_walls_by_id, event_rows)
        if skipped:
            with st.expander(f"{len(skipped)} item(s) skipped during hydration (fail-closed)"):
                for s in skipped:
                    st.warning(f"[{s.kind}] id={s.source_id} ({s.label}): {s.reason}")
        if replay_warnings:
            with st.expander(f"{len(replay_warnings)} correction-replay warning(s)"):
                for w in replay_warnings:
                    st.warning(f"[{w.object_id}] {w.reason}")
        if not object_ids:
            st.info(
                "No building masses recorded for this workspace yet. You can export "
                "your actual uploaded PDF house to VR below, add masses on the "
                "\"3D Building Model\" page, or switch to the demo scenario above."
            )
            _render_source_pdf_vr_house_export(workspace)
            return

        # Resolve the current selection *before* building the figure, so the
        # selected wall can be drawn highlighted in the scene rather than
        # only described in the text below it.
        if st.session_state.get(_SELECTED_REAL_OBJECT_KEY) not in object_ids:
            st.session_state[_SELECTED_REAL_OBJECT_KEY] = object_ids[0]

        st.markdown("### 3D view")
        st.caption(
            "Read-only — orbit (drag), pan (right-drag/shift-drag), zoom (scroll). "
            "Solid panels are walls with an authoritative height; dashed lines are "
            "walls whose height isn't authoritative (shown at footprint only). "
            "The selected wall (dropdown below) is drawn with a highlighted "
            "outline. Hover a wall's marker dot to see its object id."
        )
        fig = build_workspace_3d_figure(
            walls, zone_rows, selected_wall_id=st.session_state[_SELECTED_REAL_OBJECT_KEY],
        )
        st.plotly_chart(fig, key="_editable_3d_viewer")
        _render_vr_review_scene_export(
            workspace, ledger, object_ids, len(event_rows),
        )
        _render_source_pdf_vr_house_export(workspace)

    if mode == "Real workspace objects":
        selected = st.selectbox(
            "Select an editable 3D object", object_ids, key=_SELECTED_REAL_OBJECT_KEY,
        )
    else:
        selected = st.selectbox("Select an editable 3D object", object_ids)
    obj = ledger.get_object(selected)
    if obj is None:
        st.error(f"Object {selected!r} not found in the ledger.")
        return

    _render_quick_summary(obj)

    if mode == "Real workspace objects":
        walls_by_id = {w.wall_id: w for w in walls}
        _render_correction_form(workspace_id, ledger, selected, walls_by_id.get(selected))
        _render_approval_form(workspace_id, ledger, selected, obj)
        _render_commercial_sync_form(workspace_id, obj, rows)

    _render_object_summary(obj)

    if mode == "Demo scenario" and selected == "WALL-DEMO-3" and block_reason:
        st.error(f"Real approval attempt on this object failed closed:\n\n{block_reason}")

    st.divider()
    st.markdown("### Correction event log")
    _render_correction_events(ledger, selected)

    st.divider()
    _render_linked_quantities(obj, rows)
