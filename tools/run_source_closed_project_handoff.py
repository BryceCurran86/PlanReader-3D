"""Generate benchmark-neutral source-closed production handoff artifacts.

This command runs source-owned production extraction against one PDF, discovers
eligible floor-plan topology from source evidence, seals every currently
supported production family, and combines those family runs into one project
handoff.

It deliberately has no dependency on frozen benchmark truth, expected
quantities, tolerances, denominator eligibility, identity maps, or scoring.
"""
from __future__ import annotations

import argparse
import contextlib
import cProfile
import io
import pstats
import sys
from time import perf_counter
from dataclasses import replace
import gc
import hashlib
import json
import math
import os
import re
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Iterable, Optional

import fitz

from pb_live_ceiling_area_quantity_publication import (
    publish_live_ceiling_area_quantities,
)
from pb_live_ceiling_area_source_closed_export import seal_live_ceiling_area_run
from pb_live_ceiling_lining_integration import collect_live_ceiling_lining_claims
from pb_live_ceiling_lining_source_closed_export import (
    seal_live_ceiling_lining_run,
)
from pb_source_floor_plan_page_scope import source_floor_plan_topology_scope
from pb_source_run_workers import MISSING, active_workers, source_run_workers, survivors_set_aside
from pb_live_opening_count_source_closed_export import (
    seal_live_opening_count_run,
)
from pb_live_opening_source_closed_export import (
    seal_live_opening_area_claim_run,
)
from pb_live_opening_metric_dimensions_source_closed_export import (
    seal_live_opening_dimension_claim_run,
)
from pb_live_physical_net_wall_integration import (
    collect_live_physical_net_wall_claim,
)
from pb_live_floor_area_quantity_publication import (
    publish_live_floor_area_quantities,
)
from pb_live_floor_area_source_closed_export import seal_live_floor_area_run
from pb_live_external_wall_surface_area_quantity_publication import (
    publish_live_per_wall_surface_area_quantities,
    seal_live_per_wall_surface_area_run,
)
from pb_live_external_physical_net_wall_publication import (
    LiveExternalPhysicalNetWallPublication,
)
from pb_live_floor_area_customer_projection import project_live_floor_area_customer_rows
from pb_live_floor_finish_customer_projection import (
    project_live_floor_finish_customer_rows,
)
from pb_live_ceiling_customer_projection import project_live_ceiling_customer_rows
from pb_live_ceiling_area_customer_projection import (
    project_live_ceiling_area_customer_rows,
)
from pb_live_opening_customer_projection import project_live_opening_customer_rows
from pb_customer_output_verification import verify_sealed_customer_output
from pb_live_floor_finish_area_source_closed_export import (
    FloorFinishBoundingWallAuthorityIncompleteError,
    seal_live_floor_finish_area_run,
)
from pb_migration_contracts import QuantityEvidence
from pb_source_closed_run_export import (
    SealedSourceClosedRun,
    combine_source_closed_runs,
)
from pb_source_registered_family_issuers import (
    RegisteredSourceFamilySlot,
    preflight_registered_source_family_issuers,
    registered_slot,
    require_source_issuer_revision_contract,
    resolve_issuer,
)


