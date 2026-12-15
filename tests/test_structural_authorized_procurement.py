from types import SimpleNamespace as NS
from pb_structural_authorized_procurement import extract_definition_lengths, stock_options_from_company_rates
from pb_builder_edition_architecture import CanonicalCompanyRate


def test_extract_only_explicit_unique_owned_length():
    definition = NS(definition_id="d", member_kind="lintel",
                    section_spec="LVL 300x45 CUT LENGTH: 2200 mm",
                    source_evidence_ids=("e",))
    member = NS(definition_ids=("d",), member_kind="lintel", physical_member_id="p")
    resolution = NS(definitions=(definition,), members=(member,),
                    selector=NS(source_sha256="a"*64, snapshot_id="s"))
    lengths = extract_definition_lengths(resolution)
    assert len(lengths) == 1 and lengths[0].length_mm == 2200
    definition.section_spec = "LVL 300x45"
    assert extract_definition_lengths(resolution) == ()
    definition.section_spec = "LVL CUT LENGTH: 2200 mm CUT LENGTH: 2400 mm"
    assert extract_definition_lengths(resolution) == ()


def test_stock_rate_exact_key_and_units():
    rate = CanonicalCompanyRate(rate_key="stock:LVL:4800", unit="No.", currency="AUD",
                               material_cost_per_unit=45.25, evidence_ids=("rate:1",))
    book = NS(bindings=(NS(rate=rate),), currency="AUD")
    result = stock_options_from_company_rates(book, [("LVL", 4800, rate.rate_key),
                                                       ("LVL", 3600, "missing")])
    assert len(result) == 1
    assert result[0].price_cents == 4525
    assert result[0].length_mm == 4800


import pytest
from dataclasses import replace
from pb_migration_contracts import EvidenceResolutionStatus
from pb_structural_geometry_fabrication import RoofMemberGeometryLength, derive_geometry_lengths

@pytest.mark.parametrize("kind,host,end,expected", [
    ("rafter", "individual_roof_member_axis", (3000,0,4000),5000),
    ("hip_rafter", "individual_roof_member_axis", (2000,3000,6000),7000),
    ("valley_rafter", "individual_roof_member_axis", (2000,3000,-6000),7000),
    ("jack_rafter", "individual_roof_member_axis", (1200,0,900),1500),
    ("truss_top_chord", "individual_truss_component_axis", (2400,0,1800),3000),
    ("truss_bottom_chord", "individual_truss_component_axis", (4800,0,0),4800),
    ("truss_web", "individual_truss_component_axis", (0,0,1800),1800),
])
def test_roof_member_exact_axis_and_end_evidence(kind,host,end,expected):
    resolution = NS(status=EvidenceResolutionStatus.CORROBORATED,
        unresolved_observation_ids=(), selector=NS(source_sha256="a"*64,snapshot_id="s"),
        members=(NS(physical_member_id="p",member_kind=kind,definition_ids=("d",),
                    source_evidence_ids=("axis","start","end")),),
        definitions=(NS(definition_id="d",member_kind=kind,section_spec="90x45 MGP10",
                        source_evidence_ids=("spec",)),))
    row = RoofMemberGeometryLength("p","a"*64,"s","d",host,(0,0,0),end,20,-10,
                                   "axis","start","end","spec")
    assert derive_geometry_lengths(resolution,(row,))[0].length_mm == expected+10
    for invalid in (replace(row,snapshot_id="stale"),replace(row,end_xyz_mm=(0,0,0)),
                    replace(row,start_connection_evidence_id="foreign"),
                    replace(row,host_kind="truss_spacing"),replace(row,specification_evidence_id="foreign")):
        with pytest.raises(ValueError):
            derive_geometry_lengths(resolution,(invalid,))
    with pytest.raises(ValueError):
        derive_geometry_lengths(resolution,(row,row))


