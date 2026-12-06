"""Verify shared native text extraction without bypassing integrity."""
import hashlib
import fitz
import pytest

import pb_raster_text_corroboration_authority as rtc
from pb_source_observation_authority import SourceObservationProducer


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_warm_glyph_cover_reuses_exact_native_text_facts(monkeypatch, rotation):
    with fitz.open() as doc:
        page = doc.new_page(width=400, height=300)
        page.insert_text((50, 70), "ROOM 100 CEILING")
        page.insert_text((50, 130), "HEIGHT 2700", rotate=90)
        page.set_rotation(rotation)
        data = doc.tobytes()
    digest = hashlib.sha256(data).hexdigest()
    source = SourceObservationProducer(producer_method="test", producer_version="1")
    source._store.source_bytes_by_revision["rev"] = data
    args = dict(revision_id="rev", source_sha256=digest, page_number=1)
    reference = rtc._rawdict_words_blocks_cached(data, **args)
    source.page_text_facts(data, 1)

    def forbidden(*a, **kw):
        pytest.fail("warm page was decoded again")
    monkeypatch.setattr(rtc, "_rawdict_words_blocks_cached", forbidden)
    assert rtc._glyph_cover_page_blocks(source, data, **args) == reference
    with pytest.raises(ValueError, match="integrity_mismatch"):
        rtc._glyph_cover_page_blocks(source, data + b"tampered", **args)


def test_cold_page_retains_independent_decoder(monkeypatch):
    source = SourceObservationProducer(producer_method="test", producer_version="1")
    data = b"source"
    digest = hashlib.sha256(data).hexdigest()
    expected = ((), fitz.Matrix())
    monkeypatch.setattr(rtc, "_rawdict_words_blocks_cached", lambda *a, **kw: expected)
    assert rtc._glyph_cover_page_blocks(source, data, revision_id="rev",
                                       source_sha256=digest, page_number=2) is expected
