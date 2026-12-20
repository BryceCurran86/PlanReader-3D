"""In-process authenticated structural costing integration; no hosted service."""
from dataclasses import replace

from pb_builder_edition_architecture import CanonicalCompanyRate
from pb_migration_contracts import EvidenceResolutionStatus
from pb_structural_costing_app import make_structural_costing_app
from pb_structural_member_authority import (
    PhysicalStructuralMember, StructuralMemberDefinition,
    StructuralMemberResolution, StructuralMemberSelector,
)
from test_vr_editor_command_preview import _fixture
from test_vr_live_costing import _book
from test_vr_live_costing_wsgi import _request

PATH = "/api/editor/workspaces/w1/costing/structural"
SECTION = "90x45 MGP10 H2 CUT LENGTH: 2397 mm"


def _app(*, authenticated=True, csrf=True, viewer=False, stale=False,
         missing_rate=False, test_key=False, missing_length=False,
         dedicated=False, foreign_catalogue=False):
    principal, ws, ledger, _ = _fixture()
    if viewer:
        principal = replace(principal, allowed_preview_workspace_ids=frozenset())
    calls = []
    selector = StructuralMemberSelector("doc-1", "rev-1",
        "b" * 64 if stale else ws.scope.source_sha256,
        ws.scope.snapshot_id, "scope-1", "lintel")
    definition = StructuralMemberDefinition("def-1", "lintel",
        "90x45 MGP10 H2" if missing_length else SECTION,
        ("definition-evidence",), "1", "plan-1")
    members = tuple(PhysicalStructuralMember(
        f"member-{i}", "lintel", (f"obs-{i}",), (f"ev-{i}",),
        (f"prim-{i}",), ("1",), ("plan-1",), ("def-1",)
    ) for i in range(2))
    resolution = StructuralMemberResolution(EvidenceResolutionStatus.CORROBORATED,
        (), selector, members, (definition,), ())
    key = "TEST-ONLY:stock" if test_key else "fixture-stock-4800"
    rate = CanonicalCompanyRate(rate_key=key, unit="No.", currency="AUD",
        material_cost_per_unit=23.50, evidence_ids=("fixture-rate",))
    base = _book(ws)
    book = replace(base, bindings=() if missing_rate else
        (replace(base.bindings[0], rate=rate),))
    def load_resolution(p, w):
        calls.append("resolution")
        return resolution
    def load_book(p, w):
        calls.append("book")
        return book
    from pb_structural_company_stock_catalogue import StructuralStockCatalogue
    from pb_material_stock_cut_review import StockOption
    import sqlite3
    from contextlib import closing

    def load_catalogue(p, w):
        if not dedicated:
            return [(SECTION, 4800, key)]
        # Isolated fictional company stock records. Never access the app DB.
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE stock (tenant TEXT, material TEXT, length INTEGER, cents INTEGER, evidence TEXT)')
            db.execute('INSERT INTO stock VALUES (?,?,?,?,?)', (ws.tenant_id, SECTION, 4800, 2350, 'fixture-demo-stock-v1'))
            options = tuple(StockOption(material, length, cents, evidence, 'AUD')
                for material, length, cents, evidence in db.execute(
                    'SELECT material,length,cents,evidence FROM stock WHERE tenant=?', (p.tenant_id,)))
        return StructuralStockCatalogue('foreign-company' if foreign_catalogue else ws.tenant_id,
            ws.scope.workspace_id, ws.scope.source_sha256, ws.scope.snapshot_id,
            'demo-catalogue-v1', 'AUD', options, 3)

    app = make_structural_costing_app(
        authenticate_session=lambda env: principal if authenticated else None,
        load_authorized_workspace=lambda p, wid: ws,
        load_authorized_ledger=lambda p, w: (ledger, ()),
        verify_csrf=lambda env, p: csrf,
        load_authorized_cost_book=load_book,
        load_member_resolution=load_resolution,
        load_stock_catalogue=load_catalogue,
        load_kerf_mm=lambda p, w: 3,
    )
    return app, calls, ledger


def test_structural_pricing_end_to_end_review():
    app, calls, ledger = _app()
    status, headers, result = _request(app, {}, path=PATH)
    assert status.startswith("200"), result
    assert calls == ["resolution", "book"]
    assert result["allocated_cost_cents"] == 2350
    assert result["missing_lengths"] == []
    assert len(result["stock_review"]["allocations"]) == 1
    assert result["stock_review"]["unresolved"] == []
    assert result["commercial_projection_allowed"] is False
    assert headers["Cache-Control"] == "no-store, private"
    assert ledger.events == ()


def test_structural_denials_before_providers():
    for kwargs, expected in (({"authenticated": False}, "401"),
                              ({"csrf": False}, "403"),
                              ({"viewer": True}, "403")):
        app, calls, _ = _app(**kwargs)
        assert _request(app, {}, path=PATH)[0].startswith(expected)
        assert calls == []
    app, calls, _ = _app()
    assert _request(app, {"catalogue": []}, path=PATH)[0].startswith("422")
    assert calls == []


def test_structural_missing_data_and_stale_source():
    app, _, _ = _app(missing_rate=True)
    status, _, result = _request(app, {}, path=PATH)
    assert status.startswith("200")
    assert len(result["stock_review"]["unresolved"]) == 2
    assert result["commercial_projection_allowed"] is False
    app, _, _ = _app(missing_length=True)
    status, _, result = _request(app, {}, path=PATH)
    assert status.startswith("200")
    assert result["missing_lengths"] == ["member-0", "member-1"]
    assert result["stock_review"]["allocations"] == []
    for kwargs in ({"stale": True}, {"test_key": True}):
        app, _, _ = _app(**kwargs)
        assert _request(app, {}, path=PATH)[0].startswith("409")


def test_dedicated_demo_company_catalogue_database_to_authenticated_endpoint():
    app, calls, ledger = _app(dedicated=True)
    status, headers, result = _request(app, {}, path=PATH)
    assert status.startswith("200"), result
    assert calls == ["resolution"]
    assert result["allocated_cost_cents"] == 2350
    assert not result["missing_lengths"]
    assert not result["stock_review"]["unresolved"]
    assert not result["commercial_projection_allowed"]
    assert ledger.events == ()


def test_demo_catalogue_never_crosses_tenant():
    app, _, _ = _app(dedicated=True, foreign_catalogue=True)
    assert _request(app, {}, path=PATH)[0].startswith("409")
