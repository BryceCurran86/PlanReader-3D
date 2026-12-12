"""Dependency-free CI guard: original PlanReader trace UI and approved runner must stay canonical."""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _parse(root: Path, relative_path: str) -> ast.Module:
    return ast.parse((root / relative_path).read_text(encoding="utf-8-sig"))


def _function(module: ast.Module, name: str) -> ast.FunctionDef:
    functions = [
        node for node in ast.walk(module)
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    if len(functions) != 1:
        raise AssertionError(f"CANONICAL_TRACE_ROUTE_BLOCKED: expected one {name}")
    return functions[0]


def _calls(node: ast.AST) -> set[str]:
    return {
        n.func.id if isinstance(n.func, ast.Name) else n.func.attr
        for n in ast.walk(node) if isinstance(n, ast.Call)
        and isinstance(n.func, (ast.Name, ast.Attribute))
    }


# High-level production routes must consume the validated runtime. The final
# lower-level row remains the native exterior kernel used inside that runtime.
PRODUCTION_TRACE_ROUTES = (
    ("pb_planreader_pdf_extractor.py", "extract_from_pdf", "collect_live_physical_net_wall_claim"),
    ("pb_live_physical_net_wall_integration.py", "_collect_live_physical_net_wall_claim", "trace_canonical_source_pages"),
    ("pb_source_native_tiled_room_face_authority.py", "find_footprint_bounded_native_tiled_room_face", "trace_canonical_source_bytes"),
    ("pb_vr_source_plan_scene_builder.py", "_extract_source_plan_geometry_with_doc", "trace_canonical_source_page"),
    ("pb_guided_review_recalculation.py", "recalculate_review", "trace_canonical_source_page"),
    ("pb_external_footprint_first_trace.py", "_recover_native_footprint", "attempt_source_native_outer_wall_first"),
)


# Public browser/XR launch routes must remain a transparent chain into the
# canonical VR extractor.  Guarding only the extractor's private implementation
# leaves the inspector, CLI exporter or multi-storey wrapper free to introduce
# an independent geometry producer before that implementation is reached.
VR_CANONICAL_ENTRYPOINT_ROUTES = (
    (
        "pb_vr_source_plan_scene_builder.py",
        "extract_source_plan_geometry",
        "_extract_source_plan_geometry_with_doc",
    ),
    (
        "pb_vr_source_plan_scene_builder.py",
        "extract_building_source_plan",
        "extract_source_plan_geometry",
    ),
    (
        "pb_editable_3d_inspector_panel.py",
        "_prepare_source_pdf_vr_export_bundle",
        "extract_source_plan_geometry",
    ),
    (
        "pb_editable_3d_inspector_panel.py",
        "_prepare_source_pdf_vr_export_bundle",
        "extract_building_source_plan",
    ),
    (
        "tools/export_pdf_to_vr_house.py",
        "main",
        "extract_source_plan_geometry",
    ),
    (
        "tools/export_pdf_to_vr_house.py",
        "main",
        "extract_building_source_plan",
    ),
)

VR_FORBIDDEN_GEOMETRY_PRODUCERS = frozenset({
    "source_native_trace_preview",
    "build_layered_wall_doorway_room_rings",
    "trace_external_footprint_first",
    "run_inside_face_footprint_runtime_stage",
})


def _verify_production_call(
    root: Path,
    path: str,
    function: str,
    required: str,
) -> None:
    nodes = [
        node for node in ast.walk(_parse(root, path))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == function
    ]
    if len(nodes) != 1 or required not in _calls(nodes[0]):
        raise AssertionError(
            f"CANONICAL_TRACE_ROUTE_BLOCKED: {path}:{function} missing {required}"
        )


def _verify_vr_entrypoint_has_no_independent_geometry_producer(
    root: Path,
    path: str,
    function: str,
) -> None:
    node = _function(_parse(root, path), function)
    forbidden = sorted(_calls(node) & VR_FORBIDDEN_GEOMETRY_PRODUCERS)
    if forbidden:
        raise AssertionError(
            "CANONICAL_TRACE_ROUTE_BLOCKED: "
            f"{path}:{function} independently calls {','.join(forbidden)}"
        )


def verify_route_contract(root: Path = ROOT) -> None:
    app = _function(_parse(root, "pb_planreader_3d_app.py"), "plan_mapper_page")
    if "trace_canonical_source_page" not in _calls(app):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: original app stopped using canonical trace runtime")
    if "canonical_spatial_review_report" not in _calls(app):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: live spatial review bypasses canonical trace model")
    if "attempt_source_native_outer_wall_first" in _calls(app):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: live app independently retraces exterior geometry")
    if {"auto_detect_building_envelope", "auto_detect_envelope_shapes"} & _calls(app):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: old envelope fallback reintroduced to drawing UI")

    preview = _function(_parse(root, "pb_new_source_trace_preview.py"), "source_native_trace_preview")
    if "attempt_source_native_outer_wall_first" not in _calls(preview):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: original native outside-wall producer not called")
    if "build_layered_wall_doorway_room_rings" not in _calls(preview):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: native doorway/room producer not called")
    if {"auto_detect_building_envelope", "auto_detect_envelope_shapes"} & _calls(preview):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: old auto envelope used by native preview")

    for path, function, required in PRODUCTION_TRACE_ROUTES:
        _verify_production_call(root, path, function, required)

    for path, function, required in VR_CANONICAL_ENTRYPOINT_ROUTES:
        _verify_production_call(root, path, function, required)
    for path, function in {
        (path, function)
        for path, function, _required in VR_CANONICAL_ENTRYPOINT_ROUTES
    }:
        _verify_vr_entrypoint_has_no_independent_geometry_producer(
            root, path, function,
        )

    runtime = _parse(root, "pb_canonical_source_trace_runtime.py")
    runtime_page = _function(runtime, "trace_canonical_source_page")
    if "source_native_trace_preview" not in _calls(runtime_page):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: canonical runtime bypasses native preview")
    if {"trace_external_footprint_first", "run_inside_face_footprint_runtime_stage"} & _calls(runtime_page):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: diagnostic substituted in canonical runtime")

    physical = _function(
        _parse(root, "pb_live_physical_net_wall_integration.py"),
        "_collect_live_physical_net_wall_claim",
    )
    if "trace_canonical_source_pages" not in _calls(physical):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: production physical claim bypasses canonical tracer")
    if {"trace_external_footprint_first", "run_inside_face_footprint_runtime_stage"} & _calls(physical):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: production physical claim uses supplementary diagnostic")

    extractor = _function(
        _parse(root, "pb_planreader_pdf_extractor.py"), "extract_from_pdf",
    )
    if "collect_live_physical_net_wall_claim" not in _calls(extractor):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: Analyse extractor bypasses physical claim")
    if "trace_external_footprint_first" in _calls(extractor):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: Analyse extractor substitutes footprint diagnostic")

    vr = _function(
        _parse(root, "pb_vr_source_plan_scene_builder.py"),
        "_extract_source_plan_geometry_with_doc",
    )
    if "trace_canonical_source_page" not in _calls(vr):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: VR bypasses canonical trace runtime")
    if {"source_native_trace_preview", "build_layered_wall_doorway_room_rings"} & _calls(vr):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: VR independently retraces canonical geometry")

    handoff = _function(
        _parse(root, "tools/run_source_closed_project_handoff.py"),
        "_generate_project_handoff_locked",
    )
    if "collect_live_physical_net_wall_claim" not in _calls(handoff):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: source-closed replay bypasses production physical claim")

    runner = _parse(root, "tools/run_canonical_source_native_preview.py")
    if not any(
        isinstance(node, ast.ImportFrom)
        and node.module == "pb_new_source_trace_preview"
        and any(alias.name == "source_native_trace_preview" for alias in node.names)
        for node in ast.walk(runner)
    ):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: approved preview runner rerouted")
    execute = _function(runner, "run_preview")
    if "source_native_trace_preview" not in _calls(execute):
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: approved preview runner does not execute native preview")

    # Cached source reuse must not downgrade to a raster/inside-face diagnostic.
    cache = _parse(root, "tools/run_verified_planreader_sources.py")
    cached_run = _function(cache, "run")
    cache_calls = _calls(cached_run)
    if not {"resolve_private_sources", "_git_head", "run_preview"} <= cache_calls:
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: cached owner source launcher rerouted")
    if {"trace_external_footprint_first", "run_inside_face_footprint_runtime_stage"} & cache_calls:
        raise AssertionError("CANONICAL_TRACE_ROUTE_BLOCKED: diagnostic substituted for native preview")


if __name__ == "__main__":
    verify_route_contract()
    print("CANONICAL_TRACE_ROUTE_OK: original UI and exact-head runner preserve source-native engine")
