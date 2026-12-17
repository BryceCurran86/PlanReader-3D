"""Exclusive Plan Mapper ordered-review UI; no metric or legacy trace authority.

Use the existing bounded geometry cache for immutable candidate reports and
overlays within one session. The ordered controller is the only producer.
"""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import json

import fitz

from pb_geometry_fixed_wall_pipeline import (
    CONTROLLER_VERSION, REVIEW_STAGES, render_colour_coded_trace_overlay, render_fixed_regions, run_ordered_geometry,
)
from pb_shared_pdf_geometry_cache import GeometryCacheKey, SharedPdfGeometryCache

ORDERED_REVIEW = "Residential ordered geometry review"
EXISTING_TOOLS = "Existing guided and manual measurement tools"
REVIEW_MODES = (ORDERED_REVIEW, EXISTING_TOOLS)
_CACHE_KEY = "_pb_residential_ordered_review_cache_v1"


@dataclass(frozen=True)
class ReviewSource:
    path: Path
    digest: str
    workspace_id: int
    document_id: int

    def cache_key(self, kind, page_index=0):
        return GeometryCacheKey(
            self.digest, page_index,
            f"workspace:{self.workspace_id}:document:{self.document_id}:{CONTROLLER_VERSION}",
            f"local-review-{CONTROLLER_VERSION}-pymupdf-{fitz.VersionBind}", kind,
        )


def registered_review_source(path, *, workspace_id, document_id, registered_sha):
    source = Path(path) if path else None
    if source is None or source.suffix.lower() != ".pdf" or not source.is_file():
        raise ValueError("Registered original PDF required.")
    digest = sha256(source.read_bytes()).hexdigest()
    expected = str(registered_sha or "").strip().lower()
    if expected and expected != digest:
        raise ValueError("Original PDF changed since registration.")
    return ReviewSource(source, digest, int(workspace_id), int(document_id))


def _session_cache(session):
    cache = session.get(_CACHE_KEY)
    if not isinstance(cache, SharedPdfGeometryCache):
        cache = SharedPdfGeometryCache(max_entries=6, max_bytes=32*1024*1024)
        session[_CACHE_KEY] = cache
    return cache


def _validated_candidate_report(report, source):
    if (report.get("controller") != CONTROLLER_VERSION
            or report.get("source_sha256") != source.digest
            or report.get("quantity_authorized") is not False
            or report.get("commercial_publishable") is not False
            or not isinstance(report.get("pages"), list)
            or not isinstance(report.get("page_selection"), list)):
        raise ValueError("Ordered geometry report source or authority mismatch.")
    for page in report["pages"]:
        receipt = page.get("pipeline_receipt") or {}
        if (receipt.get("controller") != CONTROLLER_VERSION
                or receipt.get("source_sha256") != source.digest
                or receipt.get("page_index") != page.get("page_index")
                or page.get("quantity_authorized", False) is not False
                or page.get("commercial_publishable", False) is not False
                or page.get("physical_exterior_authenticated", False) is not False
                or page.get("physical_wall_authenticated", False) is not False):
            raise ValueError("Ordered geometry page receipt mismatch.")
        if page.get("status") == "CANDIDATE":
            if (receipt.get("accepted_candidate") is not True
                    or receipt.get("completed_review_stages") != list(REVIEW_STAGES)
                    or page.get("source_sha256") != source.digest):
                raise ValueError("Ordered geometry review stages incomplete.")
        elif page.get("status") != "ABSTAINED" or receipt.get("accepted_candidate") is not False:
            raise ValueError("Unexpected ordered geometry page status.")
    return report


