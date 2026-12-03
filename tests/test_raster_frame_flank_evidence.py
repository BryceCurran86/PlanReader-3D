from types import SimpleNamespace
from io import BytesIO
from PIL import Image
import numpy as np
from pb_raster_frame_flank_evidence import flank_profiles, remote_overlay_without_aligned_paint


def test_unequal_flanks_remain_separate_in_both_bases():
    g=SimpleNamespace(origin=(100.,200.),axis=(1.,0.),normal=(0.,1.))
    flanks={'left':(-10.,0.,-1.2,.96,0.),'right':(20.,30.,-1.44,1.44,20.)}
    a=flank_profiles(flanks,g,(0.,1.))
    assert a[0][3]==(198.8,200.96) and a[1][3]==(198.56,201.44)
    b=flank_profiles(flanks,g,(0.,-1.))
    assert b[0][3]==(-200.96,-198.8) and b[1][3]==(-201.44,-198.56)
    assert not flank_profiles(flanks,g,(1.,0.))
    assert not flank_profiles({'left':flanks['left']},g,(0.,1.))


def png(a):
    b=BytesIO();Image.fromarray(a).save(b,format='PNG');return b.getvalue()


def test_remote_overlay_requires_no_continuous_neutral_raster_run():
    a=np.full((120,120,3),255,dtype=np.uint8)
    a[60:63,19:22]=0
    kwargs=dict(dpi=72,host_interval=(10.,30.),axis=(0.,1.),normal=(1.,0.),half_band=2.)
    assert remote_overlay_without_aligned_paint((20.,50.,20.,100.),png(a),**kwargs)
    assert not remote_overlay_without_aligned_paint((20.,25.,20.,100.),png(a),**kwargs)
    a[60:64,19:22]=0
    assert not remote_overlay_without_aligned_paint((20.,50.,20.,100.),png(a),**kwargs)
    a[60:64,19:22]=(0,100,0)
    assert remote_overlay_without_aligned_paint((20.,50.,20.,100.),png(a),**kwargs)
