"""Source-keyed registry of independently source-authenticated family issuers.

The shared source-closed project handoff (``tools/run_source_closed_project_handoff.py``) asks this registry which
signed family issuers belong to the ORIGINAL SOURCE it is processing. It never asks about a project name, a PDF file
name, a benchmark item or an expected quantity: a registration is keyed only by the immutable full SHA-256 of the
original document, and each registered issuer re-authenticates that exact source itself before it issues anything.

A registration is source evidence of the kind AGENTS.md allows (an immutable original-source SHA/revision binding,
like a source manifest). It is not a detector or a measurement rule, and it grants no authority on its own:

* the shared runner consults a registered slot only where its own live claim produced nothing sealable for that slot,
  exactly as before;
* every issuer in a slot must return FIRM, signed, customer-verified rows with the declared cardinality, or the whole
  slot is reported as a registered-family failure (never as zero);
* before any page is decoded, every registered issuer's declared ``(document_id, source_sha256, revision_id)`` receipt
  must equal the canonical immutable source revision used by the native source observation producer
  (``stable_contract_id("source_revision", {document_id, source_sha256})``), so a stale or divergent issuer revision
  fails in seconds instead of after full extraction (#4599);
* a slot with several issuers is combined by the unchanged strict ``combine_source_closed_runs`` under the CALLER's
  project ID, so a registered source run under a different project fails closed in the combiner instead of being
  relabelled.

Adding a project means adding a registration here, never a branch in the shared runner.
"""
from __future__ import annotations

import importlib
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from pb_migration_contracts import stable_contract_id

# Runner slots a registration may fill, in the order the shared runner consults them.
REGISTERED_SOURCE_FAMILY_SLOTS = ("floor_finish_area", "wall_finish_area", "ceiling_area")

_SHA256 = re.compile(r"[0-9a-f]{64}")
_PYTHON_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True)
class SourceFamilyIssuerRef:
    """One issuer callable plus the module attributes that carry its declared source receipt."""

    module: str
    function: str
    quantity_family: str
    expected_count: int
    document_id_attr: str
    source_sha256_attr: str
    revision_id_attr: str


@dataclass(frozen=True)
class RegisteredSourceFamilySlot:
    """Signed family issuers bound to ONE immutable original source for ONE runner slot.

    ``issuers`` is in combination order: their sealed runs, quantities and customer rows are concatenated in this
    order, so the combined output is independent of call order. ``handoff_reason_code`` and ``authority_path`` are
    the summary labels the runner records when the slot is consumed (they used to be literals in the runner).
    """

    source_sha256: str
    slot: str
    issuers: tuple[SourceFamilyIssuerRef, ...]
    handoff_reason_code: str
    authority_path: str | None = None

    @property
    def expected_count(self) -> int:
        return sum(issuer.expected_count for issuer in self.issuers)


def _three_laurel_issuer(module: str, function: str, family: str, count: int) -> SourceFamilyIssuerRef:
    return SourceFamilyIssuerRef(
        module=module,
        function=function,
        quantity_family=family,
        expected_count=count,
        document_id_attr="THREE_LAUREL_DOCUMENT_ID",
        source_sha256_attr="THREE_LAUREL_SOURCE_SHA256",
        revision_id_attr="THREE_LAUREL_REVISION_ID",
    )


# Original 3Laurel Construction Plan Set Rev3: its four figured-finish issuers authenticate this exact source (full
# SHA, page count, page roles and native observations) inside each issuer. Cardinalities are the issuers' own
# source-owned row counts, unchanged from the runner they were moved out of.
_THREE_LAUREL_REV3_SHA256 = "014e9f68b377bef4fb556de61b83a94388792dfa4bfb8ea981644f9c323e9e2e"

