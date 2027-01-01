"""Google Gemini is the only AI PlanReader uses, whatever settings are left from before."""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_old_openai_settings_are_ignored(monkeypatch):
    import pb_planreader_3d_app as app

    monkeypatch.setenv("AI_PROVIDER", "OpenAI")
    monkeypatch.setenv("OPENAI_API_KEY", "old")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert app.resolve_ai_provider() == "Google Gemini"
    assert app.resolve_ai_key(app.resolve_ai_provider()) == ""
    monkeypatch.setenv("GEMINI_API_KEY", "key")
    assert app.resolve_ai_key(app.resolve_ai_provider()) == "key"

    asked = []

    class Answer:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": '{"ok": 1}'}]}}]}

    monkeypatch.setattr(app.requests, "post", lambda url, **_: asked.append(url) or Answer())
    assert app.run_ai_structured("Google Gemini", "key", app.default_ai_model(""), "p", [], {}, "s") == {"ok": 1}
    assert len(asked) == 1 and asked[0].startswith("https://generativelanguage.googleapis.com/")


def test_nothing_installs_or_asks_for_openai():
    files = subprocess.run(["git", "grep", "-il", "openai", "--", "*.py", "*.yaml", "*.txt", "*.bat", "*.ps1", "Dockerfile", ":!tests"],
                           cwd=ROOT, capture_output=True, text=True).stdout.split()
    assert files == []