def test_native_roof_axis_discovery_and_scope():
    import fitz
    from pb_structural_roof_endpoint_discovery import discover_roof_member_endpoints
    import hashlib
    with fitz.open() as source:
        layer = source.add_ocg("STRUCTURAL ROOF HIP RAFTER AXIS")
        page = source.new_page()
        page.insert_text((72,72), "ROOF FRAMING PLAN")
        page.draw_line((100,100),(200,200),oc=layer)
        page.draw_line((100,200),(200,100))
        other = source.new_page()
        other.insert_text((72,72),"GENERAL NOTES")
        other.draw_line((100,100),(200,200),oc=layer)
        raw = source.tobytes()
    digest = hashlib.sha256(raw).hexdigest()
    with fitz.open(stream=raw,filetype="pdf") as doc:
        report = discover_roof_member_endpoints(doc,[0,1],lambda i:doc[i].get_text(),digest)
        assert report["examined_pages"] == [1]
        assert len(report["candidates"]) == 1
        row = report["candidates"][0]
        assert row["member_kind"] == "hip_rafter"
        assert row["endpoints_source_pts"] == ((100.,100.),(200.,200.))
        assert row["source_sha256"] == digest
        assert row["commercial_projection_allowed"] is False
        assert "metric_xyz_registration" in row["missing_authorities"]
        assert discover_roof_member_endpoints(doc,[1],lambda i:doc[i].get_text(),digest)["status"] == "abstained"


def test_registered_roof_xyz_to_fabrication_and_rejection():
    from pb_migration_contracts import stable_contract_id
    from pb_structural_member_authority import (
        StructuralMemberResolution, StructuralMemberSelector,
        PhysicalStructuralMember, StructuralMemberDefinition)
    from pb_structural_roof_xyz_registration import RoofAxisRegistration, convert_registered_roof_axes
    from pb_structural_authorized_procurement import resolve_fabrication_lengths
    sha = "a"*64
    payload = dict(source_sha256=sha, page=1, path_index=0, member_kind="rafter",
                   endpoints_source_pts=((0.,0.),(100.,0.)),source_layer="RAFTER AXIS")
    cid = stable_contract_id("roof_axis_candidate_v1",payload)
    candidate = dict(payload,candidate_id=cid)
    selector = StructuralMemberSelector("doc","rev",sha,"snap","roof","rafter")
    evidence = (cid,"cal-a","cal-b","cal-c","start","end")
    member = PhysicalStructuralMember("p","rafter",("obs",),evidence,("axis",),("1",),("plan",),("d",))
    definition = StructuralMemberDefinition("d","rafter","90x45 MGP10",("spec",),"1","plan")
    resolution = StructuralMemberResolution(EvidenceResolutionStatus.CORROBORATED,(),selector,(member,),(definition,),())
    reg = RoofAxisRegistration("p",cid,sha,"snap",1,"d",
        ((0,0),(100,0),(0,100)),((0,0,2500),(3000,0,4000),(0,3000,2500)),
        "roof_plan",("cal-a","cal-b","cal-c"),10,-5,"start","end","spec")
    rows = convert_registered_roof_axes(resolution,[candidate],[reg])
    assert rows[0].start_xyz_mm == (0,0,2500)
    assert rows[0].end_xyz_mm == (3000,0,4000)
    assert resolve_fabrication_lengths(resolution,rows)[0].length_mm == 3359
    for invalid in (replace(reg,snapshot_id="old"),
                    replace(reg,calibration_evidence_ids=("cal-a","cal-b","wrong")),
                    replace(reg,metric_controls_mm=((0,0,2500),(3000,0,4000),(0,2000,2500))),
                    replace(reg,source_controls=((0,0),(50,0),(0,50))),
                    replace(reg,end_connection_evidence_id="wrong")):
        with pytest.raises(ValueError):
            convert_registered_roof_axes(resolution,[candidate],[invalid])
    with pytest.raises(ValueError):
        convert_registered_roof_axes(resolution,[dict(candidate,page=2)],[reg])