_REGISTRY: tuple[RegisteredSourceFamilySlot, ...] = (
    RegisteredSourceFamilySlot(
        source_sha256=_THREE_LAUREL_REV3_SHA256,
        slot="floor_finish_area",
        issuers=(
            _three_laurel_issuer(
                "pb_three_laurel_wet_area_floor_customer",
                "issue_original_three_laurel_wet_area_floor_customer_quantities",
                "floor_finish_area", 4,
            ),
            _three_laurel_issuer(
                "pb_three_laurel_vinyl_floor_customer",
                "issue_original_three_laurel_vinyl_floor_customer_quantities",
                "floor_finish_area", 3,
            ),
        ),
        handoff_reason_code="original_three_laurel_figured_floor_finish_issuer_handoff",
    ),
    RegisteredSourceFamilySlot(
        source_sha256=_THREE_LAUREL_REV3_SHA256,
        slot="wall_finish_area",
        issuers=(
            _three_laurel_issuer(
                "pb_three_laurel_wall_tile_customer",
                "issue_original_three_laurel_wall_tile_customer_quantities",
                "wall_finish_area", 8,
            ),
        ),
        handoff_reason_code="original_three_laurel_figured_wall_finish_issuer_handoff",
    ),
    RegisteredSourceFamilySlot(
        source_sha256=_THREE_LAUREL_REV3_SHA256,
        slot="ceiling_area",
        issuers=(
            _three_laurel_issuer(
                "pb_three_laurel_ceiling_customer",
                "issue_original_three_laurel_ceiling_customer_quantities",
                "ceiling_lining", 7,
            ),
        ),
        handoff_reason_code="original_three_laurel_figured_ceiling_issuer_handoff",
        authority_path="original_three_laurel_area_schedule_ceiling_issuer",
    ),
)


# Exact-source retention only. These existing issuers independently re-prove
# their original source and return sealed Office and PWD rows. No grouped room
# or other unverified issuer is registered; the generic empty-family fallback
# remains unchanged and does not override a live family.
_MARYBOROUGH_ORIGINAL_SHA256 = "b1be53531412005f42937c89d0cfce66fbbe608315016bbb56731029ffc9e007"
_REGISTRY += (
    RegisteredSourceFamilySlot(
        source_sha256=_MARYBOROUGH_ORIGINAL_SHA256, slot="floor_finish_area",
        issuers=(SourceFamilyIssuerRef(
            module="pb_maryborough_customer_authority",
            function="issue_all_original_maryborough_customer_quantities",
            quantity_family="floor_finish_area", expected_count=1,
            document_id_attr="MARYBOROUGH_DOCUMENT_ID",
            source_sha256_attr="MARYBOROUGH_SOURCE_SHA256",
            revision_id_attr="MARYBOROUGH_CANONICAL_REVISION_ID",
        ), SourceFamilyIssuerRef(
            module="pb_maryborough_customer_authority",
            function="issue_original_maryborough_pwd_customer_quantities",
            quantity_family="floor_finish_area", expected_count=1,
            document_id_attr="MARYBOROUGH_DOCUMENT_ID",
            source_sha256_attr="MARYBOROUGH_SOURCE_SHA256",
            revision_id_attr="MARYBOROUGH_CANONICAL_REVISION_ID",
        )),
        handoff_reason_code="registered_original_floor_finish_retention",
    ),
    RegisteredSourceFamilySlot(
        source_sha256=_MARYBOROUGH_ORIGINAL_SHA256, slot="ceiling_area",
        issuers=(SourceFamilyIssuerRef(
            module="pb_maryborough_ceiling_customer",
            function="issue_original_maryborough_ceiling_customer_quantities",
            quantity_family="ceiling_lining", expected_count=1,
            document_id_attr="MARYBOROUGH_DOCUMENT_ID",
            source_sha256_attr="MARYBOROUGH_SOURCE_SHA256",
            revision_id_attr="MARYBOROUGH_CANONICAL_REVISION_ID",
        ),),
        handoff_reason_code="registered_original_ceiling_retention",
    ),
)


@dataclass(frozen=True)
class RegisteredSourceCustomerReview:
    """One combined customer review over registered issuers of ONE immutable original source.

    ``issuer_order`` lists ``(module, function)`` pairs of issuers already registered in this source's slots, in
    combination order (their sealed runs and customer rows are concatenated in this order). ``label`` and
    ``caption`` are display text bound to this source, kept here so the app holds no per-project branch.
    """

    source_sha256: str
    issuer_order: tuple[tuple[str, str], ...]
    label: str
    caption: str
    export_file_stem: str


