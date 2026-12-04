#!/usr/bin/env python3
"""Read-only parity of current customer-row issuers against the generic source producers.

Purpose: a job-specific customer issuer can be deleted only when the generic, source-driven producers issue the same
rows from the same original. This tool says, row by row, whether that is already true. It changes nothing, seals
nothing, publishes nothing and grants no authority; its report is review evidence only.

Inputs are all supplied by the caller: the original PDF and the issuer callables to compare (``module:function``,
each returning an object with ``quantities``). Nothing here names a project, page, room, coordinate or expected value.

Rows are matched on fields both sides already carry:

* ``family``: exact (``floor_finish_area``, ``ceiling_lining``, ``wall_finish_area``, ...);
* the room label: the generic producer's source-bound ``room_label``, against the issuer's ``room_label``, or its
  ``location`` when it has none, compared as upper-case words;
* the semantic finish, when both sides state one;
* the value, compared exactly (to 1e-9 m2, float noise only). There is no measurement tolerance.

Each current row gets exactly one verdict:

* ``EQUIVALENT``: exactly one generic row of the family has the same value, the same label words, no conflicting
  finish, and no conflicting source identity, and no other current row claims it;
* ``VALUE_MATCH_LABEL_REVIEW``: exactly one same-value generic row, but the labels differ or only one contains the
  other (e.g. a storey prefix);
* ``LABEL_MATCH_VALUE_DIFFERS``: no same-value row, and exactly one same-label row (the delta is reported);
* ``FINISH_CONFLICT``: the only same-value, same-label row states a different finish;
* ``SOURCE_IDENTITY_CONFLICT``: the only same-value, same-label row carries a conflicting source identity
  (``source_sha256``, ``source_page``, ``physical_room_id``, ``canonical_floor_id``, or ``source_room_face_record_id``);
* ``AMBIGUOUS``: more than one candidate, or a generic row claimed by several current rows;
* ``MISSING``: the generic producers issued nothing comparable for the row.

Generic rows that no current row claims are listed as ``generic_only``. A label/value match alone is NOT source
identity: ``replaceable`` requires every current row to be ``EQUIVALENT`` AND independently verified on source
identity (``source_identity_verified``). Output files are written exclusively through create-only diagnostic helpers
(``tools.gpt3_safe_original_report_output``) so existing reports, input PDFs and frozen holdout files can never be
overwritten.

Usage (on a trusted machine holding the original; nothing is uploaded):

    python tools/compare_customer_rows_with_generic_producers.py --pdf ORIGINAL.pdf \\
        --issuer some_module:issue_function [--issuer ...] [--claim-flag layered_doorway_room_rings ...] \\
        [--out report.json]
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import importlib
import json
import math
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tools.gpt3_safe_original_report_output import (
    preflight_new_diagnostic,
    write_new_diagnostic,
)

EQUIVALENT = "EQUIVALENT"
VALUE_MATCH_LABEL_REVIEW = "VALUE_MATCH_LABEL_REVIEW"
LABEL_MATCH_VALUE_DIFFERS = "LABEL_MATCH_VALUE_DIFFERS"
FINISH_CONFLICT = "FINISH_CONFLICT"
SOURCE_IDENTITY_CONFLICT = "SOURCE_IDENTITY_CONFLICT"
AMBIGUOUS = "AMBIGUOUS"
MISSING = "MISSING"

DIAGNOSTIC_STATUS_VERIFIED_IDENTITY_PARITY = "DIAGNOSTIC_ONLY_VERIFIED_IDENTITY_PARITY"
DIAGNOSTIC_STATUS_LABEL_VALUE_ONLY = "DIAGNOSTIC_ONLY_LABEL_VALUE_MATCH_NOT_SOURCE_IDENTITY"
DIAGNOSTIC_STATUS_MISMATCH = "DIAGNOSTIC_ONLY_MISMATCH"
DIAGNOSTIC_STATUS_EMPTY = "DIAGNOSTIC_ONLY_EMPTY"

LABEL_SAME = "same"
LABEL_CONTAINED = "contained"
LABEL_DIFFERENT = "different"
LABEL_UNSTATED = "unstated"

_VALUE_EPSILON = 1e-9
_WORD = re.compile(r"[A-Z0-9]+")
_REPO_ROOT = Path(__file__).resolve().parents[1]
_FROZEN_ROOT = _REPO_ROOT / "benchmarks" / "frozen_holdout" / "full_plan_v2"
_IDENTITY_OBJECT_KEYS = (
    "physical_room_id",
    "canonical_floor_id",
    "source_room_face_record_id",
    "canonical_object_id",
)


def _metadata(quantity: Any) -> Mapping[str, Any]:
    value = getattr(quantity, "metadata", None)
    return value if isinstance(value, Mapping) else {}


def _label_words(text: Any) -> tuple[str, ...]:
    if not isinstance(text, str):
        return ()
    return tuple(_WORD.findall(text.upper()))


def _current_label(quantity: Any) -> tuple[str, ...]:
    meta = _metadata(quantity)
    return _label_words(meta.get("room_label")) or _label_words(meta.get("location"))


def _generic_label(quantity: Any) -> tuple[str, ...]:
    return _label_words(_metadata(quantity).get("room_label"))


def label_relation(current: Sequence[str], generic: Sequence[str]) -> str:
    """How two labels' words relate: same words, one contained in the other, different, or unstated."""
    if not current or not generic:
        return LABEL_UNSTATED
    if tuple(current) == tuple(generic):
        return LABEL_SAME
    a, b = set(current), set(generic)
    if a <= b or b <= a:
        return LABEL_CONTAINED
    return LABEL_DIFFERENT


