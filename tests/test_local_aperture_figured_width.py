from dataclasses import replace
from pb_local_aperture_frame_authority import local_figured_width_mm
from pb_opening_label_dimension_authority import OpeningLabelDimensionResult, OpeningLabelDimensionEvidence
from pb_migration_contracts import EvidenceResolutionStatus as S


def test_owned_single_door_width_needs_no_scale():
    evidence = OpeningLabelDimensionEvidence('receipt','door','3',None,('text',),'870',(870.,),None,None)
    result = OpeningLabelDimensionResult(S.CORROBORATED,(),evidence)
    assert local_figured_width_mm(result,'door','door') == 870
    assert local_figured_width_mm(result,'other','door') is None
    assert local_figured_width_mm(result,'door',None) == 870
    assert local_figured_width_mm(result,'door','window') is None
    assert local_figured_width_mm(replace(result,status=S.CONFLICT),'door','door') is None
    assert local_figured_width_mm(replace(result,evidence=replace(evidence,source_text_observation_ids=())),'door','door') is None


def test_swing_width_accepts_hinge_without_exact_second_jamb(monkeypatch):
    from pb_local_aperture_frame_authority import LocalApertureFrame, local_swing_width
    from pb_source_swing_figured_width_shadow import SwingFiguredWidthCallout
    import pb_source_quarter_swing_opening_kind_shadow as sw
    from pb_opening_kind_authority import SOURCE_QUARTER_SWING_AND_RADIAL_LEAF
    f=LocalApertureFrame('f','a',(),(0.,0.),(1.,0.),30.,(),())
    w=dict(centre=(0.,0.),open_tip=(0.,24.),closed_tip=(24.,0.),radius=24.,pattern=SOURCE_QUARTER_SWING_AND_RADIAL_LEAF,arc=1,leaf=2)
    monkeypatch.setattr(sw,'_witnesses',lambda drawings:(w,))
    callout=SwingFiguredWidthCallout('label',870.,(8.,8.,12.,12.))
    assert local_swing_width(f,[f],[],[callout])[:2] == (870.,'label')
    assert local_swing_width(f,[f,replace(f,opening_id='b')],[],[callout]) is None
    assert local_swing_width(f,[f],[],[callout,replace(callout,callout_id='second')]) is None


def test_slider_descriptor_and_title_scale():
    from types import SimpleNamespace as N
    from pb_local_aperture_frame_authority import LocalApertureFrame, local_slider_label, local_title_ratio
    f=LocalApertureFrame('f','a',(),(0.,0.),(0.,1.),45.,(),())
    l=N(text='2 sld drs',bbox=(-7,14,-2,29),observation_ids=('s',))
    assert local_slider_label(f,[l]) is l
    assert local_slider_label(f,[l,l]) is None
    assert local_slider_label(f,[N(text='870',bbox=l.bbox,observation_ids=('x',))]) is None
    words=[N(text=t,center=(x,10),observation_id=str(x)) for x,t in [(0,'SCALE'),(20,'1'),(30,':'),(40,'100'),(70,'@A3')]]
    assert local_title_ratio(words)[0]==100
    assert local_title_ratio(words[1:]) is None


def test_vertical_slider_split_native_words():
    from types import SimpleNamespace as N
    from pb_local_aperture_frame_authority import LocalApertureFrame, local_slider_words
    f=LocalApertureFrame('f','a',(),(0.,0.),(0.,1.),45.,(),())
    words=[N(text=t,center=(-5,y),bbox=(-7,y-2,-3,y+2),observation_id=t) for t,y in [('2',29),('sld',23),('drs',16)]]
    assert local_slider_words(f,words).text=='2 sld drs'
    assert local_slider_words(f,words[:2]) is None


def test_dimension_extension_requires_feature_not_hash():
    from pb_native_dimension_cap_evidence import _dimension_end_reaches_geometry as reaches
    lines={'extension':(0,0,0,20),'wall':(-10,22,10,22)}
    assert reaches((0,0),(0,1),(1,0),lines,())
    assert not reaches((0,0),(0,1),(1,0),{'extension':lines['extension']},())
    assert not reaches((0,0),(0,1),(1,0),{**lines,'tick':(0,22,2,24)},())
    assert not reaches((0,0),(0,1),(1,0),{**lines,'wall':(-10,30,10,30)},())


def test_dimension_endpoint_rejects_untyped_annotation():
    from pb_native_dimension_cap_evidence import _dimension_end_reaches_geometry as reaches
    lines={'extension':(0,0,0,20),'annotation':(-10,22,10,22)}
    assert not reaches((0,0),(0,1),(1,0),lines,(),feature_ids=set())
    assert reaches((0,0),(0,1),(1,0),lines,(),feature_ids={'annotation'})


