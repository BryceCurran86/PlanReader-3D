"""Short-lived native material publication reuse for section projection.

No process-global cache, cross-revision reuse, quantity authority or mutable
caller-owned result. Keep at most one original producer live at a time.
"""
from pb_source_material_semantic_authority import SourceMaterialSemanticProducer


class SectionMaterialSession:
    def __init__(self):
        self._source = self._revision = self._snapshot = self._producer = None
        self._rcp_page_id = self._floor_page_id = None

    def prepare_parent_walls(self, claim, recover):
        # Reuse only the exact claim within this one synchronous export batch.
        # No global cache, caller-provided receipt, or cross-claim reuse.
        if claim is not None:
            if getattr(self, "_prepared_claim", None) is claim:
                return claim
            if getattr(self, "_prepared_input_claim", None) is claim:
                return self._prepared_claim
        # A different input starts a new claim-scoped recovery. Keep the
        # original input identity as well as the result: the caller may pass
        # the original unchanged claim for every floor and ceiling.
        self._prepared_input_claim = self._prepared_claim = None
        prepared = recover(claim)
        self._prepared_input_claim = claim
        self._prepared_claim = prepared
        return prepared

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.clear()
        self._prepared_input_claim = self._prepared_claim = None

    def producer_for(self, source, revision, snapshot, *, rcp_page_id=None, floor_page_id=None):
        try:
            published = source.published_snapshot_for_revision(revision)
        except BaseException:
            self.clear()
            raise
        if published is None or published.snapshot.snapshot_id != snapshot:
            self.clear()
            raise ValueError("original section material snapshot mismatch")
        if rcp_page_id is not None and floor_page_id is not None:
            self.clear()
            raise ValueError("one original section plane required")
        selected_page = rcp_page_id if rcp_page_id is not None else floor_page_id
        if selected_page is not None and (
                type(selected_page) is not str or not selected_page.isascii()
                or not selected_page.isdecimal() or selected_page.startswith("0")
                or selected_page not in {str(p) for p in published.coverage.decoded_pages}):
            self.clear()
            role = "RCP" if rcp_page_id is not None else "floor"
            raise ValueError(f"original {role} section page scope mismatch")
        if (self._source is source and self._revision == revision
                and self._snapshot == snapshot and self._rcp_page_id == rcp_page_id
                and self._floor_page_id == floor_page_id and self._producer is not None):
            return self._producer
        self.clear()
        if rcp_page_id is not None:
            producer = SourceMaterialSemanticProducer.for_source_connected_original_rcp_plan_shadow(
                source, page_ids=(rcp_page_id,))
        elif floor_page_id is not None:
            producer = SourceMaterialSemanticProducer.for_physical_plan_view_shadow(
                source, page_ids=(floor_page_id,))
        else:
            producer = SourceMaterialSemanticProducer.from_source_visibility_producer(source)
        producer.publish(revision)
        self._source, self._revision, self._snapshot, self._producer = (
            source, revision, snapshot, producer)
        self._rcp_page_id, self._floor_page_id = rcp_page_id, floor_page_id
        return producer

    def clear(self):
        self._source = self._revision = self._snapshot = self._producer = None
        self._rcp_page_id = self._floor_page_id = None


def resolve_section_rcp_viewport(source, *, revision_id, page_id, viewport_id):
    """Return the exact native RCP section viewport, never an architectural alias.

    Ordinary authority takes precedence. A missing ordinary viewport may be
    recovered by the existing source-connected F07 segmentation on the one
    decoded original page. The return flag selects the matching material
    producer; neither the view nor the flag grants metric or quantity authority.
    """
    from pb_cross_view_ceiling_finish_authority import (
        _rcp_viewports, _source_bytes, _finite_bbox, _viewport_is_authoritative,
    )
    from pb_viewport_segmentation import (
        segment_page_viewports, is_segment_page_viewports_product,
        validate_non_overlapping_viewports,
    )
    import fitz

    if (type(page_id) is not str or not page_id.isascii()
            or not page_id.isdecimal() or page_id.startswith("0")
            or type(viewport_id) is not str or not viewport_id
            or viewport_id != viewport_id.strip()):
        return None, False
    key = (page_id, viewport_id)
    ordinary = _rcp_viewports(source, revision_id=revision_id)
    if key in ordinary:
        return ordinary[key], False
    published = source.published_snapshot_for_revision(revision_id)
    payload = _source_bytes(source, revision_id)
    if (published is None or payload is None
            or page_id not in {str(p) for p in published.coverage.decoded_pages}):
        return None, False
    with fitz.open(stream=payload, filetype="pdf") as document:
        if int(page_id) > document.page_count:
            return None, False
        views = tuple(segment_page_viewports(
            document[int(page_id) - 1], page_number=int(page_id),
            source_connected_table_cell_shadow=True,
            source_native_multipath_semantic_frame_shadow=True,
            source_connected_text_cell_plan_frame_shadow=True))
    if not views or any(not is_segment_page_viewports_product(v) for v in views):
        return None, False
    nonoverlap = validate_non_overlapping_viewports(views)
    matches = [v for v in views if v.view_id == viewport_id
               and str(v.page_number) == page_id
               and v.view_type == "reflected_ceiling_plan"
               and _viewport_is_authoritative(v, sibling_non_overlapping=nonoverlap)]
    if len(matches) != 1:
        return None, False
    bounds = _finite_bbox(matches[0].bounding_box)
    return (bounds, True) if bounds is not None else (None, False)


def resolve_section_floor_viewport(source, *, revision_id, page_id, viewport_id):
    """Recover only an exact original bounded floor-finish viewport.

    No architectural-plan alias or cross-sheet coordinate transfer. The
    material producer and commercial exporter must independently verify the
    same native source view, metric parent and all finish boundaries.
    """
    from pb_cross_view_floor_finish_authority import (
        _floor_finish_viewports, _bbox, _cross_viewport_is_authoritative,
    )
    from pb_viewport_segmentation import (
        segment_source_page_viewports, is_segment_page_viewports_product,
        validate_non_overlapping_viewports,
    )

    if (type(page_id) is not str or not page_id.isascii()
            or not page_id.isdecimal() or page_id.startswith("0")
            or type(viewport_id) is not str or not viewport_id
            or viewport_id != viewport_id.strip()):
        return None, False
    ordinary = _floor_finish_viewports(source, revision_id=revision_id)
    key = (page_id, viewport_id)
    if key in ordinary:
        return ordinary[key], False
    published = source.published_snapshot_for_revision(revision_id)
    if (published is None
            or page_id not in {str(p) for p in published.coverage.decoded_pages}):
        return None, False
    views = tuple(segment_source_page_viewports(
        source, revision_id=revision_id, page_id=page_id,
        physical_plan_view_shadow=True))
    if not views or any(not is_segment_page_viewports_product(v) for v in views):
        return None, False
    nonoverlap = validate_non_overlapping_viewports(views)
    matches = [v for v in views if v.view_id == viewport_id
               and str(v.page_number) == page_id
               and v.view_type == "floor_finish_plan"
               and v.provenance.get("source_owned_plan_view_proven") is True
               and _cross_viewport_is_authoritative(v, sibling_non_overlapping=nonoverlap)]
    if len(matches) != 1 or matches[0].bounding_box is None:
        return None, False
    bounds = _bbox(matches[0].bounding_box)
    return (bounds, True) if bounds is not None else (None, False)