def ordered_review_report(session, source, *, launch=False, refresh=False, progress=lambda _: None):
    """Lookup first, compute only on explicit launch; refresh is intentional.

    Cache immutable JSON, not shared mutable objects, and never cache a
    raised failure. A review abstention is a result, not an invitation to
    launch a different detector.
    """
    if sha256(source.path.read_bytes()).hexdigest() != source.digest:
        raise ValueError("Original PDF changed since review selection.")
    cache = _session_cache(session)
    key = source.cache_key("ordered-document-review")
    if refresh:
        if not launch:
            raise ValueError("Refresh requires an explicit ordered review launch.")
        cache.release_source_runtime_memory(source_sha256=source.digest)
    else:
        saved = cache.get(key)
        if saved is not None:
            return _validated_candidate_report(json.loads(saved), source)
    if not launch:
        return None
    result = _validated_candidate_report(
        run_ordered_geometry(source.path, expected_source_sha256=source.digest, progress=progress),
        source,
    )
    payload = json.dumps(result, allow_nan=False, separators=(",", ":")).encode()
    cache.put(key, payload)
    # Return the same JSON representation as subsequent session reads.
    return json.loads(payload)


def ordered_review_overlay(session, source, report, page_index, *, colour_coded=False):
    """Render only the selected candidate page; never launch another trace."""
    _validated_candidate_report(report, source)
    page = next((row for row in report["pages"]
                 if row["page_index"] == page_index and row["status"] == "CANDIDATE"), None)
    if page is None:
        raise ValueError("No accepted geometry review candidate on this page.")
    payload = source.path.read_bytes()
    if sha256(payload).hexdigest() != source.digest:
        raise ValueError("Original PDF changed since review selection.")
    report_digest = sha256(json.dumps(page, sort_keys=True, allow_nan=False).encode()).hexdigest()
    prefix = "ordered-review-colour-overlay-" if colour_coded else "ordered-review-overlay-"
    key = source.cache_key(prefix + report_digest, page_index)
    cache = _session_cache(session)
    def render():
        with fitz.open(stream=payload, filetype="pdf") as doc:
            if colour_coded:
                return render_colour_coded_trace_overlay(doc[page_index], page)
            return render_fixed_regions(doc[page_index], page)
    return cache.get_or_compute(key, render)


