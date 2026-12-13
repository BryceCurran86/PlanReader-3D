"""Read-only live release smoke from the actual authenticated production UI.

Synthetic geometry and rows exercise loaded code. No customer data, original
PDF, database mutation, credential, or external publication is involved.
This is not a substitute for original-source application acceptance.
"""
from functools import lru_cache, wraps
from pathlib import Path
import json
import math
import os
import re
import subprocess
import uuid

ROOT = Path(__file__).resolve().parent
CHECKS = ("floor_installation", "independent_ceiling", "builder_pricing")


def _sha(value):
    return value if isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value) else None


def current_build_head():
    if (ROOT / ".git").exists():
        try:
            cmd = ["git", "-C", str(ROOT)]
            head = subprocess.check_output(cmd + ["rev-parse", "HEAD"], text=True, timeout=10).strip()
            # Production data can be untracked; tracked source changes cannot.
            if subprocess.run(cmd + ["diff", "--quiet", "HEAD", "--"],
                              timeout=10, capture_output=True).returncode != 0:
                return None
            return _sha(head)
        except (OSError, subprocess.SubprocessError):
            return None
    return _sha(os.environ.get("RENDER_GIT_COMMIT"))


@lru_cache(maxsize=1)
def startup_build_head():
    return current_build_head()


def _pricing(app):
    import pandas as pd
    from pb_builder_edition_architecture import BuilderEditionEngine
    base = dict(workspace_id=1, section="Flooring", location="Synthetic test",
                substrate="Floor", finish_system="Tiles", unit="m\u00b2",
                quantity_status="Measured", inclusion_status="INCLUSION",
                rate_per_unit=50.0, row_role="", source_page="A101")
    rows = [
        dict(base, element="Clear floor", quantity=20., row_role="floor_area", source_reference="clear"),
        dict(base, element="Approved installation", quantity=20.5, source_reference="approved"),
        dict(base, element="Unapproved installation", quantity=30., inclusion_status="PROVISIONAL",
             quantity_status="To review", source_reference="unapproved"),
        dict(base, element="Excluded installation", quantity=30., inclusion_status="EXCLUSION",
             source_reference="excluded"),
    ]
    frame = pd.DataFrame(rows)
    if app.takeoff_work_rows(frame)["element"].tolist() != ["Approved installation"]:
        return False
    engine = BuilderEditionEngine()
    estimate = engine.aggregate_and_price_workspace(rows, 1)
    if estimate.direct_cost_subtotal != 1025. or [
            item.element for pkg in estimate.packages.values() for item in pkg.items
    ] != ["Approved installation"]:
        return False
    csv = app._jobhub_takeoff_lines_csv({"id": 1, "job_no": "RELEASE-SMOKE"}, frame)
    if "Approved installation" not in csv or any(r["element"] in csv for r in (rows[0], rows[2], rows[3])):
        return False
    rows[1]["inclusion_status"] = "PROVISIONAL"
    return (app.takeoff_work_rows(pd.DataFrame(rows)).empty
            and engine.aggregate_and_price_workspace(rows, 1).direct_cost_subtotal == 0)


def _ceiling():
    from pb_chain_room_ceiling_publication import admit_disjoint_chain_ceiling_rows
    old = dict(quantity_id="old", quantity_family="ceiling_lining", source_sha256="a"*64,
               source_page="1", source_bbox=(0, 0, 10, 10), canonical_entity_ids=("old",))
    new = dict(old, quantity_id="new", source_bbox=(10, 0, 20, 10), canonical_entity_ids=("new",))
    return (admit_disjoint_chain_ceiling_rows((new,), (old,)) == (new,)
            and not admit_disjoint_chain_ceiling_rows((dict(new, source_bbox=(9, 0, 20, 10)),), (old,))
            and not admit_disjoint_chain_ceiling_rows((dict(new, source_page="2"),), (old,)))


def _floor():
    import fitz
    from shapely.geometry import box
    from pb_live_floor_installation_costing import _source_installation_geometry
    def ring(*bounds):
        return tuple(box(*bounds).exterior.coords)
    def run(gap=False):
        with fitz.open() as doc:
            page = doc.new_page(width=200, height=200)
            slab = doc.add_ocg("Structure_Slab")
            tiles = doc.add_ocg("Floor_Finish_Tiles")
            vinyl = doc.add_ocg("A-FLOR-FIN-VINYL")
            page.draw_rect(fitz.Rect(10, 10, 110, 110), color=(0, 0, 0), width=.5, oc=slab)
            a = [(10,10),(60,10),(60,50),(56,50),(56,70),(60,70),(60,110),(10,110),(10,10)]
            b = [(60,10),(110,10),(110,110),(60,110),(60,70),(56,70),(56,50),(60,50),(60,10)]
            if gap:
                b = [(x+1 if x==56 else x,y) for x,y in b]
            for pts, fill, oc in ((a,(.9,.8,.8),tiles),(b,(.8,.9,.8),vinyl)):
                page.draw_polyline(pts, closePath=True, color=None, fill=fill, oc=oc)
            data = doc.tobytes()
        with fitz.open(stream=data, filetype="pdf") as doc:
            result, _ = _source_installation_geometry(
                drawings=doc[0].get_drawings(), viewport=box(0,0,200,200),
                faces={"tiles":ring(21,21,49,99),"vinyl":ring(71,21,99,99)},
                mm_per_pt=1., doorways=({"opening_id":"door","finish_ids":("tiles","vinyl"),
                    "aperture_ring_pdf_pts":ring(49,50,71,70),
                    "closed_leaf_line_pdf_pts":((56,50),(56,70)),
                    "source_evidence_ids":("source-leaf","source-frame")},))
        return result
    result = run()
    return (result is not None
            and math.isclose(result["tiles"]["installed_area_m2"], .00492, abs_tol=1e-10)
            and math.isclose(result["vinyl"]["installed_area_m2"], .00508, abs_tol=1e-10)
            and result["tiles"]["allowance_mm"] == 11.
            and run(gap=True) is None)


def run_probe(app, head):
    actual = current_build_head()
    results = {}
    for name, callback in (("floor_installation", _floor), ("independent_ceiling", _ceiling),
                           ("builder_pricing", lambda: _pricing(app))):
        try:
            passed = callback() is True
        except Exception as exc:
            results[name] = {"passed": False, "failure": type(exc).__name__}
        else:
            results[name] = {"passed": passed}
    return {"schema": "planreader-live-smoke-v1", "head": head, "observed_head": actual,
            "run_id": uuid.uuid4().hex, "checks": results,
            "passed": bool(head and head == actual and all(r["passed"] for r in results.values())),
            "original_source_acceptance": False}


def install(app):
    import streamlit as st
    # Capture at first launcher execution, not when the smoke button is clicked.
    head = startup_build_head()
    original = app.sidebar_workspace_selector
    if getattr(original, "_pb_release_probe", False):
        return

    @wraps(original)
    def selector(*args, **kwargs):
        result = original(*args, **kwargs)
        user = st.session_state.get("planreader_user")
        if isinstance(user, dict) and str(user.get("role", "")).lower() in {"admin", "owner"}:
            st.sidebar.caption("Release build: " + (head or "UNVERIFIED"))
            if st.sidebar.button("Run release acceptance smoke", key="_pb_release_probe_button"):
                st.session_state["_pb_release_probe_result"] = run_probe(app, head)
            receipt = st.session_state.get("_pb_release_probe_result")
            if receipt is not None:
                st.sidebar.code(json.dumps(receipt, sort_keys=True), language="json")
        return result
    selector._pb_release_probe = True
    app.sidebar_workspace_selector = selector
