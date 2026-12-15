"""Read-only mass-validation call-site inventory; no source or quantity authority.

A static call site (even with a literal True option) is not proof it ran.
Runtime, original-source and live stages stay UNVERIFIED here; the existing
CI, source-closed handoff, Frozen120 and live validators supply those receipts.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Route:
    task: str
    label: str
    path: str
    caller: str
    callee: str
    flag: str | None = None


ROUTES = (
    Route("H35", "customer geometry entry", "pb_auto_geometry_v1219.py",
          "_try_physical_net_wall_rows", "collect_live_physical_net_wall_claim"),
    Route("H56", "customer native finish text", "pb_auto_geometry_v1219.py",
          "_try_physical_net_wall_rows", "collect_live_physical_net_wall_claim",
          "source_native_finish_text_shadow"),
    Route("H56", "benchmark native finish text", "tools/run_frozen120_owner_benchmark.py",
          "_produce_project", "produce_all_source_roles", "source_native_finish_text_shadow"),
    Route("H35", "public geometry wrapper", "pb_live_physical_net_wall_integration.py",
          "collect_live_physical_net_wall_claim", "_collect_live_physical_net_wall_claim"),
    Route("H56", "primary source producer", "pb_live_physical_net_wall_integration.py",
          "_collect_live_physical_net_wall_claim", "SourceVisibilityProducer"),
    Route("H56", "wall statement source producer", "pb_live_physical_net_wall_integration.py",
          "_collect_finished_face_statements", "SourceVisibilityProducer"),
    Route("H55", "customer section publication", "pb_auto_geometry_v1219.py",
          "_try_physical_net_wall_rows", "project_live_section_customer_output"),
    Route("H58", "canonical native preview", "pb_canonical_source_trace_runtime.py",
          "trace_canonical_source_page", "source_native_trace_preview"),
    Route("H51", "source exterior preflight", "pb_new_source_trace_preview.py",
          "source_native_trace_preview", "attempt_source_native_outer_wall_first"),
    Route("H52", "historical native barriers", "pb_new_source_trace_preview.py",
          "source_native_trace_preview", "retain_recovered_room_barriers"),
    Route("H68", "combined customer verification", "tools/gpt3_owner_all_source_role_handoff.py",
          "produce_all_source_roles", "verify_sealed_customer_output"),
)


def _nodes(node):
    """Visit lexical caller body, not functions or classes declared within it."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        yield child
        yield from _nodes(child)


def _callee(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _literal_true(node):
    return isinstance(node, ast.Constant) and node.value is True


def _flag_present(call, flag, nodes):
    for keyword in call.keywords:
        if keyword.arg == flag and _literal_true(keyword.value):
            return True
        if keyword.arg is None and isinstance(keyword.value, ast.Name):
            name = keyword.value.id
            # A unique literal dictionary initialization is only static evidence;
            # runtime mutation and conditional execution are not certified.
            values = []
            for node in nodes:
                if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                    if node.target.id == name:
                        values.append(node.value)
                if isinstance(node, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == name for t in node.targets
                ):
                    values.append(node.value)
            if len(values) != 1 or not isinstance(values[0], ast.Dict):
                continue
            entries = [(k, v) for k, v in zip(values[0].keys, values[0].values)
                       if isinstance(k, ast.Constant) and k.value == flag]
            if len(entries) == 1 and _literal_true(entries[0][1]):
                return True
    return False


def inspect_route(root: Path, route: Route) -> dict:
    result = {**asdict(route), "static": "MISSING", "call_lines": [],
              "runtime": "UNVERIFIED", "tested": "UNVERIFIED",
              "source_verified": "UNVERIFIED", "live_verified": "UNVERIFIED"}
    try:
        path = root / route.path
        if not path.resolve().is_relative_to(root.resolve()):
            raise ValueError("route outside checkout")
        data = path.read_bytes()
        result["file_sha256"] = hashlib.sha256(data).hexdigest()
        tree = ast.parse(data, filename=route.path)
        callers = [n for n in tree.body
                   if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                   and n.name == route.caller]
        if len(callers) != 1:
            result["reason"] = "caller_missing_or_ambiguous"
            return result
        nodes = tuple(_nodes(callers[0]))
        calls = [n for n in nodes if isinstance(n, ast.Call)
                 and _callee(n.func) == route.callee]
        if not calls:
            result["reason"] = "callsite_missing"
            return result
        result["call_lines"] = sorted(n.lineno for n in calls)
        if route.flag and not all(_flag_present(n, route.flag, nodes) for n in calls):
            result["reason"] = "literal_activation_not_found_at_all_callsites"
            return result
        result["static"] = "STATIC_PRESENT"
        result["reason"] = None
    except (OSError, SyntaxError, ValueError) as exc:
        result["reason"] = type(exc).__name__
    return result


def audit_tree(root: Path, routes=ROUTES) -> dict:
    items = [inspect_route(root, route) for route in routes]
    return {"schema": "planreader.mass_validation.wiring.v1", "routes": items,
            "static_present": sum(i["static"] == "STATIC_PRESENT" for i in items),
            "static_missing": sum(i["static"] != "STATIC_PRESENT" for i in items),
            "runtime_verified": False, "live_verified": False,
            "benchmark_score_granted": False, "commercial_promotion_granted": False}


def _git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def audit_exact_checkout(root: Path, expected_head: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{40}", expected_head):
        raise ValueError("full lowercase Git SHA required")
    root = root.resolve()
    if Path(_git(root, "rev-parse", "--show-toplevel")).resolve() != root:
        raise ValueError("repository root required")
    if _git(root, "rev-parse", "HEAD") != expected_head or _git(
        root, "status", "--porcelain", "--untracked-files=all"
    ):
        raise ValueError("checkout is dirty or not the pinned head")
    report = audit_tree(root)
    if _git(root, "rev-parse", "HEAD") != expected_head or _git(
        root, "status", "--porcelain", "--untracked-files=all"
    ):
        raise ValueError("checkout changed during audit")
    report["app_head"] = expected_head
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--expected-head", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.resolve().is_relative_to(args.repo.resolve()):
        parser.error("report must be outside checkout")
    report = audit_exact_checkout(args.repo, args.expected_head)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return int(report["static_missing"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
