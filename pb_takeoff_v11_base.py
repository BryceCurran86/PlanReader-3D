"""Take-off behaviour overlay for PlanReader 3D v1.1.

This module deliberately leaves the large standalone app intact and patches the
AI take-off + JobHub import behaviour at startup.  That makes the production
change small, reversible and easy to review.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

PB_AI_BATCH_SIZE = 8


def _unique_text(values: Sequence[Any]) -> List[str]:
    seen = set()
    out: List[str] = []
    for value in values:
        text = str(value or "").strip()
        if not text:
            continue
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
    return out


def _merge_ai_results(results: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    merged: Dict[str, Any] = {
        "executive_summary": "",
        "drawing_issue": "",
        "takeoff_rows": [],
        "register_items": [],
        "model_masses": [],
        "model_openings": [],
        "unknowns": [],
    }
    summaries = _unique_text(r.get("executive_summary", "") for r in results)
    issues = _unique_text(r.get("drawing_issue", "") for r in results)
    merged["executive_summary"] = "\n\n".join(summaries)
    merged["drawing_issue"] = " | ".join(issues)

    def extend_unique(target: str, key_fn):
        seen = set()
        for result in results:
            for item in result.get(target, []) or []:
                key = key_fn(item)
                if key in seen:
                    continue
                seen.add(key)
                merged[target].append(item)

    extend_unique(
        "takeoff_rows",
        lambda x: (
            str(x.get("section", "")).casefold(),
            str(x.get("element", "")).casefold(),
            str(x.get("location", "")).casefold(),
            str(x.get("substrate", "")).casefold(),
            str(x.get("source_reference", "")).casefold(),
            round(float(x.get("quantity") or 0), 4),
        ),
    )
    extend_unique(
        "register_items",
        lambda x: (
            str(x.get("register_name", "")).casefold(),
            str(x.get("title", "")).casefold(),
            str(x.get("detail", "")).casefold(),
            str(x.get("source_reference", "")).casefold(),
        ),
    )
    extend_unique(
        "model_masses",
        lambda x: (str(x.get("label", "")).casefold(), str(x.get("source_reference", "")).casefold()),
    )
    extend_unique(
        "model_openings",
        lambda x: (
            str(x.get("mass_label", "")).casefold(),
            str(x.get("label", "")).casefold(),
            str(x.get("source_reference", "")).casefold(),
        ),
    )
    merged["unknowns"] = _unique_text(v for r in results for v in (r.get("unknowns", []) or []))
    return merged


def apply(app) -> None:
    """Patch the loaded pb_planreader_3d_app module in place."""
    app.APP_VERSION = "1.1.0"

    def run_ai_plan_read(
        workspace_id: int,
        page_ids: Sequence[int],
        api_key: str,
        model: str,
        provider: str = "Google Gemini",
    ) -> Dict[str, Any]:
        if not page_ids:
            raise RuntimeError("Select at least one page.")
        pages = app.lquery(
            f"SELECT p.*,d.file_name FROM pages p JOIN documents d ON d.id=p.document_id "
            f"WHERE p.id IN ({','.join('?' for _ in page_ids)}) ORDER BY p.id",
            tuple(page_ids),
        )

        prompt = """
You are a senior painting estimator. Produce a PRELIMINARY
PAINT TAKE-OFF using the detailed take-off method
workbooks and subscription reports. This is a quantity take-off, not a priced
tender.

TAKE-OFF METHOD
1. Establish the drawing/specification basis first. Identify revisions, page
   references and conflicts before measuring.
2. Separate INTERNAL, EXTERNAL, DOORS/TRIMS and SPECIALIST/SEPARATE scope.
3. Produce row-by-row measurable work. Split internal walls, ceilings and
   bulkhead faces, door leaves, frames, architraves, skirtings, external walls
   and cladding, soffits/eaves, posts/columns, downpipes and specialist coatings
   wherever the supplied documents support them.
4. Every measured row must explain the calculation in notes using this format:
   PB CALC | Base: <value + unit/meaning> | Factor: <value/meaning> | Gross:
   <value> | Deduction: <value + reason> | Adj%: <value + reason> | Net:
   <final quantity> | Height: <flag or normal> | Colour: <flag or normal> |
   Access: <flag or normal>.