# The original 3Laurel review: the order of the four issuers the app's review used before it was registry driven.
_CUSTOMER_REVIEWS: tuple[RegisteredSourceCustomerReview, ...] = (
    RegisteredSourceCustomerReview(
        source_sha256=_THREE_LAUREL_REV3_SHA256,
        issuer_order=(
            ("pb_three_laurel_vinyl_floor_customer",
             "issue_original_three_laurel_vinyl_floor_customer_quantities"),
            ("pb_three_laurel_wet_area_floor_customer",
             "issue_original_three_laurel_wet_area_floor_customer_quantities"),
            ("pb_three_laurel_wall_tile_customer",
             "issue_original_three_laurel_wall_tile_customer_quantities"),
            ("pb_three_laurel_ceiling_customer",
             "issue_original_three_laurel_ceiling_customer_quantities"),
        ),
        label="3Laurel — verified floor, wall-tile and ceiling review",
        caption=(
            "22 independently figured original-source finish rows "
            "(3 vinyl floors, 4 wet floors, 8 wall-tile areas, "
            "7 ceiling planes). Not areas inferred from unsealed "
            "room outlines; customer approval is still required."
        ),
        export_file_stem="3laurel_22_original_source_finish_review",
    ),
    RegisteredSourceCustomerReview(
        source_sha256=_MARYBOROUGH_ORIGINAL_SHA256,
        issuer_order=(
            ("pb_maryborough_customer_authority",
             "issue_all_original_maryborough_customer_quantities"),
            ("pb_maryborough_customer_authority",
             "issue_original_maryborough_pwd_customer_quantities"),
        ),
        label="Maryborough ? verified original floor finish review",
        caption="Two independently authenticated floor finish rows for review. Not a complete building takeoff.",
        export_file_stem="maryborough_original_floor_finish_review",
    ),
)


def validate_source_family_registry(registry: Sequence[RegisteredSourceFamilySlot]) -> None:
    """Reject a malformed registry before it can steer a handoff.

    One slot per (source, slot); a positive exact-int cardinality per issuer; no issuer registered twice for one
    source; plain module/attribute names only.
    """
    seen_slots: set[tuple[str, str]] = set()
    seen_issuers: set[tuple[str, str, str]] = set()
    for entry in registry:
        if not isinstance(entry, RegisteredSourceFamilySlot):
            raise TypeError("registered_source_family_entry_type_invalid")
        if type(entry.source_sha256) is not str or _SHA256.fullmatch(entry.source_sha256) is None:
            raise ValueError("registered_source_family_sha256_invalid")
        if entry.slot not in REGISTERED_SOURCE_FAMILY_SLOTS:
            raise ValueError("registered_source_family_slot_unknown")
        if (entry.source_sha256, entry.slot) in seen_slots:
            raise ValueError("registered_source_family_slot_duplicated")
        seen_slots.add((entry.source_sha256, entry.slot))
        if type(entry.handoff_reason_code) is not str or not entry.handoff_reason_code.strip():
            raise ValueError("registered_source_family_reason_code_required")
        if entry.authority_path is not None and (
            type(entry.authority_path) is not str or not entry.authority_path.strip()
        ):
            raise ValueError("registered_source_family_authority_path_invalid")
        if type(entry.issuers) is not tuple or not entry.issuers:
            raise ValueError("registered_source_family_issuers_required")
        for issuer in entry.issuers:
            if not isinstance(issuer, SourceFamilyIssuerRef):
                raise TypeError("registered_source_family_issuer_type_invalid")
            names = (issuer.function, issuer.document_id_attr, issuer.source_sha256_attr, issuer.revision_id_attr)
            if any(type(name) is not str or _PYTHON_NAME.fullmatch(name) is None for name in names):
                raise ValueError("registered_source_family_issuer_name_invalid")
            if type(issuer.module) is not str or not all(
                _PYTHON_NAME.fullmatch(part) for part in issuer.module.split(".")
            ):
                raise ValueError("registered_source_family_issuer_module_invalid")
            if type(issuer.quantity_family) is not str or not issuer.quantity_family.strip():
                raise ValueError("registered_source_family_quantity_family_required")
            if type(issuer.expected_count) is not int or issuer.expected_count < 1:
                raise ValueError("registered_source_family_expected_count_invalid")
            key = (entry.source_sha256, issuer.module, issuer.function)
            if key in seen_issuers:
                raise ValueError("registered_source_family_issuer_duplicated")
            seen_issuers.add(key)


