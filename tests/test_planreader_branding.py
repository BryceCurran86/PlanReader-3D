import pb_planreader_3d_app as app

def test_brand_and_legacy_quote_header(monkeypatch):
    assert app.APP_NAME == "PlanReader & 3D Take-off"
    for old in ("Premier Brushworks Pty Ltd", "PB", "PB PlanReader", "Premier Brushworks"):
        monkeypatch.setattr(app, "workspace_setting", lambda *a, **k: old)
        assert app._quote_company_name(1) == "PlanReader"
    monkeypatch.setattr(app, "workspace_setting", lambda *a, **k: "Example Builders")
    assert app._quote_company_name(1) == "Example Builders"


def test_production_launcher_branding():
    import subprocess, sys
    subprocess.run([sys.executable, "-B", "-c", "import pb_planreader_v133_app as production; assert production.app.APP_NAME == 'PlanReader & 3D Take-off'"], check=True)
