"""Company-owned structural stock catalogue, separate from installed trade rates."""
from dataclasses import dataclass
from pb_material_stock_cut_review import StockOption, plan_stock_cuts
from pb_structural_authorized_procurement import resolve_fabrication_lengths
from pb_structural_member_procurement_bridge import reconcile_member_lengths
from pb_vr_editor_readonly_wsgi import EditorPrincipal, AuthorizedSceneWorkspace

@dataclass(frozen=True)
class StructuralStockCatalogue:
    tenant_id: str
    workspace_id: str
    source_sha256: str
    snapshot_id: str
    revision: str
    currency: str
    options: tuple
    kerf_mm: int

    def __post_init__(self):
        if not self.revision or not self.options or len(self.options) > 100:
            raise ValueError("explicit stock catalogue required")
        if type(self.kerf_mm) is not int or self.kerf_mm < 0:
            raise ValueError("explicit kerf required")
        keys = set()
        for option in self.options:
            if type(option) is not StockOption or option.currency != self.currency:
                raise ValueError("stock currency or type conflict")
            if option.rate_evidence_id.startswith("TEST-ONLY:"):
                raise ValueError("synthetic rate forbidden")
            key = (option.material_key, option.length_mm)
            if key in keys:
                raise ValueError("duplicate stock SKU")
            keys.add(key)

def review_company_stock(principal, workspace, resolution, catalogue, *, geometry=()):
    if (not isinstance(principal, EditorPrincipal) or
            not isinstance(workspace, AuthorizedSceneWorkspace) or
            principal.tenant_id != workspace.tenant_id or
            workspace.scope.workspace_id not in principal.allowed_preview_workspace_ids):
        raise PermissionError("structural stock access denied")
    if type(catalogue) is not StructuralStockCatalogue:
        raise TypeError("company catalogue required")
    scope = workspace.scope
    if (catalogue.tenant_id, catalogue.workspace_id, catalogue.source_sha256,
        catalogue.snapshot_id) != (workspace.tenant_id, scope.workspace_id,
                                   scope.source_sha256, scope.snapshot_id):
        raise ValueError("stock catalogue scope conflict")
    if (resolution.selector.source_sha256, resolution.selector.snapshot_id) != (
            scope.source_sha256, scope.snapshot_id):
        raise ValueError("member source scope conflict")
    cuts, missing = reconcile_member_lengths(resolution, resolve_fabrication_lengths(resolution, geometry))
    return {"missing_lengths": missing,
            "stock_review": plan_stock_cuts(cuts, catalogue.options, kerf_mm=catalogue.kerf_mm),
            "catalogue_revision": catalogue.revision,
            "commercial_projection_allowed": False}