def render_ordered_geometry_review(st, *, path, workspace_id, document_id, registered_sha,
                                   selected_page_index, on_load_to_workspace=None):
    """Ordered review does not enter the old guided/quantity/VR UI path."""
    st.caption("Original-source residential geometry review. Quantities and costing are not authorised.")
    try:
        source = registered_review_source(path, workspace_id=workspace_id, document_id=document_id,
                                          registered_sha=registered_sha)
        report = ordered_review_report(st.session_state, source)
        if st.button("Run ordered geometry" if report is None else "Refresh ordered geometry",
                     key=f"ordered_review_run_{workspace_id}_{document_id}"):
            live = st.empty()
            with st.spinner("Running ordered source geometry..."):
                report = ordered_review_report(st.session_state, source, launch=True,
                                               refresh=report is not None,
                                               progress=lambda message:live.info(message))
            live.empty()
        if report is None:
            st.info("Run the review once. Changing pages will reuse the same document result.")
            return
        st.dataframe([{"PDF page": row["page_index"]+1, "Classification": row["classification"],
                       "Source route": row["source_route"] or "Evidence only"}
                      for row in report["page_selection"]], use_container_width=True)
        ms = report.get("multistorey_rollup") or {}
        if ms.get("is_multistorey"):
            st.info(
                f"Multi-storey building detected ({ms['storey_count']} floor levels"
                + (" · stairs detected" if ms.get("stairs_detected") else "")
                + (" · balconies detected" if ms.get("balconies_detected") else "")
                + f") · Combined Total (Inc GST): ${ms.get('combined_grand_total_inc_gst', 0.0):,.2f} AUD"
            )
            st.dataframe(ms.get("levels") or [], use_container_width=True)
        for page in report["pages"]:
            st.write(f"PDF page {page['page_index']+1}: {page['status']}")
            if page["status"] == "CANDIDATE":
                st.caption(" → ".join(page["pipeline_receipt"]["completed_review_stages"]))
                cleanup=page.get("source_cleanup") or page.get("baseline",{}).get("source_cleanup")
                if cleanup:
                    if "excluded_path_count" in cleanup:
                        st.caption(f"Source cleanup: {cleanup['excluded_path_count']} native paths excluded.")
                    else:
                        st.caption(f"Source cleanup: {cleanup['excluded_barrier_pixel_count']} corroborated raster barrier pixels excluded.")
                    if cleanup.get("fixture_removal_complete") is not True:
                        st.caption("Unclassified fixture and drawing ink remains subject to review.")
                evidence=page.get("residential_review") or {}
                if evidence.get("status")=="CANDIDATE_ONLY":
                    audit=evidence.get("opening_completeness_audit") or {}
                    st.caption(f"Opening review: {audit.get('admitted_count',0)} unique candidates; {audit.get('rejected_count',0)} rejected. Not authenticated openings.")
                    heights=evidence.get("heights_evidence") or {}
                    if heights.get("plate_height_mm") is not None or heights.get("joinery_head_height_mm") is not None:
                        st.caption(f"Printed datum observations: plate {heights.get('plate_height_mm')} mm; joinery head {heights.get('joinery_head_height_mm')} mm. Room heights not assigned.")
                    quantities=evidence.get("measurements") or {}
                    if quantities.get("raw_floor_candidate_total_m2") is not None:
                        st.caption(f"Raw candidate area: {quantities['raw_floor_candidate_total_m2']:.2f} m²; {len(quantities.get('unmeasured_regions',[]))} unclassified regions retained. Not a finished floor, ceiling or wall takeoff.")
                    nine_trade = evidence.get("unified_nine_trade_takeoff") or {}
                    if nine_trade.get("trade_ledger"):
                        from pb_residential_roof_exterior_costing import compute_live_trade_costing, export_priced_boq_csv
                        from pb_unified_building_takeoff import export_nine_trade_boq_csv
                        st.caption(f"Complete Building Takeoff Ledger ({nine_trade.get('trades_acknowledged_count', 0)}/{nine_trade.get('total_trades', 11)} trades acknowledged — candidate review only):")
                        st.dataframe(
                            [
                                {
                                    "Trade": row["trade"],
                                    "Status": row["status"],
                                    "Quantity": row["primary_quantity"],
                                    "Unit": row["unit"],
                                    "Notes": row["notes"],
                                }
                                for row in nine_trade["trade_ledger"]
                            ],
                            use_container_width=True,
                        )
                        nt_meas = nine_trade.get("measurements") or {}
                        nt_sk = {r["region_id"]: r for r in ((nine_trade.get("skirting") or {}).get("rooms") or ())}
                        nt_floors = nt_meas.get("floor_measurements") or []
                        if nt_floors:
                            st.caption("Room-by-Room Floors (+11 mm framed / 0 mm slab), Ceilings & Skirting:")
                            nt_ceil = {r["region_id"]: r for r in (nt_meas.get("ceiling_measurements") or ())}
                            st.dataframe(
                                [
                                    {
                                        "Room": r.get("display_name"),
                                        "Finish": r.get("flooring_finish"),
                                        "Floor (m²)": r.get("finished_installation_area_m2"),
                                        "Ceiling (m²)": (nt_ceil.get(r["region_id"]) or {}).get("measured_ceiling_area_m2"),
                                        "Timber Skirting (lm)": (nt_sk.get(r["region_id"]) or {}).get("net_skirting_lm", 0.0),
                                        "Tile Skirting (lm)": (nt_sk.get(r["region_id"]) or {}).get("wet_area_tile_skirting_lm", 0.0),
                                    }
                                    for r in nt_floors
                                ],
                                use_container_width=True,
                            )
                        audit_ops = audit.get("openings") or []
                        if audit_ops:
                            st.caption(f"Opening Schedule ({audit.get('host_bound_count', 0)}/{len(audit_ops)} wall-host bound):")
                            st.dataframe(
                                [
                                    {
                                        "Opening": o.get("opening_id"),
                                        "Type": o.get("opening_category"),
                                        "Label": o.get("label") or "",
                                        "Wall": o.get("wall_location") or "unbound",
                                        "Rooms": " / ".join(o.get("adjacent_room_names") or ()),
                                        "Width (mm)": o.get("takeoff_width_mm"),
                                        "Height (mm)": o.get("opening_height_mm"),
                                    }
                                    for o in audit_ops
                                ],
                                use_container_width=True,
                            )
                        live_cost = nine_trade.get("live_trade_costing") or evidence.get("live_trade_costing") or {}
                        if live_cost.get("lines"):
                            from pb_residential_ratebook_store import (
                                get_estimator_signoff,
                                load_saved_ratebook,
                                record_estimator_signoff,
                                save_company_ratebook,
                            )
                            from pb_ordered_review_security import review_scope, scoped_ratebook_path, review_fingerprint
                            import os
                            scope = review_scope(st.session_state.get("planreader_user") or {}, configured_company=os.environ.get("PLANREADER_COMPANY_ID"))
                            scoped_db = scoped_ratebook_path(scope) if scope else None
                            saved_rb = load_saved_ratebook(db_path=scoped_db) if scoped_db else {}
                            if not scoped_db:
                                st.caption("Persistent pricing and review acknowledgement require an authenticated estimator and company scope.")
                            st.caption("Live Editable Trade Costing (AUD — edit any Unit Rate; save as Company Ratebook to persist across jobs):")
                            margin_pct = float(saved_rb.get("margin_pct", 0.0))
                            gst_pct = float(saved_rb.get("gst_pct", 10.0))
                            stud_override = saved_rb.get("stud_spacing_override_mm")
                            overrides: dict[str, float] = dict(saved_rb.get("rate_overrides") or {})
                            if hasattr(st, "number_input"):
                                c1, c2, c3 = st.columns(3) if hasattr(st, "columns") else (st, st, st)
                                margin_pct = float(c1.number_input("Margin (%)", min_value=0.0, max_value=95.0, value=margin_pct, step=1.0, key=f"ordered_margin_{workspace_id}_{document_id}_{page['page_index']}"))
                                gst_pct = float(c2.number_input("GST (%)", min_value=0.0, max_value=25.0, value=gst_pct, step=1.0, key=f"ordered_gst_{workspace_id}_{document_id}_{page['page_index']}"))
                                if hasattr(c3, "selectbox"):
                                    stud_opts = ["Auto (sheet only)", "450 mm", "600 mm"]
                                    stud_idx = 1 if stud_override == 450 else (2 if stud_override == 600 else 0)
                                    picked_stud = c3.selectbox("Stud spacing override", stud_opts, index=stud_idx, key=f"ordered_stud_{workspace_id}_{document_id}_{page['page_index']}")
                                    stud_override = 450 if picked_stud == "450 mm" else (600 if picked_stud == "600 mm" else None)
                            edit_rows = [
                                {
                                    "rate_key": ln["rate_key"],
                                    "Item": ln["item"],
                                    "Qty": ln["quantity"],
                                    "Unit": ln["unit"],
                                    "Rate (AUD)": overrides.get(ln["rate_key"], ln["unit_rate"]),
                                    "Total (AUD)": ln["line_total"],
                                }
                                for ln in live_cost["lines"]
                            ]
                            if hasattr(st, "data_editor"):
                                edited = st.data_editor(
                                    edit_rows,
                                    disabled=["rate_key", "Item", "Qty", "Unit", "Total (AUD)"],
                                    hide_index=True,
                                    use_container_width=True,
                                    key=f"ordered_cost_editor_{workspace_id}_{document_id}_{page['page_index']}",
                                )
                                for er in edited or ():
                                    rk = er.get("rate_key")
                                    rv = er.get("Rate (AUD)")
                                    if rk and isinstance(rv, (int, float)) and rv >= 0:
                                        overrides[str(rk)] = float(rv)
                            else:
                                st.dataframe(edit_rows, use_container_width=True)
                            live_cost = compute_live_trade_costing(
                                nine_trade,
                                roof_exterior=nine_trade.get("roof_and_exterior") or evidence.get("roof_and_exterior"),
                                complete_trades=nine_trade.get("complete_trades") or evidence.get("complete_trades"),
                                rate_overrides=overrides,
                                margin_pct=margin_pct,
                                gst_pct=gst_pct,
                            )
                            st.write(
                                f"**Subtotal (Ex GST):** ${live_cost['subtotal_ex_gst']:,.2f} · "
                                f"**Margin ({live_cost['margin_pct']:.0f}%):** ${live_cost['margin_amount']:,.2f} · "
                                f"**GST ({live_cost['gst_pct']:.0f}%):** ${live_cost['gst_amount']:,.2f} · "
                                f"**Grand Total (Inc GST):** ${live_cost['grand_total_inc_gst']:,.2f} AUD"
                            )
                            if scoped_db and hasattr(st, "button"):
                                if st.button("Save My Scoped Company Ratebook", key=f"ordered_save_rb_{workspace_id}_{document_id}_{page['page_index']}"):
                                    n_saved = save_company_ratebook(
                                        overrides,
                                        margin_pct=margin_pct,
                                        gst_pct=gst_pct,
                                        stud_spacing_override_mm=stud_override,
                                        db_path=scoped_db,
                                    )
                                    st.success(f"Saved {n_saved} trade rates + margin ({margin_pct:.0f}%) + GST ({gst_pct:.0f}%) to your persistent company ratebook.")
                            # Ordered geometry remains provisional; acknowledgement cannot approve a quote.
                            if scoped_db:
                                try:
                                    fingerprint = review_fingerprint(document_id=document_id, workspace_id=workspace_id,
                                        page_index=page["page_index"], source_sha=str(source.digest),
                                        wall_sha=str(page.get("wall_inventory_sha256") or ""), costing=live_cost)
                                except (ValueError, TypeError):
                                    fingerprint = None
                                if fingerprint:
                                    signoff = get_estimator_signoff(source_sha256=str(source.digest),
                                        wall_inventory_sha256=fingerprint, db_path=scoped_db)
                                    acknowledged = bool(signoff.get("approved_for_quote"))
                                    if acknowledged:
                                        st.success("Estimator acknowledgement recorded for this exact review; commercial publication remains blocked.")
                                    if st.button("Revoke Review Acknowledgement" if acknowledged else "Acknowledge Provisional Review",
                                            key=f"ordered_signoff_{workspace_id}_{document_id}_{page['page_index']}"):
                                        record_estimator_signoff(source_sha256=str(source.digest), wall_inventory_sha256=fingerprint,
                                            estimator_name=scope[2], approved=not acknowledged, notes="review acknowledgement only; never quote authority", db_path=scoped_db)
                                        st.success("Updated provisional review acknowledgement.")
                            if callable(on_load_to_workspace) and hasattr(st, "button"):
                                if st.button(
                                    "Load provisional rows into Workspace Take-off Schedule",
                                    type="primary",
                                    key=f"ordered_load_ws_{workspace_id}_{document_id}_{page['page_index']}",
                                ):
                                    loaded_count = on_load_to_workspace(live_cost, int(page["page_index"]) + 1)
                                    st.success(
                                        f"Loaded {loaded_count} trade rows into the Workspace Take-off Schedule for review only."
                                    )
                            if hasattr(st, "download_button"):
                                st.download_button(
                                    "Download Provisional Priced BOQ (CSV)",
                                    data=export_priced_boq_csv(live_cost),
                                    file_name=f"planreader_page_{page['page_index']+1}_priced_boq.csv",
                                    mime="text/csv",
                                    key=f"ordered_priced_boq_csv_{workspace_id}_{document_id}_{page['page_index']}",
                                )
                        if hasattr(st, "download_button"):
                            st.download_button(
                                "Download Complete Quantities BOQ (CSV)",
                                data=export_nine_trade_boq_csv(nine_trade),
                                file_name=f"planreader_page_{page['page_index']+1}_boq_review.csv",
                                mime="text/csv",
                                key=f"ordered_boq_csv_{workspace_id}_{document_id}_{page['page_index']}",
                            )
                            try:
                                import json as _vr_json
                                from pb_vr_ordered_geometry_exporter import (
                                    build_vr_editable_design_from_ordered_geometry,
                                    build_vr_scene_manifest_from_ordered_geometry,
                                )
                                _vr_manifest = build_vr_scene_manifest_from_ordered_geometry(
                                    page,
                                    workspace_id=f"ws-{workspace_id}",
                                    project_id=f"PR-{workspace_id}",
                                    for_editable_overlay=True,
                                )
                                _vr_design = build_vr_editable_design_from_ordered_geometry(page, _vr_manifest)
                                _vr_sum = _vr_design.get("orderedGeometrySummary") or {}
                                st.caption(
                                    f"3D/VR Model Ready: {_vr_sum.get('exteriorWalls', 0)} exterior walls · "
                                    f"{_vr_sum.get('internalWalls', 0)} internal walls · "
                                    f"{_vr_sum.get('doors', 0)} doors · {_vr_sum.get('windows', 0)} windows · "
                                    f"{_vr_sum.get('roomCeilings', 0)} room ceilings · "
                                    f"{_vr_sum.get('roomFloorFinishes', 0)} floor finishes · "
                                    f"{_vr_sum.get('roofMode', 'flat')} roof ({_vr_sum.get('roofPitchDeg', 0)}°)"
                                )
                                st.download_button(
                                    "Download VR Review Scene (review_scene.json)",
                                    data=_vr_json.dumps(_vr_manifest, indent=2),
                                    file_name=f"planreader_page_{page['page_index']+1}_review_scene.json",
                                    mime="application/json",
                                    key=f"ordered_vr_manifest_{workspace_id}_{document_id}_{page['page_index']}",
                                )
                                st.download_button(
                                    "Download Full 3D VR Design (editable_design_copy.json)",
                                    data=_vr_json.dumps(_vr_design, indent=2),
                                    file_name=f"planreader_page_{page['page_index']+1}_editable_design_copy.json",
                                    mime="application/json",
                                    key=f"ordered_vr_design_{workspace_id}_{document_id}_{page['page_index']}",
                                )
                            except Exception:
                                pass
                    checklist = evidence.get("discrepancy_review_checklist") or {}
                    if checklist.get("total_review_items"):
                        st.caption(f"Owner review checklist: {checklist['total_review_items']} items requiring verification before sign-off.")
                elif evidence.get("status")=="ABSTAINED":
                    st.caption("Additional residential evidence requires review.")


                st.write(f"{len(page['openings'])} aperture candidates · {len(page['regions'])} bounded regions · "
                         f"{len(page['unbound_labels'])} unresolved recognised labels")
                if page.get("review_only"):
                    st.warning("Raster topology review only: physical exterior and fixture classification remain unverified.")
            else:
                st.warning(page.get("reason") or "Review required")
        candidates = [p["page_index"] for p in report["pages"] if p["status"] == "CANDIDATE"]
        if not candidates:
            st.info("No accepted review candidates. No alternate detector was launched.")
            return
        # Even when the manually selected drawing is an elevation, display
        # the actual automatically selected floor plan, not an elevation trace.
        chosen = st.selectbox("Reviewed floor plan", candidates,
                              index=candidates.index(selected_page_index) if selected_page_index in candidates else 0,
                              format_func=lambda n:f"PDF page {n+1}",
                              key=f"ordered_review_sheet_{workspace_id}_{document_id}_{source.digest}")
        row = next(p for p in report["pages"] if p["page_index"] == chosen)
        st.image(ordered_review_overlay(st.session_state, source, report, chosen), use_container_width=True)
        st.caption("Colour-coded trace overlay: Walls (blue) · Doors (green) · Windows (orange) · Openings (yellow) · Unmatched hashes (red-magenta)")
        st.image(ordered_review_overlay(st.session_state, source, report, chosen, colour_coded=True), use_container_width=True)
        st.dataframe([{"Region": r["display_name"], "Review role": r["role"]}
                      for r in row["regions"]], use_container_width=True)
    except (ValueError, RuntimeError, OSError) as exc:
        st.error(f"Ordered geometry stopped: {exc}")
