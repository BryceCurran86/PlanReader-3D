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
