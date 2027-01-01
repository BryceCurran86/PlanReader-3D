"""Source-classified floor-plan pages for physical wall/opening topology scope.

The live physical net-wall chain needs two different kinds of page:

* topology pages: sheets whose linework may be turned into wall candidates,
  openings, rooms and canonical objects; and
* evidence pages: sheets (typically elevations) that only supply cross-sheet
  registration and wall-height evidence.

Replaying the opening detector and canonical-object composition over every
selected sheet puts elevation, section, roof and detail linework into the same
object universe as the floor plan. This module classifies pages from SOURCE
evidence only, so a caller can name the topology pages without using filenames,
page numbers, coordinates, project names or database page labels:

* a title-block title bound to an explicit drawing-title field by the page-title
  authority, classified by the existing view classifier / page-type rules; or
* where a page has no bound title, an authoritative F.07 floor-plan viewport.

It never raises authority and publishes nothing. It narrows the topology scope
only with positive evidence on both sides: at least one selected page is
positively a floor plan AND at least one other selected page is positively
titled as a different drawing (that page is then evidence-only). A page with no
title or viewport evidence is never removed, and an unreadable source is never
narrowed, so the default remains the CURRENT behaviour. A separately proven
engineering detail sheet can be routed to evidence-only when at least one
other page remains available for topology, even in a structural-only set.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, replace
from hashlib import sha256
import re
from typing import Any, Iterable, Optional, Sequence

import pb_page_title_authority as title_authority
from pb_drawing_evidence_binding import DrawingViewClassifier, DrawingViewType
from pb_page_registration_v1225 import weighted_page_type
from pb_viewport_segmentation import ViewportSegmentationStatus, segment_page_viewports
from pb_shared_native_vector_inventory import once_per_page, page_text
from pb_page_lettering import page_lettering


SOURCE_FLOOR_PLAN_PAGE_SCOPE_SCHEMA_VERSION = "1.1.0"

FLOOR_PLAN_PAGE_BOUND_TITLE = "floor_plan_bound_title"
FLOOR_PLAN_PAGE_F07_VIEWPORT = "floor_plan_f07_viewport"
FLOOR_PLAN_PAGE_CORROBORATED_OCR_TITLE = "floor_plan_corroborated_ocr_title"
NOT_FLOOR_PLAN_PAGE_BOUND_TITLE = "not_floor_plan_bound_title"
NOT_FLOOR_PLAN_PAGE_CORROBORATED_OCR_TITLE = "not_floor_plan_corroborated_ocr_title"
NOT_FLOOR_PLAN_PAGE_DOCUMENT_HEADER = "not_floor_plan_document_header"
NOT_FLOOR_PLAN_PAGE_SCHEDULE_VIEWPORT = "not_floor_plan_schedule_viewport"
NOT_FLOOR_PLAN_PAGE_ENGINEERING_DETAIL = "not_floor_plan_engineering_detail"
FLOOR_PLAN_PAGE_DRAWN_TITLE = "floor_plan_drawn_title"
NOT_FLOOR_PLAN_PAGE_EXISTING_BUILDING = "not_floor_plan_existing_building"
UNPROVEN_FLOOR_PLAN_PAGE = "floor_plan_page_unproven"
UNREADABLE_FLOOR_PLAN_PAGE = "floor_plan_page_unreadable"

FLOOR_PLAN = "floor_plan"
NOT_FLOOR_PLAN = "not_floor_plan"
UNPROVEN = "unproven"

_MIN_TITLE_SCORE = 60.0
_MIN_PAGE_TYPE_CONFIDENCE = 60
_TITLE_SPLIT_RE = re.compile(r"\s*(?:&|/|\+|,|;|\band\b)\s*", re.IGNORECASE)
_HEADER_TOP_FRACTION = 0.25

# Generic administrative register / transmittal document headers that appear at
# the top of standalone non-plan sheets lacking an architectural title block.
_NON_PLAN_REGISTER_HEADER_PATTERNS = (
    re.compile(r"\b(?:document|drawing)\s+transmittal\b", re.IGNORECASE),
    re.compile(r"\btransmittal\b", re.IGNORECASE),
    re.compile(
        r"\b(?:drawing|document|sheet|issue)\s+(?:register|list|index|schedule)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\btable\s+of\s+contents\b", re.IGNORECASE),
)
_FLOOR_PLAN_HEADER_GUARD_RE = re.compile(r"\bfloor\s+plan\b", re.IGNORECASE)

# Room-area cross-view support must be plan-like source evidence rather than
# every positively non-floor-plan sheet. These roles are generic architectural
# drawing titles: they commonly repeat room labels and plan dimensions while
# schedules/specifications/roof/details/elevations do not establish horizontal
# room extents. Missing/unknown titles remain fail-closed and are not promoted.
_ROOM_AREA_SUPPORT_TITLE_PATTERNS = (
    re.compile(r"\breflected\s+ceiling\s+plan\b", re.IGNORECASE),
    re.compile(r"\bceiling\s+plan\b", re.IGNORECASE),
    re.compile(
        r"\b(?:floor\s+)?finish(?:es)?\s*(?:(?:&|and|/|\+)\s*)?"
        r"partition(?:s)?\s+plan\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bfloor\s+finish(?:es)?\s+plan\b", re.IGNORECASE),
    re.compile(r"\bpartition(?:s)?\s+plan\b", re.IGNORECASE),
)


def _is_room_area_support_title(title: object) -> bool:
    clean = " ".join(str(title or "").strip().split())
    return bool(
        clean
        and any(pattern.search(clean) for pattern in _ROOM_AREA_SUPPORT_TITLE_PATTERNS)
    )


@dataclass(frozen=True)
class SourceFloorPlanPageDecision:
    page_index: int
    classification: str
    reason_code: str
    title: Optional[str] = None
    view_types: tuple[str, ...] = ()
    sheet_role: str = UNPROVEN
    authenticated_floor_plan_viewport_count: int = 0
    viewport_types: tuple[str, ...] = ()
    is_mixed_sheet: bool = False


@dataclass(frozen=True)
class SourceSetAdmissionPacket:
    """Generic multi-sheet drawing-set admission summary (A25).

    Summarizes authenticated sheet roles across floor, section, elevation,
    setout/detail, schedule, RCP, floor-finish, specification, and register
    sheets, and explicitly abstains on finish specifications when no finish
    specification / finish plan / RCP source sheet exists in the set.
    """

    floor_plan_pages: tuple[int, ...]
    section_pages: tuple[int, ...]
    elevation_pages: tuple[int, ...]
    setout_or_detail_pages: tuple[int, ...]
    schedule_pages: tuple[int, ...]
    rcp_pages: tuple[int, ...]
    floor_finish_plan_pages: tuple[int, ...]
    specification_pages: tuple[int, ...]
    register_pages: tuple[int, ...]
    unproven_pages: tuple[int, ...]
    has_finish_specification_source: bool
    finish_specification_status: str
    commercial_quantity_authority: bool = False
    schema_version: str = SOURCE_FLOOR_PLAN_PAGE_SCOPE_SCHEMA_VERSION
    slab_plan_pages: tuple[int, ...] = ()
    structural_plan_pages: tuple[int, ...] = ()
    roof_plan_pages: tuple[int, ...] = ()
    electrical_plan_pages: tuple[int, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "floor_plan_pages": list(self.floor_plan_pages),
            "section_pages": list(self.section_pages),
            "elevation_pages": list(self.elevation_pages),
            "setout_or_detail_pages": list(self.setout_or_detail_pages),
            "schedule_pages": list(self.schedule_pages),
            "rcp_pages": list(self.rcp_pages),
            "floor_finish_plan_pages": list(self.floor_finish_plan_pages),
            "specification_pages": list(self.specification_pages),
            "register_pages": list(self.register_pages),
            "unproven_pages": list(self.unproven_pages),
            "has_finish_specification_source": self.has_finish_specification_source,
            "finish_specification_status": self.finish_specification_status,
            "commercial_quantity_authority": False,
            "slab_plan_pages": list(self.slab_plan_pages),
            "structural_plan_pages": list(self.structural_plan_pages),
            "roof_plan_pages": list(self.roof_plan_pages),
            "electrical_plan_pages": list(self.electrical_plan_pages),
        }


@dataclass(frozen=True)
class SourceFloorPlanPageScope:
    decisions: tuple[SourceFloorPlanPageDecision, ...]
    selected_page_indices: tuple[int, ...]
    floor_plan_page_indices: tuple[int, ...]
    other_drawing_page_indices: tuple[int, ...] = ()
    schema_version: str = SOURCE_FLOOR_PLAN_PAGE_SCOPE_SCHEMA_VERSION

    @property
    def restricts(self) -> bool:
        """True only with positive evidence on both sides.

        Ordinary architectural sets require a positive floor/non-floor split.
        Engineering detail sheets require their own positive report and body
        evidence, and at least one remaining possible topology page.
        Unknown and unreadable pages are never removed.
        """
        return bool(self._topology_exclusions())

    def _topology_exclusions(self) -> tuple[int, ...]:
        if self.floor_plan_page_indices:
            return self.other_drawing_page_indices
        # Engineering-only drawing sets have detail sheets alongside possible
        # structural layouts. Remove only the independently proven detail
        # sheets, never the unknown pages or a whole document.
        details = tuple(d.page_index for d in self.decisions
                        if d.reason_code == NOT_FLOOR_PLAN_PAGE_ENGINEERING_DETAIL)
        return details if len(details) < len(self.selected_page_indices) else ()

    @property
    def evidence_page_indices(self) -> tuple[int, ...]:
        """Pages that only supply cross-sheet evidence (empty unless ``restricts``)."""
        return self._topology_exclusions()

    @property
    def room_area_support_page_indices(self) -> tuple[int, ...]:
        """Plan-like evidence pages eligible for cross-view room-area support.

        This is deliberately narrower than `evidence_page_indices`. It never
        changes topology classification and never removes evidence from other
        families; it only prevents room-area measurement from replaying every
        positively non-floor-plan sheet.
        """
        if not self.restricts:
            return ()
        other = set(self._topology_exclusions())
        return tuple(
            decision.page_index
            for decision in self.decisions
            if decision.page_index in other
            and decision.classification == NOT_FLOOR_PLAN
            and _is_room_area_support_title(decision.title)
        )

    def topology_page_indices(self) -> Optional[tuple[int, ...]]:
        """Pages to use as topology scope, or ``None`` meaning "no restriction"."""
        if not self.restricts:
            return None
        other = set(self._topology_exclusions())
        return tuple(index for index in self.selected_page_indices if index not in other)

    def build_source_set_admission_packet(self) -> SourceSetAdmissionPacket:
        """Assemble a fail-closed generic multi-sheet admission packet (A25)."""
        floor_pages = tuple(
            d.page_index for d in self.decisions if d.classification == FLOOR_PLAN
        )
        section_pages = tuple(
            d.page_index for d in self.decisions if d.sheet_role == DrawingViewType.SECTION.value
        )
        elevation_pages = tuple(
            d.page_index for d in self.decisions if d.sheet_role == DrawingViewType.ELEVATION.value
        )
        setout_or_detail_pages = tuple(
            d.page_index
            for d in self.decisions
            if d.sheet_role in (DrawingViewType.DETAIL.value, "setout")
        )
        schedule_pages = tuple(
            d.page_index for d in self.decisions if d.sheet_role == DrawingViewType.SCHEDULE.value
        )
        rcp_pages = tuple(
            d.page_index
            for d in self.decisions
            if d.sheet_role == DrawingViewType.REFLECTED_CEILING_PLAN.value
        )
        floor_finish_pages = tuple(
            d.page_index
            for d in self.decisions
            if d.sheet_role == DrawingViewType.FLOOR_FINISH_PLAN.value
        )
        specification_pages = tuple(
            d.page_index
            for d in self.decisions
            if d.sheet_role == DrawingViewType.SPECIFICATION.value
        )
        register_pages = tuple(
            d.page_index for d in self.decisions if d.sheet_role == "register"
        )
        unproven_pages = tuple(
            d.page_index for d in self.decisions if d.classification == UNPROVEN
        )
        has_finish_spec = bool(floor_finish_pages or specification_pages or rcp_pages)
        status = (
            "finish_specification_source_present"
            if has_finish_spec
            else "abstained_no_finish_specification_source"
        )
        return SourceSetAdmissionPacket(
            floor_plan_pages=floor_pages,
            section_pages=section_pages,
            elevation_pages=elevation_pages,
            setout_or_detail_pages=setout_or_detail_pages,
            schedule_pages=schedule_pages,
            rcp_pages=rcp_pages,
            floor_finish_plan_pages=floor_finish_pages,
            specification_pages=specification_pages,
            register_pages=register_pages,
            unproven_pages=unproven_pages,
            has_finish_specification_source=has_finish_spec,
            finish_specification_status=status,
            slab_plan_pages=tuple(d.page_index for d in self.decisions
                                  if d.sheet_role == "slab_plan"),
            structural_plan_pages=tuple(d.page_index for d in self.decisions
                                        if d.sheet_role == "structural_plan"),
            roof_plan_pages=tuple(d.page_index for d in self.decisions
                                  if d.sheet_role == DrawingViewType.ROOF_PLAN.value),
            electrical_plan_pages=tuple(d.page_index for d in self.decisions
                                        if d.sheet_role == "electrical_plan"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "selected_page_indices": list(self.selected_page_indices),
            "floor_plan_page_indices": list(self.floor_plan_page_indices),
            "other_drawing_page_indices": list(self.other_drawing_page_indices),
            "evidence_page_indices": list(self.evidence_page_indices),
            "room_area_support_page_indices": list(
                self.room_area_support_page_indices
            ),
            "restricts": self.restricts,
            "decisions": [
                {
                    "page_index": d.page_index,
                    "classification": d.classification,
                    "reason_code": d.reason_code,
                    "title": d.title,
                    "view_types": list(d.view_types),
                    "sheet_role": d.sheet_role,
                    "authenticated_floor_plan_viewport_count": int(
                        d.authenticated_floor_plan_viewport_count
                    ),
                    "viewport_types": list(d.viewport_types),
                    "is_mixed_sheet": bool(d.is_mixed_sheet),
                }
                for d in self.decisions
            ],
        }


_CORROBORATED_TITLE_BLOCK_ANCHOR_RE = re.compile(
    r"\b(?:DRAWING\s*NO|SHEET\s*NO|SHEET\s*SIZE|SCALE|DRAWN|ISSUE\s*DATE|JOB\s*NUMBER|"
    r"PROJECT\s*NO|PROJECT\s*NAME|AUTHORISED\s+FOR\s+ISSUE|DISCIPLINE\s+TEAM\s+LEADER|REV(?:ISION)?)\b",
    re.IGNORECASE,
)
_SHEET_SUFFIX = r"(?:\s+(?:SHEET\s+\d+|\d+\s+OF\s+\d+|\d+))?"
_STANDALONE_SHEET_TITLE_RE = re.compile(
    r"^(?:COVER\s+SHEET|TITLE\s+SHEET|DRAWING\s+LIST|DEVELOPMENT\s+DATA|SITE\s+PLAN|EXTERNAL\s+WORKS\s+PLAN|"
    r"(?:GENERAL\s+ARRANGEMENT\s+)?PLAN\s*[-–]\s*(?:GROUND\s+LEVEL|LEVEL\s+\d+|BASEMENT|ROOF\s+PLAN)|"
    r"(?:(?:GROUND|UPPER|FIRST|SECOND|THIRD|LOWER|MAIN|PROPOSED|EXISTING|OVERALL|LEVEL\s+\d+)\s+)*FLOOR\s+PLAN(?:S)?" + _SHEET_SUFFIX + r"|"
    r"(?:(?:NORTH|SOUTH|EAST|WEST|FRONT|REAR|SIDE|EXTERNAL|INTERNAL|BUILDING)\s+)*ELEVATION(?:S)?" + _SHEET_SUFFIX + r"|"
    r"(?:(?:CROSS|LONGITUDINAL|BUILDING|TYPICAL|SITE)\s+)*SECTION(?:S)?" + _SHEET_SUFFIX + r"|"
    r"UNIT\s+PLANS?" + _SHEET_SUFFIX + r"|"
    r"PERSPECTIVE\s+VIEWS?" + _SHEET_SUFFIX + r"|"
    r"(?:ELECTRICAL|LIGHTING)(?:\s+(?:LAYOUT|PLAN|&\s*LIGHTING\s+PLAN))?" + _SHEET_SUFFIX + r"|"
    r"(?:SLAB|FOOTING|FOUNDATION)\s+(?:PLAN|SETOUT|SET[\s-]?OUT)" + _SHEET_SUFFIX + r"|"
    r"ROOF\s+PLAN" + _SHEET_SUFFIX + r"|LANDSCAPE\s+PLAN" + _SHEET_SUFFIX + r"|DRAINAGE\s+PLAN" + _SHEET_SUFFIX + r"|"
    r"BRACING\s+PLAN" + _SHEET_SUFFIX + r"|FRAMING\s+PLAN" + _SHEET_SUFFIX + r"|"
    r"REFLECTED\s+CEILING\s+PLAN" + _SHEET_SUFFIX + r"|CEILING\s+PLAN" + _SHEET_SUFFIX + r"|"
    r"(?:(?:WINDOW|DOOR|FINISHES?)(?:\s*(?:&|AND|/)\s*(?:WINDOW|DOOR|FINISHES?))*)\s+SCHEDULE" + _SHEET_SUFFIX + r")$",
    re.IGNORECASE,
)


# One storey drawn again for a service trade ("ELECTRICAL FIRST FLOOR PLAN", "GROUND FLOOR LIGHTING LAYOUT"). Its walls
# are a copy of the floor plan's and must never be measured as another storey.
_SERVICE = r"(?:ELECTRICAL|LIGHTING|POWER|PLUMBING|HYDRAULICS?|MECHANICAL)"
_STOREY = r"(?:(?:GROUND|FIRST|SECOND|THIRD|UPPER|LOWER|MAIN|PROPOSED|LEVEL|\d+)\s+)*(?:FLOOR\s+)?"
_SERVICE_FLOOR_PLAN_RE = re.compile(
    r"(?:" + _SERVICE + r"\s+" + _STOREY + r"|" + _STOREY + _SERVICE + r"\s+)(?:FLOOR\s+)?(?:PLANS?|LAYOUTS?)" + _SHEET_SUFFIX,
    re.IGNORECASE,
)


def _title_view_types(text: str) -> frozenset[str]:
    types: set[str] = set()
    full_clean = " ".join(str(text or "").strip().split())
    if re.search(r"\bPLAN\s*[-–]\s*ROOF\s+PLAN\b", full_clean, re.IGNORECASE):
        return frozenset({DrawingViewType.ROOF_PLAN.value})
    if re.search(r"\bPLAN\s*[-–]\s*(?:GROUND\s+LEVEL|LEVEL\s+\d+)\b", full_clean, re.IGNORECASE):
        return frozenset({DrawingViewType.FLOOR_PLAN.value})
    if re.fullmatch(r"UNIT\s+PLANS?" + _SHEET_SUFFIX, full_clean, re.IGNORECASE):
        return frozenset({DrawingViewType.DETAIL.value})
    if re.fullmatch(r"(?:DEVELOPMENT\s+DATA|EXTERNAL\s+WORKS\s+PLAN|PERSPECTIVE\s+VIEWS?" + _SHEET_SUFFIX + r")", full_clean, re.IGNORECASE):
        return frozenset({"other_drawing"})
    if re.fullmatch(r"(?:(?:WINDOW|DOOR|FINISHES?)(?:\s*(?:&|AND|/)\s*(?:WINDOW|DOOR|FINISHES?))*)\s+SCHEDULE" + _SHEET_SUFFIX, full_clean, re.IGNORECASE):
        return frozenset({DrawingViewType.SCHEDULE.value})
    for part in _TITLE_SPLIT_RE.split(full_clean):
        clean = " ".join(part.strip().split())
        if not clean:
            continue
        if _SERVICE_FLOOR_PLAN_RE.fullmatch(clean):
            types.add("electrical_plan" if re.search(r"ELECTRICAL|LIGHTING|POWER", clean, re.IGNORECASE) else "other_drawing")
            continue
        view_type = DrawingViewClassifier.classify_text(clean).value
        if view_type != DrawingViewType.UNKNOWN.value:
            types.add(view_type)
        page_type, confidence, _evidence = weighted_page_type("", "", clean)
        if page_type == "Floor Plan" and confidence >= _MIN_PAGE_TYPE_CONFIDENCE:
            types.add(DrawingViewType.FLOOR_PLAN.value)
        if re.fullmatch(r"(?:(?:CROSS|LONGITUDINAL|BUILDING|TYPICAL|SITE)\s+)*SECTION(?:S)?" + _SHEET_SUFFIX, clean, re.IGNORECASE):
            types.add(DrawingViewType.SECTION.value)
        elif re.fullmatch(r"(?:(?:NORTH|SOUTH|EAST|WEST|FRONT|REAR|SIDE|EXTERNAL|INTERNAL|BUILDING)\s+)*ELEVATION(?:S)?" + _SHEET_SUFFIX, clean, re.IGNORECASE):
            types.add(DrawingViewType.ELEVATION.value)
        elif re.fullmatch(r"COVER\s+SHEET|TITLE\s+SHEET", clean, re.IGNORECASE):
            types.add("register")
        elif re.fullmatch(r"(?:SITE|LANDSCAPE|DRAINAGE|EXTERNAL\s+WORKS)\s+PLAN" + _SHEET_SUFFIX, clean, re.IGNORECASE):
            types.add("other_drawing")
        elif re.fullmatch(r"(?:SLAB|FOOTING|FOUNDATION)\s+(?:PLAN|SETOUT|SET[\s-]?OUT)" + _SHEET_SUFFIX, clean, re.IGNORECASE):
            types.add("slab_plan")
        elif re.fullmatch(r"(?:ELECTRICAL|LIGHTING)\s+(?:LAYOUT|PLAN)" + _SHEET_SUFFIX, clean, re.IGNORECASE):
            types.add("electrical_plan")
    return frozenset(types)


def _corroborated_title_block_titles(page: Any) -> list[str]:
    """Read standalone sheet titles from a corroborated native title block strip.

    Only fires when explicit field-labelled title extraction returns nothing AND
    the title-block strip contains >= 2 standard title-block metadata anchors
    (e.g. DRAWING NO, SCALE, SHEET SIZE, DRAWN, ISSUE DATE, JOB NUMBER, PROJECT NAME).
    """
    try:
        mb = getattr(page, "mediabox", None) or page.rect
        width = float(mb.width)
        height = float(mb.height)
    except Exception:  # noqa: BLE001
        return []
    if width <= 0 or height <= 0:
        return []
    import fitz  # local import to keep module import-safe in mock tests

    strips = (
        fitz.Rect(width * 0.70, height * 0.80, width, height),
        fitz.Rect(width * 0.82, 0.0, width, height),
        fitz.Rect(0.0, height * 0.82, width, height),
    )
    for clip in strips:
        try:
            raw_text = page.get_text("text", clip=clip)
        except Exception:  # noqa: BLE001
            continue
        if not raw_text:
            continue
        anchors = {m.group(0).upper() for m in _CORROBORATED_TITLE_BLOCK_ANCHOR_RE.finditer(raw_text)}
        if len(anchors) < 2:
            continue
        lines = [" ".join(line.strip().split()) for line in raw_text.splitlines() if line.strip()]
        # Skip boilerplate drawing-category legend blocks that list 3+ plural disciplines
        # (e.g. "CEILING PLANS | ELEVATIONS | FLOOR PLANS | ROOF PLANS | SECTIONS") on every sheet.
        _PLURAL_LEGEND_RE = re.compile(
            r"^(?:CEILING\s+PLANS|ELEVATIONS|FLOOR\s+PLANS|ROOF\s+PLANS|SECTIONS|CONSTRUCTION\s+DETAILS|SITE\s+PLAN)$",
            re.IGNORECASE,
        )
        plural_legend_count = sum(1 for ln in lines if _PLURAL_LEGEND_RE.fullmatch(ln))
        ignore_plural_legend = plural_legend_count >= 3
        hits: list[str] = []
        for idx, clean in enumerate(lines):
            if ignore_plural_legend and _PLURAL_LEGEND_RE.fullmatch(clean):
                continue
            # Check 2-line wrapped title first (e.g. "GENERAL ARRANGEMENT" + "PLAN - GROUND LEVEL")
            if idx + 1 < len(lines):
                joined = f"{clean} {lines[idx + 1]}"
                if _STANDALONE_SHEET_TITLE_RE.fullmatch(joined):
                    if joined not in hits:
                        hits.append(joined)
                    continue
            if _STANDALONE_SHEET_TITLE_RE.fullmatch(clean):
                if not any(clean in h for h in hits):
                    hits.append(clean)
        if not hits and ignore_plural_legend:
            # If the sheet itself IS "SITE PLAN" (no other specific title found), recover it
            if any(re.fullmatch(r"SITE\s+PLAN", ln, re.IGNORECASE) for ln in lines):
                hits.append("SITE PLAN")
        if hits:
            return hits
    return []


def _bound_titles(page: Any, page_number: int) -> list[str]:
    width = float(page.rect.width)
    height = float(page.rect.height)
    analysis = title_authority.analyse_cells(
        title_authority.page_cells(page), width, height, int(page_number), "native"
    )
    explicit = [
        str(candidate.text)
        for candidate in analysis.candidates
        if candidate.kind == "label"
        and candidate.label_strength == "title_explicit"
        and not candidate.rejected
        and candidate.text
        and float(candidate.score) >= _MIN_TITLE_SCORE
    ]
    if explicit:
        return explicit
    return _corroborated_title_block_titles(page)


def _viewport_scope_signals(
    page: Any, page_number: int
) -> tuple[int, tuple[str, ...], bool]:
    """Return (authenticated_floor_plan_vp_count, unique_viewport_types, schedule_only)."""
    viewports = tuple(segment_page_viewports(page, page_number=page_number))
    auth_fp_count = sum(
        1
        for viewport in viewports
        if viewport.view_type == DrawingViewType.FLOOR_PLAN.value
        and viewport.bounding_box is not None
        and viewport.status
        in (
            ViewportSegmentationStatus.RESOLVED.value,
            ViewportSegmentationStatus.DERIVED.value,
        )
    )
    vp_types = tuple(
        sorted(
            {
                str(viewport.view_type)
                for viewport in viewports
                if getattr(viewport, "view_type", None)
                and str(viewport.view_type) != DrawingViewType.UNKNOWN.value
                # "Section Diagram": the small key picture showing which storey the sheet is
                and not re.search(r"\bDIAGRAM\b", str(getattr(viewport, "label", None) or ""), re.IGNORECASE)
            }
        )
    )
    schedule_only = bool(viewports) and all(
        str(getattr(viewport, "view_type", "")) == DrawingViewType.SCHEDULE.value
        for viewport in viewports
    )
    return auth_fp_count, vp_types, schedule_only


def _has_f07_floor_plan_viewport(page: Any, page_number: int) -> bool:
    auth_fp_count, _vp_types, _schedule_only = _viewport_scope_signals(
        page, page_number
    )
    return auth_fp_count > 0


def _document_header_non_plan_role(page: Any) -> Optional[tuple[str, str]]:
    """Detect an explicit standalone non-plan document header in the top band.

    Only fires when a page has no bound architectural title block and no
    authoritative floor-plan viewport. Rejects any top band mentioning a floor
    plan so mixed sheets are never silently excluded.
    """
    height = float(getattr(getattr(page, "rect", None), "height", 0.0) or 0.0)
    if height <= 0.0:
        return None
    top_limit = height * _HEADER_TOP_FRACTION
    blocks = page_text(page, "blocks") or ()
    header_lines: list[str] = []
    for block in blocks:
        if len(block) < 5:
            continue
        y0 = float(block[1])
        if y0 > top_limit:
            continue
        text = " ".join(str(block[4] or "").strip().split())
        if text:
            header_lines.append(text)
    if not header_lines:
        return None
    header_blob = " ".join(header_lines)
    if _FLOOR_PLAN_HEADER_GUARD_RE.search(header_blob):
        return None
    for line in header_lines:
        if any(pattern.search(line) for pattern in _NON_PLAN_REGISTER_HEADER_PATTERNS):
            return ("register", line)
    return None


# These are generic source-document phrases, never job identifiers or
# sheet numbers. Report metadata alone is insufficient to exclude a page.
_ENGINEERING_REPORT = re.compile(
    r"^(?:WIND LOADING|STRUCTURAL ENGINEERING|STRUCTURAL DESIGN|STRUCTURAL NOTES(?: AND DETAILS)?)$", re.I)
_ENGINEERING_CAPTION = re.compile(
    r"\b(?:BRACING|TIE[ -]?DOWN|BEAM|COLUMN|JOIST|RAFTER|TRUSS|FRAMING|"
    r"PLATE|LINTEL|FOOTING|STRUCTURAL STEELWORK|TIMBER)\b", re.I)
_DETAIL_CAPTION = re.compile(r"\b(?:DETAILS?|CONNECTIONS?|FIXINGS?|NOTES|SCHEDULE|SUPPORT)\b", re.I)
# A structural layout is not a connection detail. Preserve every page with a
# plan heading, not just architectural floor plans.
_PLAN_CAPTION = re.compile(r"^(?:[A-Z0-9][A-Z0-9 .&/()'-]{0,65}\s+)?PLAN(?:\s+\d+)?$", re.I)


def _engineering_detail_role(page: Any) -> Optional[str]:
    """Positive native report title block AND independent technical captions.

    Called only after the existing explicit-title and floor-plan viewport
    paths fail. Unknown or mixed evidence stays in the topology universe.
    The relative footer boundary locates metadata, not wall geometry.
    """
    height = float(getattr(getattr(page, "rect", None), "height", 0.0) or 0.0)
    if height <= 0 or int(getattr(page, "rotation", 0)) != 0:
        return None
    footer, body = [], []
    for block in page_text(page, "blocks") or ():
        if len(block) < 5 or (len(block) >= 7 and block[6] != 0):
            continue
        lines = [" ".join(line.upper().split()) for line in str(block[4]).splitlines()]
        (footer if float(block[1]) >= .85 * height else body).extend(line for line in lines if line)
    fields = set(footer)
    if not (("REPORT NAME" in fields or "REPORT TITLE" in fields)
            and any(re.fullmatch(r"(?:DRG|DRAWING|SHEET)\s+(?:NO\.?|NUMBER)", item) for item in fields)
            and ("SCALE" in fields or "DATE" in fields)
            and any(_ENGINEERING_REPORT.fullmatch(item) for item in fields)):
        return None
    # An amendment note is not an actual view title; never ignore body plan
    # titles, including bracing, slab, framing, and mixed architectural plans.
    if any(_PLAN_CAPTION.fullmatch(line) and not re.search(r"\b(?:KEY|ABBREVIATION|AMENDMENT)\b", line)
           for line in body):
        return None
    captions = {line for line in body if len(line) <= 120
                and _ENGINEERING_CAPTION.search(line) and _DETAIL_CAPTION.search(line)
                and not re.match(r"^\d+[.)]\s", line)}
    if len(captions) < 2:
        return None
    # Independent drawing metadata: a notes/connection sheet has repeated
    # detail captions, explicit NTS notation, or independently titled notes.
    return next(item for item in footer if _ENGINEERING_REPORT.fullmatch(item))


def _infer_sheet_role(
    classification: str,
    view_types: tuple[str, ...],
    *,
    is_mixed: bool,
    title: Optional[str] = None,
) -> str:
    if classification == UNPROVEN:
        return UNPROVEN
    if classification == FLOOR_PLAN:
        return "mixed_floor_plan" if is_mixed else FLOOR_PLAN
    # Explicit bound sheet titles distinguish physical engineering layouts
    # from architectural floor plans. Notes mentioning beams or slabs are
    # not titles and never select a role. No dimensions or counts are issued.
    if title and not is_mixed:
        if re.fullmatch(r"(?:[A-Z0-9]+\s+)*(?:SLAB|FOUNDATION|FOOTING)\s+(?:PLAN|SETOUT|SET[\s-]?OUT)", title.strip(), re.IGNORECASE):
            return "slab_plan"
        if re.fullmatch(r"(?:[A-Z0-9]+\s+)*(?:BRACING|FRAMING|STRUCTURAL)\s+PLAN", title.strip(), re.IGNORECASE):
            return "structural_plan"
        if re.fullmatch(
            r"(?:[A-Z0-9]+\s+)*(?:ELECTRICAL|LIGHTING)(?:\s*(?:&|AND|/|\+)\s*(?:ELECTRICAL|LIGHTING|POWER|DATA|COMMUNICATIONS))*\s+(?:PLAN|LAYOUT)",
            title.strip(),
            re.IGNORECASE,
        ):
            return "electrical_plan"
        if "electrical_plan" in view_types:
            return "electrical_plan"
    for candidate in (
        DrawingViewType.SCHEDULE.value,
        DrawingViewType.LEGEND.value,
        DrawingViewType.SPECIFICATION.value,
        DrawingViewType.REFLECTED_CEILING_PLAN.value,
        DrawingViewType.FLOOR_FINISH_PLAN.value,
        DrawingViewType.ELEVATION.value,
        DrawingViewType.SECTION.value,
        DrawingViewType.ROOF_PLAN.value,
        DrawingViewType.DETAIL.value,
    ):
        if candidate in view_types:
            return candidate
    if "register" in view_types:
        return "register"
    if title and re.search(r"\bset[\s-]?out\b", str(title), re.IGNORECASE):
        return "setout"
    return "other_drawing"


def _classify_page(page: Any, page_index: int) -> SourceFloorPlanPageDecision:
    page_number = page_index + 1
    try:
        titles = _bound_titles(page, page_number)
    except Exception:  # noqa: BLE001 - unreadable evidence never removes a page
        return SourceFloorPlanPageDecision(
            page_index, UNPROVEN, UNREADABLE_FLOOR_PLAN_PAGE, sheet_role=UNPROVEN
        )
    if titles:
        types = tuple(sorted(frozenset().union(*(_title_view_types(title) for title in titles))))
        title = titles[0]
        if DrawingViewType.FLOOR_PLAN.value in types:
            auth_fp_count = 0
            vp_types: tuple[str, ...] = ()
            try:
                auth_fp_count, vp_types, _schedule_only = _viewport_scope_signals(
                    page, page_number
                )
            except Exception:  # noqa: BLE001
                auth_fp_count = 0
                vp_types = ()
            distinct_views = set(types) | set(vp_types)
            is_mixed = len(distinct_views) > 1
            return SourceFloorPlanPageDecision(
                page_index,
                FLOOR_PLAN,
                FLOOR_PLAN_PAGE_BOUND_TITLE,
                title,
                types,
                sheet_role=_infer_sheet_role(FLOOR_PLAN, types, is_mixed=is_mixed),
                authenticated_floor_plan_viewport_count=auth_fp_count,
                viewport_types=vp_types,
                is_mixed_sheet=is_mixed,
            )
        # Cover sheets / title sheets / drawing registers often contain a table
        # of contents listing "FLOOR PLAN" and "ROOF PLAN" — never let an F07
        # viewport hit on a cover sheet override an explicit cover-sheet title.
        if "register" in types and re.fullmatch(r"COVER\s+SHEET|TITLE\s+SHEET", str(title or "").strip(), re.IGNORECASE):
            return SourceFloorPlanPageDecision(
                page_index,
                NOT_FLOOR_PLAN,
                NOT_FLOOR_PLAN_PAGE_BOUND_TITLE,
                title,
                types,
                sheet_role="register",
                authenticated_floor_plan_viewport_count=0,
                viewport_types=(),
                is_mixed_sheet=False,
            )
        # A title naming a different drawing must not discard an independently
        # authenticated floor-plan viewport on a mixed sheet. Preserve the
        # page, but do not infer floor geometry from the title or other views.
        try:
            auth_fp_count, vp_types, _schedule_only = _viewport_scope_signals(
                page, page_number
            )
        except Exception:  # unreadable viewport evidence cannot prove a split
            return SourceFloorPlanPageDecision(
                page_index, UNPROVEN, UNREADABLE_FLOOR_PLAN_PAGE, title, types,
                sheet_role=UNPROVEN,
            )
        if auth_fp_count > 0:
            return SourceFloorPlanPageDecision(
                page_index, FLOOR_PLAN, FLOOR_PLAN_PAGE_F07_VIEWPORT,
                title, types, sheet_role="mixed_floor_plan",
                authenticated_floor_plan_viewport_count=auth_fp_count,
                viewport_types=vp_types, is_mixed_sheet=True,
            )
        is_mixed = len(set(types) | set(vp_types)) > 1
        return SourceFloorPlanPageDecision(
            page_index,
            NOT_FLOOR_PLAN,
            NOT_FLOOR_PLAN_PAGE_BOUND_TITLE,
            title,
            types,
            sheet_role=_infer_sheet_role(
                NOT_FLOOR_PLAN, types, is_mixed=is_mixed, title=title
            ),
            authenticated_floor_plan_viewport_count=auth_fp_count,
            viewport_types=vp_types,
            is_mixed_sheet=is_mixed,
        )
    try:
        auth_fp_count, vp_types, schedule_only = _viewport_scope_signals(
            page, page_number
        )
    except Exception:  # noqa: BLE001
        return SourceFloorPlanPageDecision(
            page_index, UNPROVEN, UNREADABLE_FLOOR_PLAN_PAGE, sheet_role=UNPROVEN
        )
    if auth_fp_count > 0:
        is_mixed = len(vp_types) > 1
        return SourceFloorPlanPageDecision(
            page_index,
            FLOOR_PLAN,
            FLOOR_PLAN_PAGE_F07_VIEWPORT,
            view_types=vp_types,
            sheet_role=_infer_sheet_role(FLOOR_PLAN, vp_types, is_mixed=is_mixed),
            authenticated_floor_plan_viewport_count=auth_fp_count,
            viewport_types=vp_types,
            is_mixed_sheet=is_mixed,
        )
    # No positive floor-plan viewport exists here. Do not override an
    # independently authenticated plan or a mixed/unknown viewport inventory.
    if not vp_types or set(vp_types) <= {DrawingViewType.DETAIL.value, DrawingViewType.SCHEDULE.value,
                                        DrawingViewType.SPECIFICATION.value, DrawingViewType.LEGEND.value}:
        try:
            engineering_report = _engineering_detail_role(page)
        except (AttributeError, TypeError, ValueError, RuntimeError):
            engineering_report = None
        if engineering_report is not None:
            return SourceFloorPlanPageDecision(
                page_index, NOT_FLOOR_PLAN, NOT_FLOOR_PLAN_PAGE_ENGINEERING_DETAIL,
                title=engineering_report, view_types=(DrawingViewType.DETAIL.value,),
                sheet_role=DrawingViewType.DETAIL.value, viewport_types=vp_types,
            )
    try:
        header_hit = _document_header_non_plan_role(page)
    except Exception:  # noqa: BLE001
        header_hit = None
    if header_hit is not None:
        role, header_title = header_hit
        return SourceFloorPlanPageDecision(
            page_index,
            NOT_FLOOR_PLAN,
            NOT_FLOOR_PLAN_PAGE_DOCUMENT_HEADER,
            title=header_title,
            view_types=(role,),
            sheet_role=role,
            authenticated_floor_plan_viewport_count=0,
            viewport_types=vp_types,
            is_mixed_sheet=False,
        )
    if schedule_only:
        return SourceFloorPlanPageDecision(
            page_index,
            NOT_FLOOR_PLAN,
            NOT_FLOOR_PLAN_PAGE_SCHEDULE_VIEWPORT,
            view_types=(DrawingViewType.SCHEDULE.value,),
            sheet_role=DrawingViewType.SCHEDULE.value,
            authenticated_floor_plan_viewport_count=0,
            viewport_types=vp_types,
            is_mixed_sheet=False,
        )
    return SourceFloorPlanPageDecision(
        page_index,
        UNPROVEN,
        UNPROVEN_FLOOR_PLAN_PAGE,
        sheet_role=UNPROVEN,
        authenticated_floor_plan_viewport_count=0,
        viewport_types=vp_types,
        is_mixed_sheet=len(vp_types) > 1,
    )


def _apply_corroborated_ocr_title_fallback(
    doc: Any,
    selected: tuple[int, ...],
    decisions: tuple[SourceFloorPlanPageDecision, ...],
) -> tuple[SourceFloorPlanPageDecision, ...]:
    """Use pb_page_title_authority's corroborated OCR title-block reader on outlined-text sets.

    Only accepts titles bound to an explicit title-block field label
    (``source == "label"``) with confidence >= ``_MIN_TITLE_SCORE``. Never
    accepts bare OCR headings and never mutates already-classified pages.
    """
    from pb_residential_plan_beside_elevations import SMALL_BUILDING_PLAN_RE

    try:
        analyses = [
            title_authority.analyse_page(doc[index], index + 1)
            for index in selected
        ]
        resolved = title_authority.resolve_document(analyses)
    except Exception:  # noqa: BLE001
        return decisions
    by_page_no = {int(pt.page_no): pt for pt in resolved}
    updated: list[SourceFloorPlanPageDecision] = []
    for decision in decisions:
        if decision.classification != UNPROVEN:
            updated.append(decision)
            continue
        pt = by_page_no.get(decision.page_index + 1)
        if (
            pt is None
            or not pt.title
            or pt.source != "label"
            or float(pt.confidence) < _MIN_TITLE_SCORE
        ):
            updated.append(decision)
            continue
        types = tuple(sorted(_title_view_types(pt.title)))
        # "Drawing Title: Upper Floor": a sheet its title block calls by a storey and nothing else is the plan of that storey
        if not types and " FLOOR" in f" {pt.title.upper()}" and _STOREY_ALONE_RE.fullmatch(" ".join(pt.title.upper().split())):
            types = (DrawingViewType.FLOOR_PLAN.value,)
        # "Drawing Title: Shed Plan": a small building has one floor, and its plan is titled by what the building is
        if not types and SMALL_BUILDING_PLAN_RE.fullmatch(" ".join(pt.title.upper().split())):
            types = (DrawingViewType.FLOOR_PLAN.value,)
        # A recognised title field is not proof of a drawing role. An
        # unknown OCR title must not remove a potentially valid floor plan.
        # Likewise, an unreadable native page cannot prove safe exclusion.
        if not types or decision.reason_code == UNREADABLE_FLOOR_PLAN_PAGE:
            updated.append(decision)
            continue
        if DrawingViewType.FLOOR_PLAN.value in types:
            is_mixed = len(set(types) | set(decision.viewport_types)) > 1
            updated.append(
                SourceFloorPlanPageDecision(
                    decision.page_index,
                    FLOOR_PLAN,
                    FLOOR_PLAN_PAGE_CORROBORATED_OCR_TITLE,
                    title=str(pt.title),
                    view_types=types,
                    sheet_role=_infer_sheet_role(
                        FLOOR_PLAN, types, is_mixed=is_mixed, title=str(pt.title)
                    ),
                    authenticated_floor_plan_viewport_count=decision.authenticated_floor_plan_viewport_count,
                    viewport_types=decision.viewport_types,
                    is_mixed_sheet=is_mixed,
                )
            )
        else:
            is_mixed = len(types) > 1
            updated.append(
                SourceFloorPlanPageDecision(
                    decision.page_index,
                    NOT_FLOOR_PLAN,
                    NOT_FLOOR_PLAN_PAGE_CORROBORATED_OCR_TITLE,
                    title=str(pt.title),
                    view_types=types,
                    sheet_role=_infer_sheet_role(
                        NOT_FLOOR_PLAN, types, is_mixed=is_mixed, title=str(pt.title)
                    ),
                    authenticated_floor_plan_viewport_count=decision.authenticated_floor_plan_viewport_count,
                    viewport_types=decision.viewport_types,
                    is_mixed_sheet=is_mixed,
                )
            )
    return tuple(updated)


# A sheet's title need not stand in a labelled title block: most offices print it under the drawing or in a plain corner box
# ("UNIT 1 - FLOOR PLAN", "Floor Plan - Upper", "PROPOSED FLOOR PLAN 1:100"). Every word of such a title is one of these.
_STOREY_WORDS = frozenset("GROUND GRD FIRST SECOND THIRD FOURTH FIFTH SIXTH SEVENTH EIGHTH NINTH TENTH UPPER LOWER MAIN TOP MEZZANINE LOFT BASEMENT UPSTAIRS DOWNSTAIRS".split())
_PLAN_TITLE_WORDS = _STOREY_WORDS | frozenset(
    "FLOOR FLOORS LEVEL LEVELS PLAN PLANS LAYOUT LAYOUTS PROPOSED NEW EXISTING TYPICAL OVERALL GENERAL ARRANGEMENT GA UNIT UNITS DWELLING DWELLINGS "
    "HOUSE RESIDENCE TOWNHOUSE TOWNHOUSES TERRACE TERRACES TH APARTMENT APARTMENTS BLOCK BUILDING STAGE LOT TYPE SITE SHEET OF AND SCALE DIMENSION DIMENSIONED "
    "ONE TWO THREE FOUR FIVE SIX".split())
_OTHER_DRAWING_TITLE_RE = re.compile(
    r"(?:(?:[A-Z0-9&/]+ ){0,5}(?:SITE|ROOF|DEMOLITION|ELECTRICAL|LIGHTING|PLUMBING|SLAB|FOOTING|FOUNDATION|LANDSCAPE|LANDSCAPING|DRAINAGE|STORMWATER|SURVEY|"
    r"LOCALITY|LOCATION|SHADOW|CEILING|FRAMING|BRACING|SERVICE|SERVICES|HYDRAULIC|SEDIMENT|EROSION|FINISHES|CIVIL|KEY)(?: [A-Z&/]+){0,3} (?:PLANS?|LAYOUT)"
    r"|(?:[A-Z0-9&/]+ ){0,3}(?:ELEVATIONS?|SECTIONS?|SCHEDULES?|PERSPECTIVES?))(?: [A-Z0-9-]{1,3}){0,2}")
_MIN_PLAN_LINEWORK = 200


# A plan titled by its storey alone ("GROUND FLOOR") is told from a note or a level mark by the scale printed under it.
_STOREY_ALONE_RE = re.compile(r"(?:(?:PROPOSED|NEW|EXISTING) )?(?:" + "|".join(sorted(_STOREY_WORDS)) + r"|LEVEL \d{1,2}) ?(?:FLOOR|LEVEL)?")
_DRAWING_SCALE_RE = re.compile(r"(?:SCALE)?[\s:@]*1\s*:\s*(?:50|75|100|125|150|200)\b.*", re.IGNORECASE)


def _only_plan_title_words(raw: str) -> bool:
    """A line that reads on into a storey name: "DWELLING 1 - PROPOSED" over "LOWER FLOOR"."""
    words = re.sub(r"[^A-Z0-9]", " ", raw.upper()).split()
    return bool(words) and all(w in _PLAN_TITLE_WORDS or re.fullmatch(r"\d{1,3}|[A-Z]\d{0,2}|\d[A-Z]", w) for w in words)


def _leading_floor_plan_title(lines: Sequence[tuple[float, str, tuple[float, float, float, float]]]) -> Optional[str]:
    plans: list[tuple[float, str]] = []
    others: dict[str, float] = {}
    scales = [box for _size, raw, box in lines if _DRAWING_SCALE_RE.fullmatch(raw.strip())]
    for size, raw, box in lines:
        if not 4 <= len(raw) <= 60:
            continue
        text = " ".join(re.sub(r"[-\u2010-\u2015\u2212:()\[\],.|]", " ", re.sub(r"1\s*:\s*\d+", " ", raw.upper())).split())
        words = text.replace("/", " ").replace("&", " ").split()
        named = set(words)
        if (named & {"PLAN", "PLANS", "LAYOUT"} and named & (_STOREY_WORDS | {"FLOOR", "FLOORS", "LEVEL", "LEVELS", "ARRANGEMENT", "GA"})
                and all(w in _PLAN_TITLE_WORDS or re.fullmatch(r"\d{1,3}|[A-Z]\d{0,2}|\d[A-Z]", w) for w in words)
                and not ("SITE" in named and "FLOOR" not in named)):
            plans.append((size, raw))
        elif _STOREY_ALONE_RE.fullmatch(text) and not any(     # the second line of another title ("ALT. GROUND FLOOR -" / "BASEMENT") is no title
                q is not box and abs(z - size) <= 0.5 and abs(q[0] - box[0]) <= 0.5 * size and -0.5 * size <= box[1] - q[3] <= 0.8 * size
                and not _only_plan_title_words(t) for z, t, q in lines) and any(
                abs(q[0] - box[0]) <= 2 * size and -size <= q[1] - box[3] <= 2 * size
                # a title carried over to a second line ("GROUND FLOOR -" / "BASEMENT | RETAIL") above the scale in one title-block column
                or raw.rstrip().endswith(("-", "\u2013")) and abs(q[0] - box[0]) <= 0.5 * size and 0 < q[1] - box[3] <= 5 * size for q in scales):
            plans.append((size, raw))
        elif _OTHER_DRAWING_TITLE_RE.fullmatch(text):      # "ELEVATIONS" alone labels the key of numbered view marks, so its size says nothing
            others[text] = 0.0 if text == "ELEVATIONS" else max(size, others.get(text, 0.0))
    if not plans or len(others) >= 3:
        return None
    size, title = max(plans, key=lambda found: found[0])
    return None if any(other > size + 0.5 for other in others.values()) else title


def drawn_floor_plan_title(page: Any) -> Optional[str]:
    """The floor-plan title printed on a sheet, when it is the leading drawing title there and the sheet is drawn on.

    A list of drawings (three or more other titles) and a note that only mentions a floor plan are not titles.
    """
    import unicodedata

    lines = []
    for block in page_lettering(page).get("blocks", ()):
        for line in block.get("lines", ()):
            spans = [span for span in line.get("spans", ()) if str(span.get("text", "")).strip()]
            if spans:
                raw = unicodedata.normalize("NFKC", " ".join("".join(str(span["text"]) for span in spans).split()))
                lines.append((max(float(span["size"]) for span in spans), raw, tuple(line["bbox"])))
    title = _leading_floor_plan_title(lines)
    from pb_shared_native_vector_inventory import shared_native_drawings
    return title if title and len(shared_native_drawings(page)) >= _MIN_PLAN_LINEWORK else None


MAX_SHEETS_READ_FOR_TITLES = 30


def _with_outlined_titles(doc: Any, decisions: tuple[SourceFloorPlanPageDecision, ...]) -> tuple[SourceFloorPlanPageDecision, ...]:
    """Read the sheets whose lettering is drawn as lines, when nothing in the set was found to be a floor plan."""
    from pb_shared_native_vector_inventory import shared_native_drawings
    silent = [d for d in decisions if d.reason_code == UNPROVEN_FLOOR_PLAN_PAGE and len((page_text(doc[d.page_index], "text") or "").split()) < 25
              and len(shared_native_drawings(doc[d.page_index])) >= _MIN_PLAN_LINEWORK][:MAX_SHEETS_READ_FOR_TITLES]
    if not silent:
        return decisions
    from pb_residential_candidate_review import _height_ocr_engine
    from pb_residential_heights_ceilings import height_sheet_images
    read = _height_ocr_engine()
    if read is None:
        return decisions
    found = {}
    for d in silent:
        lines = []
        for image in height_sheet_images(doc[d.page_index], dpi=110, rotations=(0,)):
            got = read(image)
            boxes = getattr(got, "boxes", None)
            for quad, text, score in zip(() if boxes is None else boxes, getattr(got, "txts", None) or (), getattr(got, "scores", None) or ()):
                xs, ys = [float(q[0]) for q in quad], [float(q[1]) for q in quad]
                if float(score) >= 0.8:
                    lines.append((max(ys) - min(ys), " ".join(str(text).split()), (min(xs), min(ys), max(xs), max(ys))))
        title = _leading_floor_plan_title(lines)
        if title:
            found[d.page_index] = SourceFloorPlanPageDecision(
                d.page_index, FLOOR_PLAN, FLOOR_PLAN_PAGE_DRAWN_TITLE, title, (DrawingViewType.FLOOR_PLAN.value,), sheet_role=FLOOR_PLAN)
    return tuple(found.get(d.page_index, d) for d in decisions)


def _with_drawn_titles(doc: Any, decisions: tuple[SourceFloorPlanPageDecision, ...]) -> tuple[SourceFloorPlanPageDecision, ...]:
    """Add the sheets titled as floor plans outside a labelled title block, and set aside the building as it stands today.

    A sheet is only looked at again when its own title named no kind of drawing. Where a proposed plan is in the set, the
    plan of the existing building is not material to be supplied.
    """
    found = []
    for d in decisions:
        unread = d.reason_code in (UNPROVEN_FLOOR_PLAN_PAGE, NOT_FLOOR_PLAN_PAGE_SCHEDULE_VIEWPORT) or (
            d.reason_code == NOT_FLOOR_PLAN_PAGE_BOUND_TITLE and not d.view_types)
        # a ceiling plan drawn beside the floor plan it belongs to: the sheet is both, and the plan is measured on its own
        beside = d.reason_code == NOT_FLOOR_PLAN_PAGE_BOUND_TITLE and set(d.view_types) == {DrawingViewType.REFLECTED_CEILING_PLAN.value}
        title = drawn_floor_plan_title(doc[d.page_index]) if unread or beside else None
        found.append(d if title is None else SourceFloorPlanPageDecision(
            d.page_index, FLOOR_PLAN, FLOOR_PLAN_PAGE_DRAWN_TITLE, title, (DrawingViewType.FLOOR_PLAN.value,), sheet_role=FLOOR_PLAN,
            viewport_types=d.view_types if beside else (), is_mixed_sheet=beside))
    existing = [d for d in found if d.classification == FLOOR_PLAN and re.search(
        r"\bEXISTING\b", d.title or drawn_floor_plan_title(doc[d.page_index]) or "", re.IGNORECASE)]
    if existing and any(d.classification == FLOOR_PLAN and d not in existing for d in found):
        found = [d if d not in existing else SourceFloorPlanPageDecision(
            d.page_index, NOT_FLOOR_PLAN, NOT_FLOOR_PLAN_PAGE_EXISTING_BUILDING, d.title, d.view_types, sheet_role="other_drawing",
            viewport_types=d.viewport_types) for d in found]
    return tuple(found)


_A_DRAWINGS_NAME_RE = re.compile(r"\b(?:PLANS?|ELEVATIONS?|SECTIONS?|SCHEDULES?|DETAILS?|PERSPECTIVES?|3D\s+VIEWS?)\b", re.IGNORECASE)
_A_FLOORS_NAME_RE = re.compile(r"(?:[\w&/.-]+\s+){0,5}FLOOR\s+PLANS?(?:\s*[-\u2013]\s*[\w ]{1,24})?", re.IGNORECASE)
_AREA_SUMS_RE = re.compile(r"(?:SITE|AREA|GFA|FSR|FLOOR\s+SPACE|FLOOR\s+AREA)\s+(?:CALCULATIONS?|DIAGRAMS?)(?:\s+(?:PLAN|SHEET|DIAGRAM)S?)?", re.IGNORECASE)
_LISTED_ON_PAGES, _LISTED_DRAWINGS = 3, 4


def _drawing_names_by_page(doc: Any, pages: Sequence[int]) -> dict[int, list[tuple[str, tuple[int, int]]]]:
    out: dict[int, list[tuple[str, tuple[int, int]]]] = {}
    for index in pages:
        found = []
        for block in page_lettering(doc[index]).get("blocks") or ():
            for line in block.get("lines") or ():
                text = " ".join("".join(span.get("text") or "" for span in line.get("spans") or ()).split())
                if 3 < len(text) <= 60 and _A_DRAWINGS_NAME_RE.search(text):
                    found.append((text.upper(), (round(line["bbox"][0] / 3.0), round(line["bbox"][1] / 3.0))))
        out[index] = found
    return out


def _without_the_drawing_list(doc: Any, decisions: tuple[SourceFloorPlanPageDecision, ...]) -> tuple[SourceFloorPlanPageDecision, ...]:
    """A drawing list printed on every sheet names other sheets, not this one; and a sheet of area sums repeats floors that have their own.

    The list is four or more different drawings, named at the same spots on three or more sheets. A sheet called a floor plan only
    because the list says "floor plan" is not one.
    """
    called = [d for d in decisions if d.classification == FLOOR_PLAN]
    if len(called) < 2:
        return decisions
    try:
        names = _drawing_names_by_page(doc, [d.page_index for d in called])
    except Exception:  # noqa: BLE001 - a page that cannot be read keeps its role
        return decisions
    seen: dict[tuple[str, tuple[int, int]], int] = {}
    for found in names.values():
        for entry in set(found):
            seen[entry] = seen.get(entry, 0) + 1
    listed = {entry for entry, times in seen.items() if times >= _LISTED_ON_PAGES}
    listed = listed if len({text for text, _spot in listed}) >= _LISTED_DRAWINGS else set()
    own = {index: [entry[0] for entry in found if entry not in listed] for index, found in names.items()}
    floors = {index: {t for t in found if _A_FLOORS_NAME_RE.fullmatch(t)} for index, found in own.items()}
    out = []
    for d in decisions:
        if d.classification == FLOOR_PLAN:
            others = set().union(*(f for index, f in floors.items() if index != d.page_index and len(f) == 1), set())
            only_listed = bool(listed) and not floors[d.page_index] and any(_A_FLOORS_NAME_RE.fullmatch(t) for t, _spot in listed)
            sums = any(_AREA_SUMS_RE.fullmatch(t) for t in own[d.page_index]) and bool(floors[d.page_index]) and floors[d.page_index] <= others
            if only_listed or sums:
                role = "elevation" if any("ELEVATION" in t for t in own[d.page_index]) else "other_drawing"
                title = next(iter(own[d.page_index]), None)
                d = replace(d, classification=NOT_FLOOR_PLAN, reason_code=NOT_FLOOR_PLAN_PAGE_BOUND_TITLE, title=title, view_types=(role,),
                            sheet_role=role, authenticated_floor_plan_viewport_count=0, viewport_types=(role,), is_mixed_sheet=False)
            elif listed and floors[d.page_index] and not _A_FLOORS_NAME_RE.search(d.title or ""):
                d = replace(d, title=sorted(floors[d.page_index])[0])                     # "DRAWING INDEX" is the list's heading
        out.append(d)
    return tuple(out)


_A_LISTED_DRAWING_RE = re.compile(r"\s*[A-Z]{0,3}[-.]?\d{1,3}[.):]?\s+\S.*", re.IGNORECASE)


def _without_covers(doc: Any, decisions: tuple[SourceFloorPlanPageDecision, ...]) -> tuple[SourceFloorPlanPageDecision, ...]:
    """A sheet that lists the set's drawings and has next to nothing drawn on it is the cover, whatever its title block was left saying."""
    from pb_shared_native_vector_inventory import shared_native_drawings
    out = []
    for d in decisions:
        if d.classification == FLOOR_PLAN and len(shared_native_drawings(doc[d.page_index])) < _MIN_PLAN_LINEWORK and not doc[d.page_index].get_images():
            listed = {text for text, _spot in _drawing_names_by_page(doc, [d.page_index])[d.page_index] if _A_LISTED_DRAWING_RE.fullmatch(text)}
            if len(listed) >= _LISTED_DRAWINGS:
                d = replace(d, classification=NOT_FLOOR_PLAN, reason_code=NOT_FLOOR_PLAN_PAGE_BOUND_TITLE, view_types=("register",), sheet_role="other_drawing",
                            authenticated_floor_plan_viewport_count=0, viewport_types=("register",), is_mixed_sheet=False)
        out.append(d)
    return tuple(out)


