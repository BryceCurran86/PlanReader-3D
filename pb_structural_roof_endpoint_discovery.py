"""Native roof framing endpoint discovery, review only.

A named member axis layer is positive candidate evidence, not proof of a
physical census, calibration, connection or fabrication length. Never
promote generic roof contours, dimension ink or nominal VR trusses.
"""
import math
import re
from pb_migration_contracts import stable_contract_id

_LAYER = re.compile(r"^(?:STRUCTURAL[ _-]+)?(?:ROOF[ _-]+)?(COMMON[ _-]+RAFTER|HIP[ _-]+RAFTER|VALLEY[ _-]+RAFTER|JACK[ _-]+RAFTER|RAFTER|TRUSS[ _-]+TOP[ _-]+CHORD|TRUSS[ _-]+BOTTOM[ _-]+CHORD|TRUSS[ _-]+WEB)[ _-]+AXIS$", re.I)
_TITLE = re.compile(r"(?im)^\s*(?:ROOF\s+FRAMING\s+(?:PLAN|LAYOUT)|TRUSS\s+(?:FRAMING\s+)?LAYOUT|RAFTER\s+LAYOUT)\s*$")

def discover_roof_member_endpoints(document, page_indices, native_text, source_sha256):
    candidates = []
    examined = []
    for index in sorted(set(page_indices)):
        if not _TITLE.search(native_text(index)):
            continue
        examined.append(index + 1)
        for path_index, path in enumerate(document[index].get_drawings()):
            match = _LAYER.fullmatch(str(path.get("layer") or "").strip())
            if not match or path.get("type") != "s" or path.get("closePath"):
                continue
            items = path.get("items", ())
            # A multi-segment path may represent an outline or a joined member.
            if len(items) != 1 or len(items[0]) != 3 or items[0][0] != "l":
                continue
            a, b = items[0][1:]
            points = tuple(sorted(((float(a.x), float(a.y)), (float(b.x), float(b.y)))))
            if points[0] == points[1] or not all(math.isfinite(v) for p in points for v in p):
                continue
            kind = re.sub(r"[ _-]+", "_", match[1].lower())
            if kind == "common_rafter":
                kind = "rafter"
            payload = {"source_sha256": source_sha256, "page": index + 1,
                       "path_index": path_index, "member_kind": kind,
                       "endpoints_source_pts": points, "source_layer": path["layer"]}
            candidates.append(dict(payload, candidate_id=stable_contract_id("roof_axis_candidate_v1", payload),
                status="candidate", coordinate_space="pdf_page_points",
                missing_authorities=["physical_member_identity", "metric_xyz_registration",
                                     "section_definition", "start_connection", "end_connection"],
                commercial_projection_allowed=False))
    return {"status": "candidates" if candidates else "abstained",
            "source_sha256": source_sha256, "examined_pages": examined,
            "candidates": candidates, "commercial_projection_allowed": False}
