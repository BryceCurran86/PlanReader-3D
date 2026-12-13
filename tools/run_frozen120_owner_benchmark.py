"""Run the official four-project benchmark on this computer."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import nullcontext
import multiprocessing
from datetime import datetime, timezone
import json
from hashlib import file_digest, sha256
import re
import zipfile
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile
from time import perf_counter
from typing import Callable

from tools.gpt3_safe_original_report_output import preflight_new_diagnostic, publish_staged_file
from tools.report_gpt3_four_project_evidence import FROZEN_ROOT, main as report_evidence


_REPO = Path(__file__).resolve().parents[1]
_SETTINGS = ".planreader-benchmark.local.json"
_WINDOWS_ONLINE_CHECK = (
    "[Console]::WriteLine([int](@("
    "[System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | "
    "Where-Object { $_.NetworkInterfaceType -ne 'Loopback' "
    "-and $_.OperationalStatus -eq 'Up' }).Count -gt 0))"
)


def _require_local_offline() -> None:
    """Verify the local execution session is disconnected before extraction."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        raise ValueError("original-source benchmark execution is local only")
    if os.name == "nt":
        powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / (
            "System32/WindowsPowerShell/v1.0/powershell.exe"
        )
        result = subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-Command", _WINDOWS_ONLINE_CHECK],
            check=True, capture_output=True, text=True, timeout=15,
        )
        if result.stdout.strip() == "0":
            return
        if result.stdout.strip() != "1":
            raise ValueError("could not verify the local network state")
    else:
        interfaces = Path("/sys/class/net")
        if not interfaces.is_dir():
            raise ValueError("could not verify the local network state")
        if not any(
            dev.name != "lo" and int((dev / "flags").read_text(), 16) & 1
            for dev in interfaces.iterdir()
        ):
            return
    raise ValueError("original-source extraction requires a disconnected local session")


def _read_checkout_head() -> str:
    command = ["git", "-C", str(_REPO)]
    head = subprocess.check_output(
        [*command, "rev-parse", "--verify", "HEAD"], text=True, timeout=15,
    ).strip()
    status = subprocess.check_output(
        [*command, "status", "--porcelain", "--untracked-files=all"], text=True, timeout=15,
    )
    if status.strip():
        raise ValueError("benchmark checkout must be clean")
    return head


def _archive_entry_matches(local: Path, bundle: zipfile.ZipFile, entry: zipfile.ZipInfo) -> bool:
    """Compare exact bytes without retaining entire extracted and ZIP files."""
    with local.open("rb") as extracted, bundle.open(entry, "r") as archived:
        while True:
            left = extracted.read(1024 * 1024)
            right = archived.read(1024 * 1024)
            if left != right:
                return False
            if not left:
                return True


def _archive_identity(archive: Path, expected_sha256: str) -> str:
    """Bind an extracted, cache-free app tree to an independently pinned ZIP digest."""
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("expected archive SHA-256 must be 64 lowercase hex characters")
    with archive.open("rb") as stream:
        actual = sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            actual.update(chunk)
        if actual.hexdigest() != expected_sha256:
            raise ValueError("app archive SHA-256 mismatch")
        stream.seek(0)
        with zipfile.ZipFile(stream) as bundle:
            entries = [entry for entry in bundle.infolist() if not entry.is_dir()]
            roots = {entry.filename.split("/")[0] for entry in entries}
            if len(roots) != 1 or not entries:
                raise ValueError("app archive must have one top-level directory")
            expected = set()
            for entry in entries:
                parts = entry.filename.split("/")[1:]
                if (not parts or any(part in ("", ".", "..") or "\\" in part for part in parts)
                        or (entry.external_attr >> 16) & 0o170000 == 0o120000):
                    raise ValueError("unsafe app archive entry")
                relative = Path(*parts)
                if relative in expected or relative.is_absolute():
                    raise ValueError("duplicate or unsafe app archive entry")
                expected.add(relative)
                local = _REPO / relative
                if not local.is_file() or any(p.is_symlink() for p in (local, *local.parents) if p != _REPO.parent):
                    raise ValueError("app archive file missing or symbolic link")
                if not _archive_entry_matches(local, bundle, entry):
                    raise ValueError("extracted app differs from pinned archive")
            actual_files = {p.relative_to(_REPO) for p in _REPO.rglob("*") if p.is_file() or p.is_symlink()}
            if actual_files != expected:
                raise ValueError("unexpected files in extracted app; use a fresh tree and python -B")
            # ZIP comments are not proof of a Git commit. Record the digest instead.
            return "archive-sha256:" + expected_sha256


def _discover_directory(explicit: str | Path | None, candidates: list[Path], label: str) -> Path:
    if explicit is not None:
        return Path(explicit).expanduser()
    present = {p.expanduser().resolve() for p in candidates if p.is_dir() and not p.is_symlink()}
    if len(present) != 1:
        raise ValueError(f"{label}: {'multiple directories found; select one explicitly' if present else 'no directory found; stage the existing input bundle'}")
    return present.pop()


