import numpy as np
from pb_raster_fixed_wall_contacts import recover_raster_contacts


def fixture():
    rgb=np.full((240,240,3),255,np.uint8)
    wall=np.zeros((240,240),bool)
    wall[10:40,80:90]=True
    wall[160:200,80:90]=True
    rgb[wall]=0
    rgb[40:160,82]=0
    rgb[40:160,86]=0
    words=[(15,17,17,24,'2',0,0,0),(15,24,17,28,'sld',0,0,1),(15,28,17,33,'drs',0,0,2),
           (25,22,27,28,'ROBE',1,0,0)]
    return rgb,wall,words


def test_robe_requires_rails_hosts_and_label_and_keeps_wall_inventory():
    rgb,wall,words=fixture(); before=wall.copy()
    def run(w=words):
        return recover_raster_contacts(rgb,wall,wall,w,pixels_per_pt=(4,4),mm_per_pt=35)
    result,seam,receipts=run()
    assert len(receipts)==1 and not receipts[0]['physical_opening_authenticated']
    assert result[40:160,82].all() and np.array_equal(before,wall)
    assert not run(words[:-1])[2]
    rgb[40:160,86]=255
    assert not run()[2]


def test_contact_repair_requires_original_ink():
    rgb=np.full((60,60,3),255,np.uint8); wall=np.zeros((60,60),bool)
    wall[20:30,10:20]=True;wall[20:30,22:32]=True;rgb[wall]=0
    rgb[20:30,20:22]=(43,0,0)
    result,seam,_=recover_raster_contacts(rgb,wall,wall,[],pixels_per_pt=(4,4),mm_per_pt=35)
    assert seam[20:30,20:22].all()
    assert not wall[20:30,20:22].any()
    rgb[20:30,20:22]=255
    assert not recover_raster_contacts(rgb,wall,wall,[],pixels_per_pt=(4,4),mm_per_pt=35)[1].any()