def _runtime_log(message: str) -> None:
    """Best-effort counts/timings only; diagnostics never grant source authority."""
    try:
        print(message, file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass


def _runtime_checkpoint(previous: float, stage: str) -> float:
    now = perf_counter()
    mode = os.environ.get("PB_SOURCE_HANDOFF_PROFILE")
    if mode in {"stages", "cpu", "resources"}:
        _runtime_log(f"SOURCE_STAGE {stage} elapsed_seconds={now - previous:.6f}")
    # Share one native process-tree sample with the legacy opt-in resource log.
    try:
        from tools.four_job_windows_launcher import sample_memory_kb
        working, private, free = sample_memory_kb(os.getpid())
        def safe(value):
            return value if type(value) is int and value > 0 else None
        memory = {"stage": stage, "working_set_kb": safe(working),
                  "private_kb": safe(private) if os.name == "nt" else None,
                  "system_available_kb": safe(free)}
    except Exception:
        memory = {"stage": stage, "working_set_kb": None, "private_kb": None,
                  "system_available_kb": None}
    if mode == "resources":
        _runtime_log("SOURCE_STAGE_MEMORY " + json.dumps(memory, sort_keys=True))
    _runtime_log("SOURCE_STAGE_TELEMETRY " + json.dumps({
        "stage": stage, "elapsed_seconds": round(now - previous, 6),
        "working_set_mb": memory["working_set_kb"] / 1024 if memory["working_set_kb"] is not None else None,
        "private_mb": memory["private_kb"] / 1024 if memory["private_kb"] is not None else None,
    }, allow_nan=False, separators=(",", ":")))
    return now


@contextlib.contextmanager
def _profile_source_handoff():
    """Opt-in private process CPU profile, including unsuccessful source runs."""
    if os.environ.get("PB_SOURCE_HANDOFF_PROFILE") != "cpu":
        yield
        return
    profiler = cProfile.Profile()
    profiler.enable()
    try:
        yield
    finally:
        profiler.disable()
        # Never dump PDF text, geometry, arguments or customer data.
        # Function names, line numbers, call counts and timings only.
        stream = io.StringIO()
        pstats.Stats(profiler, stream=stream).strip_dirs().sort_stats(
            "cumulative"
        ).print_stats(40)
        _runtime_log("SOURCE_CPU_PROFILE\n" + stream.getvalue())


def _clean(value: object) -> str:
    return str(value or "").strip()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _source_page_scopes(
    path: Path,
) -> tuple[tuple[int, ...], tuple[int, ...], int]:
    """Return production topology + cross-view support scopes from source evidence.

    This mirrors the customer runtime contract:
    - topology narrows only when source classification positively proves it;
    - cross-view room-area support receives only positively classified evidence
      pages;
    - when scope is unavailable/unproven, topology remains the full universe and
      no extra room-area support pages are invented.
    """
    doc = fitz.open(path)
    try:
        page_count = int(doc.page_count)
    finally:
        doc.close()

    selected = tuple(range(page_count))
    if not selected:
        return (), (), page_count
    if active_workers() is not None:
        active_workers().read_views(index + 1 for index in selected)

    # Outlined-vector title blocks (Q5446-class) have no native words; the
    # existing corroborated OCR title fallback separates floor-plan topology
    # pages from roof/elevation/schedule sheets without inventing geometry.
    # Default-off callers remain unchanged; this handoff path opts in.
    scope = source_floor_plan_topology_scope(
        path, selected, allow_corroborated_ocr_titles=True,
    )
    if scope is None:
        return selected, (), page_count

    topology = scope.topology_page_indices()
    support = tuple(
        getattr(
            scope,
            "room_area_support_page_indices",
            getattr(scope, "evidence_page_indices", ()),
        )
        or ()
    )
    if topology is None:
        return selected, (), page_count
    return tuple(topology), support, page_count


def _source_topology_pages(path: Path) -> tuple[tuple[int, ...], int]:
    """Compatibility helper for diagnostics that need only topology pages."""
    topology, _support, page_count = _source_page_scopes(path)
    return topology, page_count


def _source_family_customers_verified(
    quantities: tuple[QuantityEvidence, ...],
    sealed: SealedSourceClosedRun,
    rows: Sequence[Mapping[str, Any]],
    *,
    source_sha256: str,
    expected_count: int,
) -> bool:
    """Require exact unique signed quantity and finished-floor ownership."""
    verified = verify_sealed_customer_output(sealed, rows)
    issued_ids = {quantity.quantity_id for quantity in quantities}
    sealed_ids = {quantity.quantity_id for quantity in sealed.quantities}
    # An issuer can return a stale quantity body under the same ID as a
    # valid sealed/customer pair. The exact signed fields, not just IDs,
    # must agree before the family participates in the project composer.
    by_id = {quantity.quantity_id: quantity for quantity in sealed.quantities}
    for quantity in quantities:
        signed = by_id.get(quantity.quantity_id)
        if signed is None or any(
            getattr(quantity, field) != getattr(signed, field)
            for field in ("family", "semantic_key", "value", "unit", "status",
                          "authority", "confidence", "abstained")
        ) or any(
            tuple(sorted(getattr(quantity, field))) != getattr(signed, signed_field)
            for field, signed_field in (("input_entity_ids", "object_identity_refs"),
                                        ("evidence_ids", "evidence_ids"),
                                        ("blocking_reasons", "blocking_reasons"),
                                        ("reason_codes", "reason_codes"))
        ):
            return False
    floor_owners = [
        owner
        for quantity in sealed.quantities
        if quantity.family == "floor_finish_area"
        for owner in quantity.object_identity_refs
    ]
    return (
        len(quantities) == len(issued_ids) == expected_count
        and len(sealed.quantities) == len(sealed_ids) == expected_count
        and len(rows) == verified.customer_row_count == expected_count
        and len(verified.verified_quantity_ids) == expected_count
        and issued_ids == sealed_ids == set(verified.verified_quantity_ids)
        and set(sealed.source_sha256s) == {source_sha256}
        and len(floor_owners) == len(set(floor_owners))
    )


def _verified_source_family_handoff(
    pdf_path: Path,
    *,
    workspace_id: int,
    source_sha256: str,
    issuer,
    family: str,
    expected_count: int,
) -> tuple[tuple[QuantityEvidence, ...], SealedSourceClosedRun, tuple[dict[str, Any], ...]] | None:
    """Verify one independently source-issued family from *any* project.

    The caller selects an authenticated source producer; this helper never
    picks an issuer by project name, PDF filename or benchmark receipt.
    """
    if (type(source_sha256) is not str
        or re.fullmatch(r"[0-9a-fA-F]{64}", source_sha256) is None
        or type(workspace_id) is not int or workspace_id <= 0
        or type(expected_count) is not int or expected_count < 1
        or type(family) is not str or not family.strip()
        or not callable(issuer)):
        return None
    issued = issuer(pdf_path, workspace_id=workspace_id)
    if (
        issued.status != "FIRM_SOURCE_CUSTOMER_TO_REVIEW"
        or issued.sealed_run is None
        or len(issued.quantities) != expected_count
        or len(issued.customer_rows) != expected_count
        or len(issued.sealed_run.quantities) != expected_count
    ):
        return None
    quantities = tuple(issued.quantities)
    if any(
        not isinstance(q, QuantityEvidence)
        or q.family != family
        or q.abstained
        or str(q.status).lower() != "firm"
        or q.metadata.get("source_sha256") != source_sha256
        or q.metadata.get("commercial_projection_allowed") is not True
        for q in quantities
    ):
        return None
    try:
        if not _source_family_customers_verified(
            quantities, issued.sealed_run, issued.customer_rows,
            source_sha256=source_sha256, expected_count=expected_count,
        ):
            return None
    except (ValueError, RuntimeError, TypeError, KeyError):
        return None
    return quantities, issued.sealed_run, tuple(issued.customer_rows)



def _preflight_registered_original_figure_issuers(
    source_sha256: str,
) -> tuple[RegisteredSourceFamilySlot, ...]:
    """Source-keyed signed-family issuers registered for this exact original, revision-checked before decode.

    The registry is keyed by the immutable full source SHA-256 only (never a
    project name, filename or benchmark receipt). An unregistered source gets
    ``()`` and keeps its existing native path. A registered issuer whose
    declared document/SHA/revision differs from the canonical immutable source
    revision raises before any page is read.
    """
    return preflight_registered_source_family_issuers(source_sha256)


def _registered_source_family_handoff(
    pdf_path: Path,
    registration: RegisteredSourceFamilySlot,
    *,
    workspace_id: int,
    source_sha256: str,
    project_id: str,
) -> tuple[tuple[QuantityEvidence, ...], SealedSourceClosedRun, tuple[dict[str, Any], ...]] | None:
    """Issue and verify every signed family issuer registered for this source slot.

    Each issuer must independently return its declared FIRM, signed and
    customer-verified rows (``_verified_source_family_handoff``). One issuer is
    used as issued; several are concatenated in registration order and combined
    by the strict ``combine_source_closed_runs`` under the caller's project ID,
    then re-verified as one exact signed/customer bijection. Any failure is None.
    """
    if (not isinstance(registration, RegisteredSourceFamilySlot)
            or registration.source_sha256 != source_sha256):
        return None
    issued = []
    for issuer in registration.issuers:
        try:
            function = resolve_issuer(issuer)
        except (ImportError, TypeError):
            return None
        verified = _verified_source_family_handoff(
            pdf_path,
            workspace_id=workspace_id,
            source_sha256=source_sha256,
            issuer=function,
            family=issuer.quantity_family,
            expected_count=issuer.expected_count,
        )
        if verified is None or verified[1].project_id != project_id:
            return None
        issued.append(verified)
    if len(issued) == 1:
        return issued[0]
    quantities = tuple(q for part_quantities, _sealed, _rows in issued for q in part_quantities)
    rows = tuple(row for _quantities, _sealed, part_rows in issued for row in part_rows)
    try:
        sealed = combine_source_closed_runs(
            tuple(part_sealed for _quantities, part_sealed, _rows in issued),
            project_id=project_id,
        )
        if not _source_family_customers_verified(
            quantities, sealed, rows,
            source_sha256=source_sha256, expected_count=registration.expected_count,
        ):
            return None
    except (ValueError, RuntimeError, TypeError, KeyError):
        return None
    return quantities, sealed, rows


def _non_abstained(
    quantities: Iterable[QuantityEvidence],
) -> tuple[QuantityEvidence, ...]:
    """Only source-closed eligible quantities may enter a sealed handoff.

    Non-ABSTAIN with a numeric value is not itself a publication grant.
    Shadow and conflicted provisional records remain unavailable, not zero.
    """
    retained = []
    for quantity in quantities:
        if not isinstance(quantity, QuantityEvidence) or quantity.abstained or quantity.value is None:
            continue
        if type(quantity.value) not in (int, float):
            continue
        try:
            if not math.isfinite(quantity.value) or quantity.value < 0:
                # Reject impossible physical area/count while retaining real zero.
                continue
        except OverflowError:
            continue
        status = getattr(quantity.status, "value", quantity.status)
        status = str(status).strip().lower().replace("-", "_").replace(" ", "_")
        metadata = quantity.metadata if isinstance(quantity.metadata, Mapping) else {}
        if status not in {"firm", "corroborated"}:
            continue
        if quantity.blocking_reasons or any(
            any(token in str(code).lower() for token in ("conflict", "stale", "superseded"))
            for code in quantity.reason_codes
        ):
            continue
        if "shadow_only" in metadata and metadata["shadow_only"] is not False:
            continue
        # Final source-owned QuantityEvidence may be eligible for an authenticated
        # signed-family handoff without being eligible for *direct* customer
        # projection. Keep the latter denied until a distinct projection gate.
        if "commercial_projection_allowed" in metadata:
            permission = metadata["commercial_projection_allowed"]
            handoff_only = metadata.get("quantity_handoff_only") is True
            if permission is not True and not (handoff_only and permission is False):
                continue
        if metadata.get("is_stale") is not None and metadata.get("is_stale") is not False:
            continue
        if metadata.get("is_superseded") is not None and metadata.get("is_superseded") is not False:
            continue
        retained.append(quantity)
    return tuple(retained)


def _source_complexity_blocked(reason_codes: object) -> bool:
    """Distinguish a safety-stopped source universe from an empty measured one.

    These source-owned reason codes signal that the producer could not examine
    the complete requested wall/room evidence scope. This is NOT a physical
    nonexistence assertion and must never be reported as a completed empty
    material/quantity universe.
    """
    if type(reason_codes) not in (tuple, list):
        return False
    return any(
        type(reason) is str
        and reason == "physical_wall_candidate_scope_complexity_exceeded"
        for reason in reason_codes
    )


def _write_text_atomic(path: Path, encoded: str) -> None:
    """Atomically publish one complete artifact without following final symlinks."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as writer:
            temporary_path = Path(writer.name)
            writer.write(encoded)
            writer.flush()
            os.fsync(writer.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def _write_json(path: Path, payload: Any) -> None:
    """Persist an unsealed source-attempt summary without a torn replacement."""
    _write_text_atomic(path, json.dumps(payload, indent=2, sort_keys=True) + "\n")


_EXPECTED_FAMILIES_BY_GROUP: dict[str, tuple[str, ...]] = {
    "floor_area": ("floor_area",),
    "core": ("wall_net_area", "opening_count", "opening_area", "opening_linear"),
    "surfaces": ("floor_area", "floor_finish_area", "ceiling_lining"),
    "all": (
        "wall_net_area",
        "opening_count",
        "opening_area",
        "opening_linear",
        "floor_area",
        "floor_finish_area",
        "ceiling_lining",
    ),
}


def _published_quantity_families(
    family_runs: Sequence[tuple[str, SealedSourceClosedRun]],
) -> set[str]:
    """Families that really have sealed rows, by run name and by the family each quantity carries.

    Run names and quantity families differ (the ``ceiling_area`` run seals ``ceiling_lining`` rows, the
    ``opening_metric_axes`` run seals widths and heights), so comparing run names alone reported sealed rows as
    unemitted. Emitted never means complete: it says a family has at least one sealed row.
    """
    published = {name for name, _run in family_runs}
    for _name, run in family_runs:
        published.update(
            str(getattr(quantity, "family", "")) for quantity in (getattr(run, "quantities", ()) or ())
        )
    if {"opening_width", "opening_height"} <= published:
        published.add("opening_linear")
    published.discard("")
    return published


def _reject_symlink_ancestors(target: Path, *, trusted_root: Path) -> Path:
    """Resolve ``target`` and require it to stay strictly inside ``trusted_root`` with zero symlinks."""
    if trusted_root.is_symlink() or not trusted_root.is_dir():
        raise ValueError("trusted output_dir must be an existing non-symlink directory")
    resolved_root = trusted_root.resolve(strict=True)
    # Walk from target up to trusted_root checking every intermediate component.
    cur = target
    while True:
        if cur.is_symlink():
            raise ValueError(f"unsafe symlink in artifact path: {cur}")
        if cur == trusted_root:
            break
        parent = cur.parent
        if parent == cur:
            break
        cur = parent
    if not target.is_file():
        raise ValueError(f"required artifact file missing: {target}")
    resolved_target = target.resolve(strict=True)
    try:
        resolved_target.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError("artifact path escapes trusted output_dir") from exc
    return resolved_target


def verify_family_only_floor_area_manifest(
    summary: Mapping[str, Any],
    *,
    output_dir: Path,
    expected_source_sha256: str,
    expected_project_id: str,
    expected_workspace_id: int,
    expected_revision_id: Optional[str] = None,
) -> tuple[dict[str, Any], ...]:
    """Fail-closed consumer verifier for independent family-only ``floor_area`` handoff.

    Requires a caller-owned trusted ``output_dir`` and mandatory authenticated
    ``expected_source_sha256`` / ``expected_project_id`` / ``expected_workspace_id``
    context. Resolves and constrains both artifact paths strictly to the
    canonical filenames under ``output_dir``, rejects ancestor/leaf symlinks,
    cross-workspace traversal, cross-context substitution, duplicate IDs, and
    any non-``floor_area`` sealed quantity.
    """
    if not isinstance(summary, Mapping):
        raise TypeError("summary must be a mapping")
    if not isinstance(output_dir, Path):
        output_dir = Path(output_dir)
    if output_dir.is_symlink() or not output_dir.is_dir():
        raise ValueError("trusted output_dir must be an existing non-symlink directory")
    clean_expected_sha = str(expected_source_sha256 or "").strip().lower()
    if len(clean_expected_sha) != 64 or any(c not in "0123456789abcdef" for c in clean_expected_sha):
        raise ValueError("expected_source_sha256 must be a valid 64-hex SHA-256")
    clean_project_id = str(expected_project_id or "").strip()
    if not clean_project_id:
        raise ValueError("expected_project_id must be a non-empty string")
    if isinstance(expected_workspace_id, bool) or not isinstance(expected_workspace_id, int) or expected_workspace_id <= 0:
        raise ValueError("expected_workspace_id must be a positive integer")
    clean_revision_id = (
        str(expected_revision_id).strip() if expected_revision_id is not None else None
    )
    if expected_revision_id is not None and not clean_revision_id:
        raise ValueError("expected_revision_id cannot be blank when provided")

    if summary.get("status") != "source_attempt_recorded_unsealed":
        raise ValueError("family-only verifier requires unsealed whole-project status")
    if summary.get("customer_rows_verified") is not False:
        raise ValueError("whole-project customer_rows_verified must be False")
    if summary.get("combined_run_file") is not None:
        raise ValueError("whole-project combined_run_file must be None")
    if summary.get("benchmark_score_granted") is not False:
        raise ValueError("benchmark_score_granted must be False")
    if str(summary.get("project_id") or "").strip() != clean_project_id:
        raise ValueError("summary project_id mismatch against expected_project_id")
    if summary.get("workspace_id") != expected_workspace_id or isinstance(summary.get("workspace_id"), bool):
        raise ValueError("summary workspace_id mismatch against expected_workspace_id")
    summary_sha = str(summary.get("source_sha256") or "").strip().lower()
    if summary_sha and summary_sha != clean_expected_sha:
        raise ValueError("summary source_sha256 mismatch against expected_source_sha256")

    family_outputs = summary.get("family_only_verified_outputs")
    if not isinstance(family_outputs, Mapping):
        raise ValueError("missing family_only_verified_outputs manifest block")
    entry = family_outputs.get("floor_area")
    if not isinstance(entry, Mapping):
        raise ValueError("missing family_only_verified_outputs['floor_area'] entry")

    if entry.get("family") != "floor_area":
        raise ValueError("manifest entry family must be 'floor_area'")
    if entry.get("scope") != "family_only_incomplete_project":
        raise ValueError("manifest entry scope must be 'family_only_incomplete_project'")
    if entry.get("verified") is not True:
        raise ValueError("manifest entry verified must be True")
    if entry.get("whole_project_verified") is not False:
        raise ValueError("manifest entry whole_project_verified must be False")
    if entry.get("benchmark_score_granted") is not False:
        raise ValueError("manifest entry benchmark_score_granted must be False")

    source_sha = str(entry.get("source_sha256") or "").strip().lower()
    if source_sha != clean_expected_sha:
        raise ValueError("manifest entry source_sha256 does not match expected_source_sha256")

    rows_path_raw = entry.get("customer_rows_file")
    run_path_raw = entry.get("family_run_file")
    if not isinstance(rows_path_raw, str) or not rows_path_raw.strip():
        raise ValueError("manifest entry missing customer_rows_file")
    if not isinstance(run_path_raw, str) or not run_path_raw.strip():
        raise ValueError("manifest entry missing family_run_file")

    # Constrain both artifacts strictly to canonical paths under trusted output_dir
    # and reject any ancestor or leaf symlinks or cross-directory traversal.
    canonical_rows_path = _reject_symlink_ancestors(
        output_dir / "verified_floor_area_family_customer_rows.json",
        trusted_root=output_dir,
    )
    canonical_run_path = _reject_symlink_ancestors(
        output_dir / "family_runs" / "floor_area.sealed.json",
        trusted_root=output_dir,
    )
    manifest_rows_path = _reject_symlink_ancestors(Path(rows_path_raw), trusted_root=output_dir)
    manifest_run_path = _reject_symlink_ancestors(Path(run_path_raw), trusted_root=output_dir)
    if manifest_rows_path != canonical_rows_path:
        raise ValueError("manifest customer_rows_file does not match canonical artifact path")
    if manifest_run_path != canonical_run_path:
        raise ValueError("manifest family_run_file does not match canonical artifact path")

    raw_rows_bytes = canonical_rows_path.read_bytes()
    actual_sha = hashlib.sha256(raw_rows_bytes).hexdigest()
    expected_rows_sha = str(entry.get("customer_rows_sha256") or "").strip().lower()
    if actual_sha != expected_rows_sha:
        raise ValueError("customer_rows_file SHA-256 mismatch against manifest")

    rows_loaded = json.loads(raw_rows_bytes.decode("utf-8"))
    if not isinstance(rows_loaded, list) or not rows_loaded:
        raise ValueError("customer_rows_file must contain a non-empty JSON list")
    rows = tuple(rows_loaded)
    seen_row_qids: set[str] = set()
    for row in rows:
        if not isinstance(row, Mapping) or str(row.get("quantity_family", "")).strip() != "floor_area":
            raise ValueError("customer_rows_file contains non-floor_area row")
        row_qid = str(row.get("quantity_id", "")).strip()
        if not row_qid or row_qid in seen_row_qids:
            raise ValueError("customer_rows_file contains missing or duplicate quantity_id")
        seen_row_qids.add(row_qid)
        if "project_id" in row and str(row.get("project_id") or "").strip() != clean_project_id:
            raise ValueError("customer row project_id mismatch against expected_project_id")
        if "workspace_id" in row and (
            row.get("workspace_id") != expected_workspace_id
            or isinstance(row.get("workspace_id"), bool)
        ):
            raise ValueError("customer row workspace_id mismatch against expected_workspace_id")
        if clean_revision_id is not None and "revision_id" in row:
            if str(row.get("revision_id") or "").strip() != clean_revision_id:
                raise ValueError("customer row revision_id mismatch against expected_revision_id")

    from pb_source_closed_run_export import sealed_source_closed_run_from_dict

    floor_run = sealed_source_closed_run_from_dict(
        json.loads(canonical_run_path.read_text(encoding="utf-8"))
    )
    if floor_run.run_id != entry.get("family_run_id"):
        raise ValueError("family_run_id mismatch against sealed family run")
    if set(floor_run.source_sha256s) != {source_sha}:
        raise ValueError("sealed family run source_sha256 envelope mismatch")
    run_quantities = tuple(getattr(floor_run, "quantities", ()) or ())
    if not run_quantities:
        raise ValueError("sealed family run contains no quantities")
    seen_run_qids: set[str] = set()
    for q in run_quantities:
        if str(getattr(q, "family", "")).strip() != "floor_area":
            raise ValueError("sealed family run contains non-floor_area quantity")
        qid = str(getattr(q, "quantity_id", "")).strip()
        if not qid or qid in seen_run_qids:
            raise ValueError("sealed family run contains missing or duplicate quantity_id")
        seen_run_qids.add(qid)
    if clean_revision_id is not None:
        run_rev = str(getattr(floor_run, "revision_id", "") or "").strip()
        if run_rev and run_rev != clean_revision_id:
            raise ValueError("sealed family run revision_id mismatch against expected_revision_id")

    raw_qids = list(entry.get("verified_quantity_ids") or ())
    if len(raw_qids) != len(set(raw_qids)):
        raise ValueError("manifest verified_quantity_ids contains duplicate IDs")
    expected_qids = tuple(sorted(str(q) for q in raw_qids))
    if tuple(sorted(seen_run_qids)) != expected_qids:
        raise ValueError("sealed family run quantity IDs do not match manifest verified_quantity_ids")

    verified = verify_sealed_customer_output(floor_run, rows)
    if (
        len(rows) != int(entry.get("customer_row_count", -1))
        or verified.customer_row_count != len(expected_qids)
        or tuple(sorted(verified.verified_quantity_ids)) != expected_qids
    ):
        raise ValueError("family-only floor_area customer row bijection mismatch")
    return rows


def _verify_independent_floor_area_family_customer_projection(
    *,
    claim: Any,
    family_runs: Sequence[tuple[str, SealedSourceClosedRun]],
    workspace_id: int,
    project_id: str,
    source_sha256: str,
) -> tuple[tuple[dict[str, Any], ...], SealedSourceClosedRun, tuple[str, ...]]:
    """Verify exact family-only floor_area customer projection against its sealed family run.

    Used strictly when another family abstains and withholds the whole-project
    combined seal. Enforces:
    - exactly one sealed ``floor_area`` family run;
    - exact ``source_sha256`` envelope match;
    - every sealed quantity belongs to ``floor_area`` with unique IDs;
    - exact 1:1 bijection via ``verify_sealed_customer_output`` with zero
      duplicate, extra, missing, or cross-family customer rows.
    """
    floor_runs = tuple(run for family, run in family_runs if family == "floor_area")
    if len(floor_runs) != 1:
        raise RuntimeError("independent floor_area family seal is ambiguous or missing")
    floor_run = floor_runs[0]
    if set(floor_run.source_sha256s) != {source_sha256}:
        raise RuntimeError("independent floor_area family seal source SHA envelope mismatch")
    if not floor_run.quantities:
        raise RuntimeError("independent floor_area family seal has no quantities")
    if any(str(getattr(q, "family", "")).strip() != "floor_area" for q in floor_run.quantities):
        raise RuntimeError("independent floor_area family seal contains non-floor_area quantity")
    quantity_ids = tuple(q.quantity_id for q in floor_run.quantities)
    if len(set(quantity_ids)) != len(quantity_ids):
        raise RuntimeError("independent floor_area family seal has duplicate quantity IDs")
    rows = tuple(
        project_live_floor_area_customer_rows(
            claim, workspace_id=workspace_id, project_id=project_id,
        )
    )
    if not rows:
        raise RuntimeError("independent floor_area customer projection returned no rows")
    if any(
        not isinstance(r, Mapping) or str(r.get("quantity_family", "")).strip() != "floor_area"
        for r in rows
    ):
        raise RuntimeError("independent floor_area customer projection contains wrong family row")
    verified = verify_sealed_customer_output(floor_run, rows)
    expected_ids = set(quantity_ids)
    if (
        len(rows) != len(expected_ids)
        or verified.customer_row_count != len(expected_ids)
        or set(verified.verified_quantity_ids) != expected_ids
    ):
        raise RuntimeError("independent floor_area family customer projection bijection failed")
    return rows, floor_run, tuple(sorted(expected_ids))


def _write_run(
    directory: Path,
    family: str,
    run: SealedSourceClosedRun,
) -> Path:
    path = directory / "family_runs" / f"{family}.sealed.json"
    _write_text_atomic(path, run.to_json())
    return path


def _reject_existing_sealed_handoff(output_dir: Path, project_id: str) -> None:
    """Do not allow a failed rerun to expose a previous sealed customer output.

    This command writes fixed family filenames inside one output directory.
    Retrying a failed/unsealed attempt is valid, but reusing a directory with
    any existing final seal can silently mix revisions or source SHA values.
    Preserve existing evidence rather than deleting or overwriting it.
    """
    family_run_dir = output_dir / "family_runs"
    # A directory symlink could redirect a future signed family into an
    # unrelated workspace even when no previous *.sealed.json is present.
    if family_run_dir.is_symlink():
        raise FileExistsError(
            f"unsafe family run directory symlink: {family_run_dir}; use a clean output directory"
        )
    # The optional owner door review lane writes only into its own directory.
    # An old review run must not mix with a new source attempt either.
    review_dir = output_dir / "owner_door_review"
    if review_dir.is_symlink():
        raise FileExistsError(
            f"unsafe owner door review directory symlink: {review_dir}; use a clean output directory"
        )
    # A combined seal for another project is just as unsafe as a seal for the
    # requested project. Only the two diagnostic-only JSONs may be rewritten
    # after an unsealed attempt; all other JSON artifacts demand a new folder.
    diagnostic_only = {"source_attempt_preflight.json", "production_summary.json"}
    possible_seals = (
        *(path for path in output_dir.glob("*.json")
          if path.name not in diagnostic_only),
        *(output_dir / "family_runs").glob("*.sealed.json"),
        *(review_dir.iterdir() if review_dir.is_dir() else ()),
    )
    for path in possible_seals:
        if path.exists() or path.is_symlink():
            raise FileExistsError(
                f"existing sealed handoff artifact: {path}; use a new output directory"
            )


def _validate_source_handoff_inputs(
    pdf_path: Path, project_id: str, workspace_id: int, family_group: str,
) -> str:
    """Reject invalid source/identity before touching any output directory."""
    if not pdf_path.is_file():
        raise FileNotFoundError(pdf_path)
    if type(project_id) is not str or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", project_id):
        raise ValueError("project_id must be a single filename-safe source identity")
    # A fractional/Boolean ID cannot be converted into a different producer's
    # workspace before source authentication. CLI already supplies an integer.
    if type(workspace_id) is not int or workspace_id <= 0:
        raise ValueError("workspace_id must be a positive integer")

    clean_family_group = str(family_group or "").strip().lower()
    if clean_family_group not in {"all", "core", "surfaces", "floor_area"}:
        raise ValueError(
            "family_group must be one of: all, core, surfaces, floor_area"
        )

    return clean_family_group


def _record_registered_source_family_failure(summary: dict, family: str) -> None:
    """Record a failed required source-issuer handoff, not a zero quantity."""
    failures = summary.setdefault("registered_source_family_failures", [])
    if family not in failures:
        failures.append(family)
    summary["full_project_customer_first_gate"] = "REGISTERED_SOURCE_FAMILY_UNVERIFIED"


def _publish_source_measurement_artifacts(
    *, summary, output_dir, family_runs, combined, project_id, clean_family_group,
    floor_finish_family_abstained, verified_floor_area_family_only, workspace_id,
    source_sha256, verified_ceiling_customer_rows, verified_floor_finish_customer_rows,
    verified_wall_finish_customer_rows, verified_partial_customer_rows,
):
    """Publish verified artifacts; the callers own source and family gates."""
    for family, run in family_runs:
        run_path = _write_run(output_dir, family, run)
        summary["family_run_ids"][family] = run.run_id
        summary["family_run_files"][family] = str(run_path)

    if combined is not None:
        combined_filename = (
            f"{project_id}.json"
            if clean_family_group == "all"
            else f"{project_id}.{clean_family_group}.json"
        )
        combined_path = output_dir / combined_filename
        _write_text_atomic(combined_path, combined.to_json())
        summary["combined_run_file"] = str(combined_path)
        summary["combined_run_id"] = combined.run_id
        summary["combined_quantity_count"] = len(combined.quantities)
        summary["status"] = "sealed"
    elif floor_finish_family_abstained or summary.get("registered_source_family_failures"):
        summary["combined_quantity_count"] = 0
        summary["combined_run_file"] = None
        summary["combined_run_id"] = None
        summary["customer_rows_verified"] = False
        summary["customer_rows_file"] = None
        summary["verified_customer_row_count"] = 0
        summary["benchmark_score_granted"] = False
        summary["status"] = "source_attempt_recorded_unsealed"
        if verified_floor_area_family_only is not None:
            floor_rows, floor_run, floor_qids = verified_floor_area_family_only
            floor_family_customer_path = (
                output_dir / "verified_floor_area_family_customer_rows.json"
            )
            encoded_rows = json.dumps(list(floor_rows), indent=2, sort_keys=True) + "\n"
            _write_text_atomic(floor_family_customer_path, encoded_rows)
            summary.setdefault("family_only_verified_outputs", {})["floor_area"] = {
                "family": "floor_area",
                "scope": "family_only_incomplete_project",
                "project_id": project_id,
                "workspace_id": workspace_id,
                "verified": True,
                "whole_project_verified": False,
                "benchmark_score_granted": False,
                "source_sha256": source_sha256,
                "family_run_id": floor_run.run_id,
                "family_run_file": str(output_dir / "family_runs" / "floor_area.sealed.json"),
                "customer_rows_file": str(floor_family_customer_path),
                "customer_row_count": len(floor_rows),
                "verified_quantity_ids": list(floor_qids),
                "customer_rows_sha256": hashlib.sha256(encoded_rows.encode("utf-8")).hexdigest(),
            }
    else:
        summary["combined_quantity_count"] = 0
        # ABSTAIN with a bounded-source complexity failure is not an empty
        # successfully examined source universe. Keep an explicit, unsealed
        # failure status and preserve the original reason for future recovery.
        summary["status"] = (
            "source_complexity_blocked"
            if _source_complexity_blocked(summary["claim_reason_codes"])
            else "no_sealable_quantities"
        )

    if verified_ceiling_customer_rows is not None:
        ceiling_customer_path = (
            output_dir / "verified_ceiling_customer_rows.json"
        )
        _write_json(ceiling_customer_path, list(verified_ceiling_customer_rows))
        summary["ceiling_customer_rows_verified"] = True
        summary["ceiling_customer_row_count"] = len(
            verified_ceiling_customer_rows
        )
        summary["ceiling_customer_rows_file"] = str(ceiling_customer_path)

    if verified_floor_finish_customer_rows is not None:
        finish_customer_path = (
            output_dir / "verified_floor_finish_customer_rows.json"
        )
        _write_json(
            finish_customer_path, list(verified_floor_finish_customer_rows),
        )
        summary["floor_finish_customer_rows_verified"] = True
        summary["floor_finish_customer_row_count"] = len(
            verified_floor_finish_customer_rows
        )
        summary["floor_finish_customer_rows_file"] = str(finish_customer_path)

    if verified_wall_finish_customer_rows is not None:
        wall_customer_path = (
            output_dir / "verified_wall_finish_customer_rows.json"
        )
        _write_json(
            wall_customer_path, list(verified_wall_finish_customer_rows),
        )
        summary["wall_finish_customer_rows_verified"] = True
        summary["wall_finish_customer_row_count"] = len(
            verified_wall_finish_customer_rows
        )
        summary["wall_finish_customer_rows_file"] = str(wall_customer_path)

    if verified_partial_customer_rows is not None:
        customer_path = output_dir / "verified_customer_rows.json"
        _write_json(customer_path, list(verified_partial_customer_rows))
        summary["verified_customer_row_count"] = len(verified_partial_customer_rows)
        summary["customer_rows_verified"] = True
        summary["customer_rows_file"] = str(customer_path)

    emitted_families = sorted({family for family, _run in family_runs})
    expected_families = _EXPECTED_FAMILIES_BY_GROUP.get(clean_family_group, ())
    unemitted_families = sorted(
        set(expected_families) - _published_quantity_families(family_runs)
    )
    all_expected_emitted = (
        len(unemitted_families) == 0 and not floor_finish_family_abstained
        and not summary.get("registered_source_family_failures")
    )
    summary["emitted_families"] = emitted_families
    summary["unemitted_families"] = unemitted_families
    summary["all_expected_families_emitted"] = all_expected_emitted
    summary["completeness_status"] = (
        "complete_requested_families"
        if all_expected_emitted
        else "incomplete_unemitted_or_abstained_families"
    )


def _run_opening_reconciliation(
    summary: dict[str, Any], claim, pdf_path: Path, output_dir: Path, mode: str,
    *, source_native_finish_text_shadow: bool,
):
    """Compare every opening's drawn gap with its printed size (see pb_opening_label_aperture_reconciliation).

    ``report`` writes opening_reconciliation.json and changes nothing. ``apply`` also withdraws the areas that repeat
    an opening already measured; ``apply-with-dimensions`` adds the proven widths and heights as well. A failed comparison leaves the claim as it was."""
    from pb_opening_label_aperture_reconciliation import (
        apply_opening_reconciliation, collect_opening_gaps, reconcile_opening_gaps,
    )

    before = len(claim.opening_quantity_evidence)
    try:
        gaps, printed = collect_opening_gaps(
            claim, pdf_path.read_bytes(), source_native_finish_text_shadow=source_native_finish_text_shadow)
        reconciliation = reconcile_opening_gaps(gaps, printed)
        applied = claim if mode == "report" else apply_opening_reconciliation(
            claim, reconciliation, publish_dimensions=mode == "apply-with-dimensions")
    except (TypeError, ValueError, RuntimeError) as exc:
        summary["opening_reconciliation"] = {
            "mode": mode, "applied": False, "error_type": type(exc).__name__, "openings_changed": False}
        return claim
    report = reconciliation.to_dict()
    _write_json(output_dir / "opening_reconciliation.json", report)
    summary["opening_reconciliation"] = {
        "mode": mode, "applied": applied is not claim,
        # e.g. records read from a scanned page: no drawn jambs to compare, so nothing was said about them
        "openings_not_compared": len(claim.canonical_openings) - len(reconciliation.dispositions),
        "opening_area_rows_before": before, "opening_area_rows_after": len(applied.opening_quantity_evidence),
        **{key: report[key] for key in ("disposition_counts", "published_areas", "printed_labels")},
    }
    return applied


def _adopt_layered_plan_publication(
    summary: dict[str, Any], *, pdf_path: Path, output_dir: Path, project_id: str, workspace_id: int,
    source_sha256: str, family_runs, combined, customer_rows, building_ceiling_totals: bool = False,
):
    """The normal customer list of a drawing whose named wall layers measure (owner decision, 11 December 2026).

    Returns ``(family_runs, combined, rows, family rows)`` or None to keep the result the run already has. The result
    it replaces is kept, whole and sealed, below superseded_by_layered_plan/. Nothing here selects a project: a drawing
    that does not measure, or whose printed areas do not confirm the measurement, never gets here."""
    from pb_layered_plan_publication import publish_whole_project

    report: dict[str, Any] = {"adopted": False, **({"building_ceiling_totals": True} if building_ceiling_totals else {})}
    summary["layered_plan_publication"] = report
    try:
        payload = pdf_path.read_bytes()
        if hashlib.sha256(payload).hexdigest() != source_sha256:
            raise RuntimeError("source PDF SHA changed during production handoff")
        result = publish_whole_project(payload, project_id=project_id, workspace_id=workspace_id,
                                       **({"building_ceiling_totals": True} if building_ceiling_totals else {}))
        if result.status != "published":
            report["reason"] = result.reason
            return None
        runs = list(result.family_runs)
        lost = sorted({name for name, _run in family_runs} - {name for name, _run in runs})
        if lost:
            report["reason"] = "families_only_in_the_existing_result:" + ",".join(lost)
            return None
        merged = combine_source_closed_runs(tuple(run for _name, run in runs), project_id=project_id)
        rows = tuple(result.customer_rows)
        verified = verify_sealed_customer_output(merged, rows)
        if (set(merged.source_sha256s) != {source_sha256} or verified.customer_row_count != len(merged.quantities)
                or set(verified.verified_quantity_ids) != {q.quantity_id for q in merged.quantities}):
            raise RuntimeError("layered plan customer rows do not match their seal")
    except Exception as exc:  # the run keeps the result it already has
        report["reason"] = f"layered_plan_publication_failed:{type(exc).__name__}"
        return None
    if combined is not None:
        previous = output_dir / "superseded_by_layered_plan"
        _write_text_atomic(previous / f"{project_id}.json", combined.to_json())
        _write_json(previous / "customer_rows.json", list(customer_rows or ()))
        report["superseded_run_id"] = combined.run_id
        report["superseded_customer_row_count"] = len(customer_rows or ())
        report["superseded_folder"] = str(previous)
    _write_json(output_dir / "layered_plan_not_published.json", list(result.not_published))
    report.update(adopted=True, reason=result.reason, plan_page=result.measurement.page_no, totals=result.totals(),
                  not_published=len(result.not_published))
    summary["family_counts"] = {name: len(run.quantities) for name, run in runs}
    summary["full_project_customer_first_gate"] = "PROJECT_VERIFIED"
    summary["full_project_customer_error_type"] = None
    by_family = {}
    for name in ("floor_finish_area", "wall_finish_area", "ceiling_area"):
        own = {q.quantity_id for run_name, run in runs if run_name == name for q in run.quantities}
        by_family[name] = tuple(row for row in rows if row["quantity_id"] in own) or None
        summary[f"{name.removesuffix('_area')}_customer_first_gate"] = (
            "FAMILY_VERIFIED" if by_family[name] else "NO_SEALED_" + name.removesuffix("_area").upper())
    return runs, merged, rows, by_family


def _add_chain_room_ceilings(
    summary: dict[str, Any], *, pdf_path: Path, output_dir: Path, project_id: str, workspace_id: int,
    source_sha256: str, family_runs, customer_rows,
):
    """Opt-in (``--layered-building-ceiling-totals``): ceiling and floor finish rows of rooms sized by the plan's own
    dimension chains, for a drawing the layered plan does not measure and whose run has no ceiling row. Added to the run's
    own rows; every existing family run and row is kept as it is (a family the run already has is combined with the new
    rows). Returns ``(family_runs, combined, rows, ceiling rows, floor finish rows)`` or None."""
    from pb_chain_room_ceiling_publication import publish_chain_room_ceilings

    report: dict[str, Any] = {"added": False}
    summary["chain_room_ceilings"] = report
    if any(name == "ceiling_area" and run.quantities for name, run in family_runs):
        report["reason"] = "the_run_already_has_ceiling_rows"
        return None
    try:
        payload = pdf_path.read_bytes()
        if hashlib.sha256(payload).hexdigest() != source_sha256:
            raise RuntimeError("source PDF SHA changed during production handoff")
        result = publish_chain_room_ceilings(payload, project_id=project_id, workspace_id=workspace_id)
        _write_json(output_dir / "chain_room_ceilings_not_published.json", list(result.not_published))
        if result.status != "published":
            report["reason"] = result.reason
            return None
        by_name = dict(family_runs or ())
        for name, run in result.family_runs:
            by_name[name] = (combine_source_closed_runs((by_name[name], run), project_id=project_id)
                             if by_name.get(name) is not None and by_name[name].quantities else run)
        runs = list(by_name.items())
        merged = combine_source_closed_runs(tuple(run for _name, run in runs), project_id=project_id)
        rows = (*tuple(customer_rows or ()), *result.customer_rows)
        verified = verify_sealed_customer_output(merged, rows)
        if (set(merged.source_sha256s) != {source_sha256} or verified.customer_row_count != len(merged.quantities)
                or set(verified.verified_quantity_ids) != {q.quantity_id for q in merged.quantities}):
            raise RuntimeError("chain room ceiling rows do not match their seal")
    except Exception as exc:  # the run keeps the result it already has
        report["reason"] = f"chain_room_ceilings_failed:{type(exc).__name__}"
        return None
    report.update(added=True, reason=result.reason, rows=len(result.customer_rows),
                  not_published=len(result.not_published))
    summary["family_counts"] = {**summary.get("family_counts", {}), **{name: len(run.quantities) for name, run in runs}}
    own = {name: {q.quantity_id for q in run.quantities} for name, run in runs}
    ceilings = tuple(r for r in rows if r["quantity_id"] in own.get("ceiling_area", ()))
    floors = tuple(r for r in rows if r["quantity_id"] in own.get("floor_finish_area", ()))
    summary["ceiling_customer_first_gate"] = "FAMILY_VERIFIED"
    if floors:
        summary["floor_finish_customer_first_gate"] = "FAMILY_VERIFIED"
    return runs, merged, rows, ceilings, floors or None


def _issued_opening_boxes(claim, family_runs) -> dict[int, list[tuple[float, float, float, float]]]:
    """{page number: [box pt]} of the canonical openings the run issues an opening area for."""
    import re as _re

    issued = {str(eid) for name, run in family_runs if name == "opening_area" for q in run.quantities
              for field in ("input_entity_ids", "object_identity_refs", "trace_canonical_entity_ids", "evidence_ids")
              for eid in tuple(getattr(q, field, ()) or ())}
    boxes: dict[int, list[tuple[float, float, float, float]]] = {}
    for opening in tuple(getattr(claim, "canonical_openings", ()) or ()):
        ids = {getattr(opening, "canonical_opening_id", None), getattr(opening, "physical_opening_id", None)}
        page = _re.search(r"\d+", str(getattr(opening, "page_id", "") or ""))
        if not (ids & issued) or page is None:
            continue
        for geometry in tuple(getattr(opening, "source_geometries", ()) or ()):
            values = [float(v) for v in geometry]
            if len(values) >= 4 and len(values) % 2 == 0:
                xs, ys = values[0::2], values[1::2]
                boxes.setdefault(int(page.group()), []).append((min(xs), min(ys), max(xs), max(ys)))
    return boxes



def _issued_layered_opening_boxes(family_runs, customer_rows, source_sha256):
    import math

    run = dict(family_runs or ()).get("opening_area")
    if run is None:
        return {}
    issued = {q.quantity_id: q for q in run.quantities
              if not q.abstained and q.quantity_id.startswith("layered_plan_opening_area_")}
    if not issued:
        return {}
    rows = tuple(row for row in customer_rows or () if row.get("quantity_id") in issued)
    # These producer-owned boxes are not accepted from an unverified row.
    # Verify the entire opening family first, including any other producers.
    family_ids = {q.quantity_id for q in run.quantities if not q.abstained}
    family_rows = tuple(row for row in customer_rows or () if row.get("quantity_id") in family_ids)
    verified = verify_sealed_customer_output(run, family_rows)
    if (len(family_rows) != len(family_ids) or verified.customer_row_count != len(family_ids)
            or set(verified.verified_quantity_ids) != family_ids):
        raise ValueError("issued opening customer bijection unavailable")
    boxes = {}
    for row in rows:
        q = issued[row["quantity_id"]]
        page = q.source_page
        box = row.get("source_bbox")
        if (q.source_sha256 != source_sha256 or not page.isdecimal() or int(page) < 1
                or q.viewport_id != f"page-{page}" or type(box) not in (tuple, list)
                or len(box) != 4 or any(type(v) not in (int, float) or not math.isfinite(v) for v in box)
                or box[0] > box[2] or box[1] > box[3]):
            raise ValueError("issued layered opening source box unavailable")
        boxes.setdefault(int(page), []).append(tuple(float(v) for v in box))
    if len(rows) != len(issued):
        raise ValueError("issued layered opening receipt missing")
    return boxes


def _add_drawn_openings(
    summary: dict[str, Any], *, claim, pdf_path: Path, output_dir: Path, project_id: str, workspace_id: int,
    source_sha256: str, family_runs, customer_rows, existing_opening_boxes=None,
):
    """Opt-in (``--layered-building-ceiling-totals``; owner approval of 12 December 2026): opening area rows for
    openings drawn as plan symbols at a printed size that no issued opening covers (see pb_drawn_opening_publication).
    Every issued opening and row is kept as it is. Returns ``(family_runs, combined, rows)`` or None."""
    from pb_drawn_opening_publication import publish_drawn_openings

    report: dict[str, Any] = {"added": False}
    summary["drawn_openings"] = report
    try:
        existing = (_issued_opening_boxes(claim, family_runs) if existing_opening_boxes is None
                    else {page: list(boxes) for page, boxes in existing_opening_boxes.items()})
        for page, boxes in _issued_layered_opening_boxes(family_runs, customer_rows, source_sha256).items():
            existing.setdefault(page, []).extend(boxes)
        existing = {page: list(dict.fromkeys(boxes)) for page, boxes in existing.items()}
        report["issued_openings_located"] = sum(len(v) for v in existing.values())
        report["issued_opening_boxes"] = {str(k): [[round(x, 1) for x in b] for b in v] for k, v in existing.items()}
        payload = pdf_path.read_bytes()
        if hashlib.sha256(payload).hexdigest() != source_sha256:
            raise RuntimeError("source PDF SHA changed during production handoff")
        result = publish_drawn_openings(payload, project_id=project_id, workspace_id=workspace_id,
                                        existing_boxes=existing)
        _write_json(output_dir / "drawn_openings_not_published.json", list(result.not_published))
        if result.status != "published":
            report["reason"] = result.reason
            return None
        by_name = dict(family_runs or ())
        for name, run in result.family_runs:
            by_name[name] = (combine_source_closed_runs((by_name[name], run), project_id=project_id)
                             if by_name.get(name) is not None and by_name[name].quantities else run)
        runs = list(by_name.items())
        merged = combine_source_closed_runs(tuple(run for _name, run in runs), project_id=project_id)
        rows = (*tuple(customer_rows or ()), *result.customer_rows)
        verified = verify_sealed_customer_output(merged, rows)
        if (set(merged.source_sha256s) != {source_sha256} or verified.customer_row_count != len(merged.quantities)
                or set(verified.verified_quantity_ids) != {q.quantity_id for q in merged.quantities}):
            raise RuntimeError("drawn opening rows do not match their seal")
    except Exception as exc:  # the run keeps the result it already has
        report["reason"] = f"drawn_openings_failed:{type(exc).__name__}"
        report["detail"] = str(exc)[:300]
        return None
    report.update(added=True, reason=result.reason, rows=len(result.customer_rows),
                  not_published=len(result.not_published))
    summary["family_counts"] = {**summary.get("family_counts", {}), **{name: len(run.quantities) for name, run in runs}}
    return runs, merged, rows


def _adopt_chain_room_publication(
    summary: dict[str, Any], *, pdf_path: Path, output_dir: Path, project_id: str, workspace_id: int,
    source_sha256: str, family_runs, combined, customer_rows,
):
    """Default off (owner method, 12 December 2026): rows for rooms the run has not published, measured on the floor
    finish sheet's dimension chains wall face to wall face (see pb_chain_room_publication). They are added to the run's
    own rows; nothing already published changes. Returns ``(family_runs, combined, rows, family rows)`` or None."""
    from pb_chain_room_publication import publish_chain_rooms

    report: dict[str, Any] = {"added": False}
    summary["chain_room_publication"] = report
    try:
        payload = pdf_path.read_bytes()
        if hashlib.sha256(payload).hexdigest() != source_sha256:
            raise RuntimeError("source PDF SHA changed during production handoff")
        result = publish_chain_rooms(payload, project_id=project_id, workspace_id=workspace_id,
                                     existing_rows=tuple(customer_rows or ()))
        report.update(reason=result.reason, finish_sheet_pages=[p + 1 for p in result.sheets],
                      not_published=list(result.not_published))
        if result.status != "published":
            return None
        runs = dict(family_runs or ())
        for name, run in result.family_runs:
            runs[name] = (combine_source_closed_runs((runs[name], run), project_id=project_id)
                          if name in runs else run)
        merged_runs = tuple(sorted(runs.items()))
        merged = combine_source_closed_runs(tuple(run for _name, run in merged_runs), project_id=project_id)
        rows = tuple(customer_rows or ()) + tuple(result.customer_rows)
        verified = verify_sealed_customer_output(merged, rows)
        if (set(merged.source_sha256s) != {source_sha256} or verified.customer_row_count != len(merged.quantities)
                or set(verified.verified_quantity_ids) != {q.quantity_id for q in merged.quantities}):
            raise RuntimeError("chain room customer rows do not match their seal")
    except Exception as exc:  # the run keeps the result it already has
        report["reason"] = f"chain_room_publication_failed:{type(exc).__name__}"
        return None
    report.update(added=True, added_rows=len(result.customer_rows),
                  rooms=sorted({str(q.metadata.get("location")) for q in result.quantities}))
    _write_json(output_dir / "chain_room_not_published.json", list(result.not_published))
    summary["family_counts"] = {name: len(run.quantities) for name, run in merged_runs}
    by_family = {}
    for name in ("floor_finish_area", "wall_finish_area", "ceiling_area"):
        own = {q.quantity_id for run_name, run in merged_runs if run_name == name for q in run.quantities}
        by_family[name] = tuple(row for row in rows if row["quantity_id"] in own) or None
    return merged_runs, merged, rows, by_family


def _run_layered_plan_measurement(summary: dict[str, Any], claim, pdf_path: Path, output_dir: Path) -> None:
    """Review only: walls, openings, rooms, ceilings and wall faces measured from named wall layers and printed sizes,
    and an answer for every wall candidate (see pb_layered_plan_measurement_shadow). Publishes nothing."""
    from pb_document_door_head import document_door_head_mm
    from pb_layered_plan_measurement_shadow import dispose_wall_candidates, measure_layered_plan

    try:
        payload = pdf_path.read_bytes()
        unresolved = set(claim.unresolved_wall_candidate_ids)
        candidates: dict[int, dict[str, dict]] = {}
        for wall in claim.canonical_walls:
            for member in wall.plan_members:
                candidates.setdefault(int(wall.page_id), {})[str(member.wall_candidate_id)] = {
                    "id": str(member.wall_candidate_id), "line": member.centerline_pts,
                    "primitives": member.source_primitive_ids}
        door_head, pages = document_door_head_mm(payload), []
        for page_no, rows in sorted(candidates.items()):
            measured = measure_layered_plan(payload, page_no, door_head_mm=door_head)
            pages.append({
                "measurement": measured.to_dict(),
                "unresolved_wall_candidates": dispose_wall_candidates(
                    payload, page_no, [row for key, row in rows.items() if key in unresolved], measured.walls)})
    except (TypeError, ValueError, RuntimeError, AttributeError) as exc:
        summary["layered_plan_measurement"] = {"error_type": type(exc).__name__, "published": False}
        return
    located = {key for rows in candidates.values() for key in rows}
    _write_json(output_dir / "layered_plan_measurement_REVIEW_ONLY.json", {
        "document_joinery_head_mm": door_head, "pages": pages,
        "unresolved_wall_candidates_without_geometry": sorted(unresolved - located)})
    summary["layered_plan_measurement"] = {"published": False, "pages": [{
        "page_no": page["measurement"]["page_no"], "status": page["measurement"]["status"],
        "reason": page["measurement"]["reason"], "totals": page["measurement"]["totals"],
        "unresolved_wall_candidates": page["unresolved_wall_candidates"].get("counts", {})} for page in pages]}


_CEILINGS_APART = "pb_live_ceiling_lining_integration:collect_live_ceiling_lining_claims"
# What a step measured beside the run needs for itself. With less than this free it waits, or is measured in the run.
_CEILINGS_NEED_KB = 2_000_000
# The run itself still grows while such a step is working, and so do the other programs on the machine.
_GROWTH_KB = 1_000_000


def _ceiling_arguments(room_area_quantities, semantic_execution_pages, topology_pages) -> dict[str, Any]:
    return dict(
        # Ceiling semantics may live on schedules, legends and RCP support
        # sheets. Keep the full surface execution evidence universe visible;
        # the collector still owns topology independently.
        pages=semantic_execution_pages,
        topology_pages=(topology_pages if topology_pages else semantic_execution_pages),
        authoritative_room_area_quantities=tuple(room_area_quantities or ()),
    )


def _memory_for_another_reading(needs_kb: int) -> bool:
    from tools.four_job_windows_launcher import sample_memory_kb

    free = sample_memory_kb(os.getpid())[2]
    # A guarded run is stopped once less than this is left, so what it keeps free is not there to be used.
    kept = os.environ.get("PB_RUN_MIN_FREE_COMMIT_MB", "")
    reserve_kb = int(kept) * 1024 + _GROWTH_KB if kept.isdecimal() else 0
    return type(free) is int and free >= needs_kb + reserve_kb


def _generate_project_handoff_locked(
    *,
    pdf_path: Path,
    project_id: str,
    workspace_id: int,
    output_dir: Path,
    family_group: str = "all",
    source_plan_page_index: Optional[int] = None,
    source_native_finish_text_shadow: bool = False,
    source_glyph_ledger_text_trust: bool = False,
    viewport_wall_identity_links: bool = True,
    owner_door_height_approvals: Optional[Any] = None,
    owner_door_approvals_template: bool = False,
    opening_reconciliation: str = "off",
    layered_plan_measurement: bool = False,
    layered_plan_publication: bool = True,
    layered_building_ceiling_totals: bool = True,
    chain_room_areas: bool = True,
    source_grid_local_lattice_shadow: bool = False,
) -> dict[str, Any]:
    stage_started = perf_counter()
    clean_family_group = _validate_source_handoff_inputs(
        pdf_path, project_id, workspace_id, family_group,
    )

    # Check before touching any prior attempt summary or source material.
    _reject_existing_sealed_handoff(output_dir, project_id)

    source_sha256 = _sha256(pdf_path)
    # Before any source decode/18-page geometry work, reject incompatible
    # registered signed-family revisions rather than failing after 12 minutes.
    registered_source_slots = _preflight_registered_original_figure_issuers(source_sha256)
    topology_pages, room_area_support_pages, page_count = _source_page_scopes(
        pdf_path
    )
    all_pages = tuple(range(page_count))
    # Partial signed publication only for a producer-POSITIVE original
    # floor-plan page. A caller-supplied page index does not prove its role.
    if source_plan_page_index is not None:
        if clean_family_group not in {"core", "floor_area"}:
            raise ValueError("partial original floor-plan scope requires core or floor_area")
        if (type(source_plan_page_index) is not int
                or source_plan_page_index not in all_pages):
            raise ValueError("source plan page index must be an original page")
        from pb_source_floor_plan_page_scope import (
            FLOOR_PLAN, source_floor_plan_topology_scope,
        )
        classified = source_floor_plan_topology_scope(pdf_path, all_pages)
        if (classified is None or not any(
            row.page_index == source_plan_page_index
            and row.classification == FLOOR_PLAN
            for row in classified.decisions
        )):
            raise RuntimeError("source_positive_floor_plan_page_required")
        topology_pages = (source_plan_page_index,)
        # Retain ONLY support pages already authenticated by original-source
        # classification. These may carry cross-view figured dimensions but
        # never become topology or physical-room geometry owners.
        if clean_family_group == "core":
            room_area_support_pages = ()
        else:
            room_area_support_pages = tuple(
                page for page in room_area_support_pages
                if page != source_plan_page_index
            )
    topology_restricted = source_plan_page_index is not None or (
        bool(topology_pages) and tuple(topology_pages) != tuple(all_pages)
    )
    topology_mode = (
        "source_classified_scope"
        if topology_restricted
        else "live_authority_all_pages_fallback"
    )

    if topology_restricted:
        if clean_family_group == "core":
            # Opening-only local source evidence: no room/support inference.
            claim_execution_pages = tuple(topology_pages)
            semantic_execution_pages = tuple(topology_pages)
            execution_room_support_pages = None
        elif clean_family_group == "floor_area":
            # The authenticated floor plan alone owns walls/room faces.
            # Certified dimension support pages may contribute source words,
            # never unrelated topology or unproved material finish scope.
            claim_execution_pages = tuple(sorted(
                set(topology_pages) | set(room_area_support_pages)
            ))
            semantic_execution_pages = tuple(topology_pages)
            execution_room_support_pages = (
                tuple(room_area_support_pages) if room_area_support_pages else None
            )
        elif clean_family_group == "surfaces":
            # Surface geometry and room measurement only need positively
            # classified topology plus plan-like room-area support pages.
            claim_execution_pages = tuple(
                sorted(set(topology_pages) | set(room_area_support_pages))
            )
            # Ceiling/material semantics remain free to authenticate against the
            # complete source evidence universe. This narrows expensive geometry
            # work without narrowing semantic evidence authority.
            semantic_execution_pages = tuple(all_pages)
            execution_room_support_pages = (
                room_area_support_pages
                if room_area_support_pages
                else None
            )
        else:
            # Complete handoff preserves the all-page evidence universe because
            # opening families may depend on schedules/elevations/support pages.
            claim_execution_pages = tuple(all_pages)
            semantic_execution_pages = tuple(all_pages)
            execution_room_support_pages = (
                room_area_support_pages
                if room_area_support_pages
                else None
            )
    else:
        claim_execution_pages = tuple(all_pages)
        semantic_execution_pages = tuple(all_pages)
        execution_room_support_pages = (
            room_area_support_pages
            if room_area_support_pages
            else None
        )

    summary: dict[str, Any] = {
        "schema_version": "1.0.0",
        "project_id": project_id,
        "workspace_id": workspace_id,
        "source_path": str(pdf_path),
        "source_sha256": source_sha256,
        "page_count": page_count,
        "topology_pages": [page + 1 for page in topology_pages],
        "room_area_support_pages": [
            page + 1 for page in room_area_support_pages
        ],
        "topology_mode": topology_mode,
        "family_group": clean_family_group,
        "complete_project_handoff": (clean_family_group == "all" and source_plan_page_index is None),
        "source_positive_partial_page": (None if source_plan_page_index is None else source_plan_page_index + 1),
        "execution_pages": [page + 1 for page in claim_execution_pages],
        "semantic_execution_pages": [
            page + 1 for page in semantic_execution_pages
        ],
        # A new run is never a sealed publication until every source/quantity
        # gate completes. Publish an unsealed summary before expensive source
        # processing so a killed runner cannot leave an old sealed status.
        "status": "source_attempt_recorded_unsealed",
        "benchmark_score_granted": False,
        "frozen_v2_reconciliation_complete": False,
        "family_counts": {},
        "family_run_ids": {},
        "family_run_files": {},
        "combined_run_file": None,
        "combined_run_id": None,
        "verified_customer_row_count": 0,
        "customer_rows_verified": False,
        "customer_rows_file": None,
        "full_project_customer_first_gate": "NO_SEALED_PROJECT",
        "full_project_customer_error_type": None,
        # A verified FINISH-ONLY customer projection never certifies the
        # complete mixed-family customer universe or frozen V2 score.
        "floor_finish_customer_rows_verified": False,
        "floor_finish_customer_row_count": 0,
        "floor_finish_customer_rows_file": None,
        "floor_finish_customer_first_gate": "NO_SEALED_FLOOR_FINISH",
        "wall_finish_customer_rows_verified": False,
        "wall_finish_customer_row_count": 0,
        "wall_finish_customer_rows_file": None,
        "wall_finish_customer_first_gate": "NO_SEALED_WALL_FINISH",
        "ceiling_customer_rows_verified": False,
        "ceiling_customer_row_count": 0,
        "ceiling_customer_rows_file": None,
        "ceiling_customer_first_gate": "NO_SEALED_CEILING",
        "canonical_counts": {},
        # Source-owned canonical-wall authority is distinct from overall
        # publication status. A local canonical-ID conflict must be visible
        # even when the overall source claim abstains downstream. These
        # diagnostics cannot change any produced, sealed or customer row.
        "canonical_wall_status": None,
        "canonical_wall_reason_codes": [],
        "canonical_wall_source_pages": [],
        "unresolved_wall_candidate_count": 0,
        "claim_status": None,
        "claim_reason_codes": [],
    }
    if source_native_finish_text_shadow:
        summary["source_native_finish_text_shadow"] = True
    if source_glyph_ledger_text_trust:
        summary["source_glyph_ledger_text_trust"] = True
    if viewport_wall_identity_links:
        summary["viewport_wall_identity_links"] = True
    if owner_door_height_approvals is not None:
        summary["owner_door_review"] = _owner_door_review_pending_summary(
            owner_door_height_approvals
        )
    if owner_door_approvals_template:
        summary["owner_door_approvals_template"] = _owner_door_template_pending_summary()

    output_dir.mkdir(parents=True, exist_ok=True)
    # The extractor may be terminated by an external memory/time limit rather
    # than a catchable Python exception. Preserve what source was attempted,
    # without minting a sealed quantity, provenance authority or V2 score.
    _write_json(output_dir / "source_attempt_preflight.json", {
        "status": "SOURCE_INPUT_RECORDED_UNSEALED",
        "benchmark_score_granted": False,
        "project_id": project_id,
        "source_sha256_at_start": source_sha256,
        "source_page_count": page_count,
        "execution_page_numbers": list(summary["execution_pages"]),
        "topology_mode": topology_mode,
        "family_group": clean_family_group,
        "complete_source_coverage_proven": False,
        "sealed_run_file": None,
    })

    _write_json(output_dir / "production_summary.json", summary)

    from pb_owner_verified_quantity_checkpoint import (
        quantity_checkpoint_scope, load_verified_quantity_checkpoint, save_verified_quantity_checkpoint,
    )
    if type(source_grid_local_lattice_shadow) is not bool:
        raise ValueError("source_grid_local_lattice_shadow must be an explicit boolean")
    # Checkpoint scope pins the effective publication and source controls.
    # Optional review modes still never restore or save a quantity checkpoint.
    summary.update(layered_plan_publication_enabled=layered_plan_publication,
                   layered_building_ceiling_totals_enabled=layered_building_ceiling_totals,
                   chain_room_areas_enabled=chain_room_areas,
                   source_grid_local_lattice_shadow=source_grid_local_lattice_shadow)
    quantity_checkpoint = (quantity_checkpoint_scope(summary)
                           if opening_reconciliation == "off" and not layered_plan_measurement else None)
    restored = load_verified_quantity_checkpoint(quantity_checkpoint)
    if restored is not None:
        # The complete original source role was already produced in this exact
        # pinned owner run. Rehash original bytes after checkpoint verification.
        # The parent still independently verifies native coverage and the seal.
        if _sha256(pdf_path) != source_sha256:
            raise RuntimeError("original source changed during quantity checkpoint restore")
        saved_opening_boxes = restored.pop("issued_opening_boxes")
        if (layered_plan_publication and clean_family_group == "all"
                and not restored["summary"].get("registered_source_family_failures")):
            adopted = _adopt_layered_plan_publication(
                restored["summary"], pdf_path=pdf_path, output_dir=output_dir, project_id=project_id,
                workspace_id=workspace_id, source_sha256=source_sha256, family_runs=restored["family_runs"],
                combined=restored["combined"], customer_rows=restored["verified_partial_customer_rows"],
                building_ceiling_totals=layered_building_ceiling_totals)
            if adopted is not None:
                restored.update(
                    family_runs=adopted[0], combined=adopted[1], verified_partial_customer_rows=adopted[2],
                    **{f"verified_{name.removesuffix('_area')}_customer_rows": rows for name, rows in adopted[3].items()})
                # The old canonical rows were superseded. The layered boxes
                # are recovered from the newly verified producer rows instead.
                saved_opening_boxes = {}
            elif layered_building_ceiling_totals:
                added = _add_chain_room_ceilings(
                    restored["summary"], pdf_path=pdf_path, output_dir=output_dir, project_id=project_id,
                    workspace_id=workspace_id, source_sha256=source_sha256, family_runs=restored["family_runs"],
                    customer_rows=restored["verified_partial_customer_rows"])
                if added is not None:
                    restored.update(family_runs=added[0], combined=added[1],
                                    verified_partial_customer_rows=added[2],
                                    verified_ceiling_customer_rows=added[3])
                    if added[4] is not None:
                        restored["verified_floor_finish_customer_rows"] = added[4]
        if (layered_building_ceiling_totals and clean_family_group in {"all", "core"}
                and restored["combined"] is not None):
            added = _add_drawn_openings(
                restored["summary"], claim=None, pdf_path=pdf_path, output_dir=output_dir,
                project_id=project_id, workspace_id=workspace_id, source_sha256=source_sha256,
                family_runs=restored["family_runs"], customer_rows=restored["verified_partial_customer_rows"],
                existing_opening_boxes=saved_opening_boxes)
            if added is not None:
                restored.update(family_runs=added[0], combined=added[1], verified_partial_customer_rows=added[2])
        if (chain_room_areas and restored["combined"] is not None
                and not restored["summary"].get("registered_source_family_failures")):
            added = _adopt_chain_room_publication(
                restored["summary"], pdf_path=pdf_path, output_dir=output_dir, project_id=project_id,
                workspace_id=workspace_id, source_sha256=source_sha256, family_runs=restored["family_runs"],
                combined=restored["combined"], customer_rows=restored["verified_partial_customer_rows"])
            if added is not None:
                restored.update(
                    family_runs=added[0], combined=added[1], verified_partial_customer_rows=added[2],
                    **{f"verified_{name.removesuffix('_area')}_customer_rows": rows for name, rows in added[3].items()})
        _publish_source_measurement_artifacts(
            **restored, output_dir=output_dir, project_id=project_id,
            clean_family_group=clean_family_group, floor_finish_family_abstained=False,
            verified_floor_area_family_only=None, workspace_id=workspace_id,
            source_sha256=source_sha256,
        )
        summary = restored["summary"]
        _write_json(output_dir / "production_summary.json", summary)
        _runtime_log("SOURCE_QUANTITY_CHECKPOINT_REUSED")
        return summary

    # Keep the claim and both optional owner-review lanes on the same source
    # policy. Another door's page height cannot supply a target's second axis.
    single_width_uniform_page_door_height_shadow = False
    stage_started = _runtime_checkpoint(stage_started, "source_preflight_and_scope")
    def physical_stage_checkpoint(name):
        nonlocal stage_started
        stage_started = _runtime_checkpoint(stage_started, "physical_" + name)
        # Released geometry/semantic caches may have left cyclic objects in
        # the frozen generation. Revisit them at the explicit release points,
        # rather than retaining them until the entire physical claim ends.
        if name.endswith("_cache_release"):
            _gc_stage_boundary()
        else:
            _settle_heap()
        if name == "wall_opening_authority" and active_workers() is not None:
            active_workers().finish_reading()
        if active_workers() is not None:
            active_workers().start_waiting()

    run_workers = active_workers()
    if run_workers is not None:
        run_workers.has_memory = _memory_for_another_reading
        run_workers.read_pages(
            (index + 1 for index in sorted({*claim_execution_pages, *(execution_room_support_pages or ())})),
            finish_text=source_native_finish_text_shadow,
        )
        if clean_family_group == "all":
            from pb_layered_plan_publication import LAYERED_PAGES_APART
            from pb_source_rcp_ceiling_correspondence_registrar import RCP_SET_EVIDENCE_APART

            run_workers.start_apart(RCP_SET_EVIDENCE_APART, by_a_reader=True)
            if layered_plan_publication:
                run_workers.start_apart(LAYERED_PAGES_APART, by_a_reader=True)
            # The ceilings need only the room areas and the PDF: they are measured beside the surfaces and openings.
            run_workers.when_rooms_measured = lambda areas: run_workers.start_apart(
                _CEILINGS_APART, needs_kb=_CEILINGS_NEED_KB, **_ceiling_arguments(areas, semantic_execution_pages, topology_pages))
    if type(source_grid_local_lattice_shadow) is not bool:
        raise ValueError("source_grid_local_lattice_shadow must be an explicit boolean")
    from pb_wall_room_topology_typed_negative_evidence import source_grid_local_lattice_shadow as _grid_lattice
    if source_grid_local_lattice_shadow:
        summary["source_grid_local_lattice_shadow"] = True
    try:
        with _grid_lattice(source_grid_local_lattice_shadow):
            claim = collect_live_physical_net_wall_claim(
                pdf_path,
                pages=claim_execution_pages,
                # Opening-area recovery replays single-page wall/opening geometry
                # and is only relevant to opening-bearing families ("all", "core").
                # Skipping it for "floor_area" and "surfaces" avoids a redundant
                # full page-decode + raster pixmap pass while holding the primary
                # claim in memory.
                recover_supported_opening_areas=(clean_family_group in {"all", "core"}),
                topology_pages=(topology_pages if topology_restricted else None),
                # Core-family execution never activates cross-view room-area
                # measurement. Surface/all execution retains the source-classified
                # support-page contract.
                room_area_support_pages=execution_room_support_pages,
                surface_semantic_pages=semantic_execution_pages,
                **({"retain_section_runtime": True} if clean_family_group in {"all", "surfaces"} else {}),
                single_width_uniform_page_door_height_shadow=single_width_uniform_page_door_height_shadow,
                **({"source_native_finish_text_shadow": True}
                   if source_native_finish_text_shadow else {}),
                **({"source_glyph_ledger_text_trust": True}
                   if source_glyph_ledger_text_trust else {}),
                viewport_wall_identity_links=viewport_wall_identity_links,
                stage_checkpoint=physical_stage_checkpoint,
            )
            _gc_stage_boundary()
        stage_started = _runtime_checkpoint(stage_started, "physical_claim_and_gc")
    except Exception as exc:
        _runtime_checkpoint(stage_started, "physical_claim_failed")
        summary["status"] = "production_failed"
        summary["production_error_type"] = type(exc).__name__
        summary["production_error_message"] = str(exc)
        summary["claim_reason_codes"] = [
            f"production_extraction_error:{type(exc).__name__}"
        ]
        _write_json(output_dir / "production_summary.json", summary)
        raise
    # Retain independently sealed section output for the ordinary family handoff.
    section_run, section_rows = None, ()
    if clean_family_group in {"all", "surfaces"}:
        try:
            from pb_live_section_customer_output import project_live_section_customer_output
            section_run, section_rows, section_diagnostics = project_live_section_customer_output(
                claim=claim, workspace_id=workspace_id, project_id=project_id,
            )
            summary["section_recovery_review"] = {
                "verified_review_rows": len(section_rows),
                "source_sealed": section_run is not None,
                "benchmark_score_granted": False,
                "diagnostics": [list(item) for item in section_diagnostics],
            }
            if section_rows:
                _write_json(output_dir / "section_customer_review_UNPUBLISHED.json", list(section_rows))
        except Exception as exc:
            section_run, section_rows = None, ()
            summary["section_recovery_review"] = {
                "verified_review_rows": 0,
                "source_sealed": False,
                "benchmark_score_granted": False,
                "error_type": type(exc).__name__,
            }

        finally:
            from pb_live_physical_net_wall_integration import release_live_section_runtime
            claim = release_live_section_runtime(claim)
            _gc_stage_boundary()
        stage_started = _runtime_checkpoint(stage_started, "section_recovery_and_gc")

    if opening_reconciliation != "off":
        claim = _run_opening_reconciliation(
            summary, claim, pdf_path, output_dir, opening_reconciliation,
            source_native_finish_text_shadow=source_native_finish_text_shadow)
        _gc_stage_boundary()
        stage_started = _runtime_checkpoint(stage_started, "opening_reconciliation_and_gc")

    if layered_plan_measurement:
        _run_layered_plan_measurement(summary, claim, pdf_path, output_dir)
        _gc_stage_boundary()
        stage_started = _runtime_checkpoint(stage_started, "layered_plan_measurement_and_gc")

    summary["claim_status"] = getattr(
        getattr(claim, "status", None),
        "value",
        str(getattr(claim, "status", "")),
    )
    summary["claim_reason_codes"] = list(
        getattr(claim, "reason_codes", ()) or ()
    )
    wall_status = getattr(claim, "canonical_wall_status", None)
    summary["canonical_wall_status"] = (
        getattr(wall_status, "value", str(wall_status))
        if wall_status is not None else None
    )
    summary["canonical_wall_reason_codes"] = list(
        getattr(claim, "canonical_wall_reason_codes", ()) or ()
    )
    summary["canonical_wall_source_pages"] = list(
        getattr(claim, "canonical_wall_source_pages", ()) or ()
    )
    summary["unresolved_wall_candidate_count"] = len(tuple(
        getattr(claim, "unresolved_wall_candidate_ids", ()) or ()
    ))
    # Preserve bounded, source-neutral recovery gate codes in the local
    # production report. No original drawing text or coordinates are copied.
    surface_diagnostics = getattr(claim, "surface_pipeline_diagnostics", None)
    if isinstance(surface_diagnostics, Mapping):
        for field in (
            "registered_floor_finish_scope_diagnostics",
            "recovered_registered_floor_finish_scopes",
        ):
            if field in surface_diagnostics:
                summary[field] = surface_diagnostics[field]
    summary["canonical_counts"] = {
        "walls": len(tuple(getattr(claim, "canonical_walls", ()) or ())),
        "openings": len(tuple(getattr(claim, "canonical_openings", ()) or ())),
        "rooms": len(tuple(getattr(claim, "canonical_rooms", ()) or ())),
        "floors": len(tuple(getattr(claim, "canonical_floors", ()) or ())),
        "ceilings": len(tuple(getattr(claim, "canonical_ceilings", ()) or ())),
        "spaces": len(tuple(getattr(claim, "canonical_spaces", ()) or ())),
    }

    # Source-only observation of real canonical opening gates: 180 drawing
    # candidates must not be mistaken for 180 quantities. This diagnostic
    # never issues a quantity, modifies a seal, or grants a benchmark point.
    # Failure to audit is explicitly recorded but never promotes an opening
    # or changes the existing original customer quantity execution.
    try:
        from pb_original_opening_area_gate_diagnostics import (
            audit_original_opening_area_gates,
        )
        summary["opening_area_issuer_audit"] = audit_original_opening_area_gates(
            getattr(claim, "canonical_openings", ()) or (),
            getattr(claim, "opening_quantity_evidence", ()) or (),
        )
    except (TypeError, ValueError, RuntimeError, AttributeError) as audit_error:
        summary["opening_area_issuer_audit"] = {
            "status": "DIAGNOSTIC_ABSTAINED",
            "diagnostic_error_type": type(audit_error).__name__,
            "measurement_authorized": False,
            "official_benchmark_scored": False,
        }

    # Local per-owner metric/publication receipts from the already collected
    # claim, not another source extraction. An audit failure cannot change
    # any existing source or commercial quantity.
    try:
        from pb_live_recovered_measurement_gate_audit import audit_live_recovered_measurement_gates
        summary["recovered_measurement_gate_audit"] = audit_live_recovered_measurement_gates(claim)
    except (TypeError, ValueError, RuntimeError, AttributeError) as audit_error:
        summary["recovered_measurement_gate_audit"] = {
            "diagnostic_only": True, "error_type": type(audit_error).__name__,
        }

    stage_started = _runtime_checkpoint(stage_started, "claim_diagnostics")
    family_runs: list[tuple[str, SealedSourceClosedRun]] = []

    if clean_family_group in {"all", "surfaces", "floor_area"}:
        floor_quantities = _non_abstained(
            publish_live_floor_area_quantities(claim)
        )
    else:
        floor_quantities = ()
    summary["family_counts"]["floor_area"] = len(floor_quantities)
    if floor_quantities:
        family_runs.append(
            (
                "floor_area",
                seal_live_floor_area_run(
                    claim,
                    workspace_id=int(workspace_id),
                    project_id=project_id,
                ),
            )
        )

    # The existing combined/all-project source fingerprints stay unchanged.
    # Surface-focused execution may separately seal one physical opening-
    # deducted net area per authenticated external wall. This is not a
    # plastering, painting, cladding or two-face trade-material quantity.
    wall_surface_quantities: tuple[QuantityEvidence, ...] = ()
    if clean_family_group == "surfaces":
        # Floor/ceiling-only source claims may legitimately carry no external
        # wall publication. Never manufacture a wall issuer or abort other
        # independently source-proven families on a missing optional lane.
        wall_publication = getattr(claim, "publication", None)
        if type(wall_publication) is LiveExternalPhysicalNetWallPublication:
            wall_surface_quantities = _non_abstained(
                publish_live_per_wall_surface_area_quantities(wall_publication)
            )
        summary["family_counts"]["wall_net_area"] = len(wall_surface_quantities)
        if wall_surface_quantities:
            family_runs.append(
                (
                    "wall_net_area",
                    seal_live_per_wall_surface_area_run(
                        wall_publication,
                        workspace_id=workspace_id,
                        project_id=project_id,
                    ),
                )
            )

    registered_floor_finish = registered_slot(registered_source_slots, "floor_finish_area")
    registered_wall_finish = registered_slot(registered_source_slots, "wall_finish_area")
    registered_ceiling = registered_slot(registered_source_slots, "ceiling_area")
    verified_floor_finish_customer_rows_from_original = None
    verified_wall_finish_customer_rows_from_original = None
    verified_ceiling_customer_rows_from_original = None
    wall_finish_quantities: tuple[QuantityEvidence, ...] = ()
    if clean_family_group in {"all", "surfaces"}:
        original_floor_finishes = tuple(
            getattr(claim, "floor_finish_quantity_evidence", ())
        )
        floor_finish_quantities = _non_abstained(original_floor_finishes)
        # The project handoff must not filter a contradictory ORIGINAL FIRM
        # quantity before the family source sealer gets to reject it.  Direct
        # floor-finish sealing already vets numeric source blockers, but that
        # check used to be skipped when every such quantity was filtered here.
        disputed_numeric_floor_finish = any(
            isinstance(quantity, QuantityEvidence)
            and quantity.family == "floor_finish_area"
            and not quantity.abstained
            and quantity.value is not None
            and bool(quantity.blocking_reasons)
            for quantity in original_floor_finishes
        )
        # When the live claim has no sealable floor finishes, consume the
        # signed floor-finish issuers registered for this exact original
        # source (if any) without inventing topology.
        if (
            not floor_finish_quantities
            and not disputed_numeric_floor_finish
            and registered_floor_finish is not None
        ):
            original_finish = _registered_source_family_handoff(
                pdf_path,
                registered_floor_finish,
                workspace_id=int(workspace_id),
                source_sha256=source_sha256,
                project_id=project_id,
            )
            if original_finish is not None:
                floor_finish_quantities, finish_sealed, finish_rows = (
                    original_finish
                )
                family_runs.append(("floor_finish_area", finish_sealed))
                verified_floor_finish_customer_rows_from_original = finish_rows
                summary["claim_reason_codes"] = [
                    *summary["claim_reason_codes"],
                    registered_floor_finish.handoff_reason_code,
                ]
            else:
                _record_registered_source_family_failure(summary, "floor_finish_area")
        # Same source-registered path for wall finishes. Live claim currently
        # has no wall-finish publisher in this handoff.
        if registered_wall_finish is not None:
            original_wall = _registered_source_family_handoff(
                pdf_path,
                registered_wall_finish,
                workspace_id=int(workspace_id),
                source_sha256=source_sha256,
                project_id=project_id,
            )
            if original_wall is not None:
                wall_finish_quantities, wall_sealed, wall_rows = original_wall
                family_runs.append(("wall_finish_area", wall_sealed))
                verified_wall_finish_customer_rows_from_original = wall_rows
                summary["claim_reason_codes"] = [
                    *summary["claim_reason_codes"],
                    registered_wall_finish.handoff_reason_code,
                ]
            else:
                _record_registered_source_family_failure(summary, "wall_finish_area")
    else:
        floor_finish_quantities = ()
        disputed_numeric_floor_finish = False
    summary["family_counts"]["floor_finish_area"] = len(
        floor_finish_quantities
    )
    summary["family_counts"]["wall_finish_area"] = len(wall_finish_quantities)
    floor_finish_family_abstained = False
    if (
        (floor_finish_quantities or disputed_numeric_floor_finish)
        and verified_floor_finish_customer_rows_from_original is None
    ):
        try:
            family_runs.append(
                (
                    "floor_finish_area",
                    seal_live_floor_finish_area_run(
                        claim,
                        workspace_id=int(workspace_id),
                        project_id=project_id,
                    ),
                )
            )
        except FloorFinishBoundingWallAuthorityIncompleteError as exc:
            floor_finish_family_abstained = True
            affected_ids = sorted(
                {
                    str(q.quantity_id)
                    for q in floor_finish_quantities
                    if getattr(q, "quantity_id", None)
                }
                | ({exc.quantity_id} if exc.quantity_id else set())
            )
            wall_status_obj = getattr(claim, "canonical_wall_status", None)
            room_status_obj = getattr(claim, "canonical_room_status", None)
            summary.setdefault("family_abstentions", {})["floor_finish_area"] = {
                "status": "abstained",
                "reason_code": exc.reason_code,
                "first_gate": "FLOOR_FINISH_BOUNDING_WALL_AUTHORITY_INCOMPLETE",
                "failing_quantity_id": exc.quantity_id,
                "affected_quantity_ids": affected_ids,
                "room_entity_id": exc.room_entity_id,
                "missing_bounding_wall_ids": list(exc.missing_bounding_wall_ids),
                "known_boundary_candidate_links": [list(link) for link in exc.known_boundary_candidate_links],
                "unresolved_finished_face_wall_ids": list(exc.unresolved_finished_face_wall_ids),
                # Local source-owned recovery evidence only. Keep the original
                # wall member lineage and exact geometry available for the next
                # focused boundary replay; never turn this inventory into a seal.
                "unresolved_boundary_wall_records": [
                    {
                        "canonical_wall_id": wall.canonical_wall_id,
                        "physical_wall_id": getattr(wall, "physical_wall_id", None),
                        "physical_identity_resolved": getattr(wall, "physical_identity_resolved", None),
                        "identity_status": getattr(wall, "identity_status", None),
                        "role": getattr(wall, "role", None),
                        "whole_wall_role_record_id": getattr(wall, "whole_wall_role_record_id", None),
                        "source_sha256": getattr(wall, "source_sha256", None),
                        "document_id": getattr(wall, "document_id", None),
                        "revision_id": getattr(wall, "revision_id", None),
                        "snapshot_id": getattr(wall, "snapshot_id", None),
                        "page_id": getattr(wall, "page_id", None),
                        "decision_scope_id": getattr(wall, "decision_scope_id", None),
                        "members": [
                            {
                                "candidate_id": getattr(member, "wall_candidate_id", None),
                                "physical_identity_id": getattr(member, "physical_identity_id", None),
                                "source_primitive_ids": list(getattr(member, "source_primitive_ids", ()) or ()),
                                "centerline_pts": list(getattr(member, "centerline_pts", ()) or ()),
                            }
                            for member in (getattr(wall, "plan_members", ()) or ())
                        ],
                    }
                    for wall in claim.canonical_walls
                    if getattr(wall, "canonical_wall_id", None) in exc.unresolved_finished_face_wall_ids
                ],
                "canonical_wall_status": (
                    getattr(wall_status_obj, "value", str(wall_status_obj))
                    if wall_status_obj is not None
                    else None
                ),
                "canonical_room_status": (
                    getattr(room_status_obj, "value", str(room_status_obj))
                    if room_status_obj is not None
                    else None
                ),
                "canonical_wall_source_pages": list(
                    getattr(claim, "canonical_wall_source_pages", ()) or ()
                ),
                "canonical_room_source_pages": list(
                    getattr(claim, "canonical_room_source_pages", ()) or ()
                ),
                "unresolved_wall_candidate_count": len(
                    getattr(claim, "unresolved_wall_candidate_ids", ()) or ()
                ),
            }
            summary["floor_finish_customer_first_gate"] = (
                "FLOOR_FINISH_BOUNDING_WALL_AUTHORITY_INCOMPLETE"
            )
            summary["claim_reason_codes"] = [
                *summary["claim_reason_codes"],
                exc.reason_code,
            ]

    if clean_family_group in {"all", "core"}:
        opening_area_quantities = _non_abstained(
            getattr(claim, "opening_quantity_evidence", ())
        )
    else:
        opening_area_quantities = ()
    summary["family_counts"]["opening_area"] = len(
        opening_area_quantities
    )
    # The original collector may append independently re-proved opening areas
    # from a second snapshot. Only its typed, re-verifiable proof may select
    # the existing strict append-only sealing and customer projection path.
    opening_replay_options = {}
    if opening_area_quantities and getattr(claim, "opening_area_replay_source_proof", None) is not None:
        from pb_live_append_only_opening_area_composition import (
            _verify_original_opening_area_replay_proof,
        )
        if _verify_original_opening_area_replay_proof(claim):
            opening_replay_options = {"source_reproved_append_only": True}
    if opening_area_quantities:
        family_runs.append(
            (
                "opening_area",
                seal_live_opening_area_claim_run(
                    claim,
                    workspace_id=int(workspace_id),
                    project_id=project_id,
                    **opening_replay_options,
                ),
            )
        )

    # True original opening widths and heights are distinct measured linear
    # quantities, not inferred dimensions from an area product. Separate
    # producer/seal from the immutable area family and absent count scope.
    if clean_family_group in {"all", "core"}:
        opening_dimension_quantities = _non_abstained(
            getattr(claim, "opening_dimension_quantity_evidence", ())
        )
    else:
        opening_dimension_quantities = ()
    summary["family_counts"]["opening_width"] = sum(
        q.family == "opening_width" for q in opening_dimension_quantities
    )
    summary["family_counts"]["opening_height"] = sum(
        q.family == "opening_height" for q in opening_dimension_quantities
    )
    if opening_dimension_quantities:
        run = seal_live_opening_dimension_claim_run(
            claim,
            workspace_id=int(workspace_id),
            project_id=project_id,
        )
        if len(run.quantities) != len(opening_dimension_quantities):
            raise RuntimeError("opening axis source seal differs from actual original family")
        family_runs.append(("opening_metric_axes", run))

    if clean_family_group in {"all", "core"}:
        opening_count_quantities = _non_abstained(
            getattr(claim, "opening_count_quantity_evidence", ())
        )
    else:
        opening_count_quantities = ()
    if source_plan_page_index is not None and clean_family_group == "core":
        # A bounded source-positive plan page never proves the complete
        # original document's opening occurrence universe. A locally FIRM
        # count cannot silently become a project-total sealed/customer row.
        # Retain genuine measured opening AREAS, but withhold all counts.
        opening_count_quantities = ()
        summary["claim_reason_codes"].append(
            "partial_original_source_opening_count_universe_unproven"
        )
    summary["family_counts"]["opening_count"] = len(
        opening_count_quantities
    )
    if opening_count_quantities:
        family_runs.append(
            (
                "opening_count",
                seal_live_opening_count_run(
                    claim,
                    workspace_id=int(workspace_id),
                    project_id=project_id,
                ),
            )
        )

    new_ceiling_quantities: tuple[QuantityEvidence, ...] = ()
    legacy_ceiling_quantities: tuple[QuantityEvidence, ...] = ()
    stage_started = _runtime_checkpoint(stage_started, "floor_wall_opening_families")
    ceiling_result = None
    if clean_family_group in {"all", "surfaces"}:
        new_ceiling_quantities = _non_abstained(
            getattr(claim, "ceiling_lining_quantity_evidence", ())
        )

        # Preserve the existing scale-aware/same-scope ceiling path for rooms
        # not already owned by the new RCP authority. One valid new ceiling
        # must never suppress unrelated valid existing output.
        ceiling_arguments = _ceiling_arguments(
            getattr(claim, "room_area_quantity_evidence", ()), semantic_execution_pages, topology_pages)
        ceiling_result = MISSING if active_workers() is None else active_workers().take_apart(
            _CEILINGS_APART, **ceiling_arguments)
        if ceiling_result is MISSING:
            ceiling_result = collect_live_ceiling_lining_claims(pdf_path, **ceiling_arguments)
            _gc_stage_boundary()
        published_new_ids = {
            _clean(quantity.quantity_id)
            for quantity in new_ceiling_quantities
            if _clean(quantity.quantity_id)
        }
        # Only a genuinely published new quantity may supersede legacy.
        # A candidate canonical ceiling without FIRM QuantityEvidence must
        # leave independently valid legacy output untouched.
        published_new_ceilings = tuple(
            ceiling
            for ceiling in tuple(getattr(claim, "canonical_ceilings", ()) or ())
            if _clean(getattr(ceiling, "ceiling_quantity_id", ""))
            in published_new_ids
        )
        new_room_index_ids = {
            _clean(ceiling.source_room_index_id)
            for ceiling in published_new_ceilings
            if _clean(ceiling.source_room_index_id)
        }
        # Two different room-index IDs can describe the same authenticated
        # room-area source after cross-view remapping. A single upstream area
        # receipt must never mint duplicate legacy + RCP ceiling quantities.
        new_room_area_quantity_ids = {
            _clean(ceiling.room_area_quantity_id)
            for ceiling in published_new_ceilings
            if _clean(getattr(ceiling, "room_area_quantity_id", ""))
        }
        if new_room_index_ids or new_room_area_quantity_ids:
            retained_legacy_ceilings = tuple(
                ceiling
                for ceiling in ceiling_result.canonical_ceilings
                if _clean(ceiling.source_room_index_id)
                not in new_room_index_ids
                and _clean(getattr(ceiling, "room_area_quantity_id", ""))
                not in new_room_area_quantity_ids
            )
            retained_shadow_ids = {
                _clean(ceiling.ceiling_quantity_id)
                for ceiling in retained_legacy_ceilings
                if _clean(ceiling.ceiling_quantity_id)
            }
            ceiling_result = replace(
                ceiling_result,
                claims=(),
                canonical_ceilings=retained_legacy_ceilings,
                quantity_evidence=tuple(
                    quantity
                    for quantity in ceiling_result.quantity_evidence
                    if _clean(quantity.quantity_id) in retained_shadow_ids
                ),
            )
        legacy_ceiling_quantities = _non_abstained(
            publish_live_ceiling_area_quantities(ceiling_result)
        )

    ceiling_quantities = (
        *new_ceiling_quantities,
        *legacy_ceiling_quantities,
    )
    if (
        not ceiling_quantities
        and clean_family_group in {"all", "surfaces"}
        and registered_ceiling is not None
    ):
        original_ceiling = _registered_source_family_handoff(
            pdf_path,
            registered_ceiling,
            workspace_id=int(workspace_id),
            source_sha256=source_sha256,
            project_id=project_id,
        )
        if original_ceiling is not None:
            ceiling_quantities, ceiling_sealed, ceiling_rows = original_ceiling
            family_runs.append(("ceiling_area", ceiling_sealed))
            verified_ceiling_customer_rows_from_original = ceiling_rows
            summary["ceiling_authority_path"] = (
                registered_ceiling.authority_path or "registered_source_family_ceiling_issuer"
            )
            summary["claim_reason_codes"] = [
                *summary["claim_reason_codes"],
                registered_ceiling.handoff_reason_code,
            ]
        else:
            _record_registered_source_family_failure(summary, "ceiling_area")
    summary["family_counts"]["ceiling_area"] = len(ceiling_quantities)
    if verified_ceiling_customer_rows_from_original is None:
        if new_ceiling_quantities and legacy_ceiling_quantities:
            summary["ceiling_authority_path"] = (
                "cross_view_rcp_plus_legacy_nonoverlap"
            )
        elif new_ceiling_quantities:
            summary["ceiling_authority_path"] = (
                "cross_view_room_area_plus_rcp_finish"
            )
        elif legacy_ceiling_quantities:
            summary["ceiling_authority_path"] = "legacy_same_scope_ceiling_lining"
        else:
            summary["ceiling_authority_path"] = "unavailable"

    if ceiling_quantities and verified_ceiling_customer_rows_from_original is None:
        ceiling_runs: list[SealedSourceClosedRun] = []
        if new_ceiling_quantities:
            ceiling_runs.append(
                seal_live_ceiling_lining_run(
                    claim,
                    workspace_id=int(workspace_id),
                    project_id=project_id,
                )
            )
        if legacy_ceiling_quantities and ceiling_result is not None:
            ceiling_runs.append(
                seal_live_ceiling_area_run(
                    ceiling_result,
                    workspace_id=int(workspace_id),
                    project_id=project_id,
                )
            )
        ceiling_run = (
            ceiling_runs[0]
            if len(ceiling_runs) == 1
            else combine_source_closed_runs(
                tuple(ceiling_runs),
                project_id=project_id,
            )
        )
        family_runs.append(("ceiling_area", ceiling_run))

    # Integrate disjoint, verified section rows into the ordinary family seals.
    # Existing source-positive rows are never replaced or scored here.
    if section_run is not None and section_rows:
        from pb_live_section_customer_output import admitted_section_family
        for family, native_family in (("floor_finish_area", "floor_finish_area"),
                                      ("ceiling_area", "ceiling_lining")):
            if family == "floor_finish_area" and floor_finish_family_abstained:
                continue
            if family in summary.get("registered_source_family_failures", ()):
                continue
            try:
                existing_runs = tuple(run for key,run in family_runs if key==family)
                if family == "floor_finish_area":
                    existing = (verified_floor_finish_customer_rows_from_original
                        if verified_floor_finish_customer_rows_from_original is not None else
                        project_live_floor_finish_customer_rows(claim,workspace_id=workspace_id,project_id=project_id)
                        if floor_finish_quantities else ())
                else:
                    if verified_ceiling_customer_rows_from_original is not None:
                        existing=verified_ceiling_customer_rows_from_original
                    else:
                        existing=tuple(project_live_ceiling_customer_rows(claim,workspace_id=workspace_id,project_id=project_id)) if new_ceiling_quantities else ()
                        if legacy_ceiling_quantities:
                            existing+=tuple(project_live_ceiling_area_customer_rows(ceiling_result,workspace_id=workspace_id,project_id=project_id))
                extra, extra_run, extra_rows = admitted_section_family(section_run,section_rows,existing,family=native_family)
                if extra_run is None:
                    continue
                merged=combine_source_closed_runs((*existing_runs,extra_run),project_id=project_id)
                merged_rows=tuple(existing)+extra_rows
                verify_sealed_customer_output(merged,merged_rows)
                family_runs=[(key,run) for key,run in family_runs if key!=family]+[(family,merged)]
                if family == "floor_finish_area":
                    floor_finish_quantities=tuple(floor_finish_quantities)+extra
                    verified_floor_finish_customer_rows_from_original=merged_rows
                    summary["family_counts"][family]=len(floor_finish_quantities)
                else:
                    ceiling_quantities=tuple(ceiling_quantities)+extra
                    verified_ceiling_customer_rows_from_original=merged_rows
                    summary["family_counts"][family]=len(ceiling_quantities)
                summary.setdefault("section_customer_admitted",{})[family]=len(extra_rows)
            except Exception as exc:
                summary.setdefault("section_customer_admission_errors",{})[family]=type(exc).__name__

    stage_started = _runtime_checkpoint(stage_started, "ceiling_families")
    # The extractor may reread the file across page/source passes. Reject
    # replaced input PDFs before writing *any* family/customer seal artifact.
    try:
        current_source_sha = _sha256(pdf_path)
    except OSError as exc:
        summary["status"] = "source_unavailable_during_production"
        summary["claim_reason_codes"] = [
            *summary["claim_reason_codes"], "source_read_failed_during_production"
        ]
        _write_json(output_dir / "production_summary.json", summary)
        raise RuntimeError("source PDF unavailable during production handoff") from exc
    if current_source_sha != source_sha256:
        summary["status"] = "source_changed_during_production"
        summary["claim_reason_codes"] = [*summary["claim_reason_codes"], "source_sha_changed"]
        _write_json(output_dir / "production_summary.json", summary)
        raise RuntimeError("source PDF SHA changed during production handoff")

    # Validate *all* families before writing a single sealed file: checking
    # after _write_run would leave a plausible but unauthenticated artifact.
    # This production command accepts exactly one PDF; sibling source digests
    # in its sealed envelope have no authenticated owner here.
    for family, run in family_runs:
        if set(run.source_sha256s) != {source_sha256}:
            summary["status"] = "source_envelope_conflict"
            summary["claim_reason_codes"] = [
                *summary["claim_reason_codes"],
                f"sealed_source_envelope_conflict:{family}",
            ]
            _write_json(output_dir / "production_summary.json", summary)
            raise RuntimeError(f"{family} sealed run has conflicting source SHA envelope")

    expected_by_family = {
        "floor_area": floor_quantities,
        "wall_net_area": wall_surface_quantities,
        "floor_finish_area": floor_finish_quantities,
        "wall_finish_area": wall_finish_quantities,
        "opening_area": opening_area_quantities,
        "opening_metric_axes": opening_dimension_quantities,
        "opening_count": opening_count_quantities,
        "ceiling_area": ceiling_quantities,
    }
    for family, run in family_runs:
        expected_quantities = expected_by_family[family]
        expected_ids = tuple(q.quantity_id for q in expected_quantities)
        actual_ids = tuple(q.quantity_id for q in run.quantities)
        by_producer_id = {q.quantity_id: q for q in expected_quantities}
        content_changed = False
        for sealed_row in run.quantities:
            original = by_producer_id.get(sealed_row.quantity_id)
            if original is None:
                content_changed = True
                continue
            if any(
                getattr(sealed_row, name, None) != getattr(original, name)
                for name in (
                    "family", "semantic_key", "value", "unit", "status",
                    "authority", "confidence", "abstained",
                )
            ) or any(
                getattr(sealed_row, field, None) != tuple(sorted(getattr(original, source_field)))
                for field, source_field in (
                    ("object_identity_refs", "input_entity_ids"),
                    ("evidence_ids", "evidence_ids"),
                    ("blocking_reasons", "blocking_reasons"),
                    ("reason_codes", "reason_codes"),
                )
            ):
                content_changed = True
        if (
            content_changed
            or len(set(expected_ids)) != len(expected_ids)
            or len(set(actual_ids)) != len(actual_ids)
            or set(expected_ids) != set(actual_ids)
            or any(q.abstained or not q.lineage_ok for q in run.quantities)
        ):
            summary["status"] = "family_quantity_identity_conflict"
            summary["claim_reason_codes"] = [
                *summary["claim_reason_codes"],
                f"family_quantity_identity_conflict:{family}",
            ]
            _write_json(output_dir / "production_summary.json", summary)
            raise RuntimeError(
                f"{family} sealed quantities differ from authenticated publisher receipts"
            )

    # Project-level reconciliation is another source authority gate. Do not
    # publish even individually valid family files until the complete combined
    # seal passes duplicate, lineage and source-envelope checks.
    # A typed family-level abstention (e.g. floor-finish bounding wall authority
    # incomplete) must NEVER publish a partial combined seal or customer approval.
    combined = None
    if (family_runs and not floor_finish_family_abstained
            and not summary.get("registered_source_family_failures")):
        try:
            combined = combine_source_closed_runs(
                tuple(run for _, run in family_runs),
                project_id=project_id,
            )
        except Exception as exc:
            summary["status"] = "sealed_project_combination_failed"
            summary["claim_reason_codes"] = [
                *summary["claim_reason_codes"],
                f"sealed_project_combination_error:{type(exc).__name__}",
            ]
            _write_json(output_dir / "production_summary.json", summary)
            raise
        if set(combined.source_sha256s) != {source_sha256}:
            summary["status"] = "source_envelope_conflict"
            summary["claim_reason_codes"] = [
                *summary["claim_reason_codes"], "combined_source_envelope_conflict",
            ]
            _write_json(output_dir / "production_summary.json", summary)
            raise RuntimeError("combined sealed run has conflicting source SHA envelope")

    stage_started = _runtime_checkpoint(stage_started, "source_and_family_reconciliation")
    verified_partial_customer_rows = None
    if combined is not None and (clean_family_group == "floor_area" or (
        clean_family_group == "core" and source_plan_page_index is not None
    )):
        # A signed FIRM floor/opening is not a source-owned customer row until
        # the separate commercial authority proves a strict bijection.
        # Refuse to write ANY sealed family file on projection disagreement.
        try:
            projection = (
                project_live_floor_area_customer_rows
                if clean_family_group == "floor_area"
                else project_live_opening_customer_rows
            )
            projection_claim = claim
            if (clean_family_group == "core"
                    and source_plan_page_index is not None
                    and tuple(getattr(claim, "opening_count_quantity_evidence", ()) or ())):
                # The commercial adapter must see exactly the same eligible
                # family inventory as the signed partial source handoff.
                # This creates no evidence: it removes unproven global counts.
                projection_claim = replace(
                    claim, opening_count_quantity_evidence=(),
                )
            rows = projection(
                projection_claim, workspace_id=workspace_id, project_id=project_id,
                **(opening_replay_options if clean_family_group == "core" else {}),
            )
            verified = verify_sealed_customer_output(combined, rows)
            quantity_ids = {quantity.quantity_id for quantity in combined.quantities}
            if (len(quantity_ids) != len(combined.quantities)
                    or set(verified.verified_quantity_ids) != quantity_ids
                    or verified.customer_row_count != len(quantity_ids)):
                raise RuntimeError("floor-area sealed customer identities disagree")
            verified_partial_customer_rows = tuple(rows)
        except Exception as exc:
            summary["status"] = (
                "floor_area_customer_projection_unverified"
                if clean_family_group == "floor_area"
                else "opening_customer_projection_unverified"
            )
            summary["claim_reason_codes"] = [
                *summary["claim_reason_codes"],
                f"{clean_family_group}_customer_projection_error:{type(exc).__name__}",
            ]
            _write_json(output_dir / "production_summary.json", summary)
            raise

    verified_floor_area_family_only: Optional[
        tuple[tuple[dict[str, Any], ...], SealedSourceClosedRun, tuple[str, ...]]
    ] = None
    floor_area_family_only_error: Optional[str] = None
    if (combined is None and floor_quantities
            and (floor_finish_family_abstained or summary.get("registered_source_family_failures"))):
        try:
            verified_floor_area_family_only = (
                _verify_independent_floor_area_family_customer_projection(
                    claim=claim,
                    family_runs=family_runs,
                    workspace_id=workspace_id,
                    project_id=project_id,
                    source_sha256=source_sha256,
                )
            )
        except Exception as exc:  # noqa: BLE001 - fail closed without blocking unsealed diagnostics
            floor_area_family_only_error = f"{type(exc).__name__}: {exc}"
            summary.setdefault("family_only_verified_outputs", {})["floor_area"] = {
                "family": "floor_area",
                "scope": "family_only_incomplete_project",
                "verified": False,
                "whole_project_verified": False,
                "benchmark_score_granted": False,
                "error": floor_area_family_only_error,
            }

    # An independently sealed source-positive floor finish can now carry
    # a separately verified customer receipt. Do not label the entire
    # floor/ceiling/wall/opening project customer-verified from one family.
    # A failure to project a finish must never silently become an approved
    # customer row or block unrelated, already source-sealed families.
    verified_floor_finish_customer_rows = None
    if floor_finish_quantities and not floor_finish_family_abstained:
        finish_runs = tuple(
            run for family, run in family_runs if family == "floor_finish_area"
        )
        if len(finish_runs) != 1:
            raise RuntimeError("source floor finish family seal is ambiguous")
        try:
            if verified_floor_finish_customer_rows_from_original is not None:
                finish_rows = tuple(
                    verified_floor_finish_customer_rows_from_original
                )
            else:
                finish_rows = tuple(project_live_floor_finish_customer_rows(
                    claim, workspace_id=workspace_id, project_id=project_id,
                ))
            finish_verified = verify_sealed_customer_output(
                finish_runs[0], finish_rows,
            )
            sealed_ids = tuple(q.quantity_id for q in finish_runs[0].quantities)
            if (
                len(sealed_ids) != len(set(sealed_ids))
                or len(finish_rows) != len(sealed_ids)
                or set(finish_verified.verified_quantity_ids) != set(sealed_ids)
                or finish_verified.customer_row_count != len(sealed_ids)
            ):
                raise RuntimeError(
                    "sealed floor-finish customer quantity bijection unavailable"
                )
            verified_floor_finish_customer_rows = finish_rows
            summary["floor_finish_customer_first_gate"] = "FAMILY_VERIFIED"
        except Exception as exc:
            # Preserve the signed producer evidence for independent review,
            # but NEVER report any verified customer floor-finish output.
            summary["floor_finish_customer_first_gate"] = (
                f"FLOOR_FINISH_CUSTOMER_UNVERIFIED:{type(exc).__name__}"
            )
            summary["claim_reason_codes"].append(
                "floor_finish_customer_projection_unverified"
            )

    verified_wall_finish_customer_rows = None
    if wall_finish_quantities:
        wall_runs = tuple(
            run for family, run in family_runs if family == "wall_finish_area"
        )
        if len(wall_runs) != 1:
            raise RuntimeError("source wall finish family seal is ambiguous")
        try:
            if verified_wall_finish_customer_rows_from_original is None:
                raise RuntimeError("wall-finish customer projection unavailable")
            wall_rows = tuple(verified_wall_finish_customer_rows_from_original)
            wall_verified = verify_sealed_customer_output(wall_runs[0], wall_rows)
            sealed_ids = tuple(q.quantity_id for q in wall_runs[0].quantities)
            if (
                len(sealed_ids) != len(set(sealed_ids))
                or len(wall_rows) != len(sealed_ids)
                or set(wall_verified.verified_quantity_ids) != set(sealed_ids)
                or wall_verified.customer_row_count != len(sealed_ids)
            ):
                raise RuntimeError(
                    "sealed wall-finish customer quantity bijection unavailable"
                )
            verified_wall_finish_customer_rows = wall_rows
            summary["wall_finish_customer_first_gate"] = "FAMILY_VERIFIED"
        except Exception as exc:
            summary["wall_finish_customer_first_gate"] = (
                f"WALL_FINISH_CUSTOMER_UNVERIFIED:{type(exc).__name__}"
            )
            summary["claim_reason_codes"].append(
                "wall_finish_customer_projection_unverified"
            )

    # Legacy same-scope and new cross-view RCP ceilings can both issue
    # source-closed ceiling_lining areas. Project each through its OWN source
    # customer authority, then verify the union against the actual combined
    # sealed ceiling family. A ceiling-only receipt is never full-project
    # customer approval.
    verified_ceiling_customer_rows = None
    if ceiling_quantities:
        ceiling_family_runs = tuple(
            run for family, run in family_runs if family == "ceiling_area"
        )
        if len(ceiling_family_runs) != 1:
            raise RuntimeError("source ceiling family seal is ambiguous")
        try:
            if verified_ceiling_customer_rows_from_original is not None:
                ceiling_customer_rows = list(
                    verified_ceiling_customer_rows_from_original
                )
            else:
                ceiling_customer_rows = []
                if new_ceiling_quantities:
                    ceiling_customer_rows.extend(project_live_ceiling_customer_rows(
                        claim, workspace_id=workspace_id, project_id=project_id,
                    ))
                if legacy_ceiling_quantities:
                    if ceiling_result is None:
                        raise RuntimeError("legacy ceiling has no source-owned result")
                    ceiling_customer_rows.extend(
                        project_live_ceiling_area_customer_rows(
                            ceiling_result, workspace_id=workspace_id,
                            project_id=project_id,
                        )
                    )
            ceiling_verified = verify_sealed_customer_output(
                ceiling_family_runs[0], ceiling_customer_rows,
            )
            ceiling_ids = tuple(
                row.quantity_id for row in ceiling_family_runs[0].quantities
            )
            if (
                len(ceiling_ids) != len(set(ceiling_ids))
                or len(ceiling_customer_rows) != len(ceiling_ids)
                or ceiling_verified.customer_row_count != len(ceiling_ids)
                or set(ceiling_verified.verified_quantity_ids) != set(ceiling_ids)
            ):
                raise RuntimeError(
                    "sealed ceiling customer quantity bijection unavailable"
                )
            verified_ceiling_customer_rows = tuple(ceiling_customer_rows)
            summary["ceiling_customer_first_gate"] = "FAMILY_VERIFIED"
        except Exception as exc:
            # Keep independently verified producer seals, but grant no
            # customer permission to ANY ceiling in a disputed family.
            summary["ceiling_customer_first_gate"] = (
                f"CEILING_CUSTOMER_UNVERIFIED:{type(exc).__name__}"
            )
            # Customer-family first failure is a separate diagnostic;
            # never mutate original-source claim reason codes merely because
            # an optional customer projection did not pass.

    # Full-project source sealing and customer projection are distinct gates.
    # Reuse the actual family projectors; never synthesize rows from the seal
    # or mistake a verified finish/ceiling subset for the whole project.
    if combined is not None and clean_family_group == "all":
        try:
            summary["full_project_customer_first_gate"] = "FULL_PROJECT_FAMILY_SCOPE"
            supported = {
                "floor_area",
                "floor_finish_area",
                "wall_finish_area",
                "opening_area",
                "opening_count",
                "ceiling_area",
            }
            if any(family not in supported for family, _ in family_runs):
                # Measured opening axes are explicitly engineering-only.
                # Their existence must not mint a customer permission or be
                # silently dropped from the exact combined source seal.
                raise ValueError("source-only family has no commercial projector")
            project_rows = []
            if floor_quantities:
                summary["full_project_customer_first_gate"] = "FLOOR_AREA_CUSTOMER_PROJECTION"
                project_rows.extend(project_live_floor_area_customer_rows(
                    claim, workspace_id=workspace_id, project_id=project_id,
                ))
            if opening_area_quantities or opening_count_quantities:
                summary["full_project_customer_first_gate"] = "OPENING_CUSTOMER_PROJECTION"
                project_rows.extend(project_live_opening_customer_rows(
                    claim, workspace_id=workspace_id, project_id=project_id,
                    **opening_replay_options,
                ))
            if floor_finish_quantities:
                summary["full_project_customer_first_gate"] = "FLOOR_FINISH_CUSTOMER_UNVERIFIED"
                if verified_floor_finish_customer_rows is None:
                    raise ValueError("floor-finish family customer projection unverified")
                project_rows.extend(verified_floor_finish_customer_rows)
            if wall_finish_quantities:
                summary["full_project_customer_first_gate"] = "WALL_FINISH_CUSTOMER_UNVERIFIED"
                if verified_wall_finish_customer_rows is None:
                    raise ValueError("wall-finish family customer projection unverified")
                project_rows.extend(verified_wall_finish_customer_rows)
            if ceiling_quantities:
                summary["full_project_customer_first_gate"] = "CEILING_CUSTOMER_UNVERIFIED"
                if verified_ceiling_customer_rows is None:
                    raise ValueError("ceiling family customer projection unverified")
                project_rows.extend(verified_ceiling_customer_rows)
            summary["full_project_customer_first_gate"] = "EXACT_SEALED_PROJECT_CUSTOMER_BIJECTION"
            verified = verify_sealed_customer_output(combined, project_rows)
            project_ids = {q.quantity_id for q in combined.quantities}
            if (len(project_ids) != len(combined.quantities)
                    or len(project_rows) != len(project_ids)
                    or verified.customer_row_count != len(project_ids)
                    or set(verified.verified_quantity_ids) != project_ids):
                raise ValueError("complete project customer quantity bijection unavailable")
            verified_partial_customer_rows = tuple(project_rows)
            summary["full_project_customer_first_gate"] = "PROJECT_VERIFIED"
        except Exception as exc:
            # Preserve independently genuine source/family receipts for review.
            # Do not publish an incomplete whole-project customer artifact,
            # alter source reason codes, or promote any missing authority.
            summary["full_project_customer_error_type"] = type(exc).__name__

    # Surfaces-only handoff may customer-verify the exact sealed surface union
    # (floor/wall/ceiling finishes) without claiming openings or frozen score.
    if (
        combined is not None
        and clean_family_group == "surfaces"
        and (registered_source_slots or wall_surface_quantities)
        and verified_partial_customer_rows is None
    ):
        try:
            surface_families = {
                family for family, _ in family_runs
            }
            allowed = {
                "floor_finish_area",
                "wall_finish_area",
                "ceiling_area",
                "wall_net_area",
                "floor_area",
            }
            if not surface_families or any(
                family not in allowed for family in surface_families
            ):
                raise ValueError("surfaces handoff includes non-surface family")
            project_rows = []
            if floor_quantities:
                project_rows.extend(project_live_floor_area_customer_rows(
                    claim, workspace_id=workspace_id, project_id=project_id,
                ))
            if floor_finish_quantities:
                if verified_floor_finish_customer_rows is None:
                    raise ValueError("floor-finish family customer projection unverified")
                project_rows.extend(verified_floor_finish_customer_rows)
            if wall_finish_quantities:
                if verified_wall_finish_customer_rows is None:
                    raise ValueError("wall-finish family customer projection unverified")
                project_rows.extend(verified_wall_finish_customer_rows)
            if ceiling_quantities:
                if verified_ceiling_customer_rows is None:
                    raise ValueError("ceiling family customer projection unverified")
                project_rows.extend(verified_ceiling_customer_rows)
            if wall_surface_quantities:
                from pb_live_external_wall_surface_area_quantity_publication import project_live_per_wall_surface_review_rows
                project_rows.extend(project_live_per_wall_surface_review_rows(
                    wall_publication, workspace_id=workspace_id, project_id=project_id,
                ))
            verified = verify_sealed_customer_output(combined, project_rows)
            project_ids = {q.quantity_id for q in combined.quantities}
            if (
                len(project_ids) != len(combined.quantities)
                or len(project_rows) != len(project_ids)
                or verified.customer_row_count != len(project_ids)
                or set(verified.verified_quantity_ids) != project_ids
            ):
                raise ValueError("surfaces customer quantity bijection unavailable")
            verified_partial_customer_rows = tuple(project_rows)
            summary["full_project_customer_first_gate"] = "SURFACES_VERIFIED"
        except Exception as exc:
            summary["full_project_customer_error_type"] = type(exc).__name__
            summary["full_project_customer_first_gate"] = (
                f"SURFACES_CUSTOMER_UNVERIFIED:{type(exc).__name__}"
            )

    stage_started = _runtime_checkpoint(stage_started, "customer_verification")
    if quantity_checkpoint is not None:
        try:
            checkpoint_opening_boxes = (_issued_opening_boxes(claim, family_runs)
                                        if layered_building_ceiling_totals else {})
        except (TypeError, ValueError, AttributeError, OverflowError):
            # Restart assistance must never interrupt normal publication.
            quantity_checkpoint = None
    if quantity_checkpoint is not None:
        save_verified_quantity_checkpoint(
            quantity_checkpoint, summary=summary, family_runs=family_runs, combined=combined,
            rows=verified_partial_customer_rows,
            issued_opening_boxes=checkpoint_opening_boxes,
            family_rows={"verified_ceiling_customer_rows": verified_ceiling_customer_rows,
                         "verified_floor_finish_customer_rows": verified_floor_finish_customer_rows,
                         "verified_wall_finish_customer_rows": verified_wall_finish_customer_rows},
        )
    if (layered_plan_publication and clean_family_group == "all" and not floor_finish_family_abstained
            and not summary.get("registered_source_family_failures")
            and owner_door_height_approvals is None and not owner_door_approvals_template):
        # The owner door lanes replay and compare the live opening rows, so they keep them.
        adopted = _adopt_layered_plan_publication(
            summary, pdf_path=pdf_path, output_dir=output_dir, project_id=project_id, workspace_id=workspace_id,
            source_sha256=source_sha256, family_runs=family_runs, combined=combined,
            customer_rows=verified_partial_customer_rows, building_ceiling_totals=layered_building_ceiling_totals)
        if adopted is not None:
            family_runs, combined, verified_partial_customer_rows, by_family = adopted
            verified_floor_finish_customer_rows = by_family["floor_finish_area"]
            verified_wall_finish_customer_rows = by_family["wall_finish_area"]
            verified_ceiling_customer_rows = by_family["ceiling_area"]
        elif layered_building_ceiling_totals:
            added = _add_chain_room_ceilings(
                summary, pdf_path=pdf_path, output_dir=output_dir, project_id=project_id, workspace_id=workspace_id,
                source_sha256=source_sha256, family_runs=family_runs, customer_rows=verified_partial_customer_rows)
            if added is not None:
                (family_runs, combined, verified_partial_customer_rows, verified_ceiling_customer_rows,
                 chain_floor_rows) = added
                verified_floor_finish_customer_rows = chain_floor_rows or verified_floor_finish_customer_rows
    if layered_building_ceiling_totals and clean_family_group in {"all", "core"} and combined is not None:
        added = _add_drawn_openings(
            summary, claim=claim, pdf_path=pdf_path, output_dir=output_dir, project_id=project_id,
            workspace_id=workspace_id, source_sha256=source_sha256, family_runs=family_runs,
            customer_rows=verified_partial_customer_rows,
            existing_opening_boxes=({} if summary.get("layered_plan_publication", {}).get("adopted") else None))
        if added is not None:
            family_runs, combined, verified_partial_customer_rows = added
    if (chain_room_areas and clean_family_group == "all" and not floor_finish_family_abstained
            and not summary.get("registered_source_family_failures") and combined is not None):
        added = _adopt_chain_room_publication(
            summary, pdf_path=pdf_path, output_dir=output_dir, project_id=project_id, workspace_id=workspace_id,
            source_sha256=source_sha256, family_runs=family_runs, combined=combined,
            customer_rows=verified_partial_customer_rows)
        if added is not None:
            family_runs, combined, verified_partial_customer_rows, by_family = added
            verified_floor_finish_customer_rows = by_family["floor_finish_area"]
            verified_wall_finish_customer_rows = by_family["wall_finish_area"]
            verified_ceiling_customer_rows = by_family["ceiling_area"]
    _publish_source_measurement_artifacts(
        summary=summary, output_dir=output_dir, family_runs=family_runs, combined=combined,
        project_id=project_id, clean_family_group=clean_family_group,
        floor_finish_family_abstained=floor_finish_family_abstained,
        verified_floor_area_family_only=verified_floor_area_family_only,
        workspace_id=workspace_id, source_sha256=source_sha256,
        verified_ceiling_customer_rows=verified_ceiling_customer_rows,
        verified_floor_finish_customer_rows=verified_floor_finish_customer_rows,
        verified_wall_finish_customer_rows=verified_wall_finish_customer_rows,
        verified_partial_customer_rows=verified_partial_customer_rows,
    )
    if owner_door_height_approvals is not None:
        # Additive estimator-review lane: runs only after every other output is
        # final, writes only below owner_door_review/, and cannot change any
        # family run, the combined run, customer rows, claim or project status.
        _run_owner_door_review_lane(
            summary,
            output_dir,
            owner_door_height_approvals,
            pdf_path=pdf_path,
            claim=claim,
            workspace_id=workspace_id,
            project_id=project_id,
            source_sha256=source_sha256,
            page_count=page_count,
            pages=claim_execution_pages,
            topology_pages=(topology_pages if topology_restricted else None),
            room_area_support_pages=execution_room_support_pages,
            single_width_uniform_page_door_height_shadow=single_width_uniform_page_door_height_shadow,
            native_text_kwargs={
                **({"source_native_finish_text_shadow": True}
                   if source_native_finish_text_shadow else {}),
                **({"source_glyph_ledger_text_trust": True}
                   if source_glyph_ledger_text_trust else {}),
            },
        )
    if owner_door_approvals_template:
        # Same isolation as the review lane: after every other output is final,
        # one file below owner_door_review/, no effect on any other output.
        _run_owner_door_approvals_template_lane(
            summary,
            output_dir,
            pdf_path=pdf_path,
            claim=claim,
            source_sha256=source_sha256,
            page_count=page_count,
            pages=claim_execution_pages,
            topology_pages=(topology_pages if topology_restricted else None),
            room_area_support_pages=execution_room_support_pages,
            single_width_uniform_page_door_height_shadow=single_width_uniform_page_door_height_shadow,
            native_text_kwargs={
                **({"source_native_finish_text_shadow": True}
                   if source_native_finish_text_shadow else {}),
                **({"source_glyph_ledger_text_trust": True}
                   if source_glyph_ledger_text_trust else {}),
            },
        )
    _write_json(output_dir / "production_summary.json", summary)
    _runtime_checkpoint(stage_started, "publish_and_review")
    return summary


def _owner_door_review_pending_summary(approvals: Any) -> dict[str, Any]:
    """Summary block of the optional owner door review lane before it has run."""
    from pb_owner_door_review_handoff import GATE_NOT_RUN

    return {
        "enabled": True,
        "approvals_file_sha256": approvals.file_sha256,
        "approval_count": len(approvals.records),
        "approval_pages": list(approvals.pages),
        "first_gate": GATE_NOT_RUN,
        "candidate_count": 0,
        "withheld_counts": {},
        "unused_approval_count": 0,
        "approval_pages_out_of_scope": [],
        "review_run_id": None,
        "review_run_file": None,
        "review_rows_file": None,
        "review_row_count": 0,
        "included_in_combined_run": False,
        "benchmark_score_granted": False,
    }


def _run_owner_door_review_lane(
    summary: dict[str, Any],
    output_dir: Path,
    approvals: Any,
    *,
    pdf_path: Path,
    **step_kwargs: Any,
) -> None:
    """Optional estimator-review rows for owner-approved doors (origin AI, "To review", all commercial gates closed).

    A failure here is recorded as a gate and never changes another output or the project status; rows are reported only
    when the sealed review run verified against them.
    """
    from pb_owner_door_review_handoff import (
        GATE_VERIFIED,
        REVIEW_DIRNAME,
        REVIEW_ROWS_FILENAME,
        REVIEW_RUN_FILENAME,
        run_owner_door_review_step,
    )

    lane = summary["owner_door_review"]
    review_dir = output_dir / REVIEW_DIRNAME
    written: list[Path] = []
    try:
        outcome = run_owner_door_review_step(pdf_path, approvals=approvals, **step_kwargs)
        lane["candidate_count"] = int(outcome.candidate_count)
        lane["withheld_counts"] = dict(outcome.withheld_counts)
        lane["unused_approval_count"] = int(outcome.unused_approval_count)
        lane["approval_pages_out_of_scope"] = list(outcome.approval_pages_out_of_scope)
        if outcome.gate == GATE_VERIFIED:
            run_text = outcome.run.to_json()
            rows = list(outcome.rows)
            run_path = review_dir / REVIEW_RUN_FILENAME
            rows_path = review_dir / REVIEW_ROWS_FILENAME
            written.append(run_path)
            _write_text_atomic(run_path, run_text)
            written.append(rows_path)
            _write_json(rows_path, rows)
            lane["review_run_id"] = outcome.run.run_id
            lane["review_run_file"] = str(run_path)
            lane["review_rows_file"] = str(rows_path)
            lane["review_row_count"] = len(rows)
        lane["first_gate"] = outcome.gate
    except Exception as exc:
        for stale in written:
            stale.unlink(missing_ok=True)
        try:
            review_dir.rmdir()
        except OSError:
            pass
        lane["first_gate"] = f"OWNER_DOOR_REVIEW_UNVERIFIED:{type(exc).__name__}"


def _owner_door_template_pending_summary() -> dict[str, Any]:
    """Summary block of the optional approvals-template export before it has run."""
    from pb_owner_door_review_handoff import GATE_TEMPLATE_NOT_RUN

    return {
        "enabled": True,
        "first_gate": GATE_TEMPLATE_NOT_RUN,
        "door_count": 0,
        "pages": [],
        "template_file": None,
        "template_file_sha256": None,
        "authority_granted": False,
        "included_in_combined_run": False,
        "benchmark_score_granted": False,
    }


def _run_owner_door_approvals_template_lane(
    summary: dict[str, Any],
    output_dir: Path,
    *,
    pdf_path: Path,
    **step_kwargs: Any,
) -> None:
    """Write an approvals file with every owner field blank, for the owner to fill in (no value is produced here).

    The loader refuses the file until each kept entry has a height, a named approver and a dated approval. A failure is
    recorded as a gate and never changes another output or the project status.
    """
    from pb_owner_door_review_handoff import (
        GATE_TEMPLATE_READY,
        REVIEW_DIRNAME,
        TEMPLATE_FILENAME,
        run_owner_door_approvals_template_step,
    )

    lane = summary["owner_door_approvals_template"]
    review_dir = output_dir / REVIEW_DIRNAME
    written: list[Path] = []
    try:
        outcome = run_owner_door_approvals_template_step(pdf_path, **step_kwargs)
        if outcome.gate == GATE_TEMPLATE_READY:
            path = review_dir / TEMPLATE_FILENAME
            written.append(path)
            _write_text_atomic(path, json.dumps(outcome.document, indent=2, sort_keys=True) + "\n")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            lane["template_file"] = str(path)
            lane["template_file_sha256"] = digest
            lane["door_count"] = int(outcome.door_count)
            lane["pages"] = list(outcome.pages)
        lane["first_gate"] = outcome.gate
    except Exception as exc:
        for stale in written:
            stale.unlink(missing_ok=True)
        try:
            review_dir.rmdir()
        except OSError:
            pass
        lane["first_gate"] = f"OWNER_DOOR_APPROVALS_TEMPLATE_UNVERIFIED:{type(exc).__name__}"



_CYCLIC_GC_MODES = ("default", "disabled", "staged")
_ACTIVE_CYCLIC_GC_MODE = "default"
_SETTLED_HEAP_ACTIVE = False


def _cyclic_gc_mode() -> str:
    """PB_CYCLIC_GC_MODE: staged, disabled, or default (collector untouched; default mode)."""
    if os.environ.get("PB_KEEP_CYCLIC_GC") == "1":
        return "default"
    mode = os.environ.get("PB_CYCLIC_GC_MODE", "").strip().lower()
    # A single physical-claim stage can run for minutes and allocate many
    # cyclic objects before reaching its first explicit stage boundary.
    # Prefer automatic reclamation unless staged collection is opted into.
    return mode if mode in _CYCLIC_GC_MODES else "default"


def _settle_heap() -> None:
    """Reclaim what the last step left behind, then set what is alive aside (default regime only)."""
    if _SETTLED_HEAP_ACTIVE:
        gc.collect()
        gc.freeze()


def _gc_stage_boundary() -> None:
    """After a major stage, reclaim its cyclic garbage (in the disabled regime nothing is reclaimed)."""
    if _ACTIVE_CYCLIC_GC_MODE == "staged":
        gc.collect()
    elif _SETTLED_HEAP_ACTIVE:
        gc.unfreeze()
        _settle_heap()


@contextlib.contextmanager
def _bulk_source_gc_regime():
    """Pause the cyclic garbage collector while one source run builds its record stores.

    A complete project run keeps millions of small acyclic objects alive (observation
    records, store keys, cached verification tuples) and allocates millions more. With
    the collector enabled every young and full collection re-traverses them: 22% of a
    Q5446 pages 1-3 run (25 full collections, 22 s of 146 s) and 9% of a 3Laurel page 3
    run, without affecting any result. Reference counting still frees acyclic garbage
    immediately. Modes (PB_CYCLIC_GC_MODE): staged (opt-in) pauses the collector for the
    run and collects once after each major stage so cyclic garbage cannot pile up across
    stages; disabled pauses it for the whole run (same CPU saving, but ~1 GB more peak
    memory in the complete 3Laurel handoff); default leaves the collector running with its
    own thresholds and sets aside what it found alive (see survivors_set_aside), so it
    walks new objects only (PB_KEEP_CYCLIC_GC=1 turns that off too). The collector is
    re-enabled, and the records handed back to it, on exit, also on error.
    """
    global _ACTIVE_CYCLIC_GC_MODE, _SETTLED_HEAP_ACTIVE
    mode = _cyclic_gc_mode()
    if os.environ.get("PB_KEEP_CYCLIC_GC") == "1" or not gc.isenabled():
        yield
        return
    if mode == "default":
        if _SETTLED_HEAP_ACTIVE:
            yield
            return
        _SETTLED_HEAP_ACTIVE = True
        try:
            with survivors_set_aside():
                yield
        finally:
            _SETTLED_HEAP_ACTIVE = False
        return
    previous_mode = _ACTIVE_CYCLIC_GC_MODE
    _ACTIVE_CYCLIC_GC_MODE = mode
    gc.disable()
    try:
        yield
    finally:
        _ACTIVE_CYCLIC_GC_MODE = previous_mode
        gc.enable()


def generate_project_handoff(
    *,
    pdf_path: Path,
    project_id: str,
    workspace_id: int,
    output_dir: Path,
    family_group: str = "all",
    source_plan_page_index: Optional[int] = None,
    source_native_finish_text_shadow: bool = False,
    source_glyph_ledger_text_trust: bool = False,
    viewport_wall_identity_links: bool = True,
    owner_door_height_approvals_file: Optional[Path] = None,
    owner_door_approvals_template: bool = False,
    opening_reconciliation: str = "off",
    layered_plan_measurement: bool = False,
    layered_plan_publication: bool = True,
    layered_building_ceiling_totals: bool = True,
    chain_room_areas: bool = True,
    source_grid_local_lattice_shadow: bool = False,
) -> dict[str, Any]:
    """Serialize one source run per output directory without trusting stale seals.

    The exclusive lock is an execution guard, not source authenticity proof.
    A process killed without cleanup leaves a lock: use a NEW output directory
    rather than pretending a possibly partial run was completed.
    """
    # Bad source inputs never create directories or lock files.
    clean_family_group = _validate_source_handoff_inputs(
        pdf_path, project_id, workspace_id, family_group,
    )
    if type(source_native_finish_text_shadow) is not bool:
        raise ValueError("source_native_finish_text_shadow must be an explicit boolean")
    if type(source_glyph_ledger_text_trust) is not bool:
        raise ValueError("source_glyph_ledger_text_trust must be an explicit boolean")
    if type(viewport_wall_identity_links) is not bool:
        raise ValueError("viewport_wall_identity_links must be an explicit boolean")
    if type(owner_door_approvals_template) is not bool:
        raise ValueError("owner_door_approvals_template must be an explicit boolean")
    if opening_reconciliation not in {"off", "report", "apply", "apply-with-dimensions"}:
        raise ValueError("opening_reconciliation must be off, report, apply or apply-with-dimensions")
    if opening_reconciliation != "off" and clean_family_group not in {"all", "core"}:
        raise ValueError("opening reconciliation requires family_group all or core")
    if layered_plan_measurement and clean_family_group not in {"all", "core"}:
        raise ValueError("layered plan measurement requires family_group all or core")
    if opening_reconciliation.startswith("apply") and (
            owner_door_height_approvals_file is not None or owner_door_approvals_template):
        # The owner door lanes compare against the unreconciled claim they replay.
        raise ValueError("applied opening reconciliation and the owner door lanes are mutually exclusive")
    if owner_door_approvals_template:
        # Optional, default off: a blank approvals file for the owner to fill in.
        if clean_family_group not in {"all", "core"}:
            raise ValueError("owner door approvals template requires family_group all or core")
        if owner_door_height_approvals_file is not None:
            raise ValueError("owner door approvals template and owner door height approvals are mutually exclusive")
    owner_door_height_approvals = None
    if owner_door_height_approvals_file is not None:
        # Optional, default off. Opening families only; the file is bound to this
        # exact document and validated before any directory or lock exists.
        if clean_family_group not in {"all", "core"}:
            raise ValueError("owner door height approvals require family_group all or core")
        from pb_owner_door_review_handoff import load_owner_door_height_approvals

        owner_door_height_approvals = load_owner_door_height_approvals(
            owner_door_height_approvals_file, source_sha256=_sha256(pdf_path),
        )
    if output_dir.is_symlink():
        raise FileExistsError("output directory cannot be a symlink")
    output_dir.mkdir(parents=True, exist_ok=True)
    lock_path = output_dir / ".source_closed_handoff.lock"
    # O_EXCL fails closed on concurrent writers, symlinks and stale crash locks.
    descriptor = os.open(
        lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600,
    )
    try:
        from pb_canonical_source_trace_runtime import canonical_trace_reuse_scope
        with _bulk_source_gc_regime(), _profile_source_handoff(), canonical_trace_reuse_scope():
            return _generate_project_handoff_locked(
                pdf_path=pdf_path,
                project_id=project_id,
                workspace_id=workspace_id,
                output_dir=output_dir,
                family_group=family_group,
                source_plan_page_index=source_plan_page_index,
                **({"source_native_finish_text_shadow": True}
                   if source_native_finish_text_shadow else {}),
                **({"source_glyph_ledger_text_trust": True}
                   if source_glyph_ledger_text_trust else {}),
                viewport_wall_identity_links=viewport_wall_identity_links,
                **({"owner_door_height_approvals": owner_door_height_approvals}
                   if owner_door_height_approvals is not None else {}),
                **({"owner_door_approvals_template": True}
                   if owner_door_approvals_template else {}),
                **({"opening_reconciliation": opening_reconciliation}
                   if opening_reconciliation != "off" else {}),
                **({"layered_plan_measurement": True} if layered_plan_measurement else {}),
                **({} if layered_plan_publication else {"layered_plan_publication": False}),
                layered_building_ceiling_totals=layered_building_ceiling_totals,
                chain_room_areas=chain_room_areas,
                **({"source_grid_local_lattice_shadow": True} if source_grid_local_lattice_shadow else {}),
            )
    finally:
        os.close(descriptor)
        lock_path.unlink(missing_ok=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate source-closed production handoff JSON."
    )
    parser.add_argument("--pdf", required=True, type=Path)
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--workspace-id", type=int, default=1)
    parser.add_argument(
        "--family-group",
        choices=("all", "core", "surfaces", "floor_area"),
        default="all",
        help=(
            "Families to seal: all=current behavior, "
            "core=opening area/count only, surfaces=floor/ceiling only, "
            "floor_area=source-owned floor areas only"
        ),
    )
    parser.add_argument("--source-plan-page-index", type=int, default=None,
                        help="0-based original page; source-positive FLOOR_PLAN required")
    parser.add_argument(
        "--source-native-finish-text-shadow", action="store_true",
        help=(
            "Opt in to the merged original-PDF source-byte/ToUnicode/symbol-GID "
            "text proof (needs fontTools; default off, grants no quantity)"
        ),
    )
    parser.add_argument(
        "--source-glyph-ledger-text-trust", action="store_true",
        help=(
            "Opt in to trusting words blocked only by the glyph proof, through sealed "
            "raster corroboration plus verified glyph mappings (needs an OCR backend; "
            "default off, grants no quantity)"
        ),
    )
    parser.add_argument(
        "--viewport-wall-identity-links", action=argparse.BooleanOptionalAction, default=True,
        help="Link identical original viewport/page wall primitives; default on; grants no finished-face authority",
    )
    parser.add_argument(
        "--owner-door-height-approvals", type=Path, default=None,
        help=(
            "Opt in to estimator-review rows for owner-approved door heights from an explicit approvals "
            "file bound to this PDF (family group all or core; default off). Writes only below "
            "owner_door_review/; never changes a family run, the combined run, customer rows or the status"
        ),
    )
    parser.add_argument(
        "--write-owner-door-approvals-template", action="store_true",
        help=(
            "Opt in to writing owner_door_review/owner_door_height_approvals_template.json: every door opening that "
            "could be approved, with height, approver and date left blank for the owner to fill in (family group all "
            "or core; default off; excludes --owner-door-height-approvals; produces no value and grants no authority)"
        ),
    )
    parser.add_argument(
        "--layered-plan-measurement", action="store_true",
        help="Review only: also measure walls, openings, rooms and wall faces from a plan's named wall layers and "
             "printed sizes, and answer every unresolved wall candidate. Needs family group all or core.")
    parser.add_argument(
        "--layered-plan-publication", action=argparse.BooleanOptionalAction, default=True,
        help="Default on, family group all: when exactly one plan page measures from its named wall layers and the sheet's "
             "printed areas confirm it, that measurement is the customer list; the result it replaces is kept below "
             "superseded_by_layered_plan/. Every other drawing keeps its existing result.")
    parser.add_argument(
        "--source-grid-local-lattice-shadow", action="store_true",
        help="Default off. Shadow only: judge each floor-tile lattice by its own overlapping lines when deciding which "
             "drafting-grid lines may join cells of a split room name.")
    parser.add_argument(
        "--layered-building-ceiling-totals", action=argparse.BooleanOptionalAction, default=True,
        help="Default on (owner approved 13 Dec 2026, after GPT MAX verification; --no-layered-building-ceiling-totals "
             "turns it off). In that customer list, the flat ceilings of the rooms of one closed building outline become "
             "one row for that building (a room named GARAGE keeps its own row); every room keeps its own row when any "
             "room is not inside exactly one building outline. Every ceiling row carries the owner's 10 mm allowance past "
             "each wall face (perimeter x 10 mm), with the measured area beside it. Rooms sized by printed dimension "
             "chains get ceiling and floor rows, and openings drawn as plan symbols at a printed size that no issued "
             "opening covers get opening area rows.")
    parser.add_argument(
        "--chain-room-areas", action=argparse.BooleanOptionalAction, default=True,
        help="Default on (owner approved 12 Dec 2026; --no-chain-room-areas turns it off). Rooms the run has not published, measured on the floor finish sheet's outside dimension "
             "chain from wall face to wall face (figures between the two ticks added together), get a floor area row, "
             "a ceiling row when one reflected ceiling region covers them, and a floor finish row when one floor finish "
             "code is printed inside them. Nothing already published changes.")
    parser.add_argument(
        "--opening-reconciliation", choices=("off", "report", "apply", "apply-with-dimensions"), default="off",
        help=(
            "Compare each opening's drawn gap with its printed size (family group all or core). report writes "
            "opening_reconciliation.json only; apply also withdraws areas that repeat an opening already measured; "
            "apply-with-dimensions also seals the proven widths and heights, which have no customer projector yet, "
            "so that run has no whole-project customer list (default off: published rows stay exactly as before)"
        ),
    )
    parser.add_argument("--output-dir", required=True, type=Path)
    return parser


def main() -> int:
    args = _parser().parse_args()
    os.environ.setdefault("PB_SOURCE_HANDOFF_PROFILE", "resources")
    with source_run_workers(args.pdf) if args.pdf.is_file() else contextlib.nullcontext():
        summary = generate_project_handoff(
            pdf_path=args.pdf,
            project_id=args.project_id,
            workspace_id=args.workspace_id,
            output_dir=args.output_dir,
            family_group=args.family_group,
            source_plan_page_index=args.source_plan_page_index,
            **({"source_native_finish_text_shadow": True}
               if args.source_native_finish_text_shadow else {}),
            **({"source_glyph_ledger_text_trust": True}
               if args.source_glyph_ledger_text_trust else {}),
            viewport_wall_identity_links=args.viewport_wall_identity_links,
            **({"owner_door_height_approvals_file": args.owner_door_height_approvals}
               if args.owner_door_height_approvals is not None else {}),
            **({"owner_door_approvals_template": True}
               if args.write_owner_door_approvals_template else {}),
            **({"opening_reconciliation": args.opening_reconciliation}
               if args.opening_reconciliation != "off" else {}),
            **({"layered_plan_measurement": True} if args.layered_plan_measurement else {}),
            **({} if args.layered_plan_publication else {"layered_plan_publication": False}),
            layered_building_ceiling_totals=args.layered_building_ceiling_totals,
            chain_room_areas=args.chain_room_areas,
            **({"source_grid_local_lattice_shadow": True} if args.source_grid_local_lattice_shadow else {}),
        )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