def _local_paths(args: argparse.Namespace) -> tuple[Path, Path, Path | None]:
    settings_path = args.config or _REPO / _SETTINGS
    if settings_path.is_file():
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        if type(settings) is not dict or any(
            name not in ("source_dir", "identity_map_dir", "run_root")
            or type(value) is not str or not value.strip()
            for name, value in settings.items()
        ):
            raise ValueError("invalid local benchmark configuration")
    elif args.config is not None:
        raise ValueError("local benchmark configuration file is unavailable")
    else:
        settings = {}

    bundle = getattr(args, "input_bundle", None) or os.getenv("PLANREADER_BENCHMARK_INPUT_BUNDLE")
    roots = [Path(bundle).expanduser()] if bundle else [_REPO.parent / "benchmark-inputs", Path.home() / "PlanReader" / "benchmark-inputs"]
    source_dir = _discover_directory(
        args.source_dir or settings.get("source_dir") or os.getenv("PLANREADER_PRIVATE_SOURCE_ROOT"),
        [*(root / "sources" for root in roots), *([] if bundle else [_REPO / "documents" / "sources"])], "original source directory",
    )
    identity_map_dir = _discover_directory(
        args.identity_map_dir or settings.get("identity_map_dir") or os.getenv("PLANREADER_IDENTITY_MAP_ROOT"),
        [root / "identity-maps" for root in roots], "independent identity map directory",
    )
    output_dir = args.output_dir
    if output_dir is None and not args.check_only:
        root = Path(settings.get("run_root") or Path.home() / "PlanReader" / "benchmark-runs")
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        output_dir = root / timestamp
    return Path(source_dir).expanduser(), Path(identity_map_dir).expanduser(), output_dir


