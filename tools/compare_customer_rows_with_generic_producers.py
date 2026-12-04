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

* ``EQUIVALENT``: exactly one generic row of the family has the same value, the same label words and no conflicting
  finish, and no other current row claims it;
* ``VALUE_MATCH_LABEL_REVIEW``: exactly one same-value generic row, but the labels differ or only one contains the
  other (e.g. a storey prefix);
* ``LABEL_MATCH_VALUE_DIFFERS``: no same-value row, and exactly one same-label row (the delta is reported);
* ``FINISH_CONFLICT``: the only same-value, same-label row states a different finish;
* ``AMBIGUOUS``: more than one candidate, or a generic row claimed by several current rows;
* ``MISSING``: the generic producers issued nothing comparable for the row.

Generic rows that no current row claims are listed as ``generic_only``. ``replaceable`` is true only when every
current row is ``EQUIVALENT``.

Usage (on a trusted machine holding the original; nothing is uploaded):

    python tools/compare_customer_rows_with_generic_producers.py --pdf ORIGINAL.pdf \\
        --issuer some_module:issue_function [--issuer ...] [--claim-flag layered_doorway_room_rings ...] \\
        [--out report.json]
"""
from __future__ import annotations

import argparse
import dataclasses
import importlib
import json
import math
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional, Sequence

EQUIVALENT = "EQUIVALENT"
VALUE_MATCH_LABEL_REVIEW = "VALUE_MATCH_LABEL_REVIEW"
LABEL_MATCH_VALUE_DIFFERS = "LABEL_MATCH_VALUE_DIFFERS"
FINISH_CONFLICT = "FINISH_CONFLICT"
AMBIGUOUS = "AMBIGUOUS"
MISSING = "MISSING"

LABEL_SAME = "same"
LABEL_CONTAINED = "contained"
LABEL_DIFFERENT = "different"
LABEL_UNSTATED = "unstated"

_VALUE_EPSILON = 1e-9
_WORD = re.compile(r"[A-Z0-9]+")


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


def _finish(quantity: Any) -> Optional[str]:
    meta = _metadata(quantity)
    value = meta.get("semantic_finish") or meta.get("finish_code")
    return str(value).strip().upper() if value not in (None, "") else None


def _value(quantity: Any) -> Optional[float]:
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


@dataclass(frozen=True)
class RowParity:
    current_quantity_id: str
    family: str
    current_label: tuple[str, ...]
    current_value: Optional[float]
    verdict: str
    generic_quantity_ids: tuple[str, ...] = ()
    generic_label: tuple[str, ...] = ()
    generic_value: Optional[float] = None
    label_relation: str = LABEL_UNSTATED
    delta: Optional[float] = None
    reasons: tuple[str, ...] = ()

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
        }


@dataclass(frozen=True)
class ParityReport:
    rows: tuple[RowParity, ...]
    generic_only_quantity_ids: tuple[str, ...]
    unusable_current_quantity_ids: tuple[str, ...]
    counts: Mapping[str, int] = field(default_factory=dict)

    @property
    def replaceable(self) -> bool:
        return bool(self.rows) and not self.unusable_current_quantity_ids and all(
            row.verdict == EQUIVALENT for row in self.rows
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "replaceable": self.replaceable,
            "counts": dict(self.counts),
            "rows": [row.to_dict() for row in self.rows],
            "generic_only_quantity_ids": list(self.generic_only_quantity_ids),
            "unusable_current_quantity_ids": list(self.unusable_current_quantity_ids),
            "measurement_authorized": False,
            "commercial_publishable": False,
        }


def _first_pass(current: Any, family_rows: Sequence[Any]) -> tuple[str, tuple[Any, ...], tuple[str, ...]]:
    """Verdict for one current row before cross-row claims are checked."""
    same_value = tuple(g for g in family_rows if _same_value(current, g))
    if len(same_value) > 1:
        return AMBIGUOUS, same_value, ("several_generic_rows_with_the_same_value",)
    if len(same_value) == 1:
        generic = same_value[0]
        relation = label_relation(_current_label(current), _generic_label(generic))
        if relation != LABEL_SAME:
            return VALUE_MATCH_LABEL_REVIEW, same_value, (f"label_{relation}",)
        a, b = _finish(current), _finish(generic)
        if a is not None and b is not None and a != b:
            return FINISH_CONFLICT, same_value, ("semantic_finish_differs",)
        return EQUIVALENT, same_value, ()
    same_label = tuple(
        g for g in family_rows if label_relation(_current_label(current), _generic_label(g)) == LABEL_SAME
    )
    if len(same_label) > 1:
        return AMBIGUOUS, same_label, ("several_generic_rows_with_the_same_label",)
    if len(same_label) == 1:
        return LABEL_MATCH_VALUE_DIFFERS, same_label, ("value_differs",)
    if not family_rows:
        return MISSING, (), ("no_generic_row_of_this_family",)
    return MISSING, (), ("no_generic_row_with_this_value_or_label",)


def compare_customer_rows(current: Iterable[Any], generic: Iterable[Any]) -> ParityReport:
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
    for _, verdict, candidates, _ in first:
        if verdict in (EQUIVALENT, VALUE_MATCH_LABEL_REVIEW, LABEL_MATCH_VALUE_DIFFERS, FINISH_CONFLICT):
            claims[id(candidates[0])] = claims.get(id(candidates[0]), 0) + 1

    rows: list[RowParity] = []
    claimed: set[int] = set()
    for q, verdict, candidates, reasons in first:
        if candidates and verdict != AMBIGUOUS and claims.get(id(candidates[0]), 0) > 1:
            verdict, reasons = AMBIGUOUS, ("generic_row_claimed_by_several_current_rows",)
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
            )
        )
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.verdict] = counts.get(row.verdict, 0) + 1
    generic_only = tuple(sorted(str(getattr(g, "quantity_id", "")) for g in generic if id(g) not in claimed))
    return ParityReport(tuple(rows), generic_only, unusable, dict(sorted(counts.items())))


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


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--pdf", required=True, type=Path)
    parser.add_argument("--issuer", action="append", required=True, help="module:function returning .quantities")
    parser.add_argument("--workspace-id", type=int, default=1)
    parser.add_argument("--claim-flag", action="append", default=[], help="boolean keyword set True on the live claim")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if not args.pdf.is_file() or args.pdf.is_symlink():
        raise SystemExit("original PDF not found (a regular file is required)")

    current: list[Any] = []
    for spec in args.issuer:
        result = _load_callable(spec)(str(args.pdf), workspace_id=args.workspace_id)
        status = getattr(result, "status", None)
        quantities = tuple(getattr(result, "quantities", ()) or ())
        print(f"issuer {spec}: status={status} quantities={len(quantities)}", file=sys.stderr)
        current.extend(quantities)

    from pb_live_physical_net_wall_integration import collect_live_physical_net_wall_claim

    claim = collect_live_physical_net_wall_claim(
        args.pdf, include_surface_finishes=True, **{flag: True for flag in args.claim_flag}
    )
    report = compare_customer_rows(current, generic_quantities_from_claim(claim))
    payload = json.dumps(report.to_dict(), indent=2, sort_keys=True)
    if args.out:
        args.out.write_text(payload + "\n", encoding="utf-8")
    print(payload if not args.out else json.dumps({"replaceable": report.replaceable, "counts": report.counts}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