_FEWEST_ROOMS_BESIDE = 3
_NOT_THE_NEW_PLAN_RE = re.compile(r"\b(?:EXISTING|EX|DEMOLITION|DEMO)\b", re.IGNORECASE)


def _with_plans_beside_elevations(doc: Any, decisions: tuple[SourceFloorPlanPageDecision, ...]) -> tuple[SourceFloorPlanPageDecision, ...]:
    """A sheet known by its elevations that draws a floor plan beside them, under a title of its own and with its rooms named, is that plan's sheet."""
    looked = {DrawingViewType.ELEVATION.value, DrawingViewType.SECTION.value}
    out = []
    for d in decisions:
        by_elevations = d.reason_code == NOT_FLOOR_PLAN_PAGE_BOUND_TITLE and d.view_types and set(d.view_types) <= looked
        if ((by_elevations or d.reason_code == UNPROVEN_FLOOR_PLAN_PAGE and looked & set(d.viewport_types))
                and DrawingViewType.FLOOR_PLAN.value in d.viewport_types and not _NOT_THE_NEW_PLAN_RE.search(d.title or "")):
            title = _plan_beside(doc[d.page_index])
            if title:
                d = SourceFloorPlanPageDecision(d.page_index, FLOOR_PLAN, FLOOR_PLAN_PAGE_DRAWN_TITLE, title, (DrawingViewType.FLOOR_PLAN.value,),
                                                sheet_role=FLOOR_PLAN, viewport_types=d.viewport_types, is_mixed_sheet=True)
        out.append(d)
    return tuple(out)


