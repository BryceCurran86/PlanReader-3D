"""Short-lived native material publication reuse for section projection.

No process-global cache, cross-revision reuse, quantity authority or mutable
caller-owned result. Keep at most one original producer live at a time.
"""
from pb_source_material_semantic_authority import SourceMaterialSemanticProducer


class SectionMaterialSession:
    def __init__(self):
        self._source = self._revision = self._snapshot = self._producer = None

    def prepare_parent_walls(self, claim, recover):
        # Reuse only the exact claim within this one synchronous export batch.
        # No global cache, caller-provided receipt, or cross-claim reuse.
        if getattr(self, "_prepared_claim", None) is claim and claim is not None:
            return claim
        prepared = recover(claim)
        self._prepared_claim = prepared
        return prepared

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.clear()
        self._prepared_claim = None

    def producer_for(self, source, revision, snapshot):
        try:
            published = source.published_snapshot_for_revision(revision)
        except BaseException:
            self.clear()
            raise
        if published is None or published.snapshot.snapshot_id != snapshot:
            self.clear()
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
