import pytest
from tests.test_guided_review_recalculation_v1 import _packet,_run,CLOSE_GAP
from tests.test_user_assisted_review_topology_v1 import _pdf,_missing_wall_room
from pb_live_correction_overlay import corrected_review_png


def test_corrected_overlay_is_source_bound(tmp_path):
    path=_pdf(tmp_path/'page.pdf',_missing_wall_room())
    packet=_packet(path,CLOSE_GAP)
    block=_run({},path,packet)['summary']['user_assisted_review']
    sha=packet['scope']['source_sha256']
    assert block['user_assisted_room_count']==1
    assert corrected_review_png(path,block,source_sha256=sha,page_index=0).startswith(b"\x89PNG")
    with pytest.raises(ValueError): corrected_review_png(path,block,source_sha256=sha,page_index=1)
    with pytest.raises(ValueError): corrected_review_png(path,dict(block,measurement_authorized=True),source_sha256=sha,page_index=0)