def _finish(quantity: Any) -> str | None:
    meta = _metadata(quantity)
    value = meta.get("semantic_finish") or meta.get("finish_code")
    return str(value).strip().upper() if value not in (None, "") else None


def _value(quantity: Any) -> float | None:
    value = getattr(quantity, "value", None)
    if type(value) not in (int, float) or not math.isfinite(value):
        return None
    return float(value)


def _usable(quantity: Any) -> bool:
    return (
        not getattr(quantity, "abstained", False)
        and not tuple(getattr(quantity, "blocking_reasons", ()) or ())
        and _value(quantity) is not None
        and isinstance(getattr(quantity, "family", None), str)
    )


def _same_value(a: Any, b: Any) -> bool:
    return abs(_value(a) - _value(b)) <= _VALUE_EPSILON


def _source_sha(quantity: Any) -> str | None:
    meta = _metadata(quantity)
    for key in ("source_sha256", "source_document_sha256", "document_sha256"):
        val = meta.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip().lower()
    val = getattr(quantity, "source_sha256", None)
    if isinstance(val, str) and val.strip():
        return val.strip().lower()
    return None


def _source_page(quantity: Any) -> int | None:
    meta = _metadata(quantity)
    for key in ("source_page", "page_index", "source_page_index"):
        val = meta.get(key)
        if type(val) is int and val >= 0:
            return val
    val = getattr(quantity, "source_page", None)
    if type(val) is int and val >= 0:
        return val
    return None


def _identity_keys(quantity: Any) -> dict[str, str]:
    meta = _metadata(quantity)
    out: dict[str, str] = {}
    for key in _IDENTITY_OBJECT_KEYS:
        val = meta.get(key)
        if isinstance(val, str) and val.strip():
            out[key] = val.strip()
    return out


