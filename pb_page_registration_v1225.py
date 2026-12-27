"""PlanReader v1.2.25 reliable sheet registration and mapper preflight.

Architectural sheets contain many references to other drawings.  Registration must
therefore prefer the issued title block over arbitrary words elsewhere on the page.
The permanent sheet identity remains document_id + page_no; detected labels/titles
are editable metadata and manual edits are never overwritten automatically.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import pb_auto_geometry_v1219 as auto
import pb_memory_stability_v1220 as memory
import pb_page_title_authority as title_authority
from pb_sheet_names import SHEET_TYPES, sheet_names, sheet_type

VERSION = "1.2.26"
SETTING_PREFIX = "page_registration_v1225_"

# Process-local only: Streamlit reruns reuse this module, but a process restart
# intentionally discards the cache so deployment/code changes always force a
# fresh registration pass.
_REGISTRATION_CACHE: Dict[Tuple[int, int], str] = {}

_DRAWING_CODE_RE = re.compile(r"\b([A-Z]{1,5}(?:[-_.]?[A-Z]{0,3})?[-_.]?\d{2,4}(?:[-_.][A-Z0-9]{1,4})?)\b", re.I)
_SCALE_RE = re.compile(r"(?<!\d)1\s*:\s*(\d{2,4})(?!\d)", re.I)
_REV_RE = re.compile(
    r"\bREV(?:ISION)?(?:\s*[:#-]\s*|\s+)([A-Z0-9]{1,4})\b",
    re.I,
)
_EXCLUDED_CODE_PREFIXES = {
    "PT", "PF", "WF", "EC", "FC", "IP", "EP", "CEIL", "SOF", "RBL", "SCR",
    "SHD", "DP", "GD", "RS", "BC", "BA", "SK", "D", "W",
}

_TYPE_RULES: Dict[str, Tuple[str, ...]] = {
    "Title / Drawing Register": ("drawing register", "drawing schedule", "cover sheet", "title sheet", "sheet index"),
    "Reflected Ceiling Plan": ("reflected ceiling plan", "reflected ceiling", "rcp", "ceiling layout"),
    "Floor Plan": ("floor plan", "partition plan", "unit plan", "apartment plan", "general arrangement", "ga plan", "tenancy plan", "layout plan"),
    "Roof Plan": ("roof plan", "roof layout"),
    "Elevation": ("external elevation", "building elevation", "elevations", "north elevation", "south elevation", "east elevation", "west elevation", "street elevation"),
    "Section": ("building section", "wall section", "cross section", "sections"),
    "Render / Artist's Impression": ("artist's impression", "artists impression", "artist impression", "perspective", "3d view", "3d render", "visualisation", "visualization"),
    "Door / Window Schedule": ("door schedule", "window schedule", "door and window schedule", "door elevations", "window elevations"),
    "Finishes Schedule": ("finish schedule", "finishes schedule", "finishing schedule", "material schedule", "colour schedule", "color schedule", "paint schedule", "schedule of finishes"),
    "Specification": ("painting specification", "architectural specification", "specification"),
    "Structural": ("structural plan", "structural", "steel framing", "footing plan"),
    "Services": ("mechanical services", "electrical services", "hydraulic services", "fire services", "services plan"),
    "Landscape / Civil": ("landscape plan", "civil plan", "stormwater", "pavement plan"),
}

# Historical specificity order. Equal scores abstain; this list does not pick a winner.
_TYPE_PRIORITY = [
    "Reflected Ceiling Plan", "Door / Window Schedule", "Finishes Schedule",
    "Render / Artist's Impression", "Floor Plan", "Roof Plan", "Elevation", "Section",
    "Title / Drawing Register", "Specification", "Structural", "Services", "Landscape / Civil",
]


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _low(value: Any) -> str:
    return _norm(value).lower()


_SHEET_INDEX_HEADINGS = frozenset({
    "drawing index", "drawing register", "drawing schedule", "sheet index", "title sheet",
})


def _sheet_index_heading(text: Any) -> bool:
    """True when a line is itself a sheet-index heading, not a reference to one."""
    for raw in str(text or "").splitlines():
        line = _low(raw)
        if not line or line.startswith(("refer ", "see ", "matchline ", "keynote ")):
            continue
        if line in _SHEET_INDEX_HEADINGS:
            return True
    return False


def _manual_key(page_id: int) -> str:
    return f"{SETTING_PREFIX}{int(page_id)}_manual"


def _meta_key(page_id: int) -> str:
    return f"{SETTING_PREFIX}{int(page_id)}_meta"


def _snapshot_manual_registration(app: Any, document_id: int) -> Dict[int, Dict[str, Any]]:
    """Capture estimator-owned registration fields before a page re-render."""
    out: Dict[int, Dict[str, Any]] = {}
    rows = app.lquery(
        "SELECT id,workspace_id,page_no,page_label,page_type,scale_text "
        "FROM pages WHERE document_id=? ORDER BY page_no,id",
        (int(document_id),),
    )
    for raw in rows:
        row = dict(raw)
        page_id = int(row.get("id") or 0)
        workspace_id = int(row.get("workspace_id") or 0)
        if not page_id or not workspace_id:
            continue
        if str(app.workspace_setting(workspace_id, _manual_key(page_id), "")) != "1":
            continue
        out[int(row.get("page_no") or 0)] = {
            "workspace_id": workspace_id,
            "page_label": str(row.get("page_label") or ""),
            "page_type": str(row.get("page_type") or "Other"),
            "scale_text": str(row.get("scale_text") or ""),
            "meta": str(app.workspace_setting(
                workspace_id, _meta_key(page_id), "{}"
            ) or "{}"),
        }
    return out


def _restore_manual_registration(
    app: Any,
    document_id: int,
    snapshot: Dict[int, Dict[str, Any]],
) -> int:
    if not snapshot:
        return 0
    rows = app.lquery(
        "SELECT id,workspace_id,page_no FROM pages "
        "WHERE document_id=? ORDER BY page_no,id",
        (int(document_id),),
    )
    restored = 0
    for raw in rows:
        row = dict(raw)
        saved = snapshot.get(int(row.get("page_no") or 0))
        if saved is None:
            continue
        page_id = int(row.get("id") or 0)
        workspace_id = int(row.get("workspace_id") or saved["workspace_id"])
        if not page_id or not workspace_id:
            continue
        app.lexecute(
            "UPDATE pages SET page_label=?,page_type=?,scale_text=? WHERE id=?",
            (
                saved["page_label"],
                saved["page_type"],
                saved["scale_text"],
                page_id,
            ),
        )
        app.set_workspace_setting(workspace_id, _manual_key(page_id), "1")
        app.set_workspace_setting(workspace_id, _meta_key(page_id), saved["meta"])
        restored += 1
    return restored


def _registration_input_signature(
    app: Any,
    *,
    workspace_id: int,
    document_id: int,
    path: Path,
    file_name: str,
    rows: Sequence[Dict[str, Any]],
) -> str:
    """Fingerprint only inputs that can change automatic registration output."""
    try:
        stat = path.stat()
        source = {
            "path": str(path.resolve()),
            "size": int(stat.st_size),
            "mtime_ns": int(stat.st_mtime_ns),
        }
    except OSError:
        source = {"path": str(path), "size": None, "mtime_ns": None}

    pages = []
    for raw in rows:
        row = dict(raw)
        page_id = int(row.get("id") or 0)
        manual = str(app.workspace_setting(
            int(workspace_id), _manual_key(page_id), ""
        )) == "1"
        pages.append({
            "id": page_id,
            "page_no": int(row.get("page_no") or 0),
            "page_label": str(row.get("page_label") or ""),
            "page_type": str(row.get("page_type") or ""),
            "scale_text": str(row.get("scale_text") or ""),
            "extracted_text_sha1": hashlib.sha1(
                str(row.get("extracted_text") or "").encode()
            ).hexdigest(),
            "manual": manual,
        })

    payload = {
        "version": VERSION,
        "title_authority_version": str(getattr(title_authority, "VERSION", "")),
        "title_reader_module": str(getattr(title_block_evidence, "__module__", "")),
        "title_reader_name": str(getattr(title_block_evidence, "__qualname__", "")),
        "workspace_id": int(workspace_id),
        "document_id": int(document_id),
        "file_name": str(file_name or ""),
        "source": source,
        "pages": pages,
    }
    return hashlib.sha1(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


_LABELLED_SHEET_RE = re.compile(
    r"(?:DRAWING|DWG|SHEET)\s*(?:NO\.?|NUMBER|#)?\s*[:\-]?\s*([A-Z][A-Z0-9._-]{1,14}\d[A-Z0-9._-]*)",
    re.I,
)


def _unique_scale(text: Any) -> str:
    """Return one printed scale. Two different denominators abstain."""
    found = {int(match.group(1)) for match in _SCALE_RE.finditer(str(text or ""))}
    if len(found) != 1:
        return ""
    return f"1:{next(iter(found))}"


def _unique_revision(text: Any) -> str:
    """Return one printed revision token. Two different tokens abstain."""
    found = {match.group(1).upper() for match in _REV_RE.finditer(str(text or ""))}
    if len(found) != 1:
        return ""
    return next(iter(found))


def _accepted_sheet_code(value: str) -> str:
    code = value.upper().strip(" ._-:")
    if not code or ":" in code:
        return ""
    prefix_match = re.match(r"[A-Z]+", code)
    prefix = prefix_match.group(0) if prefix_match else ""
    if prefix in _EXCLUDED_CODE_PREFIXES:
        return ""
    if code.isdigit() or len(code) < 3:
        return ""
    return code


def _candidate_code(text: Any) -> str:
    """Pick a drawing/sheet number while rejecting finish/door/detail tags.

    One labelled sheet number is that number. Two labelled numbers abstain.
    With no label, one remaining code is kept and two remaining codes abstain.
    """
    raw = str(text or "")
    labelled: List[str] = []
    for match in _LABELLED_SHEET_RE.finditer(raw):
        code = _accepted_sheet_code(match.group(1))
        if code and code not in labelled:
            labelled.append(code)
    if len(labelled) == 1:
        return labelled[0]
    if len(labelled) > 1:
        return ""
    found: List[str] = []
    for match in _DRAWING_CODE_RE.finditer(raw):
        code = _accepted_sheet_code(match.group(1))
        if code and code not in found:
            found.append(code)
    if len(found) == 1:
        return found[0]
    return ""


def _group_words(words: Iterable[Sequence[Any]], y_tolerance: float = 4.5) -> List[Dict[str, Any]]:
    usable = []
    for word in words or []:
        if len(word) < 5:
            continue
        try:
            x0, y0, x1, y1 = map(float, word[:4])
            text = str(word[4]).strip()
        except Exception:
            continue
        if text:
            usable.append((x0, y0, x1, y1, text))
    usable.sort(key=lambda item: (item[1], item[0]))
    lines: List[List[Tuple[float, float, float, float, str]]] = []
    for item in usable:
        cy = (item[1] + item[3]) / 2.0
        placed = False
        for line in lines[-8:]:
            ly = sum((part[1] + part[3]) / 2.0 for part in line) / len(line)
            if abs(cy - ly) <= y_tolerance:
                line.append(item); placed = True; break
        if not placed:
            lines.append([item])
    out = []
    for line in lines:
        line.sort(key=lambda item: item[0])
        out.append({
            "text": _norm(" ".join(item[4] for item in line)),
            "bbox": [min(item[0] for item in line), min(item[1] for item in line), max(item[2] for item in line), max(item[3] for item in line)],
        })
    return out


def title_block_evidence(pdf_page: Any) -> Dict[str, Any]:
    """Extract title-block text from the lower/right sheet bands.

    Different architects place title blocks either across the bottom or down the
    right edge.  We score both regions and retain their line geometry for audit.
    """
    rect = pdf_page.rect
    width, height = float(rect.width), float(rect.height)
    words = pdf_page.get_text("words") or []
    title_words = []
    for word in words:
        if len(word) < 5:
            continue
        x0, y0, x1, y1 = map(float, word[:4])
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        if cy >= height * 0.70 or cx >= width * 0.68:
            title_words.append(word)
    lines = _group_words(title_words)
    text = "\n".join(line["text"] for line in lines if line["text"])
    full_text = pdf_page.get_text("text") or ""
    code = _candidate_code(text)
    if not code:
        code = _candidate_code("\n".join(line["text"] for line in lines[-12:]))
    return {
        "text": text,
        "lines": lines,
        "drawing_no": code,
        "scale": _unique_scale(text),
        "revision": _unique_revision(text),
        "full_text": full_text,
    }


def _reference_line(line: str) -> bool:
    return line.startswith(("refer ", "see ", "matchline ", "keynote "))


def _voting_text(value: Any) -> str:
    """Sheet text with reference lines removed so a cross-reference cannot vote."""
    lines = []
    for raw in str(value or "").splitlines():
        line = _low(raw)
        if line and not _reference_line(line):
            lines.append(line)
    return "\n".join(lines)


def _phrase_present(text: str, phrase: str) -> bool:
    if phrase == "rcp":
        return re.search(r"\brcp\b", text) is not None
    return phrase in text


def _kept_phrase_hits(text: str) -> List[Tuple[str, str]]:
    """Phrase hits on one text, without a shorter phrase inside a longer hit."""
    matched = [
        (name, phrase)
        for name, phrases in _TYPE_RULES.items()
        for phrase in phrases
        if _phrase_present(text, phrase)
    ]
    return [
        (name, phrase)
        for name, phrase in matched
        if not any(phrase != other and phrase in other for _name, other in matched)
    ]


def _heading_types(text: Any) -> set[str]:
    """Distinct sheet types named by this page's own non-reference lines."""
    found: set[str] = set()
    for raw in str(text or "").splitlines():
        line = _low(raw)
        if not line or _reference_line(line):
            continue
        found.update(name for name, _phrase in _kept_phrase_hits(line))
    return found