def test_slider_geometry_needs_two_offset_leaves_and_returns():
    from pb_local_aperture_frame_authority import LocalApertureFrame, local_slider_geometry
    f=LocalApertureFrame('f','a',(),(0.,0.),(1.,0.),30.,(('left',(0,0,-2,2,0)),('right',(0,0,-2,2,30))),())
    def line(a,b): return dict(type='s',color=(0,0,0),items=[('l',a,b)])
    rows=[line((0,-1),(17,-1)),line((13,1),(30,1)),line((17,-1),(17,0)),line((13,0),(13,1))]
    assert local_slider_geometry(f,rows)==(0,1,2,3)
    assert local_slider_geometry(f,rows[:2]) is None
    assert local_slider_geometry(f,[rows[0],line((13,-1),(30,-1)),*rows[2:]]) is None


def test_independent_dimension_features_require_unique_structural_source():
    from types import SimpleNamespace as N
    from pb_physical_scale_authority import independent_dimension_feature_ids
    from pb_structural_wall_ink_shadow import WALL_NETWORK_INK_CANDIDATE, UNPROVEN
    def native(i,y): return dict(id=i,x1=0,y1=y,x2=20,y2=y)
    def obs(i,y): return N(observation_id=i,start=(20,y),end=(0,y))
    rows=[native('wall',2),native('text',4),native('duplicate',6),native('coincident',6)]
    ds=[N(source_primitive_id=r['id'],classification=UNPROVEN if r['id']=='text' else WALL_NETWORK_INK_CANDIDATE) for r in rows]
    assert independent_dimension_feature_ids([obs('w',2),obs('t',4),obs('d',6)],rows,ds)=={'w'}
    assert independent_dimension_feature_ids([obs('w',2),obs('w2',2)],rows,ds)==set()


def test_dimension_endpoint_requires_unique_feature_station():
    from pb_native_dimension_cap_evidence import _dimension_end_reaches_geometry as reaches
    lines={'extension':(0,0,0,20),'near':(-10,21,10,21),'far':(-10,22,10,22)}
    assert not reaches((0,0),(0,1),(1,0),lines,(),feature_ids={'near','far'})
    assert reaches((0,0),(0,1),(1,0),lines,(),feature_ids={'near'})
    lines['exact']=(-10,20,10,20)
    assert reaches((0,0),(0,1),(1,0),lines,(),feature_ids={'exact','near','far'})


def test_robe_slider_kind_accepts_either_slider_channel_with_nearest_robe_label():
    from types import SimpleNamespace as N
    from pb_local_aperture_frame_authority import LocalApertureFrame, local_robe_slider_kind
    frame=LocalApertureFrame('f','opening-a',(),(0.,0.),(1.,0.),30.,
        (('left',(0,0,-2,2,0)),('right',(0,0,-2,2,30))),())
    def line(a,b): return dict(type='s',color=(0,0,0),items=[('l',a,b)])
    drawings=[line((0,-1),(17,-1)),line((13,1),(30,1)),
              line((17,-1),(17,0)),line((13,0),(13,1))]
    words=[
        N(text='2',center=(8,0),bbox=(7,-1,9,1),observation_id='count'),
        N(text='sld',center=(14,0),bbox=(12,-1,16,1),observation_id='sld'),
        N(text='drs',center=(20,0),bbox=(18,-1,22,1),observation_id='drs'),
        N(text='ROBE',center=(15,10),bbox=(12,8,18,12),observation_id='robe'),
    ]
    result=local_robe_slider_kind(frame,words,drawings)
    assert result is not None and result.opening_subtype=='robe_slider'
    assert result.source_text_observation_ids==('count','sld','drs','robe')
    assert local_robe_slider_kind(frame,words[:-1],drawings) is None
    # Text can recover the kind when vector returns are incomplete.
    assert local_robe_slider_kind(frame,words,drawings[:2]) is not None
    # Vector geometry can recover the kind when descriptor OCR is incomplete.
    geometry_only=local_robe_slider_kind(frame,[words[-1]],drawings)
    assert geometry_only is not None
    assert geometry_only.source_text_observation_ids==('robe',)
    assert geometry_only.source_path_ids
    # A clearly nearer robe label owns the aperture; a distant second label
    # must not suppress the genuine candidate.
    nearer=words+[N(text='WIR',center=(15,-20),bbox=(12,-22,18,-18),observation_id='wir')]
    assert local_robe_slider_kind(frame,nearer,drawings).source_text_observation_ids[-1]=='robe'
    # Equidistant labels remain genuinely ambiguous.
    assert local_robe_slider_kind(frame,words+[N(text='WIR',center=(15,-10),bbox=(12,-12,18,-8),observation_id='wir')],drawings) is None
    assert local_robe_slider_kind(frame,words[:-1]+[N(text='STOREY',center=(15,10),bbox=(12,8,18,12),observation_id='storey')],drawings) is None
    assert local_robe_slider_kind(frame,words[:-1]+[N(text='PANTRY',center=(15,10),bbox=(12,8,18,12),observation_id='pantry')],drawings) is None


