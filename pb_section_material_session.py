"""Short-lived native material publication reuse for section projection.

No process-global cache, cross-revision reuse, quantity authority or mutable
caller-owned result. Keep at most one original producer live at a time.
"""
from pb_source_material_semantic_authority import SourceMaterialSemanticProducer


class SectionMaterialSession:
    def __init__(self):
        self._source = self._revision = self._snapshot = self._producer = None

    def producer_for(self, source, revision, snapshot):
        published = source.published_snapshot_for_revision(revision)
        if published is None or published.snapshot.snapshot_id != snapshot:
            raise ValueError("original section material snapshot mismatch")
        if (self._source is source and self._revision == revision
                and self._snapshot == snapshot and self._producer is not None):
            return self._producer
        self.clear()
        producer = SourceMaterialSemanticProducer.from_source_visibility_producer(source)
        producer.publish(revision)
        self._source, self._revision, self._snapshot, self._producer = (
            source, revision, snapshot, producer)
        return producer

    def clear(self):
        self._source = self._revision = self._snapshot = self._producer = None
