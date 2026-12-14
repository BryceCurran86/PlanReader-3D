"""Read-only Plan Mapper display: canonical room IDs, original labels and shared colours."""
from __future__ import annotations
import math
import hashlib
from io import BytesIO
import fitz
from PIL import Image, ImageDraw
from shapely.geometry import Polygon, box
from pb_canonical_source_trace_runtime import validate_canonical_source_trace_model

PALETTE = ("#B73548", "#087E91", "#98611C", "#754EB1", "#198B4E", "#D66C24")

def room_panel_rows(model, names, *, metres_per_point=None):
    """No metric authority is created. Only calibrated geometric review values."""
    if metres_per_point is not None and (not math.isfinite(metres_per_point) or metres_per_point <= 0):
        metres_per_point = None
    rooms = sorted((r for r in model["rooms"] if r["status"] == "candidate"),
                   key=lambda r: r["trace_room_id"])
    polys = [Polygon(r["polygon_pdf_pts"], r.get("interior_hole_rings_pdf_pts", [])) for r in rooms]
    holders = [[i for i,p in enumerate(polys) if p.is_valid and p.covers(box(*n.bbox))] for n in names]
    rows = []
    for i,(r,p) in enumerate(zip(rooms,polys)):
        if not p.is_valid or p.is_empty:
            continue
        labels = [n.text for n,h in zip(names,holders) if i in h]
        unique = len(labels)==1 and any(h==[i] for h in holders)
        label = labels[0] if unique else (" / ".join(labels)+" — unresolved grouping" if labels else "Unnamed candidate")
        rows.append(dict(id=r["trace_room_id"], name=label, colour=PALETTE[i%len(PALETTE)],
                         polygon=r["polygon_pdf_pts"], holes=r.get("interior_hole_rings_pdf_pts", []),
                         review_area_m2=p.area*metres_per_point**2 if metres_per_point else None,
                         review_perimeter_m=p.length*metres_per_point if metres_per_point else None,
                         floor_m2=None, ceiling_m2=None, wall_m2=None, measurement_authorized=False))
    return rows

def render_panel_overlay(page, rows, selected=None):
    """Use the PDF's native-to-display rotation matrix, retaining polygon holes."""
    pix=page.get_pixmap(matrix=fitz.Matrix(0.75,0.75),alpha=False)
    image=Image.frombytes("RGB",(pix.width,pix.height),pix.samples).convert("RGBA")
    def points(ring):
        return [(q.x*0.75-pix.x,q.y*0.75-pix.y) for q in
                (fitz.Point(*p)*page.rotation_matrix for p in ring)]
    for row in rows:
        mask=Image.new("L",image.size,0)
        d=ImageDraw.Draw(mask)
        pts=points(row["polygon"])
        active=selected is None or selected==row["id"]
        d.polygon(pts,fill=75 if active else 12)
        for hole in row["holes"]:
            d.polygon(points(hole),fill=0)
        layer=Image.new("RGBA",image.size,row["colour"])
        layer.putalpha(mask)
        image=Image.alpha_composite(image,layer)
        d=ImageDraw.Draw(image)
        if active:
            d.line(pts+[pts[0]],fill=row["colour"],width=4)
            for hole in row["holes"]:
                h=points(hole)
                d.line(h+[h[0]],fill=row["colour"],width=2)
    out=BytesIO()
    image.convert("RGB").save(out,format="PNG")
    return out.getvalue()

def render_canonical_measurement_panel(st, *, doc_path, summary, digest, page_index, key, px_per_m, image_width):
    from pb_layered_ring_room_label_binding_shadow import source_room_names
    model=validate_canonical_source_trace_model(summary["canonical_source_trace_model"],
                                               source_sha256=digest,page_index=page_index)
    data=doc_path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=digest:
        raise ValueError("original PDF digest mismatch")
    with fitz.open(stream=data,filetype="pdf") as doc:
        page=doc[page_index]
        names=source_room_names(page.get_text("words"))
        # Saved page calibration is in rendered pixels per metre. Convert using
        # the registered rendered width and rotated PDF display width.
        ratio=image_width/page.rect.width/px_per_m if px_per_m>0 and image_width>0 else None
        rows=room_panel_rows(model,names,metres_per_point=ratio)
        left,right=st.columns([3,1])
        with right:
            st.markdown("#### Traced rooms")
            options={r["id"]:f'{r["name"]} · {r["id"][-6:]}' for r in rows}
            selected=st.selectbox("Highlight room", [None]+list(options),
                                   format_func=lambda v:options.get(v,"All candidates"),key=key)
            for r in rows:
                st.markdown(f':{ "gray" }[■] **{r["name"]}**')
                st.markdown(f'<span style="color:{r["colour"]}">●</span> {r["id"][-6:]}',unsafe_allow_html=True)
                area=r["review_area_m2"]
                length=r["review_perimeter_m"]
                st.caption("Candidate geometry only" if area is None else f"Review outline: {area:.3f} m² · {length:.3f} m")
                st.caption("Floor / ceiling / wall: not authenticated")
            st.caption(f'{len(model["openings"])} opening candidates · no billable quantities')
        with left:
            st.image(render_panel_overlay(page,rows,selected),use_container_width=True)
        if not rows:
            st.warning("No canonical enclosed room candidates. No room quantities inferred.")
        st.caption("Original source names and canonical polygons only. Review outline dimensions require saved calibration; no commercial authority.")