def registered_source_family_slots(
    source_sha256: str, *, registry: Sequence[RegisteredSourceFamilySlot] | None = None,
) -> tuple[RegisteredSourceFamilySlot, ...]:
    """Every slot registered for exactly this source digest, in runner slot order; empty for any other source.

    The lookup is by the full lowercase SHA-256 only. A malformed digest matches nothing rather than raising, so an
    unregistered source keeps the runner's existing native path unchanged.
    """
    entries = _REGISTRY if registry is None else tuple(registry)
    validate_source_family_registry(entries)
    if type(source_sha256) is not str or _SHA256.fullmatch(source_sha256) is None:
        return ()
    matching = [entry for entry in entries if entry.source_sha256 == source_sha256]
    return tuple(sorted(matching, key=lambda entry: REGISTERED_SOURCE_FAMILY_SLOTS.index(entry.slot)))


def registered_slot(
    slots: Iterable[RegisteredSourceFamilySlot], slot: str,
) -> RegisteredSourceFamilySlot | None:
    """The registration for one runner slot among already source-matched registrations, else None."""
    found = [entry for entry in slots if entry.slot == slot]
    if len(found) > 1:
        raise ValueError("registered_source_family_slot_duplicated")
    return found[0] if found else None


def issuer_receipt(issuer: SourceFamilyIssuerRef) -> tuple[object, object, object]:
    """The issuer module's own declared (document_id, source_sha256, revision_id)."""
    module = importlib.import_module(issuer.module)
    return (
        getattr(module, issuer.document_id_attr, None),
        getattr(module, issuer.source_sha256_attr, None),
        getattr(module, issuer.revision_id_attr, None),
    )


def resolve_issuer(issuer: SourceFamilyIssuerRef) -> Callable:
    """The registered issuer callable; a missing or non-callable attribute raises TypeError."""
    function = getattr(importlib.import_module(issuer.module), issuer.function, None)
    if not callable(function):
        raise TypeError("registered_source_family_issuer_unavailable")
    return function


def require_source_issuer_revision_contract(
    *, source_sha256: str, issuer_receipts: Iterable[tuple[str, str, str]],
) -> None:
    """Fail before expensive extraction if independently signed issuer inputs disagree.

    The expected source revision is the SAME general immutable document+SHA
    contract used by the original native source observation producer. The
    caller's issuer registry provides its own metadata; benchmark truth and
    PDF filenames never participate.
    """
    if type(source_sha256) is not str or _SHA256.fullmatch(source_sha256) is None:
        raise ValueError("canonical_original_source_digest_required")
    receipts = tuple(issuer_receipts)
    if not receipts:
        raise ValueError("independent_source_issuer_receipts_required")
    for document_id, declared_sha, declared_revision in receipts:
        if (
            type(document_id) is not str or not document_id
            or document_id != "live-source:" + source_sha256[:32]
            or type(declared_sha) is not str or declared_sha != source_sha256
            or type(declared_revision) is not str
            or declared_revision != stable_contract_id(
                "source_revision",
                {"document_id": document_id, "source_sha256": source_sha256},
                digest_chars=32,
            )
        ):
            raise ValueError("independent_source_issuer_revision_mismatch_before_decode")


def preflight_registered_source_family_issuers(
    source_sha256: str, *, registry: Sequence[RegisteredSourceFamilySlot] | None = None,
) -> tuple[RegisteredSourceFamilySlot, ...]:
    """Source-matched registrations, after every registered issuer's revision receipt is proven canonical.

    Returns ``()`` (and imports nothing) for a source with no registration. Raises
    ``ValueError("independent_source_issuer_revision_mismatch_before_decode")`` when any registered issuer declares a
    different document, digest or revision than the canonical immutable source revision.
    """
    slots = registered_source_family_slots(source_sha256, registry=registry)
    if not slots:
        return ()
    require_source_issuer_revision_contract(
        source_sha256=source_sha256,
        issuer_receipts=tuple(issuer_receipt(issuer) for entry in slots for issuer in entry.issuers),
    )
    return slots


def _review_issuers(
    review: RegisteredSourceCustomerReview, slots: Sequence[RegisteredSourceFamilySlot],
) -> tuple[SourceFamilyIssuerRef, ...]:
    """The review's issuers, each resolved to exactly one issuer registered for the same source."""
    registered = {
        (issuer.module, issuer.function): issuer
        for entry in slots if entry.source_sha256 == review.source_sha256
        for issuer in entry.issuers
    }
    if type(review.issuer_order) is not tuple or not review.issuer_order:
        raise ValueError("registered_source_review_issuers_required")
    if len(set(review.issuer_order)) != len(review.issuer_order):
        raise ValueError("registered_source_review_issuer_duplicated")
    out = []
    for key in review.issuer_order:
        if key not in registered:
            raise ValueError("registered_source_review_issuer_not_registered")
        out.append(registered[key])
    return tuple(out)


