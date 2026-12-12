"""Cursor FX01/FX02 fixture restore evidence — never wall topology or FIRM.

FX01: preserve immutable page/path/word identity for ink blanked during
structural tracing so fixtures can be reattached later.
FX02: typed fixture identity candidates from legend/schedule/symbol text and
explicit nonstructural layers. Ambiguous instances stay review candidates.

Detection is not measurement. No host bind (FX03), no commercial (FX04),
no VR install (FX05).
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

_DENY = {
    "wall_authority": False,
    "host_authenticated": False,
    "measurement_authorized": False,
    "commercial_publishable": False,
    "mutates_canonical_walls_openings_rooms": False,
    "introduces_fixture_into_wall_topology": False,
    "prediction_input": False,
}

_TYPE_TOKENS: tuple[tuple[str, frozenset[str]], ...] = (
    (
        "plumbing_sanitary",
        frozenset(
            "basin sink toilet wc urinal shower bath tub tundish trap sanitary "
            "plumbing tap faucet dishwasher laundry".split()
        ),
    ),
    (
        "kitchen_joinery",
        frozenset(
            "kitchen joinery cabinet cabinetry bench benchtop cupboard pantry "
            "island cooktop oven rangehood".split()
        ),
    ),
    (
        "equipment",
        frozenset(
            "equipment appliance fridge freezer cooler coldroom plant machinery "
            "washer dryer".split()
        ),
    ),
    (
        "lights_electrical",
        frozenset(
            "light lighting lamp switch powerpoint gpo electrical smoke detector "
            "exit emergency".split()
        ),
    ),
    (
        "hvac_fire",
        frozenset(
            "hvac ac aircon duct grille diffuser sprinkler fire hydrant hose "
            "mechanical".split()
        ),
    ),
    (
        "furnishings",
        frozenset(
            "furniture sofa bed table chair desk wardrobe robe cupboard "
            "furnishing furnishings".split()
        ),
    ),
)

_LEGEND_CODE = re.compile(r"^[A-Z][A-Z0-9]{0,5}$")
_WORD_SPLIT = re.compile(r"[^a-z0-9]+")


def _deny(**extra: Any) -> dict[str, Any]:
    out = dict(_DENY)
    out.update(extra)
    return out


def _bbox_from_drawing(row: Mapping[str, Any]) -> tuple[float, float, float, float] | None:
    rect = row.get("rect")
    if rect is not None:
        try:
            return (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))
        except Exception:
            try:
                return tuple(float(v) for v in rect)  # type: ignore[misc]
            except Exception:
                pass
    items = row.get("items") or ()
    xs: list[float] = []
    ys: list[float] = []
    for item in items:
        if not isinstance(item, Sequence) or len(item) < 2:
            continue
        for pt in item[1:]:
            try:
                xs.append(float(pt.x))
                ys.append(float(pt.y))
            except Exception:
                try:
                    xs.append(float(pt[0]))
                    ys.append(float(pt[1]))
                except Exception:
                    continue
    if not xs or not ys:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _tokens(text: str) -> set[str]:
    return {t for t in _WORD_SPLIT.split(str(text or "").lower()) if t}


def classify_fixture_type_token(text: str) -> str | None:
    """Map source text/layer tokens to a typed fixture family, or None."""
    toks = _tokens(text)
    if not toks:
        return None
    hits = [name for name, vocab in _TYPE_TOKENS if toks & vocab]
    if len(hits) == 1:
        return hits[0]
    return None


def fx01_immutable_blanked_fixture_receipts(
    original: Sequence[Mapping[str, Any]],
    *,
    blanked_path_indices: Sequence[int] | None = None,
    blanking_counts: Mapping[str, Any] | None = None,
    page_index: int | None = None,
    source_sha256: str = "",
    source_revision: str = "",
    view_id: str = "",
) -> dict[str, Any]:
    """FX01: retain immutable IDs for blanked fixture/nonstructural ink.

    Path indices stay aligned with the original drawing sequence. Blanking
    empties ``items`` but never drops indices (path-index preserving cleanup).
    """
    if type(original) not in (list, tuple):
        raise TypeError("original drawings require a sequence")
    blanked = sorted(
        {
            i
            for i in (blanked_path_indices or ())
            if type(i) is int and 0 <= i < len(original)
        }
    )
    receipts: list[dict[str, Any]] = []
    for i in blanked[:512]:
        row = original[i] if isinstance(original[i], Mapping) else {}
        layer = str(row.get("layer") or "")
        reason = "blanked_nonstructural_for_structural_trace"
        if blanking_counts:
            # Prefer the most specific named stage when counts are present.
            for stage in (
                "legend_fixture",
                "named_nonstructural",
                "grouped_nonstructural",
                "anonymous_drafting",
                "wall_mounted_diagonal_boxes",
            ):
                val = blanking_counts.get(stage)
                if val:
                    reason = f"blanked_by_{stage}"
                    break
        receipts.append(
            {
                "native_path_index": int(i),
                "page_index": None if page_index is None else int(page_index),
                "source_sha256": str(source_sha256 or "").strip().lower() or None,
                "source_revision": str(source_revision or "").strip() or None,
                "view_id": str(view_id or "").strip() or None,
                "layer": layer,
                "bbox_pdf_pts": _bbox_from_drawing(row),
                "exclusion_reason": reason,
                "grouping": "fixture_or_nonstructural_blanked",
                "wall_authority": False,
                "introduces_fixture_into_wall_topology": False,
            }
        )
    return _deny(
        lane="fx01_immutable_blanked_fixture_receipts",
        status="CANDIDATE" if receipts else "ABSTAINED",
        reason=(
            "blanked_fixture_path_identities_retained_for_later_reattach"
            if receipts
            else "no_blanked_fixture_paths_to_retain"
        ),
        n=len(receipts),
        receipts=tuple(receipts),
        path_index_universe_length=len(original),
        path_index_length_preserved=True,
    )


def fx02_typed_fixture_identity_candidates(
    *,
    drawings: Sequence[Mapping[str, Any]] | None = None,
    words: Sequence[Any] = (),
    legend_lines: Sequence[str] = (),
    blanked_path_indices: Sequence[int] | None = None,
    page_index: int | None = None,
) -> dict[str, Any]:
    """FX02: typed fixture candidates from source legend/schedule/layers.

    Ambiguous or unsupported instances remain ``review_candidate``. Never
    invents sizes or hosts.
    """
    drawings = () if drawings is None else drawings
    blanked = {
        i for i in (blanked_path_indices or ()) if type(i) is int and i >= 0
    }

    legend = [str(x).strip() for x in (legend_lines or ()) if str(x).strip()]
    legend_pairs: list[tuple[str, str]] = []
    for code, desc in zip(legend, legend[1:]):
        if _LEGEND_CODE.fullmatch(code.upper()) and classify_fixture_type_token(desc):
            legend_pairs.append((code.upper(), desc))

    word_rows: list[dict[str, Any]] = []
    for word in words or ():
        if isinstance(word, Mapping):
            text = str(word.get("text") or "").strip()
            bbox = word.get("bbox") or word.get("bbox_pdf_pts")
            if not text:
                continue
            word_rows.append({"text": text, "bbox": bbox})
            continue
        if isinstance(word, Sequence) and not isinstance(word, (str, bytes)) and len(word) >= 5:
            word_rows.append(
                {
                    "text": str(word[4]).strip(),
                    "bbox": (float(word[0]), float(word[1]), float(word[2]), float(word[3])),
                }
            )

    candidates: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()

    def _emit(row: dict[str, Any]) -> None:
        key = (
            row.get("fixture_type"),
            row.get("legend_code"),
            row.get("native_path_index"),
            str(row.get("source_text") or ""),
            tuple(row.get("bbox_pdf_pts") or ()),
        )
        if key in seen:
            return
        seen.add(key)
        candidates.append(row)

    for code, desc in legend_pairs:
        ftype = classify_fixture_type_token(desc)
        if ftype is None:
            continue
        _emit(
            {
                "status": "CANDIDATE",
                "fixture_type": ftype,
                "legend_code": code,
                "source_text": desc,
                "source_supported_description": True,
                "source_supported_size": False,
                "native_path_index": None,
                "bbox_pdf_pts": None,
                "page_index": page_index,
                "review_candidate": False,
                "host_authenticated": False,
                "measurement_authorized": False,
                "commercial_publishable": False,
            }
        )

    for i, row in enumerate(drawings):
        if not isinstance(row, Mapping):
            continue
        layer = str(row.get("layer") or "")
        ftype = classify_fixture_type_token(layer)
        in_fixture_blank = bool(blanked) and i in blanked
        if ftype is None and not in_fixture_blank:
            # Unblanked untyped layers are not fixture candidates here.
            continue
        if ftype is None and in_fixture_blank:
            _emit(
                {
                    "status": "ABSTAINED",
                    "fixture_type": None,
                    "legend_code": None,
                    "source_text": layer,
                    "source_supported_description": bool(layer.strip()),
                    "source_supported_size": False,
                    "native_path_index": int(i),
                    "bbox_pdf_pts": _bbox_from_drawing(row),
                    "page_index": page_index,
                    "review_candidate": True,
                    "host_authenticated": False,
                    "measurement_authorized": False,
                    "commercial_publishable": False,
                    "reason": "blanked_fixture_path_untyped_review_only",
                }
            )
            if len(candidates) >= 512:
                break
            continue
        _emit(
            {
                "status": "CANDIDATE",
                "fixture_type": ftype,
                "legend_code": None,
                "source_text": layer,
                "source_supported_description": bool(layer.strip()),
                "source_supported_size": False,
                "native_path_index": int(i),
                "bbox_pdf_pts": _bbox_from_drawing(row),
                "page_index": page_index,
                "review_candidate": False,
                "host_authenticated": False,
                "measurement_authorized": False,
                "commercial_publishable": False,
            }
        )
        if len(candidates) >= 512:
            break

    for wr in word_rows:
        ftype = classify_fixture_type_token(wr["text"])
        if ftype is None:
            # Ambiguous fixture-ish tokens stay review-only.
            toks = _tokens(wr["text"])
            if not toks & {
                "basin", "sink", "toilet", "wc", "shower", "light", "gpo",
                "furniture", "cabinet", "equipment",
            }:
                continue
            _emit(
                {
                    "status": "ABSTAINED",
                    "fixture_type": None,
                    "legend_code": None,
                    "source_text": wr["text"],
                    "source_supported_description": False,
                    "source_supported_size": False,
                    "native_path_index": None,
                    "bbox_pdf_pts": wr.get("bbox"),
                    "page_index": page_index,
                    "review_candidate": True,
                    "host_authenticated": False,
                    "measurement_authorized": False,
                    "commercial_publishable": False,
                    "reason": "fixture_token_ambiguous_or_untyped",
                }
            )
            continue
        _emit(
            {
                "status": "CANDIDATE",
                "fixture_type": ftype,
                "legend_code": None,
                "source_text": wr["text"],
                "source_supported_description": True,
                "source_supported_size": False,
                "native_path_index": None,
                "bbox_pdf_pts": wr.get("bbox"),
                "page_index": page_index,
                "review_candidate": False,
                "host_authenticated": False,
                "measurement_authorized": False,
                "commercial_publishable": False,
            }
        )
        if len(candidates) >= 512:
            break

    typed = [c for c in candidates if c.get("status") == "CANDIDATE"]
    review = [c for c in candidates if c.get("review_candidate")]
    return _deny(
        lane="fx02_typed_fixture_identity_candidates",
        status="CANDIDATE" if typed else ("ABSTAINED" if review else "ABSTAINED"),
        reason=(
            "typed_fixture_identities_from_source_legend_layer_or_label"
            if typed
            else (
                "fixture_tokens_retained_as_review_candidates_only"
                if review
                else "no_source_typed_fixture_identities"
            )
        ),
        n=len(typed),
        candidates=tuple(candidates[:512]),
        typed_count=len(typed),
        review_candidate_count=len(review),
    )


_DRAFTING_LAYER_TOKENS = frozenset(
    "dimension dimensions annotation annotations hatch hatching grid grids "
    "setout landscape landscaping kerb curbing".split()
)


def _newly_blanked(before: Sequence[Mapping[str, Any]], after: Sequence[Mapping[str, Any]]) -> list[int]:
    return [
        i
        for i, (a, b) in enumerate(zip(before, after))
        if a.get("items") and not b.get("items")
    ]


def _is_fixture_restore_layer(layer: str) -> bool:
    """True for fixture/equipment families; false for pure drafting layers."""
    ftype = classify_fixture_type_token(layer)
    if ftype is not None:
        return True
    toks = _tokens(layer)
    if toks & _DRAFTING_LAYER_TOKENS:
        return False
    # Explicit fixture-ish nonstructural tokens without a typed family still restore.
    return bool(
        toks
        & {
            "fixture",
            "fixtures",
            "furniture",
            "furnishings",
            "equipment",
            "sanitary",
            "plumbing",
            "cabinetry",
            "joinery",
        }
    )


def cursor_fixture_restore_evidence_packet(
    original: Sequence[Mapping[str, Any]],
    *,
    words: Sequence[Any] = (),
    legend_lines: Sequence[str] = (),
    page_index: int | None = None,
    source_sha256: str = "",
    source_revision: str = "",
    view_id: str = "",
) -> dict[str, Any]:
    """Run live blanking, then emit FX01 + FX02 restore evidence. Never FIRM.

    FX01 retains legend fixtures, named fixture/equipment layers, and wall-
    mounted symbol blanks. Anonymous drafting, sheet frames, and pure
    dimension/hatch layers are excluded from restore receipts (still blanked
    for tracing via the live chain).
    """
    from pb_cursor_four_lane_source_evidence_shadow import (
        verify_fixture_nonstructural_removal_chain,
    )
    from pb_source_fixture_wall_scope import blank_legend_fixture_paths
    from pb_source_grouped_trace_filter import blank_grouped_nonstructural_paths
    from pb_source_structural_cleanup import (
        anonymous_drafting_path_groups,
        blank_anonymous_drafting_paths,
        blank_named_nonstructural_paths,
    )
    from pb_wall_mounted_symbol_ink_shadow import without_wall_mounted_diagonal_boxes

    removal = verify_fixture_nonstructural_removal_chain(
        original, words=words, legend_lines=legend_lines,
    )

    safe_words: list[Any] = []
    for word in (() if words is None else words):
        if isinstance(word, Mapping):
            continue
        if isinstance(word, Sequence) and not isinstance(word, (str, bytes)) and len(word) >= 5:
            safe_words.append(word)
    words_t = tuple(safe_words)
    legend_t = () if legend_lines is None else tuple(legend_lines)
    baseline = tuple(dict(row) for row in original)

    stage = baseline
    stage, legend_ids = blank_legend_fixture_paths(baseline, stage, words_t, list(legend_t))
    legend_blanked = sorted(
        {i for i in (legend_ids or ()) if type(i) is int and 0 <= i < len(baseline)}
        | set(_newly_blanked(baseline, stage))
    )

    before_named = stage
    stage, _named_n = blank_named_nonstructural_paths(baseline, stage)
    named_blanked = _newly_blanked(before_named, stage)
    named_fixture_blanked = [
        i for i in named_blanked
        if _is_fixture_restore_layer(str(baseline[i].get("layer") or ""))
    ]
    named_drafting_blanked = [i for i in named_blanked if i not in set(named_fixture_blanked)]

    before_anon = stage
    groups = anonymous_drafting_path_groups(baseline, words_t)
    stage, _anon = blank_anonymous_drafting_paths(baseline, stage, groups)
    drafting_blanked = _newly_blanked(before_anon, stage)

    before_grouped = stage
    _strict, stage, _grouped = blank_grouped_nonstructural_paths(
        baseline, stage, stage, words_t,
    )
    grouped_blanked = _newly_blanked(before_grouped, stage)
    # Grouped blanks are drafting/sheet hygiene, not fixture restore targets.
    drafting_blanked = sorted(set(drafting_blanked) | set(grouped_blanked) | set(named_drafting_blanked))

    before_symbol = stage
    stage = without_wall_mounted_diagonal_boxes(stage)
    symbol_blanked = _newly_blanked(before_symbol, stage)

    fixture_blanked = sorted(
        set(legend_blanked) | set(named_fixture_blanked) | set(symbol_blanked)
    )
    reason_by_index: dict[int, str] = {}
    for i in legend_blanked:
        reason_by_index[i] = "blanked_by_legend_fixture"
    for i in named_fixture_blanked:
        reason_by_index.setdefault(i, "blanked_by_named_nonstructural_fixture")
    for i in symbol_blanked:
        reason_by_index.setdefault(i, "blanked_by_wall_mounted_symbol")

    fx01 = fx01_immutable_blanked_fixture_receipts(
        baseline,
        blanked_path_indices=fixture_blanked,
        blanking_counts=None,
        page_index=page_index,
        source_sha256=source_sha256,
        source_revision=source_revision,
        view_id=view_id,
    )
    # Stamp per-index exclusion reasons (fixture stages only).
    if fx01.get("receipts"):
        stamped = []
        for row in fx01["receipts"]:
            item = dict(row)
            idx = item.get("native_path_index")
            if type(idx) is int and idx in reason_by_index:
                item["exclusion_reason"] = reason_by_index[idx]
            stamped.append(item)
        fx01 = dict(fx01)
        fx01["receipts"] = tuple(stamped)

    fx02 = fx02_typed_fixture_identity_candidates(
        drawings=baseline,
        words=words_t,
        legend_lines=legend_t,
        blanked_path_indices=fixture_blanked,
        page_index=page_index,
    )
    return _deny(
        lane="cursor_fixture_restore_evidence",
        status=(
            "CANDIDATE"
            if fx01.get("status") == "CANDIDATE" or fx02.get("status") == "CANDIDATE"
            else "ABSTAINED"
        ),
        reason="fixture_ink_retained_and_typed_for_post_structure_reattach",
        removal_verification=removal,
        fx01_immutable_blanked_fixture_receipts=fx01,
        fx02_typed_fixture_identity_candidates=fx02,
        drafting_blanked_path_indices=tuple(drafting_blanked[:512]),
        drafting_blanked_count=len(drafting_blanked),
        fixture_blanked_count=len(fixture_blanked),
        distinguishes_fixture_from_drafting=True,
        ready_for_fx03_host_bind=False,
        live_preview_attachable=True,
    )