def _check_source_identity(current: Any, generic: Any) -> tuple[bool, tuple[str, ...]]:
    """Verify independent source identity between current and generic rows.

    Returns ``(verified, conflict_reasons)``.
    - ``conflict_reasons`` is non-empty if both sides state an identity field
      and disagree (e.g. different ``source_sha256``, ``source_page``, or
      canonical object ID).
    - ``verified`` is True only when there are no conflicts AND both sides
      agree on ``source_sha256`` AND at least one canonical object identity key
      (``physical_room_id``, ``canonical_floor_id``, ``source_room_face_record_id``,
      or ``canonical_object_id``).
    """
    conflicts: list[str] = []
    cur_sha, gen_sha = _source_sha(current), _source_sha(generic)
    if cur_sha is not None and gen_sha is not None and cur_sha != gen_sha:
        conflicts.append("source_sha256_differs")

    cur_page, gen_page = _source_page(current), _source_page(generic)
    if cur_page is not None and gen_page is not None and cur_page != gen_page:
        conflicts.append("source_page_differs")

    cur_ids, gen_ids = _identity_keys(current), _identity_keys(generic)
    matched_id_keys = 0
    for key in _IDENTITY_OBJECT_KEYS:
        if key in cur_ids and key in gen_ids:
            if cur_ids[key] != gen_ids[key]:
                conflicts.append(f"{key}_differs")
            else:
                matched_id_keys += 1

    if conflicts:
        return False, tuple(conflicts)
    verified = (
        cur_sha is not None
        and gen_sha is not None
        and cur_sha == gen_sha
        and matched_id_keys >= 1
    )
    return verified, ()


@dataclass(frozen=True)
class RowParity:
    current_quantity_id: str
    family: str
    current_label: tuple[str, ...]
    current_value: float | None
    verdict: str
    generic_quantity_ids: tuple[str, ...] = ()
    generic_label: tuple[str, ...] = ()
    generic_value: float | None = None
    label_relation: str = LABEL_UNSTATED
    delta: float | None = None
    reasons: tuple[str, ...] = ()
    source_identity_verified: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "current_quantity_id": self.current_quantity_id,
            "family": self.family,
            "current_label": " ".join(self.current_label),
            "current_value": self.current_value,
            "verdict": self.verdict,
            "generic_quantity_ids": list(self.generic_quantity_ids),
            "generic_label": " ".join(self.generic_label),
            "generic_value": self.generic_value,
            "label_relation": self.label_relation,
            "delta": self.delta,
            "reasons": list(self.reasons),
            "source_identity_verified": self.source_identity_verified,
        }


@dataclass(frozen=True)
class ParityReport:
    rows: tuple[RowParity, ...]
    generic_only_quantity_ids: tuple[str, ...]
    unusable_current_quantity_ids: tuple[str, ...]
    counts: Mapping[str, int] = field(default_factory=dict)
    source_pdf_sha256: str | None = None

    @property
    def label_value_equivalent(self) -> bool:
        return bool(self.rows) and not self.unusable_current_quantity_ids and all(
            row.verdict == EQUIVALENT for row in self.rows
        )

    @property
    def source_identity_verified(self) -> bool:
        return bool(self.rows) and not self.unusable_current_quantity_ids and all(
            row.verdict == EQUIVALENT and row.source_identity_verified for row in self.rows
        )

    @property
    def diagnostic_status(self) -> str:
        if not self.rows and not self.unusable_current_quantity_ids:
            return DIAGNOSTIC_STATUS_EMPTY
        if self.source_identity_verified:
            return DIAGNOSTIC_STATUS_VERIFIED_IDENTITY_PARITY
        if self.label_value_equivalent:
            return DIAGNOSTIC_STATUS_LABEL_VALUE_ONLY
        return DIAGNOSTIC_STATUS_MISMATCH

    @property
    def replaceable(self) -> bool:
        """True only when every row matches on value/label AND independent source identity."""
        return self.label_value_equivalent and self.source_identity_verified

    def to_dict(self) -> dict[str, object]:
        return {
            "diagnostic_only": True,
            "diagnostic_status": self.diagnostic_status,
            "label_value_equivalent": self.label_value_equivalent,
            "source_identity_verified": self.source_identity_verified,
            "replaceable": self.replaceable,
            "source_pdf_sha256": self.source_pdf_sha256,
            "counts": dict(self.counts),
            "rows": [row.to_dict() for row in self.rows],
            "generic_only_quantity_ids": list(self.generic_only_quantity_ids),
            "unusable_current_quantity_ids": list(self.unusable_current_quantity_ids),
            "measurement_authorized": False,
            "commercial_publishable": False,
        }