def _check_local_ocr_runtime() -> None:
    """Fail before original extraction if the required local OCR is absent."""
    try:
        completed = subprocess.run(
            [sys.executable, "-B", "-m", "tools.check_frozen120_ocr_runtime"],
            cwd=_REPO, capture_output=True, text=True, timeout=120, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("local OCR readiness probe failed; check RapidOCR/ONNX Runtime") from exc
    if completed.returncode != 0:
        raise ValueError(
            "local OCR runtime not ready; while online install rapidocr and onnxruntime "
            "in this benchmark Python environment, run tools.check_frozen120_ocr_runtime, "
            "then disconnect before extraction"
        )


def _check_local_inputs(source_dir: Path, identity_map_dir: Path) -> dict:
    from tools.gpt3_owner_all_source_role_handoff import PROJECTS, original_roster

    count = sum(len(original_roster(project, source_dir.resolve())) for project in PROJECTS)
    if count != 10:
        raise ValueError("expected ten authentic frozen benchmark sources")
    for project in PROJECTS:
        identity_map = identity_map_dir / f"{project}.identity_map.json"
        if not identity_map.is_file() or identity_map.is_symlink():
            raise ValueError("a required local identity map is unavailable")
    from pb_source_bundle_inventory import verify_identity_map_bundle

    audit = verify_identity_map_bundle(
        suite_root=FROZEN_ROOT,
        identity_map_dir=identity_map_dir,
        require_all_source_hashes=True,
    )
    if audit.status != "ALL_MAPS_VALID" or audit.valid_project_count != len(PROJECTS):
        raise ValueError("frozen identity-map preflight rejected input: " +
                         ", ".join(audit.reason_codes))
    return {
        "source_files_verified": count,
        "identity_maps_present": len(PROJECTS),
        "identity_maps_valid": audit.valid_project_count,
        "identity_bindings": audit.total_bound_items,
        "denominator_items": audit.total_denominator_items,
        "identity_map_receipt_sha256": audit.receipt_sha256,
    }


def _score_run(source_dir: Path, identity_map_dir: Path, evidence_dir: Path, output_dir: Path) -> int:
    return report_evidence([
        "--source-dir", str(source_dir), "--sealed-dir", str(evidence_dir / "sealed"),
        "--identity-map-dir", str(identity_map_dir), "--customer-dir", str(evidence_dir / "customer"),
        "--output", str(output_dir / "frozen120_score.json"),
    ])


def _publish_project_evidence(role_dir: Path, sealed_path: Path, customer_path: Path) -> None:
    """Stage both receipts before exposing complete copies to the scorer."""
    copies = (
        (role_dir / "ALL_SOURCE_ROLES.sealed.json", sealed_path),
        (role_dir / "ALL_SOURCE_ROLES.customer_rows.json", customer_path),
    )
    _publish_receipt_pair(copies)


def _publish_receipt_pair(copies: tuple[tuple[Path, Path], ...]) -> None:
    staged: list[tuple[Path, Path]] = []
    published: list[tuple[Path, os.stat_result]] = []
    try:
        for source, target in copies:
            with NamedTemporaryFile(
                "wb", dir=target.parent, prefix=".replay-", suffix=".tmp", delete=False,
            ) as stream:
                staged.append((Path(stream.name), target))
                with source.open("rb") as receipt:
                    shutil.copyfileobj(receipt, stream)
                stream.flush()
                os.fsync(stream.fileno())
        for stage, target in staged:
            identity = stage.lstat()
            publish_staged_file(stage, target)
            published.append((target, identity))
    except BaseException:
        for target, identity in published:
            try:
                still_ours = os.path.samestat(target.lstat(), identity)
            except FileNotFoundError:
                continue
            if still_ours:
                target.unlink(missing_ok=True)
        raise
    finally:
        for stage, _ in staged:
            stage.unlink(missing_ok=True)


_ROLE_FAILURE_CODES = frozenset({
    "generic_role_source_scope_unverified", "original_role_signed_receipt_invalid",
    "original_role_seal_source_envelope_conflict", "role_seal_output_path_untrusted",
    "role_producer_no_sealable_result", "source_role_abstention_receipt_invalid",
    "role_producer_summary_missing", "role_producer_did_not_complete",
    "role_customer_output_invalid", "role_customer_output_unavailable",
})
_CUSTOMER_GATE_CODES = frozenset({
    "NO_SEALED_PROJECT", "FULL_PROJECT_FAMILY_SCOPE",
    "FLOOR_AREA_CUSTOMER_PROJECTION", "OPENING_CUSTOMER_PROJECTION",
    "FLOOR_FINISH_CUSTOMER_UNVERIFIED", "CEILING_CUSTOMER_UNVERIFIED",
    "EXACT_SEALED_PROJECT_CUSTOMER_BIJECTION", "PROJECT_VERIFIED", "UNAVAILABLE",
})


def _project_role_diagnostics(status: dict) -> dict:
    """Summarize safe role evidence, never copy source text, paths or quantities."""
    rows = status.get("roles")
    if type(rows) is not list:
        rows = []
    first_failure = None
    timings = []
    peaks = {"peak_working_set_kb": None, "peak_private_kb": None}
    min_free = None
    critical_memory = []
    stage_telemetry = []
    from tools.gpt3_owner_all_source_role_handoff import _safe_memory_diagnostics, _safe_stage_telemetry
    for index, row in enumerate(rows, 1):
        if type(row) is not dict:
            continue
        elapsed = row.get("elapsed_seconds")
        if type(elapsed) in (int, float) and 0 <= elapsed < float("inf"):
            timings.append({"role_index": index, "elapsed_seconds": elapsed,
                            "resumed": row.get("resumed") is True})
        usage = row.get("resource_usage")
        if type(usage) is dict:
            stages = _safe_stage_telemetry(usage.get("stage_telemetry"))
            if stages:
                stage_telemetry.append({"role_index": index, "resumed": row.get("resumed") is True,
                    "memory_semantics": "process_snapshot_at_stage_end_not_peak", "stages": stages})
            diag = _safe_memory_diagnostics(usage.get("memory_diagnostics"))
            if diag is not None:
                critical_memory.append({
                    "role_index": index,
                    "resumed": row.get("resumed") is True,
                    **diag,
                })
            for key in peaks:
                value = usage.get(key)
                if type(value) is int and value >= 0:
                    peaks[key] = value if peaks[key] is None else max(peaks[key], value)
            value = usage.get("min_system_free_commit_kb")
            if type(value) is int and value >= 0:
                min_free = value if min_free is None else min(min_free, value)
        if first_failure is None and row.get("customer_bijection_verified") is not True:
            first_failure = {"role_index": index}
            for key, allowed in (
                ("first_failure", _ROLE_FAILURE_CODES),
                ("customer_first_failure", _ROLE_FAILURE_CODES),
                ("full_project_customer_first_gate", _CUSTOMER_GATE_CODES),
            ):
                value = row.get(key)
                if type(value) is str and value in allowed:
                    first_failure[key] = value
            code = row.get("process_exit_code")
            if type(code) is int:
                first_failure["process_exit_code"] = code
    return {
        "reported_role_count": len(rows),
        "role_timings": timings,
        **({"role_stage_telemetry": stage_telemetry} if stage_telemetry else {}),
        **({"role_memory_diagnostics": critical_memory} if critical_memory else {}),
        "first_failed_role": first_failure,
        "role_process_resource_usage": {
            **peaks, "min_system_free_commit_kb": min_free,
        },
    }


def _produce_project(project: str, source_dir: Path, role_dir: Path, timeout_min: int, *,
                     viewport_wall_identity_links: bool = False, layered_building_ceiling_totals: bool = True,
                     chain_room_areas: bool = True, checkpoint_app_identity: str | None = None,
                     role_resume_from: tuple[Path, ...] = (), source_role_index: int | None = None) -> tuple[dict, dict]:
    """Run one isolated project; never publish benchmark evidence from a worker."""
    from tools.gpt3_owner_all_source_role_handoff import produce_all_source_roles

    started = perf_counter()
    started_utc = datetime.now(timezone.utc).isoformat()
    worker_pid = os.getpid()
    print(f"Starting original-source replay for {project} at {started_utc} (worker {worker_pid})", flush=True)
    status = {}
    try:
        status = produce_all_source_roles(
            project_id=project, source_dir=source_dir, output_dir=role_dir,
            timeout_min=timeout_min, record_native_source_input_coverage=True,
            source_native_finish_text_shadow=True, source_role_abstention_receipts=True,
            **({"checkpoint_app_identity": checkpoint_app_identity,
                "role_resume_from": tuple(root / "production" / project for root in role_resume_from
                                          if (root / "production" / project).exists()),
                "source_role_index": source_role_index} if checkpoint_app_identity is not None else {}),
            **({"viewport_wall_identity_links": True} if viewport_wall_identity_links else {}),
            layered_building_ceiling_totals=layered_building_ceiling_totals,
            chain_room_areas=chain_room_areas,
        )
        outcome = {"project_id": project, "status": status["status"],
                   **_project_role_diagnostics(status)}
        # Only carry the verified publication flags across the process boundary.
        status = {key: status.get(key) is True for key in (
            "native_source_input_coverage_verified",
            "source_role_coverage_verified",
            "customer_bijection_verified",
        )}
    except (OSError, TypeError, ValueError, RuntimeError) as exc:
        status = {}
        outcome = {"project_id": project, "status": "ROLE_REPLAY_FAILED",
                   "failure_type": type(exc).__name__}
    outcome.update(
        elapsed_seconds=round(perf_counter() - started, 3),
        started_utc=started_utc,
        finished_utc=datetime.now(timezone.utc).isoformat(),
        worker_pid=worker_pid,
    )
    return outcome, status


def _checkpoint_context(app_identity: str, identity_map_dir: Path, projects: tuple[str, ...], viewport_links: bool,
                        building_ceilings: bool = True, chain_rooms: bool = True) -> dict:
    return {
        "app_identity": app_identity,
        "publication_controls_schema": 2,
        "identity_maps": {p: _receipt_digest(identity_map_dir / f"{p}.identity_map.json") for p in projects},
        "viewport_wall_identity_links": viewport_links,
        "layered_building_ceiling_totals": building_ceilings,
        "chain_room_areas": chain_rooms,
    }


def _receipt_digest(path: Path) -> str:
    if not path.is_file() or path.is_symlink():
        raise ValueError("checkpoint evidence missing or symbolic link")
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _checkpoint_paths(root: Path, project: str) -> tuple[Path, Path]:
    return root / "sealed" / f"{project}.json", root / "customer" / f"{project}.customer_rows.json"


def _write_checkpoint(root: Path, project: str, context: dict, outcome: dict) -> None:
    paths = _checkpoint_paths(root, project)
    receipt = {"context": context, "project_id": project, "outcome": outcome,
               "sha256": [_receipt_digest(p) for p in paths]}
    target = root / "checkpoints" / f"{project}.json"
    with NamedTemporaryFile("w", encoding="utf-8", dir=target.parent, delete=False) as stream:
        staged = Path(stream.name)
        try:
            json.dump(receipt, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            staged.unlink(missing_ok=True)
            raise
    try:
        publish_staged_file(staged, target)
    finally:
        staged.unlink(missing_ok=True)


def _load_checkpoints(roots: tuple[Path, ...], projects: tuple[str, ...], context: dict) -> dict:
    result = {}
    for root in roots:
        if not root.is_dir() or any(p.is_symlink() for p in (root, *root.parents)):
            raise ValueError("checkpoint run directory unavailable")
        for project in projects:
            manifest = root / "checkpoints" / f"{project}.json"
            if not manifest.exists():
                continue
            if manifest.is_symlink() or manifest.parent.is_symlink():
                raise ValueError("checkpoint manifest is a symbolic link")
            receipt = json.loads(manifest.read_text(encoding="utf-8"))
            paths = _checkpoint_paths(root, project)
            if (receipt.get("context") != context or receipt.get("project_id") != project
                    or receipt.get("outcome", {}).get("project_id") != project
                    or receipt.get("outcome", {}).get("status") not in (
                        "ALL_ROLES_CLOSED_WITH_SOURCE_ABSTENTION_CUSTOMER_VERIFIED_V2_PENDING",
                        "ALL_ROLES_SEALED_CUSTOMER_VERIFIED_V2_PENDING",
                    )
                    or any(p.parent.is_symlink() for p in paths)
                    or receipt.get("sha256") != [_receipt_digest(p) for p in paths]):
                raise ValueError("checkpoint identity or receipt digest mismatch")
            if project in result:
                raise ValueError("duplicate project checkpoints")
            result[project] = (paths, receipt)
    return result


def _project_concurrency_diagnostics(fresh_outcomes: list[dict], requested_workers: int) -> dict:
    """Observe overlapping fresh project intervals; never count resumed receipts."""
    intervals = []
    invalid = 0
    for row in fresh_outcomes:
        pid = row.get("worker_pid")
        project = row.get("project_id")
        try:
            if type(pid) is not int or pid <= 0 or type(project) is not str:
                raise ValueError("missing worker identity")
            start = datetime.fromisoformat(row["started_utc"])
            end = datetime.fromisoformat(row["finished_utc"])
            if start.utcoffset() is None or end.utcoffset() is None or end < start:
                raise ValueError("invalid worker interval")
        except (KeyError, TypeError, ValueError, OverflowError):
            invalid += 1
            continue
        intervals.append((project, pid, start, end))

    overlapping_pairs = [
        [left[0], right[0]]
        for index, left in enumerate(intervals)
        for right in intervals[index + 1:]
        if left[0] != right[0] and left[1] != right[1]
        and max(left[2], right[2]) < min(left[3], right[3])
    ]
    return {
        "requested_workers": requested_workers,
        "fresh_project_count": len(fresh_outcomes),
        "valid_timing_count": len(intervals),
        "invalid_timing_count": invalid,
        "overlapping_project_pairs": overlapping_pairs,
        "two_worker_overlap_observed": (
            True if overlapping_pairs else
            None if invalid or len(intervals) < 2 else False
        ),
    }


def run_benchmark(
    *, source_dir: Path, identity_map_dir: Path, output_dir: Path, timeout_min: int,
    saved_run_dir: Path | None = None,
    check_execution: Callable[[], None] | None = None,
    project_workers: int = 1,
    app_identity: str | None = None,
    viewport_wall_identity_links: bool = False,
    layered_building_ceiling_totals: bool | None = None,
    chain_room_areas: bool | None = None,
    project: str | None = None,
    resume_from: tuple[Path, ...] = (),
    role_checkpoints: bool = False,
    role_resume_from: tuple[Path, ...] = (),
    source_role_index: int | None = None,
) -> int:
    """Run independent projects in a bounded worker pool, or re-score existing evidence."""
    if type(viewport_wall_identity_links) is not bool:
        raise ValueError("viewport_wall_identity_links must be an explicit boolean")
    if viewport_wall_identity_links and saved_run_dir is not None:
        raise ValueError("viewport wall identity links require fresh extraction")
    worker_options = {"viewport_wall_identity_links": True} if viewport_wall_identity_links else {}
    for name, mode in (("layered_building_ceiling_totals", layered_building_ceiling_totals),
                       ("chain_room_areas", chain_room_areas)):
        if mode is not None and type(mode) is not bool:
            raise ValueError(f"{name} must be a boolean or None")
        if mode is not None and saved_run_dir is not None:
            raise ValueError(f"{name} requires fresh extraction")
    # Resolve once: worker arguments, project checkpoints and source-role
    # checkpoints must describe the actual mode, not an omitted CLI switch.
    layered_building_ceiling_totals = layered_building_ceiling_totals is not False
    chain_room_areas = chain_room_areas is not False
    worker_options["layered_building_ceiling_totals"] = layered_building_ceiling_totals
    worker_options["chain_room_areas"] = chain_room_areas
    if type(role_checkpoints) is not bool:
        raise ValueError("role checkpoints require explicit boolean")
    if role_checkpoints or role_resume_from or source_role_index is not None:
        if not app_identity or saved_run_dir is not None:
            raise ValueError("role checkpoints require a pinned fresh app identity")
        if source_role_index is not None and (project is None or type(source_role_index) is not int or source_role_index < 1):
            raise ValueError("source role selection requires one project and a positive index")
        worker_options.update(checkpoint_app_identity=app_identity, role_resume_from=role_resume_from,
                              source_role_index=source_role_index)
        for root in role_resume_from:
            if not root.is_dir() or any(p.is_symlink() for p in (root, *root.parents)):
                raise ValueError("role checkpoint root unavailable")
    if type(project_workers) is not int or project_workers not in (1, 2):
        raise ValueError("project_workers must be 1 or 2")
    if saved_run_dir is not None and project_workers != 1:
        raise ValueError("parallel workers require a fresh extraction")
    if (project is not None or resume_from) and (saved_run_dir is not None or not app_identity):
        raise ValueError("project checkpoints require a pinned fresh app identity")
    if project is not None and project_workers != 1:
        raise ValueError("single-project mode requires one worker")
    source_dir = source_dir.resolve()
    identity_map_dir = identity_map_dir.resolve()
    preflight_new_diagnostic(
        output_dir, protected_roots=(source_dir, identity_map_dir, _REPO, saved_run_dir, *resume_from, *role_resume_from),
    )
    if saved_run_dir is not None:
        saved_run_dir = saved_run_dir.resolve()
        if not (saved_run_dir / "sealed").is_dir() or not (saved_run_dir / "customer").is_dir():
            raise ValueError("saved run directory must contain sealed and customer directories")
        return _score_run(source_dir, identity_map_dir, saved_run_dir, output_dir)

    from tools.gpt3_owner_all_source_role_handoff import (
        PROJECTS, original_roster,
    )

    rosters = [original_roster(project, source_dir) for project in PROJECTS]
    if sum(map(len, rosters)) != 10:
        raise ValueError("expected ten authentic frozen benchmark sources")
    if project is not None and project not in PROJECTS:
        raise ValueError("unknown benchmark project")
    selected = (project,) if project is not None else PROJECTS
    context = (_checkpoint_context(app_identity, identity_map_dir, PROJECTS, viewport_wall_identity_links,
                                   layered_building_ceiling_totals, chain_room_areas)
               if app_identity is not None else None)
    resumed = _load_checkpoints(resume_from, selected, context) if resume_from else {}
    output_dir.mkdir(parents=True, exist_ok=False)
    output_dir = output_dir.resolve()
    if app_identity is not None:
        (output_dir / "app_identity.json").write_text(json.dumps({"app_identity": app_identity}) + "\n", encoding="utf-8")
    sealed_dir = output_dir / "sealed"
    customer_dir = output_dir / "customer"
    sealed_dir.mkdir()
    customer_dir.mkdir()
    if context is not None:
        (output_dir / "checkpoints").mkdir()

    total_started = perf_counter()
    outcomes = []
    fresh_outcomes = []
    # PyMuPDF does not support concurrent threads. Spawn separate processes,
    # with at most two active projects; retain the serial default for low RAM.
    pool = (ProcessPoolExecutor(max_workers=project_workers,
                                mp_context=multiprocessing.get_context("spawn"))
            if project_workers > 1 else nullcontext(None))
    with pool as executor:
        # Submit all independent projects to the bounded pool so a free
        # worker can start the next one without waiting for its batch partner.
        # Only the parent publishes; report order remains frozen even when
        # a later project completes before an earlier one.
        jobs = {}
        if executor is not None:
            for project in selected:
                if project in resumed:
                    continue
                if check_execution is not None:
                    check_execution()
                jobs[project] = executor.submit(
                    _produce_project, project, source_dir,
                    output_dir / "production" / project, timeout_min,
                    **worker_options,
                )
        if executor is not None:
            from itertools import chain
            by_future = {future: name for name, future in jobs.items()}
            completion_order = chain((name for name in selected if name in resumed),
                                     (by_future[future] for future in as_completed(by_future)))
        else:
            completion_order = iter(selected)
        for project in completion_order:
            if check_execution is not None:
                check_execution()
            role_dir = output_dir / "production" / project
            if project in resumed:
                paths, checkpoint = resumed[project]
                outcome = dict(checkpoint["outcome"])
                status = {}
            else:
                outcome, status = (
                    jobs[project].result() if executor is not None
                    else _produce_project(project, source_dir, role_dir, timeout_min, **worker_options)
                )
            if check_execution is not None:
                check_execution()
            try:
                if context is not None and _checkpoint_context(
                    app_identity, identity_map_dir, PROJECTS, viewport_wall_identity_links,
                    layered_building_ceiling_totals, chain_room_areas,
                ) != context:
                    raise ValueError("identity maps changed during benchmark")
                if project in resumed:
                    if checkpoint["sha256"] != [_receipt_digest(p) for p in paths]:
                        raise ValueError("checkpoint receipt changed before reuse")
                    _publish_receipt_pair(tuple(zip(paths, _checkpoint_paths(output_dir, project), strict=True)))
                    if checkpoint["sha256"] != [_receipt_digest(p) for p in _checkpoint_paths(output_dir, project)]:
                        raise ValueError("checkpoint receipt changed during reuse")
                    _write_checkpoint(output_dir, project, context, outcome)
                elif (
                    status.get("native_source_input_coverage_verified") is True
                    and status.get("source_role_coverage_verified") is True
                    and status.get("customer_bijection_verified") is True
                ):
                    _publish_project_evidence(
                        role_dir, sealed_dir / f"{project}.json",
                        customer_dir / f"{project}.customer_rows.json",
                    )
                    if context is not None:
                        _write_checkpoint(output_dir, project, context, outcome)
            except (OSError, TypeError, ValueError, RuntimeError) as exc:
                if project in resumed or context is not None:
                    raise
                outcome.update(status="ROLE_REPLAY_FAILED", failure_type=type(exc).__name__)
            outcomes.append(outcome)
            outcomes.sort(key=lambda row: selected.index(row['project_id']))
            if project not in resumed:
                fresh_outcomes.append(outcome)
                fresh_outcomes.sort(key=lambda row: selected.index(row['project_id']))
            print(json.dumps(outcome, sort_keys=True), flush=True)
            status_path = output_dir / "attempt_status.json"
            staged = status_path.with_suffix(".tmp")
            staged.write_text(
                json.dumps({"projects": outcomes, "elapsed_seconds": round(perf_counter() - total_started, 3),
                            "project_concurrency": _project_concurrency_diagnostics(fresh_outcomes, project_workers)},
                           indent=2, sort_keys=True) + "\n", encoding="utf-8",
            )
            staged.replace(status_path)

    if check_execution is not None:
        check_execution()
    if source_role_index is not None:
        # Even a successful role shard cannot publish an official score.
        role_receipt = output_dir / "production" / selected[0] / ("source_role_%02d" % source_role_index) / "ROLE_CHECKPOINT.json"
        return 0 if role_receipt.is_file() else 2
    if len(selected) != len(PROJECTS):
        # A project shard is retention evidence only, not a frozen120 score.
        return 0 if (output_dir / "checkpoints" / f"{selected[0]}.json").is_file() else 2
    return _score_run(source_dir, identity_map_dir, output_dir, output_dir)


def _performance_acceptance(output_dir: Path, elapsed_seconds: float, score_rc: int) -> int:
    score_path = output_dir / "frozen120_score.json"
    score = json.loads(score_path.read_text(encoding="utf-8")) if score_path.is_file() else {}
    status_path = output_dir / "attempt_status.json"
    status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.is_file() else {}
    projects = status.get("projects", ())
    from tools.gpt3_owner_all_source_role_handoff import PROJECTS
    roles = sum(p.get("reported_role_count", 0) for p in projects)
    complete = (score_rc == 0 and score.get("publication_status") == "PUBLISHED"
                and score.get("frozen_denominator") == 120
                and score.get("independently_verified_execution_count") == len(PROJECTS)
                and len(projects) == len(PROJECTS)
                and {p.get("project_id") for p in projects} == set(PROJECTS)
                and roles == 10 and all(not p.get("first_failed_role") for p in projects))
    concurrency = status.get("project_concurrency", {})
    fresh = concurrency.get("fresh_project_count") == len(PROJECTS)
    within = 0 <= elapsed_seconds <= 900
    result = {"schema": "frozen120-performance-acceptance-v1",
              "elapsed_seconds": round(elapsed_seconds, 3), "maximum_seconds": 900,
              "complete_official_score": complete, "fresh_projects": fresh,
              "source_role_count": roles, "within_budget": within,
              "passed": bool(complete and fresh and within),
              "original_retention_and_live_acceptance_separate": True}
    with (output_dir / "performance_acceptance.json").open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write("\n")
    print(json.dumps(result, sort_keys=True), flush=True)
    return 0 if result["passed"] else 2


def main(argv: list[str] | None = None) -> int:
    acceptance_started = perf_counter()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", nargs="?", choices=("benchmark",), help=argparse.SUPPRESS)
    parser.add_argument("--config", type=Path, help="Local JSON settings file")
    parser.add_argument("--input-bundle", type=Path, help="Portable input root containing sources/ and identity-maps/")
    parser.add_argument("--app-archive", type=Path, help="Original app ZIP matching the fresh extracted tree")
    parser.add_argument("--archive-sha256", help="Independently pinned SHA-256 of the app ZIP")
    parser.add_argument("--linux-process-isolation", action="store_true", help="Deny network syscalls in the local Linux process tree")
    parser.add_argument("--source-dir", type=Path)
    parser.add_argument("--identity-map-dir", type=Path)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--check-only", action="store_true",
                        help="Verify the local original roster and map availability")
    parser.add_argument("--timeout-min", type=int, default=180,
                        help="Maximum extraction time per source document")
    parser.add_argument("--project-workers", type=int, choices=(1, 2), default=1,
                        help="Independent project processes (default 1; 2 needs sufficient RAM)")
    parser.add_argument("--saved-run-dir", type=Path,
                        help="Verify and re-score an existing sealed/customer run without extracting PDFs")
    parser.add_argument("--viewport-wall-identity-links", action="store_true",
                        help="Test exact source-owned viewport-to-page wall links")
    parser.add_argument("--layered-building-ceiling-totals", action=argparse.BooleanOptionalAction, default=None,
                        help="Fresh extraction defaults on: one ceiling row per building with the owner's 10 mm allowance. Explicit --no-layered-building-ceiling-totals preserves the old mode.")
    parser.add_argument("--chain-room-areas", action=argparse.BooleanOptionalAction, default=None,
                        help="Fresh extraction defaults on (owner approved 12 Dec 2026); "
                             "--no-chain-room-areas explicitly disables this publication path.")
    from tools.gpt3_owner_all_source_role_handoff import PROJECTS
    parser.add_argument("--project", choices=PROJECTS, help="Run one project and save verified receipts without scoring")
    parser.add_argument("--resume-from", type=Path, action="append", default=[],
                        help="Reuse verified project checkpoints from the same pinned app and identity maps")
    parser.add_argument("--role-checkpoints", action="store_true", help="Save verified source document checkpoints within projects")
    parser.add_argument("--role-resume-from", type=Path, action="append", default=[],
                        help="Reuse completed role checkpoints from earlier pinned runs")
    parser.add_argument("--source-role", type=int, help="Run one original document role (one-based); requires --project")
    parser.add_argument("--native-page-cache", type=Path,
                        help="Owner-private directory for authenticated raw page extraction checkpoints")
    parser.add_argument("--ocr-cache", type=Path, help="Private raw OCR cache on Windows or POSIX")
    parser.add_argument("--ocr-model-manifest", type=Path, help="Independently verified local OCR asset manifest")
    parser.add_argument("--ocr-model-manifest-sha256", help="Independent SHA-256 pin for OCR model manifest")
    parser.add_argument("--prewarm-native-page", type=int, action="append", default=[],
                        help="Prepare one original page (one-based), repeatable; no scoring")
    parser.add_argument("--prewarm-source-visibility", action="store_true",
                        help="Also prepare exact source visibility classifications for selected original pages")
    parser.add_argument("--acceptance-900s", action="store_true",
                        help="Require one fresh full official score in at most 900 seconds (including preflight and scoring)")
    args = parser.parse_args(argv)
    if args.acceptance_900s and (args.check_only or args.saved_run_dir or args.project
                                or args.resume_from or args.role_resume_from
                                or args.source_role is not None or args.prewarm_native_page):
        parser.error("900-second acceptance requires a fresh complete benchmark")
    ocr_options = (args.ocr_cache, args.ocr_model_manifest, args.ocr_model_manifest_sha256)
    if any(value is not None for value in ocr_options) and not all(value is not None for value in ocr_options):
        parser.error("--ocr-cache, --ocr-model-manifest and --ocr-model-manifest-sha256 must be supplied together")
    if args.ocr_cache is not None and (args.check_only or args.saved_run_dir is not None):
        parser.error("OCR checkpoints require fresh extraction mode")
    if args.prewarm_source_visibility and not args.prewarm_native_page:
        parser.error("--prewarm-source-visibility requires --prewarm-native-page")
    if args.prewarm_native_page and (args.project is None or args.source_role is None
            or args.native_page_cache is None or args.check_only or args.saved_run_dir is not None
            or args.resume_from or args.role_resume_from or args.project_workers != 1):
        parser.error("prewarming requires --project, --source-role, --native-page-cache and fresh serial mode")
    if args.native_page_cache is not None and (args.check_only or args.saved_run_dir is not None):
        parser.error("native page checkpoints require fresh extraction mode")
    if (args.role_checkpoints or args.role_resume_from or args.source_role is not None) and (args.check_only or args.saved_run_dir is not None):
        parser.error("role checkpoints require fresh extraction mode")
    if (args.project or args.resume_from) and (args.check_only or args.saved_run_dir is not None):
        parser.error("project checkpoints require fresh extraction mode")
    if args.viewport_wall_identity_links and (args.check_only or args.saved_run_dir is not None):
        parser.error("--viewport-wall-identity-links requires fresh extraction")
    if args.layered_building_ceiling_totals is not None and (args.check_only or args.saved_run_dir is not None):
        parser.error("--layered-building-ceiling-totals requires fresh extraction")
    if args.chain_room_areas is not None and (args.check_only or args.saved_run_dir is not None):
        parser.error("--chain-room-areas requires fresh extraction")
    if args.timeout_min < 1:
        parser.error("--timeout-min must be positive")
    if args.project_workers != 1 and (args.check_only or args.saved_run_dir is not None):
        parser.error("--project-workers requires fresh extraction")
    if args.check_only and args.saved_run_dir is not None:
        parser.error("--check-only and --saved-run-dir are mutually exclusive")
    if bool(args.app_archive) != bool(args.archive_sha256):
        parser.error("--app-archive and --archive-sha256 must be supplied together")
    try:
        source_dir, identity_map_dir, output_dir = _local_paths(args)
        if args.check_only:
            if args.app_archive is not None:
                _archive_identity(args.app_archive, args.archive_sha256)
            receipt = _check_local_inputs(source_dir, identity_map_dir)
            _check_local_ocr_runtime()
            print(json.dumps({**receipt, "local_ocr_runtime_verified": True}, sort_keys=True))
            return 0
        assert output_dir is not None
        if args.saved_run_dir is not None:
            return run_benchmark(
                source_dir=source_dir, identity_map_dir=identity_map_dir,
                output_dir=output_dir, timeout_min=args.timeout_min,
                saved_run_dir=args.saved_run_dir,
            )
        if args.linux_process_isolation:
            from tools.benchmark_process_isolation import install_network_denial, verify_network_denial
            install_network_denial()
            check_network = verify_network_denial
        else:
            check_network = _require_local_offline
        check_network()
        def execution_identity() -> str:
            if args.app_archive is not None:
                return _archive_identity(args.app_archive, args.archive_sha256)
            return _read_checkout_head()

        expected_head = execution_identity()

        def check_execution() -> None:
            check_network()
            if execution_identity() != expected_head:
                raise ValueError("benchmark app changed during execution")

        _check_local_inputs(source_dir, identity_map_dir)
        # Full Frozen120 includes source-owned OCR-dependent floor issuers.
        # Q5446-only execution must meet the same capability gate. Preserve
        # other focused diagnostic and saved-evidence workflows unchanged.
        if args.project is None or args.project == "au_qld_q5446_armstrong32_harlequin":
            _check_local_ocr_runtime()
            check_execution()
        print(f"Local benchmark app {expected_head}", flush=True)
        from pb_owner_native_page_checkpoint import native_page_checkpoint_scope, prewarm_native_pages
        from pb_private_ocr_checkpoint import ocr_checkpoint_scope
        with native_page_checkpoint_scope(
            args.native_page_cache, expected_head,
            protected_roots=(_REPO, source_dir, identity_map_dir, output_dir,
                             *args.resume_from, *args.role_resume_from),
        ), ocr_checkpoint_scope(
            args.ocr_cache, expected_head, model_manifest=args.ocr_model_manifest,
            manifest_sha256=args.ocr_model_manifest_sha256,
            protected_roots=(_REPO, source_dir, identity_map_dir, output_dir,
                             args.native_page_cache, *args.resume_from, *args.role_resume_from),
        ):
            if args.prewarm_native_page:
                from tools.gpt3_owner_all_source_role_handoff import original_roster
                roster = original_roster(args.project, source_dir)
                if not 1 <= args.source_role <= len(roster):
                    raise ValueError("source role index outside original roster")
                role = roster[args.source_role - 1]
                check_execution()
                receipt = prewarm_native_pages(
                    pdf_path=role["path"], source_sha256=role["sha256"],
                    page_count=role["page_count"], page_numbers=tuple(args.prewarm_native_page),
                    prepare_visibility=args.prewarm_source_visibility,
                )
                check_execution()
                print(json.dumps(receipt, sort_keys=True), flush=True)
                return 0
            effective_workers = args.project_workers
            if args.acceptance_900s:
                from pb_source_memory_budget import available_physical_bytes, admissible_project_workers
                available = available_physical_bytes()
                effective_workers = admissible_project_workers(args.project_workers, available, os.cpu_count())
                print(json.dumps({"requested_project_workers": args.project_workers,
                                  "admitted_project_workers": effective_workers,
                                  "available_physical_bytes": available}), flush=True)
            result = run_benchmark(
                source_dir=source_dir, identity_map_dir=identity_map_dir,
                output_dir=output_dir, timeout_min=args.timeout_min,
                check_execution=check_execution, app_identity=expected_head,
                project_workers=effective_workers,
                project=args.project, resume_from=tuple(args.resume_from),
                role_checkpoints=args.role_checkpoints, role_resume_from=tuple(args.role_resume_from),
                source_role_index=args.source_role,
                **({"viewport_wall_identity_links": True} if args.viewport_wall_identity_links else {}),
                layered_building_ceiling_totals=(args.layered_building_ceiling_totals is not False),
                chain_room_areas=(args.chain_room_areas is not False),
            )
            if args.acceptance_900s:
                return _performance_acceptance(output_dir, perf_counter() - acceptance_started, result)
            return result
    except (OSError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"Local benchmark could not run ({type(exc).__name__}).\n")
    except (TypeError, ValueError) as exc:
        parser.exit(2, f"Local benchmark could not run: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
