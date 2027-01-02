"""Exclusive Plan Mapper ordered-review UI; no metric or legacy trace authority.

Use the existing bounded geometry cache for immutable candidate reports and
overlays within one session. The ordered controller is the only producer.
"""
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Any
import json
import os
import threading

import fitz

from pb_geometry_fixed_wall_pipeline import (
    CONTROLLER_VERSION, REVIEW_STAGES, render_colour_coded_trace_overlay, render_fixed_regions, run_ordered_geometry,
)
from pb_shared_pdf_geometry_cache import GeometryCacheKey, SharedPdfGeometryCache
from pb_region import current as region_now, measure, metric_rate, rate as to_local_rate, say, show_rooms_of, tax_rate
from pb_sheet_names import sheet_type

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
            f"local-review-{CONTROLLER_VERSION}-cache-v{_REVIEW_CACHE_REVISION}-pymupdf-{fitz.VersionBind}", kind,
        )


# Why a floor plan sheet gave no quantities, in words that say what to do about it.
_NOT_MEASURED = {
    "outlined_vector_scale_unauthenticated": "Not measured: no drawing scale or usable dimension was found on this sheet. Add the sheet with its scale printed.",
    "outlined_vector_insufficient_wall_bars": "Not measured: no walls were found on this sheet. It may be a cover sheet, or the walls are drawn in thin lines.",
    "outlined_vector_no_closed_rooms": "Not measured: the walls on this sheet do not close into rooms.",
    "mixed_sheet_requires_isolation": "Not measured: this sheet has a floor plan and other drawings on it. Add the floor plan as a sheet of its own.",
    "ordered_geometry_source_route_unsupported": "Not measured: this kind of scanned or image sheet cannot be traced yet.",
}


_REVIEW_CACHE_REVISION = "8"    # raise it when the reading changes, so a saved review is read again


def registered_review_source(path, *, workspace_id, document_id, registered_sha):
    from pb_plan_pictures import is_picture, pdf_of_picture

    source = Path(path) if path else None
    if source is None or not (source.suffix.lower() == ".pdf" or is_picture(source)) or not source.is_file():
        raise ValueError("Registered original PDF required. A photo or picture of the plan (JPG, PNG or TIFF) can be read too.")
    digest = sha256(source.read_bytes()).hexdigest()
    expected = str(registered_sha or "").strip().lower()
    if expected and expected != digest:
        raise ValueError("Original PDF changed since registration.")
    if is_picture(source):                       # the picture itself was checked; from here on it is the sheet made from it
        source = pdf_of_picture(source)
        digest = sha256(source.read_bytes()).hexdigest()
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


_ONE_AT_A_TIME = threading.Lock()      # one plan read fills most of the online service's memory; two at once would stop it for everybody


def _with_kept_readings(run):
    """Text already read from this very drawing is not read again, however often the plan is opened."""
    from pb_ocr_readings_kept import keep_in

    from pb_page_traces_kept import keeping_page_traces
    keep_in(Path(os.environ.get("PLANREADER_DATA_DIR", Path.cwd() / "planreader_data")) / "text_readings")

    def again(*args, **kwargs):
        with keeping_page_traces():          # after a correction, only what the correction changes is worked out again
            return run(*args, **kwargs)
    return again


def _usual_heights_path():
    return Path(os.environ.get("PLANREADER_DATA_DIR", Path.cwd() / "planreader_data")) / "usual_heights.json"


def usual_heights():
    """The heights the estimator saved for every plan that prints none: "wall" and each kind of opening. Nothing until they save one."""
    try:
        saved = json.loads(_usual_heights_path().read_text(encoding="utf-8"))
        return {str(k): float(v) for k, v in saved.items() if float(v) >= 300.0}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def save_usual_heights(heights):
    path = _usual_heights_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({str(k): float(v) for k, v in heights.items() if float(v) >= (80.0 if k == "upper_slab" else 300.0)}), encoding="utf-8")


def render_usual_heights(st, key):
    """One box, saved once: used on every plan whose drawings print no height, and marked so on the take-off."""
    from pb_residential_heights_ceilings import OPENING_HEIGHT_KINDS

    if not hasattr(st, "number_input") or not hasattr(st, "expander"):
        return
    saved = usual_heights()
    with st.expander("Your usual heights, for plans that print none" + ("" if saved else " (not set yet)")):
        st.caption("Set these once. They are used only where a plan prints no height, and the take-off says so. Leave 0 to be asked each time.")
        names = {"wall": "Walls", **{k: v.capitalize() for k, v in OPENING_HEIGHT_KINDS.items()}}
        new = {k: float(st.number_input(f"{name} (mm)", min_value=0.0, max_value=6000.0, value=float(saved.get(k, 0.0)), step=10.0,
                                        key=f"usual_height_{k}_{key}")) for k, name in names.items()}
        new = {k: h for k, h in new.items() if h >= (2000.0 if k == "wall" else 300.0)}
        slab = float(st.number_input("Concrete floors between storeys, thickness (mm)", min_value=0.0, max_value=600.0, value=float(saved.get("upper_slab", 0.0)), step=10.0,
                                     key=f"usual_height_upper_slab_{key}"))
        if slab >= 80.0:
            new["upper_slab"] = slab
        if "wall_tile" in saved:
            new["wall_tile"] = saved["wall_tile"]
        if new != saved and st.button("Save my usual heights", key=f"usual_heights_save_{key}"):
            save_usual_heights(new)
            st.success("Saved. Run the review, or refresh it, to use them.")


def house_answers_kept(source):
    """What the estimator answered about this house, where its drawings say nothing. Kept with the drawing."""
    from pb_plan_editor_ui import corrections_folder
    from pb_plan_questions import saved_house_answers

    return saved_house_answers(corrections_folder(), source.digest)


def entered_wall_heights(source):
    """The wall heights given for this document, by page index."""
    from pb_plan_questions import wall_heights_from
    from pb_residential_heights_ceilings import ANY_PAGE

    return wall_heights_from(house_answers_kept(source), ANY_PAGE)


def entered_opening_heights(source):
    """One height for each kind of opening given for this document."""
    from pb_plan_questions import opening_heights_from

    return opening_heights_from(house_answers_kept(source))


def openings_without_a_height(report):
    """How many openings of each kind have no height on the plans."""
    from pb_residential_heights_ceilings import opening_height_kind

    out = {}
    for page in report["pages"]:
        for o in ((page.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}).get("openings") or ():
            if not o.get("opening_height_mm"):
                kind = opening_height_kind(o.get("opening_category"))
                out[kind] = out.get(kind, 0) + 1
    return out


