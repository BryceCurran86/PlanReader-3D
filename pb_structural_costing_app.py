"""Compose existing authenticated costing providers with structural review.

The deployment owns the authenticated resolution and catalogue readers.
No demo prices, browser schedule data, or anonymous fallbacks are accepted.
"""
from pb_structural_member_authority import StructuralMemberResolution
from pb_vr_live_costing_wsgi import make_vr_live_costing_wsgi_app


def make_structural_costing_app(*, authenticate_session, load_authorized_workspace,
        load_authorized_ledger, verify_csrf, load_authorized_cost_book,
        load_member_resolution, load_stock_catalogue, load_kerf_mm,
        load_catalogue_rate=None, load_member_geometry=None,
        load_roof_axis_registration=None):
    if not all(callable(p) for p in (load_member_resolution, load_stock_catalogue, load_kerf_mm)):
        raise ValueError("structural costing requires server-owned providers")

    if load_member_geometry is not None and not callable(load_member_geometry):
        raise TypeError('geometry provider must be callable')

    if load_roof_axis_registration is not None and not callable(load_roof_axis_registration):
        raise TypeError('roof registration provider must be callable')

    def load_structural_procurement(principal, workspace):
        if principal.tenant_id != workspace.tenant_id or workspace.scope.workspace_id not in principal.allowed_preview_workspace_ids:
            raise PermissionError("structural procurement access denied")
        resolution = load_member_resolution(principal, workspace)
        if type(resolution) is not StructuralMemberResolution:
            raise ValueError("physical structural resolution required")
        from pb_structural_company_stock_catalogue import StructuralStockCatalogue
        geometry = tuple(load_member_geometry(principal, workspace)) if load_member_geometry is not None else ()
        if load_roof_axis_registration is not None:
            from pb_structural_roof_xyz_registration import convert_registered_roof_axes
            candidates, registrations = load_roof_axis_registration(principal, workspace)
            geometry += convert_registered_roof_axes(resolution, candidates, registrations)
        supplied = load_stock_catalogue(principal, workspace)
        if type(supplied) is StructuralStockCatalogue:
            return resolution, supplied, geometry
        catalog = tuple(supplied)
        kerf = load_kerf_mm(principal, workspace)
        if len(catalog) > 100 or type(kerf) is not int or kerf < 0:
            raise ValueError("invalid procurement policy")
        for material, length, key in catalog:
            if not isinstance(key, str) or key.startswith("TEST-ONLY:"):
                raise ValueError("test pricing forbidden in production provider")
        return resolution, catalog, kerf, geometry

    return make_vr_live_costing_wsgi_app(
        authenticate_session, load_authorized_workspace, load_authorized_ledger,
        verify_csrf, load_authorized_cost_book,
        load_catalogue_rate=load_catalogue_rate,
        load_structural_procurement=load_structural_procurement)