def _plan_beside(page: Any) -> Optional[str]:
    from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE
    from pb_residential_plan_beside_elevations import plan_part_of_sheet, within
    from pb_shared_native_vector_inventory import shared_native_drawings
    tokens = [{"text": " ".join("".join(str(s.get("text") or "") for s in line.get("spans") or ()).split()), "bbox": tuple(line["bbox"])}
              for block in page_lettering(page).get("blocks") or () for line in block.get("lines") or ()]
    tokens = [t for t in tokens if t["text"]]
    drawings = shared_native_drawings(page)
    if len(drawings) < _MIN_PLAN_LINEWORK:
        return None
    part = plan_part_of_sheet(page, tokens, drawings, _OUTLINED_ROOM_RE)
    if part is None:
        return None
    here = [t["text"] for t in tokens if within(t["bbox"], part)]
    title = next((t for t in here if re.search(r"\bFLOOR\s*PLAN$", t.upper())), None)
    rooms = {t.upper() for t in here if len(t) <= 24 and _OUTLINED_ROOM_RE.search(t.upper())}
    return title if title and not _NOT_THE_NEW_PLAN_RE.search(title) and len(rooms) >= _FEWEST_ROOMS_BESIDE else None


def classify_source_floor_plan_pages(
    doc: Any,
    page_indices: Iterable[int],
    *,
    allow_corroborated_ocr_titles: bool = False,
    allow_drawn_titles: bool = False,
) -> SourceFloorPlanPageScope:
    """Classify the selected pages of one open PDF from source evidence only."""
    if type(allow_corroborated_ocr_titles) is not bool:
        raise TypeError("allow_corroborated_ocr_titles must be a bool")
    selected = tuple(
        sorted({int(i) for i in page_indices if isinstance(i, int) and 0 <= int(i) < len(doc)})
    )
    # One set is classified by several stages of a run: each page's native evidence is judged once.
    decisions = tuple(
        once_per_page(page, ("floor-plan-page-role", index), lambda page=page, index=index: _classify_page(page, index))
        for index, page in ((index, doc[index]) for index in selected)
    )
    if allow_drawn_titles:
        decisions = _with_plans_beside_elevations(doc, _without_covers(doc, _without_the_drawing_list(doc, decisions)))
        decisions = _with_drawn_titles(doc, decisions)
    if (
        allow_corroborated_ocr_titles
        and decisions
        and all(d.classification == UNPROVEN for d in decisions)
    ):
        decisions = _apply_corroborated_ocr_title_fallback(doc, selected, decisions)
    if allow_drawn_titles and allow_corroborated_ocr_titles and not any(d.classification == FLOOR_PLAN for d in decisions):
        decisions = _with_outlined_titles(doc, decisions)
    floor = tuple(d.page_index for d in decisions if d.classification == FLOOR_PLAN)
    other = tuple(d.page_index for d in decisions if d.classification == NOT_FLOOR_PLAN)
    return SourceFloorPlanPageScope(
        decisions=decisions,
        selected_page_indices=selected,
        floor_plan_page_indices=floor,
        other_drawing_page_indices=other,
    )