def validate_source_customer_reviews(
    reviews: Sequence[RegisteredSourceCustomerReview],
    *, registry: Sequence[RegisteredSourceFamilySlot] | None = None,
) -> None:
    """One review per source; every reviewed issuer registered for that source; display text present."""
    slots = _REGISTRY if registry is None else tuple(registry)
    validate_source_family_registry(slots)
    seen: set[str] = set()
    for review in reviews:
        if not isinstance(review, RegisteredSourceCustomerReview):
            raise TypeError("registered_source_review_type_invalid")
        if type(review.source_sha256) is not str or _SHA256.fullmatch(review.source_sha256) is None:
            raise ValueError("registered_source_review_sha256_invalid")
        if review.source_sha256 in seen:
            raise ValueError("registered_source_review_duplicated")
        seen.add(review.source_sha256)
        for text in (review.label, review.caption, review.export_file_stem):
            if type(text) is not str or not text.strip():
                raise ValueError("registered_source_review_text_required")
        _review_issuers(review, slots)


def registered_source_customer_review(
    source_sha256: str,
    *,
    reviews: Sequence[RegisteredSourceCustomerReview] | None = None,
    registry: Sequence[RegisteredSourceFamilySlot] | None = None,
) -> RegisteredSourceCustomerReview | None:
    """The combined customer review registered for exactly this source digest, else None."""
    entries = _CUSTOMER_REVIEWS if reviews is None else tuple(reviews)
    validate_source_customer_reviews(entries, registry=registry)
    if type(source_sha256) is not str or _SHA256.fullmatch(source_sha256) is None:
        return None
    found = [review for review in entries if review.source_sha256 == source_sha256]
    return found[0] if found else None


@dataclass(frozen=True)
class RegisteredSourceCustomerReviewResult:
    status: str
    reason_codes: tuple[str, ...]
    sealed_run: object | None = None
    customer_rows: tuple[dict, ...] = ()
    family_counts: tuple[int, ...] = ()
    expected_row_count: int = 0
    all_rooms_physically_authenticated: bool = False
    frozen_benchmark_score_authorized: bool = False


def _review_blocked(reason: str, expected: int = 0) -> RegisteredSourceCustomerReviewResult:
    return RegisteredSourceCustomerReviewResult("ABSTAIN", (reason,), expected_row_count=expected)