def _first_pass(
    current: Any, family_rows: Sequence[Any]
) -> tuple[str, tuple[Any, ...], tuple[str, ...], bool]:
    """Verdict for one current row before cross-row claims are checked."""
    same_value = tuple(g for g in family_rows if _same_value(current, g))
    if len(same_value) > 1:
        return AMBIGUOUS, same_value, ("several_generic_rows_with_the_same_value",), False
    if len(same_value) == 1:
        generic = same_value[0]
        relation = label_relation(_current_label(current), _generic_label(generic))
        if relation != LABEL_SAME:
            return VALUE_MATCH_LABEL_REVIEW, same_value, (f"label_{relation}",), False
        a, b = _finish(current), _finish(generic)
        if a is not None and b is not None and a != b:
            return FINISH_CONFLICT, same_value, ("semantic_finish_differs",), False
        id_verified, id_conflicts = _check_source_identity(current, generic)
        if id_conflicts:
            return SOURCE_IDENTITY_CONFLICT, same_value, id_conflicts, False
        reasons = () if id_verified else ("label_value_match_without_source_identity",)
        return EQUIVALENT, same_value, reasons, id_verified
    same_label = tuple(
        g for g in family_rows if label_relation(_current_label(current), _generic_label(g)) == LABEL_SAME
    )
    if len(same_label) > 1:
        return AMBIGUOUS, same_label, ("several_generic_rows_with_the_same_label",), False
    if len(same_label) == 1:
        return LABEL_MATCH_VALUE_DIFFERS, same_label, ("value_differs",), False
    if not family_rows:
        return MISSING, (), ("no_generic_row_of_this_family",), False
    return MISSING, (), ("no_generic_row_with_this_value_or_label",), False


def compare_customer_rows(
    current: Iterable[Any],
    generic: Iterable[Any],
    *,
    source_pdf_sha256: str | None = None,
) -> ParityReport:
    """Compare current issuer quantities with generic producer quantities (both duck-typed QuantityEvidence)."""
    current = tuple(current)
    generic = tuple(g for g in generic if _usable(g))
    unusable = tuple(str(getattr(q, "quantity_id", "")) for q in current if not _usable(q))
    usable_current = tuple(q for q in current if _usable(q))
    by_family: dict[str, list[Any]] = {}
    for g in generic:
        by_family.setdefault(g.family, []).append(g)

    first = [(q, *_first_pass(q, by_family.get(q.family, ()))) for q in usable_current]
    claims: dict[int, int] = {}
    for _, verdict, candidates, _, _ in first:
        if verdict in (
            EQUIVALENT,
            VALUE_MATCH_LABEL_REVIEW,
            LABEL_MATCH_VALUE_DIFFERS,
            FINISH_CONFLICT,
            SOURCE_IDENTITY_CONFLICT,
        ):
            claims[id(candidates[0])] = claims.get(id(candidates[0]), 0) + 1

    rows: list[RowParity] = []
    claimed: set[int] = set()
    for q, verdict, candidates, reasons, id_verified in first:
        if candidates and verdict != AMBIGUOUS and claims.get(id(candidates[0]), 0) > 1:
            verdict = AMBIGUOUS
            reasons = ("generic_row_claimed_by_several_current_rows",)
            id_verified = False
        claimed.update(id(c) for c in candidates)
        single = candidates[0] if len(candidates) == 1 else None
        rows.append(
            RowParity(
                current_quantity_id=str(getattr(q, "quantity_id", "")),
                family=q.family,
                current_label=_current_label(q),
                current_value=_value(q),
                verdict=verdict,
                generic_quantity_ids=tuple(str(getattr(c, "quantity_id", "")) for c in candidates),
                generic_label=_generic_label(single) if single is not None else (),
                generic_value=_value(single) if single is not None else None,
                label_relation=(
                    label_relation(_current_label(q), _generic_label(single)) if single is not None else LABEL_UNSTATED
                ),
                delta=(_value(single) - _value(q)) if single is not None else None,
                reasons=reasons,
                source_identity_verified=id_verified,
            )
        )
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.verdict] = counts.get(row.verdict, 0) + 1
    generic_only = tuple(sorted(str(getattr(g, "quantity_id", "")) for g in generic if id(g) not in claimed))
    return ParityReport(
        tuple(rows),
        generic_only,
        unusable,
        dict(sorted(counts.items())),
        source_pdf_sha256=source_pdf_sha256,
    )


