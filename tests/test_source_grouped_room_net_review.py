from types import SimpleNamespace as NS

import pytest

from pb_migration_contracts import EvidenceResolutionStatus
from pb_source_grouped_room_net_review import review_selected_grouped_room_net
import pb_source_room_trace_acceptance_runtime as runtime


def square(x, y, size):
    return ((x,y),(x+size,y),(x+size,y+size),(x,y+size))


def review(monkeypatch, *, symbol=False, family="floor", wrong_parent=False, outside=False):
    hole = square(20,20,10)
    parent = NS(record_id="ring", source_sha256="a"*64, page_index=0,
                status=EvidenceResolutionStatus.CANDIDATE, hole_count=1,
                polygon_pdf_pts=square(0,0,100), interior_hole_rings_pdf_pts=(hole,))
    owner = {"physical_room_id":"room", "source_ring_id":"other" if wrong_parent else "ring",
             "sections": ({"label":"ZONE A","label_bounds_pdf_pts":(2,2,5,5)},
                          {"label":"ZONE B","label_bounds_pdf_pts":(21,21,23,23) if outside else (40,40,45,45)})}
    monkeypatch.setattr(runtime, "classify_architectural_symbol_holes",
        lambda *a,**k: ({"classification":"nonstructural_fixture" if symbol else "unresolved",
                        "source_path_ids":(8,) if symbol else (),
                        "structural_deduction_authorized":False},))
    return review_selected_grouped_room_net(parent=parent, ownership=owner,
        drawings=(), words=(), legend_lines=(), source_sha256="a"*64,page_index=0,family=family)


@pytest.mark.parametrize("family",["floor","ceiling"])
def test_selected_source_symbol_is_restored_not_deducted(monkeypatch,family):
    result=review(monkeypatch,symbol=True,family=family)
    assert result["status"]=="CANDIDATE"
    assert result["net_review"]["net_area_pt2"]==10000
    assert result["native_drawn_void_area_pt2"]==100
    assert result["net_area_m2"] is None and not result["measurement_authorized"]
    assert not result["commercial_publishable"]
    assert result["section_group_review"]["section_count"]==2


def test_unknown_hole_cannot_issue_net_measurement(monkeypatch):
    result=review(monkeypatch)
    assert result["status"]=="ABSTAINED"
    assert result["net_review"]["ambiguous_exclusion_pt2"]==100
    assert result["net_area_m2"] is None


def test_wrong_source_ring_and_label_in_hole_rejected(monkeypatch):
    assert review(monkeypatch,wrong_parent=True)["reason"]=="original_parent_lineage_unresolved"
    assert review(monkeypatch,outside=True)["reason"]=="section_not_inside_selected_native_parent"
