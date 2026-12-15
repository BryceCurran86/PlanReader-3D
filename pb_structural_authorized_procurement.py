"""Explicit schedule length extraction and authorized stock review.

Only exact member-owned definition evidence is used. No bbox, opening span,
default stock length or generic linear-metre rate substitutes for a cut length.
"""
import re
from decimal import Decimal, ROUND_HALF_UP
from pb_structural_member_procurement_bridge import FabricationLength, reconcile_member_lengths
from pb_material_stock_cut_review import StockOption, plan_stock_cuts
from pb_vr_live_ratebook_store import load_authorized_cost_book

_LENGTH = re.compile(r"\b(?:CUT|FABRICATION)\s+LENGTH\s*[:=]\s*([1-9][0-9]*)\s*mm\b", re.I)


def extract_definition_lengths(resolution):
    """Strict explicit cut-length token on an already resolved member definition."""
    by_id = {d.definition_id: d for d in resolution.definitions}
    if len(by_id) != len(resolution.definitions):
        raise ValueError("duplicate definition")
    records = []
    for member in resolution.members:
        if len(member.definition_ids) != 1:
            continue
        definition = by_id.get(member.definition_ids[0])
        if definition is None or definition.member_kind != member.member_kind:
            continue
        if not definition.source_evidence_ids:
            continue
        matches = _LENGTH.findall(definition.section_spec)
        if len(matches) != 1:
            continue
        records.append(FabricationLength(member.physical_member_id,
            resolution.selector.source_sha256, resolution.selector.snapshot_id,
            definition.section_spec, int(matches[0]), definition.source_evidence_ids[0]))
    return tuple(records)


def resolve_fabrication_lengths(resolution, geometry=()):
    from pb_structural_geometry_fabrication import derive_geometry_lengths
    records = {row.physical_member_id: row for row in extract_definition_lengths(resolution)}
    for row in derive_geometry_lengths(resolution, geometry):
        existing = records.get(row.physical_member_id)
        if existing is not None and existing.length_mm != row.length_mm:
            raise ValueError("explicit schedule and geometry length conflict")
        records.setdefault(row.physical_member_id, row)
    return tuple(records[k] for k in sorted(records))


def stock_options_from_company_rates(book, catalog):
    """Explicit server catalog maps material/stock length to company rate key.

    Catalog tuples: (material_key, length_mm, rate_key). Company rate must be
    per purchased piece, material-only. Other cost components are not stock
    prices; procurement already accounts for waste via cut allocation.
    """
    rates = {}
    for binding in book.bindings:
        rate = binding.rate
        if rate.rate_key in rates and rates[rate.rate_key] != rate:
            raise ValueError("conflicting company rate")
        rates[rate.rate_key] = rate
    options = []
    for material, length, key in catalog:
        rate = rates.get(key)
        if rate is None or rate.unit != "No." or rate.currency != book.currency:
            continue
        if rate.material_cost_per_unit <= 0 or any((rate.labour_cost_per_unit,
                rate.subcontract_cost_per_unit, rate.plant_cost_per_unit,
                rate.material_waste_pct)):
            continue
        cents = int((Decimal(str(rate.material_cost_per_unit)) * 100).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP))
        if cents > 0:
            options.append(StockOption(material, length, cents, rate.evidence_ids[0], book.currency))
    return tuple(options)


def run_authorized_structural_review(connection, principal, workspace, resolution, catalog, *, kerf_mm):
    """Server-only review using current source and existing protected ratebook."""
    if (resolution.selector.source_sha256.lower() != workspace.scope.source_sha256.lower()
            or resolution.selector.snapshot_id != workspace.scope.snapshot_id):
        raise ValueError("structural source scope conflict")
    book = load_authorized_cost_book(connection, principal, workspace)
    return review_with_authorized_book(workspace, resolution, catalog, book, kerf_mm=kerf_mm)


def review_with_authorized_book(workspace, resolution, catalog, book, *, kerf_mm, geometry=()):
    from pb_vr_live_costing import LiveCostBook
    if type(book) is not LiveCostBook or (book.tenant_id, book.workspace_id, book.source_sha256.lower(), book.snapshot_id) != (workspace.tenant_id, workspace.scope.workspace_id, workspace.scope.source_sha256.lower(), workspace.scope.snapshot_id):
        raise ValueError("rate book scope conflict")
    if resolution.selector.source_sha256.lower() != workspace.scope.source_sha256.lower() or resolution.selector.snapshot_id != workspace.scope.snapshot_id:
        raise ValueError("structural source scope conflict")
    cuts, missing = reconcile_member_lengths(resolution, resolve_fabrication_lengths(resolution, geometry))
    # Definition text is not a normalized material SKU; catalog must explicitly
    # match the entire source section specification, with no fuzzy substitution.
    options = stock_options_from_company_rates(book, catalog)
    return {"missing_lengths": missing, "stock_review": plan_stock_cuts(cuts, options, kerf_mm=kerf_mm),
            "commercial_projection_allowed": False}