_OWNED_PDF_SCOPE_CACHE = ContextVar("owned_pdf_floor_plan_scope_cache", default=None)


@contextmanager
def _owned_pdf_scope_cache():
    if _OWNED_PDF_SCOPE_CACHE.get() is not None:
        yield
        return
    token = _OWNED_PDF_SCOPE_CACHE.set({})
    try:
        yield
    finally:
        _OWNED_PDF_SCOPE_CACHE.reset(token)


def _classify_owned_pdf_scope(payload: bytes) -> SourceFloorPlanPageScope:
    """Classify a privately opened, unmodified PDF at its default layer state."""
    import fitz

    if not isinstance(payload, bytes):
        raise TypeError("PDF payload must be immutable bytes")
    cache = _OWNED_PDF_SCOPE_CACHE.get()
    key = (sha256(payload).digest(), classify_source_floor_plan_pages)
    if cache is not None and key in cache:
        return deepcopy(cache[key])
    with fitz.open(stream=payload, filetype="pdf") as doc:
        scope = classify_source_floor_plan_pages(
            doc, range(len(doc)), allow_corroborated_ocr_titles=True, allow_drawn_titles=True
        )
    if cache is not None:
        if len(cache) >= 4:
            cache.pop(next(iter(cache)))
        cache[key] = deepcopy(scope)
    return scope


