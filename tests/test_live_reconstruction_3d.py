from types import SimpleNamespace as NS
from pb_live_reconstruction_3d import reconstruction_figure


def test_source_geometry_animation_preserves_positions_and_unknown_height():
    wall=NS(start_m=(1,2),end_m=(5,2),thickness_m=.2,height_m=2.6,height_authority='documented',role='exterior',wall_id='w1')
    unknown=NS(start_m=(5,2),end_m=(5,7),thickness_m=.2,height_m=None,height_authority='unknown_height',role='internal',wall_id='w2')
    room=NS(triangles_m=(((1,2),(5,2),(5,7)),),label='Room',room_id='r1',space_class='internal',ceiling_profile='flat')
    g=NS(walls=[wall,unknown],rooms=[room],vertical_evidence=NS(wall_height_m=None,ceiling_height_m=2.6,nominal_ceiling_height_m=None))
    fig=reconstruction_figure(g)
    assert tuple(fig.data[0].x)==(1,5,5,1,1,5,5,1)
    assert max(fig.frames[7].data[0].z)==2.6
    assert list(fig.frames[7].traces)==[0]
    assert tuple(fig.data[1].z)==(0,0)
    assert fig.frames[-2].name=='Floors' and fig.frames[-1].name=='Ceilings'
    assert fig.data[2].visible is False
