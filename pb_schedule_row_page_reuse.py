"""Bounded reuse of derived schedule rows, never cached text authority."""
from contextlib import contextmanager
from contextvars import ContextVar
from pb_migration_contracts import EvidenceResolutionStatus
from pb_source_observation_authority import ObservationSelector

_SESSION = ContextVar("schedule_page_rows_session", default=None)

@contextmanager
def reusing_schedule_page_rows():
    """Keep one derived row layout within a synchronous publication loop."""
    token = _SESSION.set([])
    try:
        yield
    finally:
        _SESSION.reset(token)

def trusted_schedule_page_words(source, published, selector):
    text = source.text_integrity_authority()
    # Addressing only: the old loop discarded all other pages after resolution.
    # Every kept word must pass the same current producer-owned proof.
    ids = text.observation_ids_with_receipt_page(
        selector.snapshot_id, published.text_observation_ids, selector.schedule_page_id)
    words = []
    for observation_id in ids:
        result = text.resolve_text(ObservationSelector(
            document_id=selector.document_id, revision_id=selector.revision_id,
            source_sha256=selector.source_sha256, snapshot_id=selector.snapshot_id,
            observation_id=observation_id))
        if (result.status is EvidenceResolutionStatus.CORROBORATED
                and result.trusted_text is not None and result.receipt is not None
                and result.receipt.page_id == selector.schedule_page_id):
            words.append((observation_id, result.trusted_text,
                          tuple(float(value) for value in result.receipt.geometry)))
    return tuple(words)

def trusted_schedule_page_rows(source, published, selector, group):
    # Resolve every relevant word again, including the current source
    # observation fingerprint. Only the pure row layout may be reused.
    words = trusted_schedule_page_words(source, published, selector)
    session = _SESSION.get()
    if session is None:
        return group(words)
    key = (selector.document_id, selector.revision_id, selector.source_sha256,
           selector.snapshot_id, selector.schedule_page_id)
    if session:
        old_key, old_group, old_words, rows = session[0]
        if old_key == key and old_group is group and old_words == words:
            return [(dict(text=t, bounds=list(b), center_y=y), ids) for t,b,y,ids in rows]
    result = group(words)
    session.clear()
    if len(words) <= 20000:
        rows = tuple((row["text"], tuple(row["bounds"]), row["center_y"], tuple(ids))
                     for row, ids in result)
        session.append((key, group, words, rows))
    return result
