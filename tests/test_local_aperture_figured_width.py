from dataclasses import replace
from pb_local_aperture_frame_authority import local_figured_width_mm
from pb_opening_label_dimension_authority import OpeningLabelDimensionResult, OpeningLabelDimensionEvidence
from pb_migration_contracts import EvidenceResolutionStatus as S


def test_owned_single_door_width_needs_no_scale():
    evidence = OpeningLabelDimensionEvidence('receipt','door','3',None,('text',),'870',(870.,),None,None)
    result = OpeningLabelDimensionResult(S.CORROBORATED,(),evidence)
    assert local_figured_width_mm(result,'door','door') == 870
    assert local_figured_width_mm(result,'other','door') is None
    assert local_figured_width_mm(result,'door',None) is None
    assert local_figured_width_mm(replace(result,status=S.CONFLICT),'door','door') is None
    assert local_figured_width_mm(replace(result,evidence=replace(evidence,source_text_observation_ids=())),'door','door') is None
