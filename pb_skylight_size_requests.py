"""Ask for a skylight size the plans do not give, instead of holding the ceiling back.

Owner rule, 18 December 2026: a skylight with no usable size never stops a ceiling being measured. The ceiling is
published as if the skylight were not there, the row says so, and the estimator can at any time:

* enter the size (the opening is taken off; a lined shaft can be added),
* choose to keep the ceiling with no deduction, or
* leave it, in which case it stays listed as needing a size.

Answers are kept apart from the measured quantity and re-applied when the same plans are read again. No size is ever
guessed: only numbers the estimator types are used.
"""
from __future__ import annotations

import json
import math
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

REQUEST_KEY = "source_manual_input_request"
REASON = "skylight_size_needed_ceiling_published_without_deduction"
REQUESTS_SETTING = "skylight_size_requests_v1"
ANSWERS_SETTING = "skylight_size_answers_v1"
ENTER, KEEP = "enter", "keep"
MAX_SIDE_MM = 20000.0
# First in the description, so a narrow take-off column cannot cut it off.
NEEDED_PREFIX = "SKYLIGHT NOT DEDUCTED, SIZE NEEDED: "


def is_skylight_only(mentions: Iterable[Mapping[str, Any]]) -> bool:
    """True when every unresolved ceiling feature in the room is a skylight (no bulkhead, coffer, hatch or soffit)."""
    labels = [str(m.get("label") or "").upper() for m in mentions]
    others = ("BULKHEAD", "COFFER", "SOFFIT", "ACCESS HATCH")
    return bool(labels) and all("SKYLIGHT" in t and not any(o in t for o in others) for t in labels)