5. Put the FINAL NET quantity in quantity. Examples of valid calculation logic:
   wall length × wall height; partition length × 2 faces × wall height; ceiling
   plan area × 1; door count × supported leaf area. Do not guess dimensions.
6. Deduct tiles, glazing, openings, prefinished joinery/cladding and other
   non-paintable areas only where the deduction is supported. If it is only an
   allowance, mark PROVISIONAL and explain the allowance.
7. Never invent dimensions from a render, photograph or unscaled drawing. If a
   quantity cannot be supported, use quantity=0 and quantity_status='To measure'.
8. source_page and source_reference must name the drawing/page/spec note that
   supports the row. source_reference should also state the measurement basis.
9. TAKE-OFF ONLY: rate_per_unit must ALWAYS be 0. Do not invent or apply rates.
10. Flag pricing-impact conditions in notes and/or registers: high ceilings,
    voids/stairwells/high soffits; grooved/profiled/feature doors; multiple or
    dark/deep colours; scaffold/EWP/boom/restricted or roof access.
11. Doors and trims: separate door leaves from frames, architraves and skirtings
    where the documents allow. Do not silently combine them.
12. External scope: distinguish painter-applied substrates from powder-coated,
    aluminium, Colorbond and other factory-finished items. Factory-finished
    items are normally EXCLUSION or CLARIFICATION unless site painting is stated.
13. Build colour_finish_schedule register items from named colours and coating
    systems. Never guess a colour.
14. Create RFIs/clarifications for missing colour layouts, uncertain tile
    extents, opening deductions, ceiling heights, feature walls, access,
    substrate preparation, coating compatibility, client-supplied items and
    conflicting revisions.
15. Standard preparation may be an inclusion where appropriate: protection and
    masking, normal wash/scrape/sand/fill/caulk/spot-prime, compatible sealer or
    primer and nominated finish coats. Do not silently include major substrate
    repairs, hazardous-material remediation or unconfirmed access equipment.

CONFIDENCE
- HIGH: directly dimensioned/scheduled and unambiguous.
- MEDIUM: derived from clear drawing relationships or calibrated geometry.
- LOW: provisional allowance or incomplete evidence.
- EXCLUDED: clearly outside painter-applied scope.

