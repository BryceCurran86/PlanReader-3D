"""Compose four INDEPENDENT source-owned 3Laurel finish issuers into one sealed customer result.

No measured area is inferred from candidate room polygons or door labels.
Reject missing, conflicting or mutated inputs. This is source-authorised only
for the 22 existing independently dimensioned finish items, not other rooms.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pb_source_closed_run_export import SealedSourceClosedRun
from pb_source_registered_family_issuers import issue_registered_source_customer_review

SOURCE_SHA = "014e9f68b377bef4fb556de61b83a94388792dfa4bfb8ea981644f9c323e9e2e"
PROJECT = "au_qld_3laurel"


@dataclass(frozen=True)
class ThreeLaurelCombinedSourceCustomerResult:
    status: str
    reason_codes: tuple[str, ...]
    sealed_run: SealedSourceClosedRun | None = None
    customer_rows: tuple[dict[str, Any], ...] = ()
    family_counts: tuple[int, int, int, int] = (0, 0, 0, 0)
    all_rooms_physically_authenticated: bool = False
    frozen_benchmark_score_authorized: bool = False


def _blocked(reason: str) -> ThreeLaurelCombinedSourceCustomerResult:
    return ThreeLaurelCombinedSourceCustomerResult("ABSTAIN", (reason,))


def issue_original_three_laurel_22_finish_customer_rows(
    original_pdf: str | Path, *, workspace_id: int = 1,
) -> ThreeLaurelCombinedSourceCustomerResult:
    """Source-seal all four existing quantities, without rescoring candidate rooms."""
    if type(workspace_id) is not int or workspace_id <= 0:
        return _blocked("authenticated_workspace_unavailable")
    try:
        path = Path(original_pdf)
        if path.is_symlink() or not path.is_file():
            return _blocked("original_source_path_unavailable")
        if hashlib.sha256(path.read_bytes()).hexdigest() != SOURCE_SHA:
            return _blocked("original_source_hash_mismatch")
    except (OSError, TypeError, ValueError):
        return _blocked("original_source_path_unavailable")

    # The combination itself is the shared registry review keyed by this source's SHA-256 (no per-project rules).
    result = issue_registered_source_customer_review(path, workspace_id=workspace_id)
    if result.status != "FIRM_SOURCE_CUSTOMER_TO_REVIEW" or result.family_counts != (3, 4, 8, 7):
        return _blocked(result.reason_codes[0] if result.reason_codes else "combined_finish_customer_seal_conflict")
    return ThreeLaurelCombinedSourceCustomerResult(
        status="FIRM_SOURCE_CUSTOMER_TO_REVIEW",
        reason_codes=result.reason_codes,
        sealed_run=result.sealed_run,
        customer_rows=result.customer_rows,
        family_counts=(3, 4, 8, 7),
        all_rooms_physically_authenticated=False,
        frozen_benchmark_score_authorized=False,
    )