def weighted_page_type(full_text: Any, file_name: Any = "", title_block: Any = "") -> Tuple[str, int, str]:
    """Score sheet type from the title block and this page's text.

    ``file_name`` is accepted so existing callers keep working. It is not
    evidence: a PDF named like a floor plan must not type an elevation, and
    it must not type a page whose own text has no sheet heading. Two sheet
    types on the page's own lines abstain. ``_TYPE_PRIORITY`` is not a winner.
    """
    del file_name
    if _sheet_index_heading(title_block) or (not _low(title_block) and _sheet_index_heading(full_text)):
        return "Title / Drawing Register", 90, "sheet index heading"
    title_types = _heading_types(title_block)
    if len(title_types) > 1:
        return "Other", 0, "competing title block headings"
    if not title_types and len(_heading_types(full_text)) > 1:
        return "Other", 0, "competing page headings"
    sources = [(_voting_text(title_block), 12, "title block"), (_voting_text(full_text), 2, "page text")]
    scores: Dict[str, int] = {name: 0 for name in _TYPE_RULES}
    evidence: Dict[str, List[str]] = {name: [] for name in _TYPE_RULES}
    for haystack, weight, source_name in sources:
        for name, phrase in _kept_phrase_hits(haystack):
            scores[name] += weight + min(3, len(phrase) // 8)
            evidence[name].append(f"{source_name}: {phrase}")
    # A title-block plan/elevation heading should dominate reference bubbles.
    tb = _voting_text(title_block)
    if "partition plan" in tb or "unit plan" in tb or "floor plan" in tb or "general arrangement" in tb:
        scores["Floor Plan"] += 20
    if "reflected ceiling" in tb or re.search(r"\brcp\b", tb):
        scores["Reflected Ceiling Plan"] += 22
    if "elevation" in tb:
        scores["Elevation"] += 18
    if "finish" in tb and "schedule" in tb:
        scores["Finishes Schedule"] += 22
    best_score = max(scores.values(), default=0)
    if best_score <= 0:
        return "Other", 0, "No reliable sheet-title evidence"
    winners = [name for name, score in scores.items() if score == best_score]
    if len(winners) != 1:
        return "Other", 0, "tied sheet types"
    best = winners[0]
    runner_up = max((value for name, value in scores.items() if name != best), default=0)
    confidence = max(0, min(100, 55 + best_score * 3 - runner_up * 2))
    return best, confidence, "; ".join(evidence.get(best, [])[:4])


def resolved_title_role_fallback(page_type, confidence, evidence, result):
    """Connect an accepted title-field reading to the register, not geometry authority.

    Never override an existing type or a competing-heading abstention. A
    discipline-qualified plan is not an architectural floor plan.
    """
    if (page_type != "Other" or evidence != "No reliable sheet-title evidence"
            or not isinstance(result, title_authority.PageTitle)
            or result.source != "label" or result.confidence < 90
            or not result.title):
        return page_type, confidence, evidence
    title = _low(result.title)
    if _reference_line(title):
        return page_type, confidence, evidence
    if re.search(r"\b(?:electrical|mechanical|hydraulic|plumbing|fire protection|lighting|power|services|hvac)\b", title):
        if "floor plan" in title or "ceiling plan" in title:
            return "Services", result.confidence, "accepted title field: " + result.title
        return page_type, confidence, evidence
    # Do not type an alternative structural/finish plan merely because it
    # contains the words floor plan. Existing native-text rules are unchanged.
    if re.search(r"\b(?:structural|slab|footing|framing|demolition|existing|site|landscape|civil|furniture|finishes?)\b", title) and "floor plan" in title:
        return page_type, confidence, evidence
    types = _heading_types(result.title)
    if len(types) != 1:
        return page_type, confidence, evidence
    return next(iter(types)), result.confidence, "accepted title field: " + result.title


def classify_page(text: str, file_name: str, page_no: int) -> Tuple[str, str]:
    """Fallback type used before native title-block geometry is available.

    The label stays ``Page N``. The first drawing-code token on the page is
    not this sheet's number; title-block resolution fills a neutral label
    only when that evidence is unique.
    """
    page_type, _confidence, _evidence = weighted_page_type(text, file_name, "")
    return page_type, f"Page {int(page_no)}"


def _authoritative_page_label(current: Any, page_no: int, sheet_number: Any) -> str:
    """Fill only neutral page labels from positive title-block sheet-number evidence.

    Existing non-neutral labels may already be referenced by take-off rows, mapper
    state, or 3D evidence, so automatic processing must not silently rename them.
    New or neutral labels (Page N or blank) may adopt the page-title authority's
    explicitly bound sheet number. If no such evidence exists, fail closed to the
    neutral page identifier.
    """
    existing = _norm(current)
    neutral = not existing or bool(re.fullmatch(r"page\s+\d+", existing, re.I))
    if not neutral:
        return existing
    strong = title_authority.normalise_sheet_number(str(sheet_number or ""))
    return strong or existing or f"Page {int(page_no)}"

def _sheet_title(title_text: Any, drawing_no: str, page_type: str) -> str:
    lines = [_norm(line) for line in str(title_text or "").splitlines() if _norm(line)]
    reject = ("project", "client", "drawing no", "sheet no", "scale", "revision", "rev ", "date", "drawn", "checked", "copyright")
    candidates = []
    for line in lines:
        low = line.lower()
        if drawing_no and drawing_no.lower() in low and len(line) <= len(drawing_no) + 12:
            continue
        if any(token in low for token in reject):
            continue
        type_hit = any(phrase in low for phrase in _TYPE_RULES.get(page_type, ()))
        if type_hit:
            candidates.append((3, line))
        elif 4 <= len(line) <= 80:
            candidates.append((1, line))
    return max(candidates, key=lambda item: (item[0], len(item[1])), default=(0, ""))[1]


def _registration_settings_for_workspace(
    app: Any, workspace_id: int
) -> Optional[Dict[str, str]]:
    try:
        rows = app.lquery(
            "SELECT key,value FROM workspace_settings "
            "WHERE workspace_id=? AND key LIKE ? ORDER BY key",
            (int(workspace_id), f"{SETTING_PREFIX}%"),
        )
    except sqlite3.OperationalError as exc:
        # Legacy adapters may provide settings outside the register database.
        # Preserve their existing accessor; never hide other database errors.
        if "no such table: workspace_settings" not in str(exc):
            raise
        return None
    return {
        str(row["key"]): row["value"]
        for row in rows
        if str(row["key"]).startswith(SETTING_PREFIX)
    }


def _registration_setting(app, workspace_id, settings, key, default):
    if settings is None:
        return app.workspace_setting(workspace_id, key, default)
    return settings.get(key, default)


def sync_drawing_register(app: Any, workspace_id: int) -> int:
    """Upsert by immutable document/page source reference, removing stale duplicates."""
    pages = app.lquery(
        """SELECT p.id,p.page_no,p.page_label,p.page_type,p.scale_text,d.file_name
           FROM pages p JOIN documents d ON d.id=p.document_id
           WHERE p.workspace_id=? ORDER BY p.document_id,p.page_no,p.id""",
        (int(workspace_id),),
    )
    registration_settings = _registration_settings_for_workspace(app, workspace_id)
    source_counts: Dict[str, int] = {}
    for page in pages:
        source = f"{page.get('file_name')} p{page.get('page_no')}"
        source_counts[source] = source_counts.get(source, 0) + 1

    existing_rows = app.lquery(
        "SELECT id,source_reference FROM register_items "
        "WHERE workspace_id=? AND register_name='drawing_register' "
        "ORDER BY source_reference,id",
        (int(workspace_id),),
    )
    existing_by_source: Dict[str, List[Dict[str, Any]]] = {}
    for raw in existing_rows:
        row = dict(raw)
        existing_by_source.setdefault(str(row.get("source_reference") or ""), []).append(row)

    changed = 0
    for page in pages:
        source = f"{page.get('file_name')} p{page.get('page_no')}"
        meta_raw = _registration_setting(app, workspace_id, registration_settings, _meta_key(int(page["id"])), "{}")
        try:
            meta = json.loads(str(meta_raw or "{}"))
        except Exception:
            meta = {}
        title = title_authority.display_title(meta, int(page.get("page_no") or 0), str(page.get("page_label") or ""))
        detail = str(page.get("page_type") or "Other")
        if meta.get("title"):
            detail = f"{detail} · {meta['title']}"
        # Normal drawing sources are unique by file/page, so reuse the one
        # workspace-wide lookup above. If a workspace contains duplicate
        # file/page source references, preserve the historical sequential
        # semantics by querying that ambiguous source live.
        if source_counts.get(source, 0) > 1:
            existing = app.lquery(
                "SELECT id FROM register_items "
                "WHERE workspace_id=? AND register_name='drawing_register' "
                "AND source_reference=? ORDER BY id",
                (int(workspace_id), source),
            )
        else:
            existing = existing_by_source.get(source, [])
        status = "Reviewed" if page.get("page_type") != "Other" else "To classify"
        priority = str(page.get("scale_text") or "")
        if existing:
            keep_id = int(existing[0]["id"])
            app.lexecute(
                "UPDATE register_items SET item_no=?,title=?,detail=?,priority=?,status=? WHERE id=?",
                (str(page.get("page_label") or ""), title, detail, priority, status, keep_id),
            )
            for duplicate in existing[1:]:
                app.lexecute("DELETE FROM register_items WHERE id=?", (int(duplicate["id"]),))
            changed += 1
        else:
            app.lexecute(
                """INSERT INTO register_items(workspace_id,register_name,item_no,title,detail,priority,source_reference,status,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (int(workspace_id), "drawing_register", str(page.get("page_label") or ""), title, detail, priority, source, status, app.now_stamp()),
            )
            changed += 1
    return changed


def repair_document_registration(app: Any, document_id: int, *, initial_index: bool = False) -> Dict[str, Any]:
    docs = app.lquery("SELECT id,workspace_id,path,file_name FROM documents WHERE id=?", (int(document_id),))
    if not docs:
        return {"updated": 0, "pages": []}
    doc = docs[0]
    path = Path(str(doc.get("path") or ""))
    rows = app.lquery("SELECT * FROM pages WHERE document_id=? ORDER BY page_no,id", (int(document_id),))
    workspace_id = int(doc["workspace_id"])
    cache_key = (workspace_id, int(document_id))
    signature = _registration_input_signature(
        app,
        workspace_id=workspace_id,
        document_id=int(document_id),
        path=path,
        file_name=str(doc.get("file_name") or ""),
        rows=rows,
    )
    if rows and _REGISTRATION_CACHE.get(cache_key) == signature:
        return {
            "updated": 0,
            "pages": [],
            "workspace_id": workspace_id,
            "cached": len(rows),
        }

    by_no = {int(row.get("page_no") or 0): dict(row) for row in rows}
    updated: List[Dict[str, Any]] = []
    pending: List[Tuple[Dict[str, Any], Dict[str, Any], Any, str]] = []
    pdf = None
    if path.is_file() and path.suffix.lower() == ".pdf" and getattr(app, "fitz", None) is not None:
        try:
            pdf = app.fitz.open(path)
        except Exception:
            pdf = None
    try:
        for page_no, page in by_no.items():
            if str(app.workspace_setting(int(doc["workspace_id"]), _manual_key(int(page["id"])), "")) == "1":
                continue
            title = {"text": "", "drawing_no": "", "scale": "", "revision": "", "full_text": str(page.get("extracted_text") or "")}
            analysis = title_authority.PageAnalysis(page_no=page_no, width=0.0, height=0.0, source="none")
            if pdf is not None and 1 <= page_no <= len(pdf):
                try:
                    pdf_page = pdf.load_page(page_no - 1)
                    title = title_block_evidence(pdf_page)
                    analysis = title_authority.analyse_page(pdf_page, page_no)
                except Exception:
                    pass
            full_text = str(title.get("full_text") or page.get("extracted_text") or "")
            page_type, confidence, evidence = weighted_page_type(full_text, str(doc.get("file_name") or ""), title.get("text"))
            current_label = str(page.get("page_label") or "")
            drawing_no = _authoritative_page_label(current_label, page_no, "")
            scale = str(page.get("scale_text") or "")
            if not scale and title.get("scale"):
                scale = str(title["scale"])
            # Do not write a weak drawing-number guess into page_label here. The
            # document-level title authority resolves explicit sheet-number evidence
            # below, after sibling title-block layout evidence is available.
            app.lexecute(
                "UPDATE pages SET page_type=?,scale_text=? WHERE id=?",
                (page_type, scale, int(page["id"])),
            )
            meta = {
                "version": VERSION, "confidence": int(confidence), "evidence": evidence,
                "drawing_no": drawing_no, "legacy_drawing_no_candidate": str(title.get("drawing_no") or _candidate_code(title.get("text")) or ""),
                "revision": str(title.get("revision") or ""), "detected_scale": str(title.get("scale") or ""),
            }
            pending.append((page, meta, analysis, page_type))
        # The drawing title comes from the page-title authority, resolved across
        # the document's sheets; it fails closed instead of guessing.
        try:
            printed = sheet_names([pdf.load_page(i) for i in range(len(pdf))]) if pdf is not None else {}
        except Exception:
            printed = {}
        for (page, meta, _analysis, page_type), result in zip(pending, title_authority.resolve_document([item[2] for item in pending])):
            meta.update(result.meta())
            if not meta.get("title") and printed.get(int(page.get("page_no") or 0) - 1):
                meta.update(title=printed[int(page["page_no"]) - 1], title_source="same_place",
                            title_reason="printed in the same place on every sheet of the set")
            resolved_type, confidence, evidence = resolved_title_role_fallback(
                page_type, meta["confidence"], meta["evidence"], result)
            if resolved_type != page_type:
                app.lexecute("UPDATE pages SET page_type=? WHERE id=?", (resolved_type, int(page["id"])))
                page_type = resolved_type
                meta.update(confidence=confidence, evidence=evidence)
                # During first indexing only, the zero from preliminary native
                # triage is not an estimator decision. Reconcile the accepted
                # title before the normal selection lock sees it. Never unlock
                # an already indexed document on repair/reprocess.
                if initial_index and auto.page_relevance(resolved_type)[0]:
                    app.lexecute("UPDATE pages SET selected=1 WHERE id=?", (int(page["id"]),))
            named = sheet_type(meta.get("title"))
            if named and named != page_type:
                # the sheet says what it is: a phrase found elsewhere on the page never outvotes its own printed name
                app.lexecute("UPDATE pages SET page_type=? WHERE id=?", (named, int(page["id"])))
                page_type = named
                meta.update(confidence=max(int(meta.get("confidence") or 0), 90), evidence="printed sheet name: " + str(meta["title"]))
            page_no = int(page.get("page_no") or 0)
            final_label = _authoritative_page_label(page.get("page_label"), page_no, result.sheet_number)
            if re.fullmatch(r"page\s+\d+", final_label, re.I) and meta.get("title"):
                final_label = _norm(f"{result.sheet_number or ''} {meta['title']}")
            if final_label != _norm(page.get("page_label")):
                app.lexecute("UPDATE pages SET page_label=? WHERE id=?", (final_label, int(page["id"])))
            meta["drawing_no"] = final_label
            app.set_workspace_setting(int(doc["workspace_id"]), _meta_key(int(page["id"])), json.dumps(meta, separators=(",", ":")))
            updated.append({"page_id": int(page["id"]), "page_no": page_no, "label": final_label,
                            "title": str(meta.get("title") or ""), "type": page_type, "confidence": meta["confidence"]})
    finally:
        if pdf is not None:
            try:
                pdf.close()
            except Exception:
                pass
    try:
        auto.auto_select_document_pages(app, int(document_id))
    except Exception:
        pass
    sync_drawing_register(app, workspace_id)
    # Re-read the rows after registration because page labels/types/scales may
    # have changed. Caching the post-write state avoids a guaranteed miss on
    # the next Streamlit rerun while preserving exact invalidation semantics.
    final_rows = app.lquery(
        "SELECT * FROM pages WHERE document_id=? ORDER BY page_no,id",
        (int(document_id),),
    )
    _REGISTRATION_CACHE[cache_key] = _registration_input_signature(
        app,
        workspace_id=workspace_id,
        document_id=int(document_id),
        path=path,
        file_name=str(doc.get("file_name") or ""),
        rows=final_rows,
    )
    return {"updated": len(updated), "pages": updated, "workspace_id": workspace_id}


def _meta_for_pages(
    app: Any,
    workspace_id: int,
    pages,
    registration_settings: Optional[Mapping[str, str]] = None,
) -> Dict[int, Dict[str, Any]]:
    settings = (
        dict(registration_settings)
        if registration_settings is not None
        else _registration_settings_for_workspace(app, workspace_id)
    )
    out: Dict[int, Dict[str, Any]] = {}
    for row in pages.itertuples():
        try:
            out[int(row.id)] = json.loads(
                str(_registration_setting(app, workspace_id, settings, _meta_key(int(row.id)), "{}") or "{}")
            )
        except Exception:
            out[int(row.id)] = {}
    return out


def drawing_register_page(app: Any, workspace: Dict[str, Any]) -> None:
    workspace_id = int(workspace["id"])
    app.hero(workspace)
    pages = app.ldf(
        """SELECT p.id,p.document_id,p.page_no,p.page_label,p.page_type,p.scale_text,p.px_per_m,p.selected,d.file_name,p.image_path
           FROM pages p JOIN documents d ON d.id=p.document_id WHERE p.workspace_id=? ORDER BY p.document_id,p.page_no,p.id""",
        (workspace_id,),
    )
    if pages.empty:
        app.st.info("Upload/process documents first."); return
    registration_settings = _registration_settings_for_workspace(app, workspace_id)
    metadata = _meta_for_pages(
        app, workspace_id, pages, registration_settings=registration_settings
    )
    # sheets registered before their printed names were read are named once, without asking; an entry typed by hand is never changed
    old = sorted({int(d) for p, d in zip(pages["id"], pages["document_id"]) if not metadata.get(int(p), {}).get("manual")
                  and metadata.get(int(p), {}).get("version") != VERSION})
    asked = f"register_named_{workspace_id}_{VERSION}"
    if old and hasattr(app.st, "session_state") and not app.st.session_state.get(asked):
        app.st.session_state[asked] = True
        with app.st.spinner("Reading the name printed on each sheet…"):
            for doc_id in old:
                repair_document_registration(app, doc_id)
        app.st.rerun()
    pages["drawing_title"] = [metadata.get(int(pid), {}).get("title", "") for pid in pages["id"]]
    pages["sheet_number"] = [metadata.get(int(pid), {}).get("sheet_number", "") for pid in pages["id"]]
    pages["confidence"] = [metadata.get(int(pid), {}).get("confidence", "") for pid in pages["id"]]
    pages["manual"] = [
        str(_registration_setting(app, workspace_id, registration_settings, _manual_key(int(pid)), "")) == "1"
        for pid in pages["id"]
    ]
    c1, c2, c3, c4 = app.st.columns(4)
    c1.metric("Sheets", len(pages)); c2.metric("To mark up", int(pages["selected"].fillna(0).astype(bool).sum()))
    c3.metric("Needs classification", int((pages["page_type"].astype(str) == "Other").sum()))
    c4.metric("Manual overrides", int(pages["manual"].sum()))
    if app.st.button("Re-register all non-manual sheets from title blocks", key=f"rereg_{workspace_id}", use_container_width=True):
        with app.st.spinner("Reading title blocks and rebuilding the drawing register…"):
            for doc_id in sorted({int(v) for v in pages["document_id"].tolist()}):
                repair_document_registration(app, doc_id)
        app.st.success("Drawing register rebuilt from the issued sheet title blocks."); app.st.rerun()

    mode = app.st.radio("Show", ["All", "Sheets to mark up", "Other sheets"], horizontal=True, key=f"reg_mode_v1225_{workspace_id}")
    app.st.caption("Tick the sheets you want to open and mark up. The measured take-off reads the sheets it needs whether they are ticked or not.")
    filtered = pages if mode == "All" else pages[pages["selected"].fillna(0).astype(bool) == (mode == "Sheets to mark up")]
    if filtered.empty:
        app.st.info("No sheets match this filter."); return
    page_size = 30
    page_count = max(1, math.ceil(len(filtered) / page_size))
    register_page = int(app.st.number_input("Register page", min_value=1, max_value=page_count, value=1, step=1, key=f"reg_pg_v1225_{workspace_id}_{mode}"))
    start = (register_page - 1) * page_size
    visible = filtered.iloc[start:start + page_size].copy()
    editable = visible[["page_no", "sheet_number", "drawing_title", "page_type", "selected", "scale_text", "page_label", "file_name", "confidence", "id"]].copy()
    edited = app.st.data_editor(
        editable, hide_index=True, use_container_width=True, num_rows="fixed",
        column_config={
            "id": app.st.column_config.NumberColumn("ID", disabled=True, width="small"),
            "file_name": app.st.column_config.TextColumn("File", disabled=True, width="medium"),
            "page_no": app.st.column_config.NumberColumn("Page", disabled=True, width="small"),
            "confidence": app.st.column_config.NumberColumn("Sure of the name, %", disabled=True, width="small"),
            "sheet_number": app.st.column_config.TextColumn("Sheet no.", disabled=True, width="small"),
            "drawing_title": app.st.column_config.TextColumn("Name printed on the sheet", width="large"),
            "page_type": app.st.column_config.SelectboxColumn("What it is", options=app.PAGE_TYPES, width="medium"),
            "selected": app.st.column_config.CheckboxColumn("Mark up", width="small"),
            "scale_text": app.st.column_config.TextColumn("Scale", width="small"),
            "page_label": app.st.column_config.TextColumn("Label", width="small"),
        }, key=f"reg_editor_v1225_{workspace_id}_{mode}_{register_page}",
    )
    if app.st.button("Save register changes", type="primary", key=f"reg_save_v1225_{workspace_id}_{mode}_{register_page}"):
        originals = {int(row.id): row for row in visible.itertuples()}
        for row in edited.to_dict("records"):
            pid = int(row["id"]); original = originals[pid]
            app.lexecute("UPDATE pages SET page_label=?,page_type=?,scale_text=?,selected=? WHERE id=?", (str(row.get("page_label") or ""), str(row.get("page_type") or "Other"), str(row.get("scale_text") or ""), 1 if row.get("selected") else 0, pid))
            title_changed = _norm(row.get("drawing_title")) != _norm(getattr(original, "drawing_title", ""))
            identity_changed = _norm(row.get("page_label")) != _norm(original.page_label) or str(row.get("page_type")) != str(original.page_type)
            if title_changed or identity_changed:
                app.set_workspace_setting(workspace_id, _manual_key(pid), "1")
                meta = metadata.get(pid, {})
                meta.update({"title": str(row.get("drawing_title") or ""), "manual": True, "confidence": 100,
                             "title_source": "manual", "title_reason": "entered by the estimator"})
                app.set_workspace_setting(workspace_id, _meta_key(pid), json.dumps(meta, separators=(",", ":")))
        sync_drawing_register(app, workspace_id)
        app.st.success("Register saved. Manual drawing number/type edits are protected from automatic reclassification."); app.st.rerun()

    app.st.subheader("Drawing preview")
    labels = [f"#{int(r.id)} · {r.page_label} · {r.drawing_title or r.page_type}" for r in visible.itertuples()]
    chosen = app.st.selectbox("Preview sheet", labels, key=f"reg_preview_v1225_{workspace_id}_{mode}_{register_page}")
    row = visible.iloc[labels.index(chosen)].to_dict()
    path = memory.regular_file(row.get("image_path"))
    if path is None:
        app.st.info("This sheet is registered but has not been rendered yet.")
        if bool(row.get("selected")) and app.st.button("Render this selected sheet now", key=f"render_reg_v1225_{int(row['id'])}"):
            with app.st.spinner("Rendering sheet…"):
                app.process_document(int(row["document_id"]), page_ids=[int(row["page_no"])])
            app.st.rerun()
        return
    payload = memory.thumbnail_bytes(path)
    if payload:
        app.st.image(payload, caption=f"{row.get('file_name')} · p{row.get('page_no')} · {row.get('page_label')}", use_container_width=True)


def mapper_preflight(app: Any, workspace_id: int) -> Tuple[int, List[Dict[str, Any]]]:
    """Ensure selected mapper sheets have real files; never allow Path('') -> '.'."""
    pages = app.lquery(
        "SELECT id,document_id,page_no,page_label,image_path FROM pages WHERE workspace_id=? AND COALESCE(selected,0)=1 ORDER BY document_id,page_no,id",
        (int(workspace_id),),
    )
    missing = [dict(row) for row in pages if memory.regular_file(row.get("image_path")) is None]
    rendered = 0
    by_doc: Dict[int, List[int]] = {}
    for row in missing:
        by_doc.setdefault(int(row["document_id"]), []).append(int(row["page_no"]))
    for doc_id, page_nos in by_doc.items():
        try:
            count, _msg = app.process_document(doc_id, page_ids=page_nos)
            rendered += int(count or 0)
        except Exception:
            pass
    remaining = app.lquery(
        "SELECT id,document_id,page_no,page_label,image_path FROM pages WHERE workspace_id=? AND COALESCE(selected,0)=1 ORDER BY document_id,page_no,id",
        (int(workspace_id),),
    )
    remaining = [dict(row) for row in remaining if memory.regular_file(row.get("image_path")) is None]
    return rendered, remaining


def apply(app: Any) -> None:
    if getattr(app, "_pb_page_registration_v1225_applied", False):
        return
    app._pb_page_registration_v1225_applied = True

    app.classify_page = classify_page
    base_index = app.index_document_pages
    base_process = app.process_document

    kinds = getattr(app, "PAGE_TYPES", None)
    if isinstance(kinds, list):
        at = kinds.index("Other") if "Other" in kinds else len(kinds)
        kinds[at:at] = [k for k in SHEET_TYPES if k not in kinds]

    def _indexed(document_id: int, *args, **kwargs):
        initial_index = not app.lquery("SELECT id FROM pages WHERE document_id=?", (int(document_id),))
        result = base_index(document_id, *args, **kwargs)
        repair_document_registration(app, int(document_id), initial_index=initial_index)
        return result

    def _processed(document_id: int, *args, **kwargs):
        manual_snapshot = _snapshot_manual_registration(app, int(document_id))
        result = base_process(document_id, *args, **kwargs)
        _restore_manual_registration(app, int(document_id), manual_snapshot)
        repair_document_registration(app, int(document_id))
        return result

    app.index_document_pages = _indexed
    app.process_document = _processed
    app.repair_document_registration = lambda document_id: repair_document_registration(app, int(document_id))
    app.sync_drawing_register_v1225 = lambda workspace_id: sync_drawing_register(app, int(workspace_id))
    app.drawing_register_page = lambda workspace: drawing_register_page(app, workspace)

    base_mapper = app.plan_mapper_page
    def _safe_mapper(workspace):
        # The native mapper renders its chosen page after the picker. Do not
        # eagerly render/re-register all selected sheets before it can open.
        if callable(getattr(app, "ensure_mapper_page_image", None)):
            return base_mapper(workspace)
        workspace_id = int(workspace["id"])
        with app.st.spinner("Checking selected drawing images…"):
            _rendered, remaining = mapper_preflight(app, workspace_id)
        if remaining:
            app.hero(workspace)
            app.st.error("Plan Mapper cannot open one or more selected sheets because their rendered image is missing. The blank-path crash has been blocked.")
            app.st.dataframe(app.pd.DataFrame([{"Page": row.get("page_label"), "PDF page": row.get("page_no"), "Page ID": row.get("id")} for row in remaining]), hide_index=True, use_container_width=True)
            app.st.info("Reprocess these selected sheets from Job & Documents, or deselect them in Drawing Register if they are not required.")
            return None
        return base_mapper(workspace)
    app.plan_mapper_page = _safe_mapper