def _side(value: Any, name: str, *, optional: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a number in millimetres")
    if optional and value == 0:
        return 0.0
    if not 0 < value <= MAX_SIDE_MM:
        raise ValueError(f"{name} must be more than 0 and at most {MAX_SIDE_MM:g} mm")
    return float(value)


def resolve(request: Mapping[str, Any], answer: Mapping[str, Any] | None) -> Dict[str, Any]:
    """Quantity and wording for one ceiling, from its measured area and the estimator's answer (if any)."""
    gross = float(request["measured_quantity_m2"])
    base = str(request["element"])
    count = len(request["skylights"])
    noun = "skylight" if count == 1 else f"{count} skylights"
    choice = (answer or {}).get("choice")
    if choice == KEEP:
        return {"quantity": gross, "element": f"{noun.capitalize()} not deducted (your choice): {base}", "open": False}
    if choice != ENTER:
        return {"quantity": gross, "element": f"{NEEDED_PREFIX}{base}", "open": True}
    sizes = list(answer.get("sizes") or ())
    if len(sizes) != count:
        raise ValueError(f"enter a size for each of the {count} skylights")
    opening = shaft = 0.0
    words = []
    if count > 1 and any(s.get("width_mm") or s.get("length_mm") for s in sizes):
        # One skylight can be labelled twice, so a label left wholly blank beside a sized one is skipped.
        sizes = [s for s in sizes if s.get("width_mm") or s.get("length_mm") or s.get("shaft_depth_mm")]
    for n, size in enumerate(sizes, 1):
        tag = "Skylight" if count == 1 else f"Skylight {n}"
        w, l = _side(size.get("width_mm"), f"{tag} width"), _side(size.get("length_mm"), f"{tag} length")
        depth = _side(size.get("shaft_depth_mm", 0), f"{tag} shaft depth", optional=True)
        opening += w * l / 1e6
        shaft += 2.0 * (w + l) * depth / 1e6
        words.append(f"{w:g} x {l:g} mm" + (f", {depth:g} mm lined shaft added" if depth else ""))
    noun = "skylight" if len(sizes) == 1 else f"{len(sizes)} skylights"
    if opening >= gross:
        raise ValueError(f"the skylight ({opening:.2f} m²) is as big as the whole ceiling ({gross:.2f} m²)")
    return {"quantity": round(gross - opening + shaft, 3), "open": False, "opening_m2": round(opening, 6),
            "shaft_m2": round(shaft, 6),
            "element": f"{noun.capitalize()} deducted, {'; '.join(words)} (size entered by you): {base}"}


def apply_to_rows(rows: Sequence[Tuple[Any, ...]], requests: Iterable[Mapping[str, Any]],
                  answers: Mapping[str, Any], fields: Sequence[str]) -> Tuple[List[Tuple[Any, ...]], List[Dict[str, Any]]]:
    """Put each answer on its own ceiling row. Returns the rows and the requests that have a row in this take-off."""
    q, e, ref = fields.index("quantity"), fields.index("element"), fields.index("source_reference")
    unique = {str(r["request_id"]): dict(r) for r in requests}
    out, live = [list(r) for r in rows], []
    for rid, request in unique.items():
        hits = [r for r in out if str(request["quantity_id"]) in str(r[ref])]
        if len(hits) != 1:
            continue  # this ceiling was published by another source, so there is nothing to ask about
        try:
            result = resolve(request, answers.get(rid))
        except (ValueError, TypeError, AttributeError):
            result = resolve(request, None)  # an unusable saved answer reopens the question
        hits[0][q], hits[0][e] = result["quantity"], result["element"]
        live.append(request)
    return [tuple(r) for r in out], live


def requests_from_reviews(reviews: Iterable[Any]) -> List[Dict[str, Any]]:
    return [dict(r[REQUEST_KEY]) for r in reviews if isinstance(r, Mapping) and isinstance(r.get(REQUEST_KEY), Mapping)]


def _load(app: Any, workspace_id: int, key: str, default: Any) -> Any:
    rows = app.lquery("SELECT value FROM workspace_settings WHERE workspace_id=? AND key=?", (int(workspace_id), key))
    try:
        value = json.loads(rows[0]["value"]) if rows else default
    except (ValueError, TypeError):
        return default
    return value if isinstance(value, type(default)) else default


def load_requests(app: Any, workspace_id: int) -> List[Dict[str, Any]]:
    return _load(app, workspace_id, REQUESTS_SETTING, [])


def load_answers(app: Any, workspace_id: int) -> Dict[str, Any]:
    return _load(app, workspace_id, ANSWERS_SETTING, {})


_UPSERT = """INSERT INTO workspace_settings(workspace_id,key,value,updated_at) VALUES(?,?,?,?)
             ON CONFLICT(workspace_id,key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at"""


def store_requests(app: Any, workspace_id: int, requests: Sequence[Mapping[str, Any]]) -> None:
    app.lexecute(_UPSERT, (int(workspace_id), REQUESTS_SETTING, json.dumps(list(requests)), app.now_stamp()))


def outstanding(app: Any, workspace_id: int) -> List[Dict[str, Any]]:
    answers = load_answers(app, workspace_id)
    return [r for r in load_requests(app, workspace_id) if (answers.get(r["request_id"]) or {}).get("choice") not in (ENTER, KEEP)]


def save_answer(app: Any, workspace_id: int, request_id: str, answer: Mapping[str, Any] | None) -> Dict[str, Any]:
    """Save (or with ``None`` clear) one answer and update its take-off row in the same transaction.

    A row whose quantity the estimator has since changed by hand or by mapping is never overwritten.
    """
    request = next((r for r in load_requests(app, workspace_id) if r["request_id"] == request_id), None)
    if request is None:
        raise ValueError("this skylight is not in the current take-off; read the plans again")
    answers = load_answers(app, workspace_id)
    before = resolve(request, answers.get(request_id))
    after = resolve(request, answer)  # raises before anything is written
    if answer is None:
        answers.pop(request_id, None)
    else:
        answers[request_id] = dict(answer)
    conn = app.local_connect()
    try:
        found = conn.execute(
            "SELECT id, quantity FROM takeoff_rows WHERE workspace_id=? AND instr(source_reference, ?) > 0",
            (int(workspace_id), str(request["quantity_id"]))).fetchall()
        if len(found) != 1:
            raise ValueError("the ceiling row for this skylight is not in the take-off; read the plans again")
        row_id, current = found[0][0], float(found[0][1] or 0)
        if abs(current - before["quantity"]) > 0.0051:
            raise ValueError(f"this ceiling was changed by hand to {current:.2f} m², so it was left alone; "
                             "adjust that row in the take-off instead")
        stamp = app.now_stamp()
        conn.execute("UPDATE takeoff_rows SET quantity=?, element=?, updated_at=? WHERE id=? AND workspace_id=?",
                     (after["quantity"], after["element"], stamp, row_id, int(workspace_id)))
        conn.execute(_UPSERT, (int(workspace_id), ANSWERS_SETTING, json.dumps(answers), stamp))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return after


def _refresh_commercial_table(app: Any, workspace_id: int) -> None:
    """The commercial take-off table is a saved copy of the rows; rebuild it so it never shows the old area."""
    import pb_premier_takeoff_v1225 as commercial
    if commercial._setting_get(app, workspace_id):
        commercial.refresh_pb_takeoff(app, workspace_id)


def render_panel(app: Any, workspace_id: int) -> None:
    """Shown under the page header on every page, so it appears as soon as the plans have been read."""
    st = app.st
    requests = load_requests(app, workspace_id)
    if not requests:
        return
    answers = load_answers(app, workspace_id)
    todo = outstanding(app, workspace_id)
    if todo:
        rooms = ", ".join(f"{r['location']} (page {r['source_page']})" for r in todo)
        st.warning(f"**Skylight size needed: {rooms}.** The plans don't give a usable size. The ceiling is in your "
                   "take-off with nothing taken off for the skylight. Enter the size below, or leave it for later.")
    title = f"Skylights to review ({len(todo)})" if todo else "Skylights (all answered)"
    with st.expander(title, expanded=bool(todo)):
        for request in requests:
            rid = request["request_id"]
            answer = answers.get(rid) or {}
            count = len(request["skylights"])
            st.markdown(f"**{request['location']}**, page {request['source_page']}: ceiling measured at "
                        f"{float(request['measured_quantity_m2']):.2f} m² before any skylight")
            if answer.get("choice") in (ENTER, KEEP):
                try:
                    done = resolve(request, answer)
                    st.caption(f"Now {done['quantity']:.2f} m². {done['element']}")
                except ValueError:
                    st.caption("The saved size no longer fits this ceiling. Enter it again.")
            with st.form(key=f"skylight_{workspace_id}_{rid}"):
                sizes = []
                saved = list(answer.get("sizes") or ())
                for n in range(count):
                    old = saved[n] if n < len(saved) else {}
                    tag = "Skylight" if count == 1 else f"Skylight {n + 1}"
                    c1, c2, c3 = st.columns(3)
                    k = f"skylight_{workspace_id}_{rid}_{n}"
                    sizes.append({
                        "width_mm": float(c1.number_input(f"{tag} width in the ceiling (mm)", min_value=0.0, max_value=MAX_SIDE_MM,
                                                          value=float(old.get("width_mm") or 0), step=10.0, key=k + "_w")),
                        "length_mm": float(c2.number_input(f"{tag} length in the ceiling (mm)", min_value=0.0, max_value=MAX_SIDE_MM,
                                                           value=float(old.get("length_mm") or 0), step=10.0, key=k + "_l")),
                        "shaft_depth_mm": float(c3.number_input(f"{tag} lined shaft depth (mm), 0 if none", min_value=0.0,
                                                                max_value=MAX_SIDE_MM, value=float(old.get("shaft_depth_mm") or 0),
                                                                step=10.0, key=k + "_d")),
                    })
                b1, b2, b3 = st.columns(3)
                enter = b1.form_submit_button("Save size", type="primary")
                keep = b2.form_submit_button("Keep without deducting")
                later = b3.form_submit_button("Put back in review") if answer else False
            if enter or keep or later:
                try:
                    save_answer(app, workspace_id, rid,
                                {"choice": ENTER, "sizes": sizes} if enter else {"choice": KEEP} if keep else None)
                except ValueError as exc:
                    st.error(f"Not saved: {exc}.")
                else:
                    _refresh_commercial_table(app, workspace_id)
                    st.rerun()


def apply(app: Any) -> None:
    """Show the panel under the shared page header."""
    if getattr(app, "_pb_skylight_size_requests_applied", False) or not hasattr(app, "hero"):
        return
    base_hero = app.hero

    def hero_with_skylights(workspace=None, *args, **kwargs):
        result = base_hero(workspace, *args, **kwargs)
        if isinstance(workspace, dict) and workspace.get("id") is not None:
            render_panel(app, int(workspace["id"]))
        return result

    app.hero = hero_with_skylights
    app._pb_skylight_size_requests_applied = True