def test_robe_slider_kind_accepts_common_source_label_variants():
    from types import SimpleNamespace as N
    from pb_local_aperture_frame_authority import LocalApertureFrame, local_robe_slider_kind
    frame=LocalApertureFrame('f','opening-a',(),(0.,0.),(1.,0.),30.,
        (('left',(0,0,-2,2,0)),('right',(0,0,-2,2,30))),())
    def line(a,b): return dict(type='s',color=(0,0,0),items=[('l',a,b)])
    drawings=[line((0,-1),(17,-1)),line((13,1),(30,1)),
              line((17,-1),(17,0)),line((13,0),(13,1))]
    for index, label in enumerate(('ROBES','WARDROBE','W.I.R.','BUILT-IN ROBE')):
        word=N(text=label,center=(15,10),bbox=(8,8,22,12),observation_id=f'robe-{index}')
        assert local_robe_slider_kind(frame,[word],drawings) is not None


def test_local_scale_receipt_rejects_foreign_scope_and_weak_corroboration():
    from dataclasses import replace
    from pb_physical_scale_authority import PhysicalScaleSelector, verified_local_dimension_scale
    from pb_source_dimension_witness_scale_shadow import DimensionWitnessScaleShadowResult
    selector=PhysicalScaleSelector('doc','rev','f'*64,'snap','3','page:3')
    result=DimensionWitnessScaleShadowResult(
        status=S.CORROBORATED,document_id='doc',revision_id='rev',source_sha256='f'*64,
        page_id='3',viewport_id='page:3',mm_per_point=3.5,implied_scale_denominator=99.2,
        corroborating_witness_ids=('w1','w2'),corroborating_ratio_denominators=(),reason_codes=('ok',))
    verified=verified_local_dimension_scale(result,selector)
    assert verified is not None and verified[0]==3.5 and verified[1].startswith('local_dimension_scale_')
    assert verified_local_dimension_scale(replace(result,revision_id='other'),selector) is None
    assert verified_local_dimension_scale(replace(result,corroborating_witness_ids=('w1',)),selector) is None
    for bad_ids in (('w1','w1'), ('w1',''), ('w1',None), ('w1',' w2')):
        assert verified_local_dimension_scale(replace(result,corroborating_witness_ids=bad_ids),selector) is None
    for bad_ratio in (float('nan'), float('inf'), 0., -1., True, '100'):
        assert verified_local_dimension_scale(replace(result,corroborating_witness_ids=('w1',),
            corroborating_ratio_denominators=(bad_ratio,)),selector) is None
    assert verified_local_dimension_scale(replace(result,corroborating_witness_ids=('w1',),corroborating_ratio_denominators=(100.,)),selector) is not None


def test_local_recovery_never_revisits_existing_opening_axes():
    from pb_live_physical_opening_void_composition import _local_aperture_recovery_allowed
    empty=dict(host_frame_record_id=None,area_m2=None,width_m=None,height_m=None,
        width_record_id=None,height_record_id=None,scale_record_id=None,
        opening_void_record_id=None,figured_area_record_id=None)
    assert _local_aperture_recovery_allowed(**empty)
    for field in ('area_m2','width_m','width_record_id','opening_void_record_id','figured_area_record_id'):
        values=dict(empty); values[field]=1.0 if field in {'area_m2','width_m'} else 'retained-receipt'
        assert not _local_aperture_recovery_allowed(**values), field
    # A source-owned height or frame is not a width. The local review is
    # supplementary and must never replace these independently issued axes.
    assert _local_aperture_recovery_allowed(**dict(empty, host_frame_record_id='frame'))
    assert _local_aperture_recovery_allowed(**dict(empty, scale_record_id='scale'))
    assert _local_aperture_recovery_allowed(**dict(empty, height_m=2.1, height_record_id='height'))
    assert not _local_aperture_recovery_allowed(**dict(empty, height_m=2.1))
    assert not _local_aperture_recovery_allowed(**dict(empty, height_record_id='height'))
    assert not _local_aperture_recovery_allowed(**dict(empty, height_m=float('nan'), height_record_id='height'))
