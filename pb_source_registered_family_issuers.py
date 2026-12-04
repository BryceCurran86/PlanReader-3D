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


__all__ = [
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