def windows_at_the_standard_height(report):
    """How many windows have no height on the plans and are taken at the standard one."""
    from pb_residential_heights_ceilings import window_height_is_assumed

    return sum(window_height_is_assumed(o) for page in report["pages"]
               for o in ((page.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}).get("openings") or ())


def _what_is_missing(st, report, source, key):
    """What the plans did not give, page by page, to read here or download."""
    if not hasattr(st, "expander") or not hasattr(st, "download_button"):
        return
    from pb_ordered_review_completeness import build_ordered_completeness_report, ordered_completeness_csv, ordered_completeness_pdf

    try:
        missing = build_ordered_completeness_report(report, source.digest, source_name=source.path.name)
    except ValueError:
        return
    with st.expander("What is missing from these plans"):
        st.dataframe(missing["issues"], use_container_width=True)
        st.download_button("Download the missing items (CSV)", ordered_completeness_csv(missing), file_name="plan-missing-items.csv",
                           mime="text/csv", key=f"ordered_completeness_csv_{key}")
        st.download_button("Download the missing items (PDF)", ordered_completeness_pdf(missing), file_name="plan-missing-items.pdf",
                           mime="application/pdf", key=f"ordered_completeness_pdf_{key}")


def _to_check(st, report, source, key):
    """At most five things to settle for the whole set, first on the screen. Returns the report with the settled rows marked."""
    from pb_plan_editor_ui import corrections_folder
    from pb_residential_electrical_counts import offer_to_count_again, render_counts_to_add, saved_counts, with_counts
    from pb_residential_review_questions import CHOICES, COUNTS, HEIGHTS, answer_to, review_questions, save_answer, saved_answers, with_answers

    folder = corrections_folder()
    report = with_counts(report, saved_counts(folder, source.digest))
    report = with_answers(report, saved_answers(folder, source.digest))
    asked = review_questions(report)
    if not hasattr(st, "expander") or not hasattr(st, "button"):
        return report
    offer_to_count_again(st, folder, source.digest, key)
    if not asked:
        st.success("Nothing is left to check on this plan.")
        return report
    st.write(f"**{len(asked)} thing{'s' if len(asked) > 1 else ''} to check**")
    for n, q in enumerate(asked, 1):
        with st.expander(f"{n}. {q['title']} (PDF page {', '.join(str(i + 1) for i in q['pages'])})", expanded=n == 1):
            st.write(q["what_to_do"])
            for reason in q["reasons"][:12]:
                st.caption(f"PDF page {reason['page_index'] + 1}: {reason['text']}")
            st.dataframe([{"PDF page": r["page_index"] + 1, "Item": r["item"], "Quantity": r["quantity"], "Unit": r["unit"]} for r in q["rows"]],
                         use_container_width=True, hide_index=True)
            if q["topic"] == CHOICES and any("wall tiles" in r["text"] for r in q["reasons"]) and hasattr(st, "number_input"):
                tile = float(st.number_input("Wall tile height in wet rooms (mm)", min_value=0.0, max_value=6000.0, value=0.0, step=50.0, key=f"usual_tile_{key}"))
                if tile >= 300.0 and st.button("Use this tile height", key=f"usual_tile_use_{key}"):
                    save_usual_heights({**usual_heights(), "wall_tile": tile})
                    with st.spinner("Measuring the tiles..."):
                        ordered_review_report(st.session_state, source, launch=True)
                    if hasattr(st, "rerun"):
                        st.rerun()
            if q["topic"] == COUNTS and render_counts_to_add(st, report, source.path, folder, source.digest, key):
                continue            # a count with items left out of it is not one to call right
            if q["topic"] != HEIGHTS and answer_to(q) and st.button("These are right", key=f"settled_{key}_{q['topic']}"):
                save_answer(folder, source.digest, q["topic"], answer_to(q))
                if hasattr(st, "rerun"):
                    st.rerun()
    return report


def pages_without_a_wall_height(report):
    """Pages whose walls are held only because no height is printed, in page order."""
    out = []
    for page in report["pages"]:
        review = page.get("residential_review") or {}
        walls = ((review.get("unified_nine_trade_takeoff") or {}).get("measurements") or {}).get("wall_measurements")
        if page["status"] == "CANDIDATE" and walls is not None and walls.get("total_net_wall_area_m2") is None:
            out.append(page["page_index"])
    return out