OUTPUT
Use practical sections. quantity is NET. Keep statuses as
Measured, Provisional measured, To measure, Allowance, Excluded or Not
applicable. Use inclusion_status INCLUSION, SEPARATE ITEM, PROVISIONAL,
EXCLUSION or CLARIFICATION. Return structured data only.
"""

        # Give every batch a project-wide text basis so plan pages still have
        # access to specification/colour notes that may be in another batch.
        shared_chunks: List[str] = []
        total_chars = 0
        for page in pages:
            excerpt = str(page.get("extracted_text") or "")[:3500]
            if not excerpt:
                continue
            piece = (
                f"{page.get('file_name')} · {page.get('page_label')} · page "
                f"{page.get('page_no')} · {page.get('page_type')}\n{excerpt}"
            )
            if total_chars + len(piece) > 50000:
                break
            shared_chunks.append(piece)
            total_chars += len(piece)
        shared_text = "PROJECT-WIDE EXTRACTED TEXT BASIS:\n" + "\n\n".join(shared_chunks)

        results: List[Dict[str, Any]] = []
        for start in range(0, len(pages), PB_AI_BATCH_SIZE):
            batch = pages[start : start + PB_AI_BATCH_SIZE]
            blocks: List[Tuple[str, str]] = [("text", shared_text)]
            for page in batch:
                text_excerpt = str(page.get("extracted_text") or "")[:12000]
                blocks.append((
                    "text",
                    f"SOURCE PAGE: {page.get('file_name')} · {page.get('page_label')} · "
                    f"page {page.get('page_no')} · classified {page.get('page_type')}\n"
                    f"EXTRACTED TEXT:\n{text_excerpt}",
                ))
                image_path = Path(str(page.get("image_path") or ""))
                if image_path.exists():
                    blocks.append(("image", str(image_path)))
            results.append(
                app.run_ai_structured(provider, api_key, model, prompt, blocks, app.ai_schema(), "paint_takeoff_analysis")
            )

        data = _merge_ai_results(results)
        app.lexecute(
            "INSERT INTO ai_runs(workspace_id,run_type,model,source_pages,status,response_json,error_message,created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                workspace_id,
                "Detailed take-off",
                f"{provider} · {model}",
                json.dumps(list(page_ids)),
                "Completed",
                json.dumps(data),
                "",
                app.now_stamp(),
            ),
        )
        return data

    def import_ai_result(workspace_id: int, data: Dict[str, Any]) -> Dict[str, int]:
        counts = {"takeoff": 0, "registers": 0, "masses": 0, "openings": 0}
        if data.get("executive_summary"):
            app.lexecute(
                "UPDATE workspaces SET executive_summary=?,drawing_issue=?,updated_at=? WHERE id=?",
                (str(data.get("executive_summary")), str(data.get("drawing_issue") or ""), app.now_stamp(), workspace_id),
            )
        for row in data.get("takeoff_rows", []) or []:
            row = dict(row)
            # Critical rule: AI take-off never invents pricing.
            row["rate_per_unit"] = 0.0
            TAKEOFF_COLUMNS = app.TAKEOFF_COLUMNS
            values = [row.get(col, "") for col in TAKEOFF_COLUMNS]
            app.lexecute(
                """
                INSERT INTO takeoff_rows(workspace_id,section,element,location,substrate,finish_system,
                    quantity,unit,quantity_status,source_page,source_reference,inclusion_status,
                    coats,coverage_m2_per_litre,productivity_m2_per_hour,rate_per_unit,confidence,notes,row_role,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (workspace_id, *values, str(row.get("row_role") or ""), app.now_stamp(), app.now_stamp()),
            )
            counts["takeoff"] += 1

        for row in data.get("register_items", []) or []:
            register_name = str(row.get("register_name") or "clarifications").lower().replace(" ", "_")
            if register_name not in app.REGISTER_NAMES:
                register_name = "clarifications"
            app.lexecute(
                "INSERT INTO register_items(workspace_id,register_name,item_no,title,detail,priority,source_reference,status,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    workspace_id, register_name, row.get("item_no", ""), row.get("title", ""),
                    row.get("detail", ""), row.get("priority", ""), row.get("source_reference", ""),
                    row.get("status", "Open"), app.now_stamp(),
                ),
            )
            counts["registers"] += 1

        mass_label_to_id: Dict[str, int] = {}
        for row in data.get("model_masses", []) or []:
            mass_id = app.lexecute(
                """INSERT INTO model_masses(workspace_id,label,level_name,x,y,z,width,depth,height,finish,source_reference,confidence,notes,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    workspace_id, row.get("label", "Building mass"), row.get("level_name", "Ground"),
                    row.get("x", 0), row.get("y", 0), row.get("z", 0), row.get("width", 1),
                    row.get("depth", 1), row.get("height", 2.7), row.get("finish", ""),
                    row.get("source_reference", ""), row.get("confidence", "Assumed"),
                    row.get("notes", ""), app.now_stamp(),
                ),
            )
            mass_label_to_id[str(row.get("label", "")).lower()] = mass_id
            counts["masses"] += 1
        for row in data.get("model_openings", []) or []:
            mass_id = mass_label_to_id.get(str(row.get("mass_label") or "").lower())
            app.lexecute(
                """INSERT INTO model_openings(workspace_id,mass_id,label,opening_type,face,offset_x,offset_z,width,height,count,notes,source_reference,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    workspace_id, mass_id, row.get("label", "Opening"), row.get("opening_type", "Door"),
                    row.get("face", "Front"), row.get("offset_x", 0), row.get("offset_z", 0),
                    row.get("width", .9), row.get("height", 2.1), row.get("count", 1),
                    row.get("notes", ""), row.get("source_reference", ""), app.now_stamp(),
                ),
            )
            counts["openings"] += 1
        for unknown in data.get("unknowns", []) or []:
            app.lexecute(
                "INSERT INTO register_items(workspace_id,register_name,item_no,title,detail,priority,source_reference,status,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (workspace_id, "clarifications", "", "AI review unknown", str(unknown), "High", "AI plan review", "Open", app.now_stamp()),
            )
            counts["registers"] += 1
        return counts

    def pull_takeoff_from_jobhub(workspace_id: int, bridge) -> int:
        workspace = app.lquery("SELECT * FROM workspaces WHERE id=?", (workspace_id,))[0]
        job_id = workspace.get("jobhub_job_id")
        if not job_id:
            raise RuntimeError("This workspace is not linked to a JobHub job.")
        tables = set(bridge.table_names())
        candidates: List[Dict[str, Any]] = []

        if "job_takeoff_rows" in tables:
            cols = set(bridge.columns("job_takeoff_rows"))
            selectable = [c for c in [
                "id", "internal_external", "area_location", "substrate", "labour_category",
                "qty_m2", "lineal_m", "count", "coats", "rate_ex_gst", "labour_hours",
                "paint_litres", "value_ex_gst", "source_note", "confidence", "updated_at",
            ] if c in cols]
            if selectable:
                for row in bridge.query(
                    f"SELECT {', '.join(selectable)} FROM job_takeoff_rows WHERE job_id=? ORDER BY id",
                    (int(job_id),),
                ):
                    item = dict(row)
                    item["_source"] = "live"
                    candidates.append(item)

        if {"painting_takeoff_packages", "painting_takeoff_lines"}.issubset(tables):
            pkg_cols = set(bridge.columns("painting_takeoff_packages"))
            order_col = "updated_at" if "updated_at" in pkg_cols else ("created_at" if "created_at" in pkg_cols else "id")
            pkg_select = [c for c in ["id", "takeoff_no", "status", "created_at", "updated_at"] if c in pkg_cols]
            packages = bridge.query(
                f"SELECT {', '.join(pkg_select)} FROM painting_takeoff_packages WHERE job_id=? "
                f"ORDER BY {order_col} DESC, id DESC LIMIT 1",
                (int(job_id),),
            ) if "id" in pkg_select else []
            if packages:
                package = dict(packages[0])
                line_cols = set(bridge.columns("painting_takeoff_lines"))
                selectable = [c for c in [
                    "id", "area_type", "location_area", "substrate", "labour_category", "m2", "unit",
                    "quantity", "coats", "productivity_m2_per_hour", "labour_hours", "finish_type",
                    "element_count", "lineal_metres", "paint_litres", "flags", "notes", "created_at",
                ] if c in line_cols]
                for row in bridge.query(
                    f"SELECT {', '.join(selectable)} FROM painting_takeoff_lines WHERE package_id=? ORDER BY id",
                    (int(package["id"]),),
                ) if selectable else []:
                    item = dict(row)
                    item["_source"] = "package"
                    item["_package_no"] = str(package.get("takeoff_no") or package.get("id") or "")
                    candidates.append(item)

        if not candidates:
            raise RuntimeError(
                "No compatible take-off data was found for this JobHub job. Checked live job_takeoff_rows "
                "and the latest painting_takeoff package."
            )

        app.lexecute(
            "DELETE FROM takeoff_rows WHERE workspace_id=? AND source_page LIKE 'JobHub import%'",
            (workspace_id,),
        )
        created = 0
        seen = set()
        for raw in candidates:
            location = str(raw.get("area_location") or raw.get("location_area") or "").strip()
            substrate = str(raw.get("substrate") or "To confirm").strip() or "To confirm"
            element = str(raw.get("labour_category") or "Painting").strip() or "Painting"
            if not location:
                continue
            qty_m2 = app.to_float(raw.get("qty_m2"), app.to_float(raw.get("m2")))
            lineal_m = app.to_float(raw.get("lineal_m"), app.to_float(raw.get("lineal_metres")))
            count = app.to_float(raw.get("count"), app.to_float(raw.get("element_count")))
            explicit_qty = app.to_float(raw.get("quantity"))
            explicit_unit = str(raw.get("unit") or "").strip()
            if qty_m2 > 0:
                quantity, unit = qty_m2, "m²"
            elif lineal_m > 0:
                quantity, unit = lineal_m, "lm"
            elif count > 0:
                quantity, unit = count, "No."
            elif explicit_qty > 0:
                quantity, unit = explicit_qty, explicit_unit or "m²"
            else:
                quantity, unit = 0.0, explicit_unit or "m²"

            area_type = str(raw.get("internal_external") or raw.get("area_type") or "Internal")
            lower = area_type.lower()
            section = "External" if ("external" in lower or "exterior" in lower) else "Internal"
            if "door" in lower or "trim" in lower:
                section = "Doors & Trims"
            if "special" in lower or "epoxy" in lower or "floor" in lower:
                section = "Specialist Coatings"

            key = (location.casefold(), substrate.casefold(), element.casefold(), unit.casefold())
            if key in seen:
                continue
            seen.add(key)
            source_kind = str(raw.get("_source") or "")
            package_no = str(raw.get("_package_no") or "")
            source_note = str(raw.get("source_note") or raw.get("notes") or "").strip()
            finish_system = str(raw.get("finish_type") or "")
            rate = app.to_float(raw.get("rate_ex_gst"), 0.0)  # preserve stored rate only; never invent one
            notes = [f"Imported from JobHub ({'live take-off rows' if source_kind == 'live' else 'reviewed package'})"]
            if source_note:
                notes.append(source_note)
            if app.to_float(raw.get("labour_hours")):
                notes.append(f"stored labour {app.to_float(raw.get('labour_hours')):.1f} hrs")
            if app.to_float(raw.get("paint_litres")):
                notes.append(f"stored paint {app.to_float(raw.get('paint_litres')):.1f} L")
            if app.to_float(raw.get("value_ex_gst")):
                notes.append(f"stored value {app.to_float(raw.get('value_ex_gst')):.2f}")
            notes.append(
                f"PB CALC | Base: {quantity:g} {unit} imported net | Factor: 1 | Gross: {quantity:g} | "
                f"Deduction: source not stored | Adj%: source not stored | Net: {quantity:g} {unit}"
            )
            source_page = (
                "JobHub import · live rows" if source_kind == "live"
                else f"JobHub import · package {package_no or 'latest'}"
            )
            app.lexecute(
                """
                INSERT INTO takeoff_rows(workspace_id,section,element,location,substrate,finish_system,
                    quantity,unit,quantity_status,source_page,source_reference,inclusion_status,
                    coats,coverage_m2_per_litre,productivity_m2_per_hour,rate_per_unit,confidence,notes,row_role,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    workspace_id, section, element, location, substrate, finish_system, quantity, unit,
                    "Measured" if quantity > 0 else "To measure", source_page,
                    source_note or (f"JobHub package {package_no}" if package_no else "JobHub live take-off"),
                    "INCLUSION", app.to_float(raw.get("coats"), 1), 12.0,
                    app.to_float(raw.get("productivity_m2_per_hour"), 8.0), rate,
                    str(raw.get("confidence") or raw.get("flags") or ""), " · ".join(notes), "",
                    app.now_stamp(), app.now_stamp(),
                ),
            )
            created += 1
        app.lexecute("UPDATE workspaces SET status='Draft',updated_at=? WHERE id=?", (app.now_stamp(), workspace_id))
        return created

    # Make the existing page default to the full selected drawing set rather
    # than silently limiting the AI to the first six pages.
    original_takeoff_page = app.subscription_takeoff_page

    def subscription_takeoff_page(workspace, session_api_key: str, ai_provider: str = "Google Gemini"):
        original_multiselect = app.st.multiselect
        original_button = app.st.button
        original_markdown = app.st.markdown

        def multiselect(label, options, *args, **kwargs):
            if label == "Pages to analyse":
                kwargs["default"] = list(options)
            return original_multiselect(label, options, *args, **kwargs)

        def button(label, *args, **kwargs):
            if label == "Run subscription-method plan read":
                label = "Run full take-off"
            return original_button(label, *args, **kwargs)

        def markdown(body, *args, **kwargs):
            if isinstance(body, str) and "AI is used to organise evidence and draft quantities" in body:
                body = (
                    "<div class='pb-note'>Full take-off mode reads the full selected drawing/specification set in batches, "
                    "uses source-based net quantities, flags height/colour/access issues, and leaves AI pricing at zero. "
                    "Unsupported dimensions stay To measure.</div>"
                )
            return original_markdown(body, *args, **kwargs)

        app.st.multiselect = multiselect
        app.st.button = button
        app.st.markdown = markdown
        try:
            return original_takeoff_page(workspace, session_api_key, ai_provider)
        finally:
            app.st.multiselect = original_multiselect
            app.st.button = original_button
            app.st.markdown = original_markdown

    app.run_ai_plan_read = run_ai_plan_read
    app.import_ai_result = import_ai_result
    app.pull_takeoff_from_jobhub = pull_takeoff_from_jobhub
    app.subscription_takeoff_page = subscription_takeoff_page
