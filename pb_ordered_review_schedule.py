"""Transactional ordered-review schedule staging; never grants quantity authority."""
from __future__ import annotations

import math
from pb_takeoff_row_contract import COMMERCIAL_FIELDS, insert_sql, values_from_mapping

LEGACY_REFERENCE = "Ordered Geometry Engine (Review)"
AUTOMATIC_DRAFTS = ("PB Auto Geometry v%", "PB Commercial Takeoff v%")


def drop_superseded_drafts(conn, workspace_id) -> int:
    """Take the first-look drafts out of a schedule that holds the measured take-off, so no surface is in it twice.

    The drafts are made when files are processed, before any plan is measured. A row a person has reviewed always stays.
    """
    wid = int(workspace_id)
    if not conn.execute("SELECT 1 FROM takeoff_rows WHERE workspace_id=? AND source_reference LIKE ?", (wid, LEGACY_REFERENCE + " %")).fetchone():
        return 0
    return sum(conn.execute("DELETE FROM takeoff_rows WHERE workspace_id=? AND source_reference LIKE ? AND COALESCE(commercial_authority_reviewed_by,'')=''",
                            (wid, draft)).rowcount for draft in AUTOMATIC_DRAFTS)


def replace_ordered_review_rows(conn, workspace_id, document_id, page_no, live_costing, timestamp):
    """Replace page-scoped provisional ordered-review rows in a single atomic SQLite SAVEPOINT.

    Enforces the canonical ``pb_takeoff_row_contract.COMMERCIAL_FIELDS`` layout,
    rejects missing/duplicate/non-finite quantities or rates before modifying
    the database, isolates rows by ``(workspace_id, document_id, page_no)``, and
    refuses to overwrite approved or manually edited rows.
    """
    wid, did, page = int(workspace_id), int(document_id), int(page_no)
    if min(wid, did, page) <= 0:
        raise ValueError("Invalid review source scope")
    ref = f"{LEGACY_REFERENCE} document={did} page={page}"
    from pb_residential_commercial_outputs import _classify_line_to_trade_pack

    rows, keys = [], set()
    for line in live_costing.get("lines") or ():
        qty, rate = float(line["quantity"]), float(line["unit_rate"])
        # as priced, with its waste: the schedule multiplies quantity by rate and has to come to the quoted line
        priced = float(line["effective_quantity"]) if line.get("effective_quantity") is not None else qty
        if not math.isfinite(priced) or priced < 0 or not math.isfinite(qty) or not math.isfinite(rate) or qty < 0 or rate < 0:
            raise ValueError("Invalid ordered review quantity or rate")
        if qty == 0:
            continue
        key = str(line.get("rate_key") or "").strip()
        if not key or key in keys:
            raise ValueError("Missing or duplicate ordered review rate key")
        keys.add(key)
        item = str(line.get("item") or key)
        section = (
            "Exterior & Roof"
            if any(k in item.lower() for k in ("external", "roof", "eaves", "soffit", "fascia", "gutter", "downpipe"))
            else "Interior & Structure"
        )
        rows.append(
            values_from_mapping(
                dict(
                    workspace_id=wid,
                    section=section,
                    element=item,
                    # JobHub keeps one line for each place and material, so each line has a place of its own or it would replace the one before
                    location=f"PDF page {page}, {item}",
                    substrate="Other",
                    finish_system="Provisional Review",
                    quantity=round(priced, 3),
                    unit=str(line.get("unit") or "item"),
                    quantity_status="Estimated",
                    source_page=f"PDF page {page}",
                    source_reference=ref,
                    inclusion_status="PROVISIONAL",
                    coats=0,
                    coverage_m2_per_litre=0.0,
                    productivity_m2_per_hour=0.0,
                    rate_per_unit=round(rate, 2),
                    confidence="Provisional",
                    notes=" ".join(filter(None, (str(line.get("check_first") or ""), f"Includes waste; {qty:g} measured." if abs(priced - qty) > 0.0005 else "", f"rate_key={key} | review_only | trade={_classify_line_to_trade_pack(key, item)}"))),
                    row_role="candidate_review",
                    commercial_authority_status="review_only",
                    commercial_authority_source="",
                    commercial_authority_reviewed_by="",
                    commercial_authority_reviewed_at="",
                    commercial_authority_fingerprint="",
                    created_at=timestamp,
                    updated_at=timestamp,
                ),
                COMMERCIAL_FIELDS,
            )
        )
    if not rows:
        raise ValueError("No valid ordered review quantities; existing schedule retained")
    # SAVEPOINT is atomic on standalone and session-owned SQLite connections.
    conn.execute("SAVEPOINT ordered_review_replace")
    try:
        if not conn.execute("SELECT 1 FROM documents WHERE id=? AND workspace_id=?", (did, wid)).fetchone():
            raise ValueError("Document not registered in workspace")
        if conn.execute(
            "SELECT 1 FROM takeoff_rows WHERE workspace_id=? AND source_reference=?",
            (wid, LEGACY_REFERENCE),
        ).fetchone():
            raise ValueError("Legacy unscoped review rows require explicit removal before loading; no rows changed")
        if conn.execute(
            "SELECT 1 FROM takeoff_rows WHERE workspace_id=? AND source_reference=? "
            "AND (COALESCE(row_role,'') != 'candidate_review' "
            "OR COALESCE(inclusion_status,'') != 'PROVISIONAL' "
            "OR COALESCE(commercial_authority_status,'') != 'review_only')",
            (wid, ref),
        ).fetchone():
            raise ValueError("Existing approved or edited rows cannot be overwritten")
        conn.execute(
            "DELETE FROM takeoff_rows WHERE workspace_id=? AND source_reference=? "
            "AND row_role='candidate_review' AND inclusion_status='PROVISIONAL' "
            "AND commercial_authority_status='review_only'",
            (wid, ref),
        )
        conn.executemany(insert_sql(COMMERCIAL_FIELDS), rows)
        drop_superseded_drafts(conn, wid)
        conn.execute("RELEASE SAVEPOINT ordered_review_replace")
    except BaseException:
        conn.execute("ROLLBACK TO SAVEPOINT ordered_review_replace")
        conn.execute("RELEASE SAVEPOINT ordered_review_replace")
        raise
    return len(rows)
