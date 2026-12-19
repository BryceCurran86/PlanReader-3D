import numpy as np
from pb_raster_hash_short_wall_review import review_short_hash_bands


def fixture():
    rgb=np.full((400,400,3),255,np.uint8)
    rgb[100:140,100:108]=0
    stage=dict(scale=dict(status='CONSENSUS',mm_per_pt=35),
        figures=[dict(observation_id='d',value_mm=70,endpoints=[(25,10),(27,10)])],
        reference_lines=[dict(line_id=k,point=(x,10),direction=(0,1),
            observation_ids=['d'],status='PROJECTED_UNAUTHENTICATED') for k,x in [('a',25),('b',27)]])
    return rgb,stage


def test_short_source_band_needs_paired_hashes_and_no_long_line_coverage():
    rgb,stage=fixture()
    def run(segments=()):
        return review_short_hash_bands(rgb,pixels_per_pt=(4,4),stage=stage,segments=segments,
            outer_polygon=[(0,0),(90,0),(90,90),(0,90)])
    out=run()
    assert len(out['candidates'])==1
    assert out['newly_supported_reference_line_ids']==['a','b']
    assert not out['physical_wall_authenticated'] and not out['tracer_geometry_changed']
    assert not run([(26,25,26,50)])['candidates']
    rgb[:]=255
    assert not run()['candidates']
    rgb[100:140,100:108]=0
    stage['reference_lines'].pop()
    assert not run()['candidates']


def test_short_dark_cross_section_is_not_a_wall_run():
    rgb,stage=fixture();rgb[:]=255;rgb[100:108,80:130]=0
    out=review_short_hash_bands(rgb,pixels_per_pt=(4,4),stage=stage,segments=(),
        outer_polygon=[(0,0),(90,0),(90,90),(0,90)])
    assert not out['candidates']
