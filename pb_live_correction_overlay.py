"""Render corrected topology separately from automatic source evidence."""
import hashlib
import fitz
from pb_native_page_frame import native_page_frame


def corrected_review_png(pdf_path, block, *, source_sha256, page_index):
    data = pdf_path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=source_sha256 or block.get('source_sha256')!=source_sha256 or block.get('page_index')!=page_index:
        raise ValueError('Correction source or page mismatch')
    if block.get('status')!='applied' or block.get('measurement_authorized') is not False:
        raise ValueError('No valid user-assisted review geometry')
    with fitz.open(stream=data,filetype='pdf') as doc, fitz.open() as preview:
        from pb_new_source_trace_preview import _new_native_frame_canvas
        frame=native_page_frame(doc[page_index])
        canvas=_new_native_frame_canvas(preview,doc,page_index,frame)
        for room in block.get('rooms',()):
            points=[fitz.Point(*point) for point in room['polygon_pdf_pts']]
            if len(points)<3: continue
            color=(.85,.2,.15) if room.get('exclusion')!='included' else ((.15,.6,.32) if room.get('same_as_automatic') else (.05,.65,.85))
            shape=canvas.new_shape();shape.draw_polyline(points+[points[0]]);shape.finish(color=color,fill=color,fill_opacity=.13,width=2);shape.commit()
        for region in block.get('finish_regions',()):
            pts=[fitz.Point(*point) for point in region['polygon_pdf_pts']]
            if len(pts)>=3: canvas.draw_polyline(pts+[pts[0]],color=(.65,.2,.8),width=2,dashes='[3 2] 0')
        for item in block.get('residual_locations',()):
            canvas.draw_circle(fitz.Point(*item['endpoint_pdf_pts']),radius=3,color=(.95,.45,.05),width=1.5)
        zoom=min(.95,1500/max(canvas.rect.width,canvas.rect.height))
        return canvas.get_pixmap(matrix=fitz.Matrix(zoom,zoom),alpha=False).tobytes('png')