def source_floor_plan_topology_scope(
    pdf_path: Any,
    page_indices: Sequence[int],
    *,
    allow_corroborated_ocr_titles: bool = False,
) -> Optional[SourceFloorPlanPageScope]:
    """Classify a PDF on disk; ``None`` when it cannot be read (no restriction)."""
    import fitz

    try:
        doc = fitz.open(str(pdf_path))
    except Exception:  # noqa: BLE001
        return None
    try:
        return classify_source_floor_plan_pages(
            doc,
            page_indices,
            allow_corroborated_ocr_titles=allow_corroborated_ocr_titles,
        )
    finally:
        doc.close()


def resolve_production_topology_page_indices(
    doc: Any,
    page_indices: Iterable[int],
    *,
    allow_corroborated_ocr_titles: bool = True,
) -> Optional[tuple[int, ...]]:
    """Live production topology pages for the open document.

    Returns the same restriction contract as closed-project handoff and the
    customer net-wall bridge: ``None`` means unrestricted (caller keeps its
    positive Floor Plan gate); a tuple means source-backed topology scope,
    including corroborated OCR titles for outlined-vector drawing sets.

    Default ``allow_corroborated_ocr_titles=True`` is intentional for general
    production Analyse/extraction. Diagnostic callers that must stay
    default-off should call ``classify_source_floor_plan_pages`` directly.
    Never invents geometry; never grants measurement/commercial authority.
    """
    if type(allow_corroborated_ocr_titles) is not bool:
        raise TypeError("allow_corroborated_ocr_titles must be a bool")
    scope = classify_source_floor_plan_pages(
        doc,
        page_indices,
        allow_corroborated_ocr_titles=allow_corroborated_ocr_titles,
    )
    return scope.topology_page_indices()