def generic_quantities_from_claim(claim: Any) -> tuple[Any, ...]:
    """Every quantity a live claim publishes in a ``*_quantity_evidence`` field (all families, present and future)."""
    names = (
        [f.name for f in dataclasses.fields(claim)] if dataclasses.is_dataclass(claim) else sorted(vars(claim))
    )
    out: list[Any] = []
    for name in names:
        if not name.endswith("_quantity_evidence"):
            continue
        value = getattr(claim, name, ())
        if isinstance(value, (tuple, list)):
            out.extend(value)
    return tuple(out)


def _load_callable(spec: str) -> Callable[..., Any]:
    module_name, _, function_name = spec.partition(":")
    if not module_name or not function_name:
        raise SystemExit(f"--issuer must be module:function, got {spec!r}")
    return getattr(importlib.import_module(module_name), function_name)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--pdf", required=True, type=Path)
    parser.add_argument("--issuer", action="append", required=True, help="module:function returning .quantities")
    parser.add_argument("--workspace-id", type=int, default=1)
    parser.add_argument("--claim-flag", action="append", default=[], help="boolean keyword set True on the live claim")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if not args.pdf.is_file() or args.pdf.is_symlink():
        raise SystemExit("original PDF not found (a regular file is required)")

    protected_roots = (args.pdf, _FROZEN_ROOT, _REPO_ROOT / "documents")
    if args.out is not None:
        preflight_new_diagnostic(args.out, protected_roots=protected_roots)

    source_sha = _sha256_file(args.pdf)

    def _verify_inputs() -> None:
        if not args.pdf.is_file() or args.pdf.is_symlink():
            raise ValueError("original PDF changed or disappeared during parity comparison")
        if _sha256_file(args.pdf) != source_sha:
            raise ValueError("original PDF bytes changed during parity comparison")

    current: list[Any] = []
    for spec in args.issuer:
        result = _load_callable(spec)(str(args.pdf), workspace_id=args.workspace_id)
        status = getattr(result, "status", None)
        quantities = tuple(getattr(result, "quantities", ()) or ())
        print(f"issuer {spec}: status={status} quantities={len(quantities)}", file=sys.stderr)
        current.extend(quantities)

    from pb_live_physical_net_wall_integration import (
        collect_live_physical_net_wall_claim,
    )

    claim = collect_live_physical_net_wall_claim(
        args.pdf, include_surface_finishes=True, **{flag: True for flag in args.claim_flag}
    )
    report = compare_customer_rows(
        current,
        generic_quantities_from_claim(claim),
        source_pdf_sha256=source_sha,
    )
    payload = json.dumps(report.to_dict(), indent=2, sort_keys=True)
    if args.out is not None:
        write_new_diagnostic(
            args.out,
            payload + "\n",
            protected_roots=protected_roots,
            verify_inputs=_verify_inputs,
        )
    print(
        payload
        if args.out is None
        else json.dumps(
            {
                "diagnostic_only": True,
                "diagnostic_status": report.diagnostic_status,
                "label_value_equivalent": report.label_value_equivalent,
                "source_identity_verified": report.source_identity_verified,
                "replaceable": report.replaceable,
                "counts": report.counts,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