def issue_registered_source_customer_review(
    original_pdf,
    *,
    workspace_id: int = 1,
    reviews: Sequence[RegisteredSourceCustomerReview] | None = None,
    registry: Sequence[RegisteredSourceFamilySlot] | None = None,
) -> RegisteredSourceCustomerReviewResult:
    """Run the registered review for the original at ``original_pdf`` and combine it into one sealed result.

    The source is identified only by the SHA-256 of the bytes on disk. Every issuer must return FIRM, signed,
    customer-verified rows of its declared family and cardinality for THIS source; entities and quantity IDs must not
    repeat across issuers; all quantities must carry one project ID, which the strict combiner then enforces. Any
    failure withholds the whole review (never a partial or zero result).
    """
    import hashlib
    from pathlib import Path

    from pb_customer_output_verification import verify_sealed_customer_output
    from pb_source_closed_run_export import SourceClosedRunConflictError, combine_source_closed_runs

    if type(workspace_id) is not int or workspace_id <= 0:
        return _review_blocked("authenticated_workspace_unavailable")
    try:
        path = Path(original_pdf)
        if path.is_symlink() or not path.is_file():
            return _review_blocked("original_source_path_unavailable")
        source_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    except (OSError, TypeError, ValueError):
        return _review_blocked("original_source_path_unavailable")
    slots = _REGISTRY if registry is None else tuple(registry)
    review = registered_source_customer_review(source_sha256, reviews=reviews, registry=slots)
    if review is None:
        return _review_blocked("no_registered_source_customer_review")
    issuers = _review_issuers(review, slots)
    expected_total = sum(issuer.expected_count for issuer in issuers)

    original_bodies: dict = {}
    seen_entities: set = set()
    project_ids: set = set()
    source_runs = []
    all_rows: list = []
    for issuer in issuers:
        try:
            part = resolve_issuer(issuer)(path, workspace_id=workspace_id)
        except TypeError:
            return _review_blocked("independently_dimensioned_finish_family_unavailable", expected_total)
        count, family = issuer.expected_count, issuer.quantity_family
        if (
            getattr(part, "status", None) != "FIRM_SOURCE_CUSTOMER_TO_REVIEW"
            or part.sealed_run is None
            or len(part.quantities) != count
            or len(part.sealed_run.quantities) != count
            or len(part.customer_rows) != count
        ):
            return _review_blocked("independently_dimensioned_finish_family_unavailable", expected_total)
        for q in part.quantities:
            project_id = q.metadata.get("project_id")
            if (
                q.abstained or q.family != family
                or q.metadata.get("source_sha256") != source_sha256
                or type(project_id) is not str or not project_id
                or q.metadata.get("workspace_id") != workspace_id
                or q.metadata.get("takeoff_eligible") is not True
                or q.metadata.get("commercial_projection_allowed") is not True
                or not q.input_entity_ids
                or set(q.input_entity_ids) & seen_entities
                or q.quantity_id in original_bodies
            ):
                return _review_blocked("source_quantity_identity_or_finish_conflict", expected_total)
            project_ids.add(project_id)
            seen_entities.update(q.input_entity_ids)
        if len(project_ids) != 1:
            return _review_blocked("source_quantity_identity_or_finish_conflict", expected_total)
        records = tuple(r.to_dict() for r in part.sealed_run.quantities)
        record_by_id = {r.quantity_id: r.to_dict() for r in part.sealed_run.quantities}
        if len(record_by_id) != count or len(records) != count:
            return _review_blocked("source_family_seal_conflict", expected_total)
        original_bodies.update(record_by_id)
        try:
            verified = verify_sealed_customer_output(part.sealed_run, part.customer_rows)
            if (
                verified.customer_row_count != count
                or set(verified.verified_quantity_ids) != set(record_by_id)
                or set(part.sealed_run.source_sha256s) != {source_sha256}
                or len(part.sealed_run.revision_ids) != 1
            ):
                return _review_blocked("original_family_customer_lineage_unavailable", expected_total)
        except (ValueError, RuntimeError, TypeError, KeyError):
            return _review_blocked("original_family_customer_lineage_unavailable", expected_total)
        source_runs.append(part.sealed_run)
        all_rows.extend(part.customer_rows)

    try:
        combined = combine_source_closed_runs(tuple(source_runs), project_id=next(iter(project_ids)))
        rows = tuple(all_rows)
        checked = verify_sealed_customer_output(combined, rows)
        recovered = {r.quantity_id: r.to_dict() for r in combined.quantities}
        if (
            len(recovered) != expected_total or len(combined.quantities) != expected_total
            or checked.customer_row_count != expected_total
            or set(checked.verified_quantity_ids) != set(original_bodies)
            or recovered != original_bodies
            or len(rows) != expected_total
            or set(combined.source_sha256s) != {source_sha256}
            or len(combined.revision_ids) != 1
            or not all(r.lineage_ok and not r.abstained for r in combined.quantities)
        ):
            return _review_blocked("combined_finish_receipt_retention_unavailable", expected_total)
    except (ValueError, RuntimeError, TypeError, KeyError, SourceClosedRunConflictError):
        return _review_blocked("combined_finish_customer_seal_conflict", expected_total)

    return RegisteredSourceCustomerReviewResult(
        status="FIRM_SOURCE_CUSTOMER_TO_REVIEW",
        reason_codes=(f"{expected_total}_independently_dimensioned_finish_rows_preserved",),
        sealed_run=combined,
        customer_rows=rows,
        family_counts=tuple(issuer.expected_count for issuer in issuers),
        expected_row_count=expected_total,
    )


__all__ = [
    "RegisteredSourceCustomerReview",
    "RegisteredSourceCustomerReviewResult",
    "issue_registered_source_customer_review",
    "registered_source_customer_review",
    "validate_source_customer_reviews",
    "REGISTERED_SOURCE_FAMILY_SLOTS",
    "RegisteredSourceFamilySlot",
    "SourceFamilyIssuerRef",
    "issuer_receipt",
    "preflight_registered_source_family_issuers",
    "registered_slot",
    "registered_source_family_slots",
    "require_source_issuer_revision_contract",
    "resolve_issuer",
    "validate_source_family_registry",
]