__all__ = [
    "FLOOR_PLAN",
    "FLOOR_PLAN_PAGE_BOUND_TITLE",
    "FLOOR_PLAN_PAGE_CORROBORATED_OCR_TITLE",
    "FLOOR_PLAN_PAGE_F07_VIEWPORT",
    "NOT_FLOOR_PLAN",
    "NOT_FLOOR_PLAN_PAGE_BOUND_TITLE",
    "NOT_FLOOR_PLAN_PAGE_CORROBORATED_OCR_TITLE",
    "NOT_FLOOR_PLAN_PAGE_DOCUMENT_HEADER",
    "NOT_FLOOR_PLAN_PAGE_SCHEDULE_VIEWPORT",
    "NOT_FLOOR_PLAN_PAGE_ENGINEERING_DETAIL",
    "SOURCE_FLOOR_PLAN_PAGE_SCOPE_SCHEMA_VERSION",
    "SourceFloorPlanPageDecision",
    "SourceFloorPlanPageScope",
    "SourceSetAdmissionPacket",
    "UNPROVEN",
    "UNPROVEN_FLOOR_PLAN_PAGE",
    "UNREADABLE_FLOOR_PLAN_PAGE",
    "classify_source_floor_plan_pages",
    "resolve_production_topology_page_indices",
    "source_floor_plan_topology_scope",
]
