"""A document's own joinery head height, as one number, through the existing authority."""
from __future__ import annotations

from typing import Optional


def document_door_head_mm(payload: bytes) -> Optional[float]:
    """The document's own joinery head-height note, through the existing authority."""
    from hashlib import sha256

    import fitz

    from pb_document_joinery_head_height_authority import DocumentJoineryHeadHeightProducer
    from pb_source_visibility_authority import SourceVisibilityProducer

    with fitz.open(stream=payload, filetype="pdf") as doc:
        pages = [str(n) for n, page in enumerate(doc, 1) if "JOINERY HEIGHT" in " ".join(page.get_text().upper().split())]
    if not pages:
        return None
    source = SourceVisibilityProducer(producer_method="layered-plan-measurement", producer_version="1.0.0")
    digest = sha256(payload).hexdigest()
    published = source.ingest_native_pdf_bytes(
        document_id=f"live-source:{digest[:32]}", source_bytes=payload,
        source_locator="memory://layered-plan-measurement.pdf", page_ids=tuple(pages))
    result = DocumentJoineryHeadHeightProducer.from_source_visibility_producer(source).publish_revision(
        published.revision.revision_id)
    return None if result.evidence is None else float(result.evidence.head_height_mm)


__all__ = ["document_door_head_mm"]