def ordered_review_report(session, source, *, launch=False, refresh=False, progress=lambda _: None):
    """Lookup first, compute only on explicit launch; refresh is intentional.

    Cache immutable JSON, not shared mutable objects, and never cache a
    raised failure. A review abstention is a result, not an invitation to
    launch a different detector.
    """
    if sha256(source.path.read_bytes()).hexdigest() != source.digest:
        raise ValueError("Original PDF changed since review selection.")
    cache = _session_cache(session)
    from pb_residential_heights_ceilings import ANY_PAGE
    usual = usual_heights()
    typed = {**({ANY_PAGE: usual.pop("wall")} if "wall" in usual else {}), **entered_wall_heights(source)}
    typed_openings = {**usual, **entered_opening_heights(source)}
    from pb_plan_editor_ui import corrections_kept
    put_right = corrections_kept(source.digest)
    from pb_imperial_sheets import plans_from
    answered = {k: v for k, v in house_answers_kept(source).items() if k in ("roof_shape", "roof_pitch_deg", "eaves_mm", "outside_walls", "plan_page") or k.startswith("mm_per_pt.")}
    key = source.cache_key("ordered-document-review" + (f"-country:{region_now().code}" if region_now().code != "AU" else "") + "".join(f"-{p}:{h:g}" for p, h in [*sorted(typed.items()), *sorted(typed_openings.items())])
                           + (f"-plan:{sha256(json.dumps(put_right, sort_keys=True).encode()).hexdigest()[:16]}" if put_right else "")
                           + (f"-house:{json.dumps(answered, sort_keys=True)}" if answered else ""))
    if refresh:
        if not launch:
            raise ValueError("Refresh requires an explicit ordered review launch.")
        cache.release_source_runtime_memory(source_sha256=source.digest)
        from pb_page_traces_kept import forget
        forget()          # asked for from scratch
    else:
        saved = cache.get(key)
        if saved is not None:
            from pb_strict_evidence_json import parse_strict_evidence_json
            decoded = parse_strict_evidence_json(saved.decode("utf-8"))
            if not isinstance(decoded, dict):
                raise ValueError("Invalid ordered geometry report.")
            return _validated_candidate_report(decoded, source)
    if not launch:
        return None
    from pb_residential_heights_ceilings import opening_heights_entered, wall_heights_entered
    from pb_geometry_fixed_wall_pipeline import floor_plans_named
    from pb_plan_questions import house_answers, scales_from
    from pb_residential_scale_unprinted import scales_given
    from pb_residential_plan_corrections import plan_corrections
    from pb_residential_complete_trades import wall_tile_height_entered
    from pb_residential_upper_slabs import THICKNESS_KEY, upper_slab_thickness_entered
    with (_ONE_AT_A_TIME, plans_from(region_now().code), wall_heights_entered(typed), opening_heights_entered(typed_openings), plan_corrections(put_right),
          wall_tile_height_entered(typed_openings.get("wall_tile")), upper_slab_thickness_entered(typed_openings.get(THICKNESS_KEY)), house_answers(answered),
          scales_given(scales_from(answered)), floor_plans_named([int(answered["plan_page"]) - 1] if "plan_page" in answered else ())):
        result = _validated_candidate_report(
            _with_kept_readings(run_ordered_geometry)(source.path, expected_source_sha256=source.digest, progress=progress),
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
        from pb_sheet_orientation import drawn_upright

        with fitz.open(stream=drawn_upright(payload, report), filetype="pdf") as doc:
            if colour_coded:
                return render_colour_coded_trace_overlay(doc[page_index], page)
            return render_fixed_regions(doc[page_index], page)
    return cache.get_or_compute(key, render)


@lru_cache(maxsize=16)
def _sheet_names_of(path, digest):
    from pb_sheet_names import sheet_names

    with fitz.open(path) as doc:
        return sheet_names([doc[i] for i in range(len(doc))])


def printed_sheet_names(source):
    """The name printed on each sheet, by page index."""
    try:
        return dict(_sheet_names_of(str(source.path), source.digest))
    except (RuntimeError, ValueError, OSError):
        return {}


def _words(value):
    return str(value or "").replace("_", " ").strip().capitalize()


def no_floor_plan_message(path):
    """Why nothing was measured, and what to do: a set of scanned pictures reads differently from a set with no floor plan."""
    with fitz.open(path) as doc:
        scanned = [i + 1 for i in range(len(doc)) if doc[i].get_images() and not doc[i].get_drawings()]   # a scan may carry hidden read text
        total = len(doc)
    if scanned and len(scanned) * 2 >= total:
        return (f"Nothing was measured. {len(scanned)} of the {total} pages are scanned pictures, not drawings the app can measure. "
                "Ask the designer for the original PDF, exported from their drawing program, and upload that.")
    return ("Nothing was measured, because no floor plan was found in this file. "
            "Check that it includes the floor plan sheets, each with its title and scale, and upload the full set.")


def ordered_audit_picture(session, source, report, page_index, item, close_up):
    """One measured item lit up on its own page of the original drawing."""
    from pb_residential_audit_view import draw_item
    from pb_sheet_orientation import drawn_upright

    payload = source.path.read_bytes()
    if sha256(payload).hexdigest() != source.digest:
        raise ValueError("Original PDF changed since review selection.")
    what = sha256(json.dumps([item, bool(close_up)], sort_keys=True).encode()).hexdigest()

    def draw():
        with fitz.open(stream=drawn_upright(payload, report), filetype="pdf") as doc:
            return draw_item(doc[page_index], item, close_up=close_up)
    return _session_cache(session).get_or_compute(source.cache_key("ordered-audit-item-" + what, page_index), draw)


def _picture_under_the_house(source, report, design):
    """The plan to lay under the 3D house. The house is published without it rather than not at all."""
    from pb_plan_picture_for_the_editor import plan_pictures

    try:
        return plan_pictures(source.path.read_bytes(), report, design)
    except (OSError, ValueError, KeyError, RuntimeError):
        return None


def _import_rates(st, company_db, saved_rb, key):
    """A price list read, checked on screen, then saved for this company only."""
    from pb_company_ratebook import changes_from, import_history, price_list_template, read_price_list, save_price_list

    with st.expander("Import rates, waste and margins (CSV or Excel)"):
        st.caption("Only your company sees these rates. Download the current list, change it, and import it back, or use a supplier's own list.")
        st.download_button("Download your current rates (CSV)", price_list_template(company_db), file_name="company-rates.csv", mime="text/csv",
                           key=f"company_rates_template_{key}")
        given = st.file_uploader("Price list", type=["csv", "xlsx"], key=f"ordered_sup_upload_{key}")
        if given is not None:
            try:
                read = read_price_list(given.getvalue(), given.name, supplier=st.text_input("Supplier (optional)", key=f"company_rates_supplier_{key}"))
            except ValueError as exc:
                st.error(str(exc))
                read = None
            if read and read["problems"]:
                st.warning(f"{len(read['problems'])} rows will not be used:")
                st.dataframe(read["problems"], hide_index=True, use_container_width=True)
            if read and (read["rates"] or read["margin_pct"] is not None):
                st.dataframe(changes_from(read, saved_rb), hide_index=True, use_container_width=True)
                if read["margin_pct"] is not None:
                    st.write(f"Margin on the whole job: {saved_rb.get('margin_pct', 0.0):g}% now, {read['margin_pct']:g}% after import")
                if st.button(f"Save {len(read['rates'])} rates for my company", key=f"ordered_sup_apply_{key}"):
                    st.success(f"Saved {save_price_list(company_db, read)} rates.")
                    st.rerun()
            elif read:
                st.info("Nothing in that file can be used.")
        past = import_history(company_db)
        if past:
            st.caption("Past imports")
            st.dataframe(past, hide_index=True, use_container_width=True)


def _editor(st, source, report, page, key):
    from pb_plan_editor_ui import render_plan_editor

    def read_again():
        with st.spinner("Measuring again with your changes..."):
            ordered_review_report(st.session_state, source, launch=True)
        if hasattr(st, "rerun"):
            st.rerun()
    render_plan_editor(st, source, report, page, key=key, read_again=read_again)


def render_plan_to_put_right(st, *, path, workspace_id, document_id, registered_sha, page_index):
    """The take-off's own reading of one sheet, to be put right by clicking on the plan."""
    try:
        source = registered_review_source(path, workspace_id=workspace_id, document_id=document_id, registered_sha=registered_sha)
        report = ordered_review_report(st.session_state, source)
        if report is None:
            st.info("The plan has not been measured yet in this session.")
            if not st.button("Measure this plan", type="primary", key=f"plan_fix_measure_{workspace_id}_{document_id}"):
                return
            from pb_whole_building_ui import ReadingProgress
            live = ReadingProgress(st, f"fix_{workspace_id}_{document_id}")
            with st.spinner("Reading the plan..."):
                report = ordered_review_report(st.session_state, source, launch=True, progress=live)
            live.done()
        pages = [p for p in report["pages"] if p["page_index"] == page_index and p["status"] == "CANDIDATE"]
        if not pages:
            measured = sorted({p["page_index"] + 1 for p in report["pages"] if p["status"] == "CANDIDATE"})
            st.info("This sheet is not measured as a floor plan." + (f" Pick PDF page {', '.join(map(str, measured))} to see the plan." if measured else ""))
            return
        for n, page in enumerate(pages):
            _editor(st, source, report, page, f"{workspace_id}_{document_id}_{page_index}_{n}")
    except (OSError, ValueError, RuntimeError) as exc:
        st.error(f"The plan could not be shown: {exc}")


def render_ordered_geometry_review(st, *, path, workspace_id, document_id, registered_sha,
                                   selected_page_index, on_load_to_workspace=None):
    """Ordered review does not enter the old guided/quantity/VR UI path."""
    st.caption("Original-source residential geometry review. Quantities and costing are not authorised.")
    try:
        source = registered_review_source(path, workspace_id=workspace_id, document_id=document_id,
                                          registered_sha=registered_sha)
        render_usual_heights(st, f"{workspace_id}_{document_id}")
        report = ordered_review_report(st.session_state, source)
        if st.button("Run ordered geometry" if report is None else "Refresh ordered geometry",
                     key=f"ordered_review_run_{workspace_id}_{document_id}"):
            from pb_whole_building_ui import ReadingProgress
            live = ReadingProgress(st, f"{workspace_id}_{document_id}")
            with st.spinner("Running ordered source geometry..."):
                report = ordered_review_report(st.session_state, source, launch=True,
                                               refresh=report is not None,
                                               progress=live)
            live.done()
        if report is None:
            st.info("Run the review once. Changing pages will reuse the same document result.")
            return
        show_rooms_of(report)
        _names=printed_sheet_names(source)
        # the reading also takes titles off scans, which the quick look does not
        _names.update({s["page_index"]: s["page_title"] for s in (report.get("drawing_set_registration") or {}).get("sheets") or () if s.get("page_title")})
        st.dataframe([{"PDF page": row["page_index"]+1, "Sheet": _names.get(row["page_index"]) or "No name printed",
                       "Kind of sheet": sheet_type(_names.get(row["page_index"])) or _words(row["classification"]),
                       "Used for": "Measured as a floor plan" if row.get("selected") else "Notes, heights and sizes"}
                      for row in report["page_selection"]], use_container_width=True, hide_index=True)
        if not report["pages"]:
            st.warning(no_floor_plan_message(source.path))
            from pb_residential_footings import footings_listed
            listed = footings_listed(str(source.path), source.digest)
            if listed:       # an engineer's set, uploaded on its own
                st.subheader("Footings in this set")
                st.caption("Read from the footing schedule, notes or legend. They are not in a priced quote.")
                st.dataframe([dict(r) for r in listed], use_container_width=True, hide_index=True)
        from pb_plan_questions import render_questions, render_share, save_house_answers
        render_share(st,report["pages"])
        _said=render_questions(st,report,house_answers_kept(source),f"{workspace_id}_{document_id}")
        if _said is not None:
            from pb_plan_editor_ui import corrections_folder
            save_house_answers(corrections_folder(),source.digest,_said)
            with st.spinner("Filling in the house..."):
                report=ordered_review_report(st.session_state,source,launch=True,progress=lambda _: None)
            if hasattr(st,"rerun"): st.rerun()
        report=_to_check(st,report,source,f"{workspace_id}_{document_id}")
        candidates = [p["page_index"] for p in report["pages"] if p["status"] == "CANDIDATE"]
        if candidates:      # the plan to click on comes straight after what there is to check
            # Even when the manually selected drawing is an elevation, display
            # the actual automatically selected floor plan, not an elevation trace.
            chosen = st.selectbox("Reviewed floor plan", candidates,
                                  index=candidates.index(selected_page_index) if selected_page_index in candidates else 0,
                                  format_func=lambda n:f"PDF page {n+1}",
                                  key=f"ordered_review_sheet_{workspace_id}_{document_id}_{source.digest}")
            for _n, _plan in enumerate(p for p in report["pages"] if p["page_index"] == chosen and p["status"] == "CANDIDATE" and p.get("residential_review")):
                _editor(st, source, report, _plan, f"ordered_{workspace_id}_{document_id}_{chosen}_{_n}")
        ms = report.get("multistorey_rollup") or {}
        if ms.get("is_multistorey"):
            st.info(
                f"Multi-storey building detected ({ms['storey_count']} floor levels"
                + (" · stairs detected" if ms.get("stairs_detected") else "")
                + (" · balconies detected" if ms.get("balconies_detected") else "")
                + f") · Combined Total (Inc GST): ${ms.get('combined_grand_total_inc_gst', 0.0):,.2f} AUD"
            )
            st.dataframe(ms.get("levels") or [], use_container_width=True)
        from pb_residential_takeoff_schedule import building_summary, building_totals, summary_csv
        _by_page=[(p["page_index"],((p.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}).get("schedule")) for p in report["pages"] if not p.get("already_drawn_on")]
        _schedules,_unread=[s for _i,s in _by_page if s],[i for i,s in _by_page if not s]
        if _schedules:
            st.write("**Building totals**")
            st.dataframe([{k:v for k,v in row.items() if k!="key"} for row in building_totals(_schedules,_unread)], use_container_width=True)
            if len(_schedules)>1 and hasattr(st,"expander"):
                _named={p["page_index"]:str((p.get("sheet_title") or "")).strip() for p in report["pages"]}
                _summary=building_summary(_schedules,[_named.get(i) or f"PDF page {i+1}" for i,s in _by_page if s],_unread)
                with st.expander("Every total, storey by storey"):
                    st.dataframe(_summary,use_container_width=True,hide_index=True)
                    if hasattr(st,"download_button"):
                        st.download_button("Download the building summary (CSV)",summary_csv(_summary),"building_summary.csv","text/csv",key=f"building_summary_{workspace_id}_{document_id}")
            _twice=[p for p in report["pages"] if p.get("already_drawn_on")]
            if _twice:
                st.caption("Left out of the building totals, so no floor is counted twice: "+", ".join(
                    f"PDF page {p['page_index']+1} ("+("the plan of one flat" if p["already_drawn_on"]["reason"]=="plan_of_one_flat"
                    else f"another version of the plan on PDF page {p['already_drawn_on']['page_index']+1}" if p["already_drawn_on"]["reason"]=="another_version"
                    else f"the same flats as PDF page {p['already_drawn_on']['page_index']+1}")+")" for p in _twice)+".")
            _costs=[(p["page_index"],((p["residential_review"].get("unified_nine_trade_takeoff") or {}).get("live_trade_costing") or p["residential_review"].get("live_trade_costing")))
                    for p in report["pages"] if p.get("residential_review") and not p.get("already_drawn_on")]
            from pb_residential_roof_exterior_costing import cost_for_levels
            _drawn_for={i:(s or {}).get("levels_on_this_plan") or () for i,s in _by_page}
            _costs=[(i,cost_for_levels(c,_drawn_for.get(i,())) if c else c) for i,c in _costs]
            if callable(on_load_to_workspace) and hasattr(st,"button") and st.button(
                    "Put this take-off in the job schedule",type="primary",key=f"ordered_load_all_{workspace_id}_{document_id}"):
                _n=sum(on_load_to_workspace(cost,int(i)+1) for i,cost in _costs if cost and any(float(l.get("quantity") or 0)>0 for l in cost.get("lines") or ()))
                st.success(f"{_n} rows are in the job schedule, one set for each plan page. They are for review, and replaced the first-look drafts.")
        from pb_whole_building_ui import render_whole_building
        render_whole_building(st,source,report,job=str(workspace_id),name=Path(str(path)).stem,key=f"{workspace_id}_{document_id}",
                              project_meta={"project_name":f"PR-{workspace_id}","job_no":f"PR-{workspace_id}","source_sha256":str(source.digest)})
        _what_is_missing(st,report,source,f"{workspace_id}_{document_id}")
        for page in report["pages"]:
            st.write(f"PDF page {page['page_index']+1}: {page['status']}")
            _levels=(((page.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}).get("schedule") or {}).get("levels_on_this_plan") or ()
            if len(_levels)>1: st.info(f"This plan is drawn for levels {', '.join(map(str,_levels))}. The rows below are for one level; the building totals and the job schedule count it {len(_levels)} times.")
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
                        from pb_residential_takeoff_schedule import ALL_TRADES, build_takeoff_schedule, display_rows
                        schedule = nine_trade.get("schedule") or build_takeoff_schedule(nine_trade)
                        trade = "All trades"
                        if hasattr(st, "selectbox"):
                            trade = st.selectbox("Show the take-off for", ["All trades", *ALL_TRADES],
                                                 key=f"ordered_trade_{workspace_id}_{document_id}_{page['page_index']}")
                        only = trade if trade in ALL_TRADES else None
                        st.caption("Each surface is counted once. \"Part of\" rows add up to their total; \"Same surface as\" rows are another trade's work on it. For review, not authorised.")
                        st.dataframe(display_rows(schedule, only), use_container_width=True, hide_index=True)
                        failed = [c for c in schedule["checks"] if not c["passed"]]
                        if failed:
                            st.warning("Check these before using the totals: " + "; ".join(f"{c['check']} (out by {abs(c['difference']):g} {c['unit']})" for c in failed))
                        else:
                            st.caption(f"All {len(schedule['checks'])} checks passed: every total equals its parts and no two rooms overlap.")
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
                        by_room = (nine_trade.get("complete_trades") or {}).get("tiles_by_room") or []
                        if by_room:
                            st.caption("Wet rooms one by one. An empty wall tile figure means the plans do not say how far that room is tiled:")
                            st.dataframe([{"Room": r["room"], "Floor membrane (m²)": r["floor_membrane_m2"], "Shower membrane (m²)": r["shower_membrane_m2"], "Turn-up (lm)": r["upturn_lm"],
                                           "Floor tiles (m²)": r["floor_tiles_m2"], "Wall tiles (m²)": r["wall_tiles_m2"], "Tiles, 10% waste (No.)": r.get("tiles_no"),
                                           "Adhesive (20 kg bags)": r.get("adhesive_20kg_bags"), "Grout (kg)": r.get("grout_kg")} for r in by_room],
                                         use_container_width=True, hide_index=True)
                        from pb_residential_outside_works import finishes_by_room
                        if by_room := finishes_by_room(nine_trade.get("measurements") or {}):
                            st.caption("Finishes room by room, with 2400 x 1200 plasterboard sheets and 10% for waste:")
                            st.dataframe([{"Room": r["room"], "Floor finish": r["floor_finish"], "Floor m²": r["floor_m2"], "Ceiling m²": r["ceiling_m2"], "Wall m²": r["wall_m2"],
                                           "Wall sheets": r["wall_sheets"], "Ceiling sheets": r["ceiling_sheets"]} for r in by_room], use_container_width=True, hide_index=True)
                        works = (nine_trade.get("complete_trades") or {}).get("outside_works") or {}
                        if works.get("elevations"):
                            st.caption("Wall materials named on each elevation:")
                            st.dataframe([{"Elevation": e["elevation"], "PDF page": e["page"], "Materials": ", ".join(e["materials"])} for e in works["elevations"]], use_container_width=True, hide_index=True)
                        if works.get("rated"):
                            st.caption("Fire and acoustic ratings printed on the plans. Price these walls and ceilings on their own:")
                            st.dataframe([{"What it says": r["says"], "PDF pages": ", ".join(map(str, r["pages"]))} for r in works["rated"]], use_container_width=True, hide_index=True)
                        points = ((nine_trade.get("complete_trades") or {}).get("services") or {}).get("points_by_room") or []
                        if points:
                            st.caption("Electrical points by room, each given to the nearest room name on the electrical plan:")
                            st.dataframe([{"Room": r["room"], "Points": r["total"], "What they are": ", ".join(f"{n} {k}" for k, n in r["points"].items())} for r in points],
                                         use_container_width=True, hide_index=True)
                        from pb_residential_heights_ceilings import opening_height_is_assumed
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
                                        "Height from": "Standard, not on the plans" if opening_height_is_assumed(o) else "",
                                    }
                                    for o in audit_ops
                                ],
                                use_container_width=True,
                            )
                        live_cost = nine_trade.get("live_trade_costing") or evidence.get("live_trade_costing") or {}
                        if live_cost.get("lines"):
                            from pb_residential_ratebook_store import (
                                get_estimator_signoff,
                                list_estimator_review_actions,
                                load_saved_ratebook,
                                record_estimator_review_action,
                                record_estimator_signoff,
                            )
                            from pb_ordered_review_security import review_fingerprint, review_scope, scoped_ratebook_path
                            import os
                            _sess_user = st.session_state.get("planreader_user") if hasattr(st, "session_state") else {}
                            scope = review_scope(_sess_user or {}, configured_company=os.environ.get("PLANREADER_COMPANY_ID"))
                            scoped_db = scoped_ratebook_path(scope) if scope else None
                            from pb_company_ratebook import company_ratebook_path, save_rates
                            company_db = company_ratebook_path(scope) if scope else None
                            saved_rb = load_saved_ratebook(db_path=company_db) if company_db else {}
                            if scoped_db and not saved_rb["rate_overrides"]:
                                saved_rb = load_saved_ratebook(db_path=scoped_db)      # rates saved before companies had their own book
                            if not scoped_db:
                                st.caption("Persistent pricing and review acknowledgement require an authenticated estimator and company scope. Sign in with a company login to save or import rates.")
                            st.caption("Live Editable Trade Costing (AUD — edit any Unit Rate; save as Company Ratebook to persist across jobs):")
                            margin_pct = float(saved_rb.get("margin_pct", 0.0))
                            gst_pct = tax_rate(saved_rb.get("gst_pct"))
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
                            if region_now().code != "AU":
                                st.info(f"PlanReader has no {region_now().name} prices yet. Lines stay at 0 until you enter your own rates. {region_now().tax_note}")
                            edit_rows = [
                                {
                                    "rate_key": ln["rate_key"],
                                    "Item": ln["item"],
                                    "Qty": measure(ln["quantity"], ln["unit"])[0],
                                    "Unit": measure(ln["quantity"], ln["unit"])[1],
                                    "Rate (AUD)": to_local_rate(overrides.get(ln["rate_key"], ln["unit_rate"]), ln["unit"]),
                                    "Total (AUD)": ln["line_total"],
                                }
                                for ln in live_cost["lines"]
                            ]
                            if hasattr(st, "data_editor"):
                                edited = st.data_editor(
                                    edit_rows,
                                    column_config={k: say(k) for k in ("Rate (AUD)", "Total (AUD)")},
                                    disabled=["rate_key", "Item", "Qty", "Unit", "Total (AUD)"],
                                    hide_index=True,
                                    use_container_width=True,
                                    key=f"ordered_cost_editor_{workspace_id}_{document_id}_{page['page_index']}",
                                )
                                for er in edited or ():
                                    rk = er.get("rate_key")
                                    rv = er.get("Rate (AUD)")
                                    was = next((ln for ln in live_cost["lines"] if ln["rate_key"] == rk), None)
                                    if was and isinstance(rv, (int, float)) and rv >= 0:
                                        kept_rate = overrides.get(rk, was["unit_rate"])
                                        overrides[str(rk)] = kept_rate if rv == to_local_rate(kept_rate, was["unit"]) else float(metric_rate(rv, was["unit"]))
                            else:
                                st.dataframe(edit_rows, use_container_width=True)
                            live_cost = compute_live_trade_costing(
                                nine_trade,
                                roof_exterior=nine_trade.get("roof_and_exterior") or evidence.get("roof_and_exterior"),
                                complete_trades=nine_trade.get("complete_trades") or evidence.get("complete_trades"),
                                rate_overrides=overrides,
                                lms_splits=saved_rb.get("lms_splits"),
                                margin_pct=margin_pct,
                                gst_pct=gst_pct,
                            )
                            st.write(
                                f"**Subtotal (Ex GST):** ${live_cost['subtotal_ex_gst']:,.2f} · "
                                f"**Margin ({live_cost['margin_pct']:.0f}%):** ${live_cost['margin_amount']:,.2f} · "
                                f"**GST ({live_cost['gst_pct']:.0f}%):** ${live_cost['gst_amount']:,.2f} · "
                                f"**Grand Total (Inc GST):** ${live_cost['grand_total_inc_gst']:,.2f} AUD"
                            )
                            if company_db and hasattr(st, "button"):
                                if st.button("Save these rates for my company", key=f"ordered_save_rb_{workspace_id}_{document_id}_{page['page_index']}"):
                                    known_rates = {ln["rate_key"]: ln["unit_rate"] for ln in (nine_trade.get("live_trade_costing") or evidence.get("live_trade_costing") or {})["lines"]}
                                    kept = {k: {**((saved_rb.get("lms_splits") or {}).get(k) or {}), "unit_rate": v} for k, v in overrides.items()
                                            if k in (saved_rb.get("rate_overrides") or {}) or v != known_rates.get(k)}
                                    for k, row in kept.items():
                                        if row["unit_rate"] != (saved_rb.get("rate_overrides") or {}).get(k):
                                            row.update(labour_rate=None, material_rate=None, subcontract_rate=None)
                                    n_saved = save_rates(company_db, kept, settings={"margin_pct": margin_pct, "gst_pct": gst_pct, "stud_spacing_override_mm": stud_override})
                                    st.success(f"Saved {n_saved} rates, {margin_pct:g}% margin and {gst_pct:g}% GST for your company.")
                            if company_db and hasattr(st, "file_uploader") and hasattr(st, "expander"):
                                _import_rates(st, company_db, saved_rb, f"{workspace_id}_{document_id}_{page['page_index']}")
                            # Ordered geometry remains provisional; acknowledgement binds exact SHA + costing fingerprint and never approves a firm quote.
                            signoff: dict[str, Any] = {"status": "REVIEW_ONLY", "approved_for_quote": False}
                            if scoped_db:
                                try:
                                    fingerprint = review_fingerprint(
                                        document_id=document_id,
                                        workspace_id=workspace_id,
                                        page_index=page["page_index"],
                                        source_sha=str(source.digest),
                                        wall_sha=str(page.get("wall_inventory_sha256") or ""),
                                        costing=live_cost,
                                    )
                                except (ValueError, TypeError):
                                    fingerprint = None
                                if fingerprint:
                                    signoff = get_estimator_signoff(
                                        source_sha256=str(source.digest),
                                        wall_inventory_sha256=fingerprint,
                                        company_id=scope[0],
                                        user_id=scope[1],
                                        db_path=scoped_db,
                                    )
                                    acknowledged = bool(signoff.get("approved_for_quote"))
                                    if acknowledged:
                                        st.success("Estimator acknowledgement recorded for this exact review; commercial publication remains blocked.")
                                    if hasattr(st, "button") and st.button(
                                        "Revoke Review Acknowledgement" if acknowledged else "Acknowledge Provisional Review",
                                        key=f"ordered_signoff_{workspace_id}_{document_id}_{page['page_index']}",
                                    ):
                                        record_estimator_signoff(
                                            source_sha256=str(source.digest),
                                            wall_inventory_sha256=fingerprint,
                                            estimator_name=scope[2],
                                            approved=not acknowledged,
                                            notes="review acknowledgement only; never quote authority",
                                            company_id=scope[0],
                                            user_id=scope[1],
                                            db_path=scoped_db,
                                        )
                                        st.success("Updated provisional review acknowledgement.")
                            if callable(on_load_to_workspace) and hasattr(st, "button"):
                                if st.button(
                                    "Load provisional rows into Workspace Take-off Schedule",
                                    type="primary",
                                    key=f"ordered_load_ws_{workspace_id}_{document_id}_{page['page_index']}",
                                ):
                                    loaded_count = on_load_to_workspace(cost_for_levels(live_cost, _levels), int(page["page_index"]) + 1)
                                    st.success(
                                        f"Loaded {loaded_count} provisional trade rows into the Workspace Take-off Schedule for review only."
                                    )
                            if hasattr(st, "download_button"):
                                st.download_button(
                                    "Download Priced Trade Costing BOQ (CSV)",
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
                                    assumed_wall_height_message,
                                    build_multistorey_vr_design_from_ordered_geometry,
                                    build_vr_editable_design_from_ordered_geometry,
                                    build_vr_scene_manifest_from_ordered_geometry,
                                    takeoff_reference,
                                )
                                from pb_residential_storeys_on_one_sheet import each_storey
                                _vr_pages = each_storey(page)          # two storeys drawn beside each other stand one on the other
                                _vr_manifest = build_vr_scene_manifest_from_ordered_geometry(
                                    _vr_pages[0],
                                    workspace_id=f"ws-{workspace_id}",
                                    project_id=f"PR-{workspace_id}",
                                    for_editable_overlay=True,
                                )
                                _vr_design = (build_multistorey_vr_design_from_ordered_geometry({**report, "pages": _vr_pages}, _vr_manifest) if len(_vr_pages) > 1
                                              else build_vr_editable_design_from_ordered_geometry(page, _vr_manifest))
                                _vr_manifest["takeoffReference"] = {"storeys": takeoff_reference(_vr_pages)["storeys"][:len(_vr_pages)]}
                                from pb_plan_questions import share_from_the_plan
                                _vr_manifest["readFromPlan"] = share_from_the_plan([page])
                                from pb_plan_pages_for_the_editor import plan_pages_for_the_editor
                                _vr_manifest["planPages"] = plan_pages_for_the_editor(report, _vr_pages, _vr_design)
                                _vr_sum = _vr_design.get("orderedGeometrySummary") or {}
                                _vr_ready = bool(_vr_design["geometry"]["walls"])
                                if not _vr_ready:
                                    st.warning("The 3D house is not ready. No rooms or walls could be placed for this plan.")
                                else: st.caption(
                                    f"3D/VR Model Ready: {_vr_sum.get('exteriorWalls', 0)} exterior walls · "
                                    f"{_vr_sum.get('internalWalls', 0)} internal walls · "
                                    f"{_vr_sum.get('doors', 0)} doors · {_vr_sum.get('windows', 0)} windows · "
                                    f"{_vr_sum.get('roomCeilings', 0)} ceilings ({_vr_sum.get('rakedCeilings', 0)} raked) · "
                                    f"{_vr_sum.get('placedFixtures', 0)} fixtures · {_vr_sum.get('placedDownlights', 0)} downlights · "
                                    f"{_vr_sum.get('roofMode', 'off')} roof ({_vr_sum.get('roofPitchDeg') or 'n/a'}°)"
                                )
                                if _vr_ready and (_assumed := assumed_wall_height_message([page])):
                                    st.warning(_assumed)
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
                                from pb_company_plan import vr_not_included
                                if no_vr := vr_not_included(st):
                                    st.info(no_vr)
                                elif _vr_ready and hasattr(st, "button") and st.button(
                                    "Publish & Launch in Live 3D / Quest 3 VR",
                                    key=f"ordered_vr_publish_{workspace_id}_{document_id}_{page['page_index']}",
                                ):
                                    from pb_vr_local_suite_server import make_qr_badge_svg, publish_workspace_to_local_vr
                                    _company_id = st.session_state.get("company_id") if hasattr(st, "session_state") else None
                                    _pub = publish_workspace_to_local_vr(
                                        f"ws-{workspace_id}",
                                        manifest=_vr_manifest,
                                        design_draft=_vr_design,
                                        base_live_costing=live_cost,
                                        organization_id=_company_id,
                                        plan_picture=_picture_under_the_house(source, report, _vr_design),
                                    )
                                    st.success(
                                        f"Published to live VR server! Desktop: {_pub['desktop_url']} | "
                                        f"Quest 3 VR: {_pub['quest3_url']} | Client Walkthrough: {_pub['quest3_client_url']}"
                                    )
                                    if hasattr(st, "markdown"):
                                        st.markdown(make_qr_badge_svg(_pub["quest3_url"]), unsafe_allow_html=True)
                            except Exception as _vr_error:
                                st.warning(f"The 3D house could not be made: {_vr_error}")
                            # Phase C (T61-T66) Commercial Exports: Branded Quote PDF, Trade RFQs ZIP, Formula Excel BOQ, Audit PDF, Options & Accounting
                            try:
                                from pb_residential_commercial_outputs import (
                                    compare_finish_options,
                                    export_accounting_connectors,
                                    export_formula_boq_xlsx,
                                    generate_client_quote_pdf,
                                    generate_subcontractor_rfq_packs,
                                    generate_visual_audit_evidence_pdf,
                                )
                                _deep = evidence.get("deep_trades") or {}
                                _p_meta = {
                                    "project_name": f"PR-{workspace_id} (Page {page['page_index']+1})",
                                    "job_no": f"PR-{workspace_id}",
                                    "source_sha256": str(source.digest),
                                }
                                if live_cost and live_cost.get("lines"):
                                    st.download_button(
                                        "Download Branded Client Quote (PDF)",
                                        data=generate_client_quote_pdf(live_cost, project_meta=_p_meta, company_profile=saved_rb,
                                                                       signoff=signoff,
                                                                       unresolved=int((nine_trade.get("schedule") or {}).get("rows_needing_review") or 0)),
                                        file_name=f"planreader_page_{page['page_index']+1}_client_quote.pdf",
                                        mime="application/pdf",
                                        key=f"ordered_quote_pdf_{workspace_id}_{document_id}_{page['page_index']}",
                                    )
                                    st.download_button(
                                        "Download Formula Excel BOQ (.xlsx)",
                                        data=export_formula_boq_xlsx(
                                            nine_trade, live_cost,
                                            purchasing_packs=_deep.get("material_purchasing_packs"),
                                            hardware_schedule=_deep.get("hardware_and_screens"),
                                            project_meta=_p_meta,
                                        ),
                                        file_name=f"planreader_page_{page['page_index']+1}_boq_formulas.xlsx",
                                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                        key=f"ordered_boq_xlsx_{workspace_id}_{document_id}_{page['page_index']}",
                                    )
                                    _rfq = generate_subcontractor_rfq_packs(
                                        live_cost,
                                        purchasing_packs=_deep.get("material_purchasing_packs"),
                                        project_meta=_p_meta,
                                        company_profile=saved_rb,
                                    )
                                    st.download_button(
                                        f"Download Subcontractor RFQ Packs ({_rfq['trade_package_count']} Trades · ZIP)",
                                        data=_rfq["zip_bytes"],
                                        file_name=f"planreader_page_{page['page_index']+1}_trade_rfqs.zip",
                                        mime="application/zip",
                                        key=f"ordered_rfq_zip_{workspace_id}_{document_id}_{page['page_index']}",
                                    )
                                    st.download_button(
                                        "Download Visual Audit Evidence Pack (PDF)",
                                        data=generate_visual_audit_evidence_pdf(
                                            page, project_meta=_p_meta,
                                            overlay_png_bytes=ordered_review_overlay(st.session_state, source, report, page["page_index"], colour_coded=True),
                                        ),
                                        file_name=f"planreader_page_{page['page_index']+1}_visual_audit.pdf",
                                        mime="application/pdf",
                                        key=f"ordered_audit_pdf_{workspace_id}_{document_id}_{page['page_index']}",
                                    )
                                    _acct = export_accounting_connectors(live_cost, project_meta=_p_meta)
                                    st.download_button(
                                        "Export to Buildxact (CSV)",
                                        data=_acct["buildxact_csv"],
                                        file_name=f"planreader_page_{page['page_index']+1}_buildxact.csv",
                                        mime="text/csv",
                                        key=f"ordered_bx_csv_{workspace_id}_{document_id}_{page['page_index']}",
                                    )
                                    st.download_button(
                                        "Export to Xero (CSV)",
                                        data=_acct["xero_csv"],
                                        file_name=f"planreader_page_{page['page_index']+1}_xero.csv",
                                        mime="text/csv",
                                        key=f"ordered_xero_csv_{workspace_id}_{document_id}_{page['page_index']}",
                                    )
                                    _opts = compare_finish_options(nine_trade, live_cost)
                                    if _opts.get("options") and hasattr(st, "expander"):
                                        with st.expander("Finish Options & Client Variations (Live AUD Delta)", expanded=False):
                                            st.dataframe(_opts["options"], use_container_width=True)
                            except Exception:
                                pass
                    checklist = evidence.get("discrepancy_review_checklist") or {}
                    if checklist.get("total_review_items"):
                        try:
                            from pb_residential_ratebook_store import (
                                list_estimator_review_actions as _list_rev,
                                record_estimator_review_action as _rec_rev,
                            )
                            from pb_ordered_review_security import review_scope as _rev_scope, scoped_ratebook_path as _rev_db_path
                            import os as _rev_os
                            _rev_user = st.session_state.get("planreader_user") if hasattr(st, "session_state") else {}
                            _rev_sc = _rev_scope(_rev_user or {}, configured_company=_rev_os.environ.get("PLANREADER_COMPANY_ID"))
                            _rev_db = _rev_db_path(_rev_sc) if _rev_sc else None
                            _saved_actions = _list_rev(source_sha256=str(source.digest), db_path=_rev_db) if _rev_db else {}
                        except Exception:
                            _saved_actions = {}
                            _rec_rev = None
                            _rev_db = None
                        _resolved_n = sum(1 for v in _saved_actions.values() if v.get("action") in ("confirmed", "dismissed"))
                        st.caption(
                            f"Owner review checklist: {checklist['total_review_items']} items "
                            f"({_resolved_n} confirmed/dismissed for this drawing revision)."
                        )
                        if hasattr(st, "expander") and checklist.get("items"):
                            with st.expander("1-Click Estimator Review Checklist (Confirm / Dismiss)", expanded=False):
                                for _idx, _item in enumerate(checklist.get("items") or ()):
                                    _ikey = f"p{page['page_index']}_{_item.get('category', 'item')}_{_idx}"
                                    _state = (_saved_actions.get(_ikey) or {}).get("action", "pending")
                                    st.write(f"[{_state.upper()}] **{_item.get('category')}**: {_item.get('detail')}")
                                    if _rec_rev and _rev_db and hasattr(st, "button") and hasattr(st, "columns"):
                                        _b1, _b2 = st.columns(2)
                                        if _b1.button("Confirm", key=f"rev_conf_{workspace_id}_{document_id}_{_ikey}"):
                                            _rec_rev(source_sha256=str(source.digest), item_key=_ikey, action="confirmed", db_path=_rev_db)
                                            st.success(f"Confirmed {_ikey}")
                                        if _b2.button("Dismiss", key=f"rev_dism_{workspace_id}_{document_id}_{_ikey}"):
                                            _rec_rev(source_sha256=str(source.digest), item_key=_ikey, action="dismissed", db_path=_rev_db)
                                            st.info(f"Dismissed {_ikey}")
                elif evidence.get("status")=="ABSTAINED":
                    st.caption("Additional residential evidence requires review.")


                st.write(f"{len(page['openings'])} aperture candidates · {len(page['regions'])} bounded regions · "
                         f"{len(page['unbound_labels'])} unresolved recognised labels")
                if page.get("review_only"):
                    st.warning("Raster topology review only: physical exterior and fixture classification remain unverified.")
            else:
                from pb_ordered_review_completeness import explain_processing_abstention
                reason=page.get("reason")
                st.warning(_NOT_MEASURED.get(str(reason)) or (explain_processing_abstention(reason) if reason else "Review required"))
        if not candidates:
            st.info("No accepted review candidates. No alternate detector was launched.")
            return
        row = next(p for p in report["pages"] if p["page_index"] == chosen)
        st.image(ordered_review_overlay(st.session_state, source, report, chosen), use_container_width=True)
        st.caption("Colour-coded trace overlay: Walls (blue) · Doors (green) · Windows (orange) · Openings (yellow) · Unmatched hashes (red-magenta)")
        st.image(ordered_review_overlay(st.session_state, source, report, chosen, colour_coded=True), use_container_width=True)
        from pb_residential_audit_view import render_audit_view
        render_audit_view(st, row, lambda item, close_up: ordered_audit_picture(st.session_state, source, report, chosen, item, close_up),
                          key=f"{workspace_id}_{document_id}_{chosen}")
        st.dataframe([{"Region": r["display_name"], "Review role": r["role"]}
                      for r in row["regions"]], use_container_width=True)
    except (ValueError, RuntimeError, OSError) as exc:
        st.error(f"Ordered geometry stopped: {exc}")
