"""Read-only structural callout discovery using the existing source parsers.

Candidate text is not a physical member, a cutting schedule or a quote.
"""
import re
from hashlib import sha256
from pb_source_lvl_glulam_timber_shadow import SourceLVLGlulamTimberShadowAuthority
from pb_source_timber_roof_truss_pitch_shadow import SourceTimberRoofTrussPitchShadowAuthority


def discover_structural_callouts(pages):
    rows = []
    for raw_page in pages:
        page = dict(raw_page)
        for n, line in enumerate(str(page.get("extracted_text") or "").splitlines(), 1):
            text = line.strip()
            upper = text.upper()
            if not text:
                continue
            roles = []
            if re.search(r"\b(?:LINTEL|LVL|GLULAM)\b", upper):
                parsed = SourceLVLGlulamTimberShadowAuthority.parse_callout(text)
                # Only display section dimensions if the original parser found them.
                # Do not display inferred grade, plies or material defaults.
                roles.append(("Lintel / timber", {
                    "section": f"{parsed['depth_mm']:g} x {parsed['ply_width_mm']:g} mm"
                    if parsed["depth_mm"] > 0 and parsed["ply_width_mm"] > 0 else "Unresolved",
                }))
            if re.search(r"\bTRUSS(?:ES)?\b", upper):
                profile, pitch, spacing, overhang = SourceTimberRoofTrussPitchShadowAuthority.parse_truss_annotation(text)
                roles.append(("Roof truss", {"profile": profile.value, "pitch": pitch or None,
                                             "spacing_mm": spacing or None, "overhang_mm": overhang or None}))
            if re.search(r"\b(?:REINFORCEMENT|REBAR|BAR BENDING|N\d{2}|SL\d{2}|RL\d{2})\b", upper):
                roles.append(("Reinforcement", {}))
            for role, details in roles:
                identity = sha256(repr((page.get("document_id"), page.get("id"), n, role, text)).encode()).hexdigest()
                rows.append({"candidate_id": identity, "page_id": page.get("id"),
                             "page_label": page.get("page_label"), "line": n,
                             "role": role, "callout": text, "details": details,
                             "status": "Unverified source text", "commercial_projection_allowed": False})
    return rows


def workspace_structural_callouts(app, workspace_id):
    pages = app.lquery(
        "SELECT id,document_id,page_label,extracted_text FROM pages WHERE workspace_id=? AND COALESCE(selected,0)=1 ORDER BY id",
        (int(workspace_id),),
    )
    return discover_structural_callouts(pages)
