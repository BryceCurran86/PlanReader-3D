"""Production section metric gates use the same source-owned polygon as the metric kernel."""
from types import SimpleNamespace as NS
from shapely.geometry import Polygon
import pytest

from pb_authenticated_section_metric import published_metric_area_agrees, validated_scaled_parent_polygon
from pb_section_figured_metric_connection import _native_figured_polygon_metric

RING=((0,0),(10,0),(10,4),(4,4),(4,10),(0,10))
BOUNDS=(0,0,10,10)


def record(ring=RING):
    return NS(source_dimension_page_id="7",area_evidence=NS(
        method="authenticated_same_view_figured_dimensions",
        metadata={"face_polygon_area":True,"metric_face_polygon_pdf_pts":ring}))


def test_exact_nonrectangular_parent_recomputes_independent_axis_area():
    r=record()
    assert _native_figured_polygon_metric(r,r,Polygon(RING),BOUNDS,4000,4000,"7")==pytest.approx(10.24)
    # A cross-page metric, unretained face, or same-box different shape is not a proof.
    assert _native_figured_polygon_metric(r,r,Polygon(RING),BOUNDS,4000,4000,"8") is None
    assert _native_figured_polygon_metric(r,None,Polygon(RING),BOUNDS,4000,4000,"7") is None
    assert _native_figured_polygon_metric(r,r,Polygon(((0,0),(10,0),(10,10),(0,10))),BOUNDS,4000,4000,"7") is None
    del r.area_evidence.metadata["metric_face_polygon_pdf_pts"]
    assert _native_figured_polygon_metric(r,r,Polygon(RING),BOUNDS,4000,4000,"7") is None


def test_existing_six_decimal_metric_publication_is_not_rejected():
    measured=64*(103.123/1000)**2
    assert published_metric_area_agrees(measured,round(measured,6))
    assert not published_metric_area_agrees(measured,round(measured,6)+.000001)
    assert validated_scaled_parent_polygon(parent_ring=RING,interior_holes=(),
        source_area_pts2=64,mm_per_point=103.123,parent_area_m2=round(measured,6)).area==64
