"""Cross-snapshot RCP production handoff retains the original metric owner."""
from types import SimpleNamespace as NS

from pb_live_independent_rcp_section_parent import _rcp_page_source

def test_rcp_uses_retained_support_snapshot_without_floor_alias(monkeypatch):
    import pb_source_visibility_authority as visibility
    import pb_cross_view_ceiling_finish_authority as finishes

    class Source:
        def __init__(self, snapshot, pages, *, sha="a"*64, failed=(), current="r"):
            self.published = NS(snapshot=NS(snapshot_id=snapshot),
                revision=NS(document_id="d", revision_id="r", source_sha256=sha),
                coverage=NS(decoded_pages=pages, failed_pages=failed))
            self._producer = NS(current_revision_id=lambda _: current)
        def published_snapshot_for_revision(self, revision):
            return self.published

    monkeypatch.setattr(visibility, "SourceVisibilityProducer", Source)
    monkeypatch.setattr(finishes, "_source_bytes", lambda candidate, revision: b"original")
    room = NS(document_id="d", revision_id="r", source_sha256="a"*64)
    floor = Source("floor-snapshot", ("7",))
    support = Source("rcp-snapshot", ("7","11"))
    claim = NS(section_source_runtime=support, section_geometry_source_runtime=floor)
    def resolve(original=floor):
        return _rcp_page_source(original=original, claim=claim, room=room,
                                page_id="11", payload=b"original")

    assert resolve() == (support, "rcp-snapshot")
    assert resolve(support) == (support, "rcp-snapshot")
    claim.section_source_runtime=Source("foreign", ("11",), sha="b"*64)
    assert resolve() is None
    claim.section_source_runtime=Source("failed", ("11",), failed=("11",))
    assert resolve() is None
    claim.section_source_runtime=Source("stale", ("11",), current="next")
    assert resolve() is None
