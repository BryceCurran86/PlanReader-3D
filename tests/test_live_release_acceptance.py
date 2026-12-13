from types import SimpleNamespace
from pb_live_release_acceptance import run_probe, install
import pb_live_release_acceptance as live


def test_probe_requires_current_loaded_head_and_all_checks(monkeypatch):
    a = "a"*40
    monkeypatch.setattr(live, "current_build_head", lambda: a)
    monkeypatch.setattr(live, "_floor", lambda: True)
    monkeypatch.setattr(live, "_ceiling", lambda: True)
    monkeypatch.setattr(live, "_pricing", lambda app: True)
    first = run_probe(None, a)
    assert first["passed"] and not first["original_source_acceptance"]
    assert first["run_id"] != run_probe(None, a)["run_id"]
    assert not run_probe(None, "b"*40)["passed"]
    monkeypatch.setattr(live, "_pricing", lambda app: False)
    assert not run_probe(None, a)["passed"]


def test_probe_exceptions_fail_closed(monkeypatch):
    monkeypatch.setattr(live, "current_build_head", lambda: "a"*40)
    def fail():
        raise RuntimeError("synthetic fault")
    monkeypatch.setattr(live, "_floor", fail)
    monkeypatch.setattr(live, "_ceiling", lambda: True)
    monkeypatch.setattr(live, "_pricing", lambda app: True)
    r = run_probe(None, "a"*40)
    assert not r["passed"] and r["checks"]["floor_installation"]["failure"] == "RuntimeError"


def test_install_is_idempotent(monkeypatch):
    monkeypatch.setattr(live, "startup_build_head", lambda: "a"*40)
    app = SimpleNamespace(sidebar_workspace_selector=lambda *a, **k: 1)
    install(app)
    first = app.sidebar_workspace_selector
    install(app)
    assert app.sidebar_workspace_selector is first
