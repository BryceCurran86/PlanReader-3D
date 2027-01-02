"""PlanReader and its 3D editor as they run online: one address, lasting storage, and nobody in without a good link or login."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
HOUSE = {"scope": {k: "x" for k in ("workspaceId", "projectId", "documentId", "revisionId", "snapshotId", "sourceSha256", "modelRevision")}}


@pytest.fixture
def online(tmp_path, monkeypatch):
    monkeypatch.setenv("PLANREADER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PLANREADER_SESSION_SECRET", "s" * 40)
    monkeypatch.setenv("PLANREADER_VR_HOSTED", "1")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://plans.example.com/")
    import pb_vr_local_suite_server as vr

    monkeypatch.setattr(vr, "VR_WORKSPACES_ROOT", tmp_path / "vr_workspaces")
    import pb_planreader_server as server

    monkeypatch.setattr(server, "_editor", [])

    def publish(name, company):
        return vr.publish_workspace_to_local_vr(name, manifest=dict(HOUSE), design_draft={"geometry": {}}, organization_id=company,
                                                workspaces_root=tmp_path / "vr_workspaces")

    routes = Starlette(routes=server.ROUTES)
    yield publish, lambda: TestClient(routes, base_url="https://plans.example.com", follow_redirects=False)
    for s in server._editor:
        s.shutdown()


def _path(url):
    assert url.startswith("https://plans.example.com/studio?")
    return url[len("https://plans.example.com"):]


def test_a_house_opens_from_its_link_only_and_a_clients_link_cannot_change_it(online):
    publish, browser = online
    made = publish("house", 7)
    slug = made["workspace_slug"]
    at = f"/api/editor/workspaces/{slug}"

    stranger = browser()
    assert stranger.get(f"/studio?workspace={slug}").status_code == 200
    assert stranger.get(at + "/manifest").status_code == 403
    assert stranger.post(at + "/save", json={}).status_code == 403
    assert stranger.get("/api/workspaces").json() == {"workspaces": []}
    assert stranger.get("/api/vr-studio/session/room/state").status_code == 403
    assert stranger.post("/api/review-issues", json={}).status_code == 403

    client = browser()
    opened = client.get(_path(made["desktop_client_url"]))
    assert "; Secure" in opened.headers["set-cookie"]
    assert client.get(at + "/manifest").status_code == 200
    assert client.post(at + "/save", json={"geometry": {}}).status_code == 403
    assert client.post(at + "/publish-jobhub", json={}).status_code == 403
    assert client.get("/api/health").json()["client_access"] == ""

    builder = browser()
    builder.get(_path(made["desktop_url"]))
    assert builder.post(at + "/save", json={"geometry": {}}).status_code == 200
    health = builder.get("/api/health").json()
    assert health["quest_https_url"] == "https://plans.example.com/studio"
    assert health["client_access"] and health["client_access"] in made["desktop_client_url"]
    builder.get(_path(made["desktop_client_url"]))      # looking at the client's link does not lose the builder's own
    assert builder.post(at + "/save", json={"geometry": {}}).status_code == 200


def test_one_company_cannot_open_anothers_house_nor_one_nobody_owns(online):
    publish, browser = online
    ours, theirs, nobodys = publish("house", 7), publish("house", 8), publish("old", None)
    person = browser()
    person.get(_path(ours["desktop_url"]))
    assert person.get("/api/workspaces").json() == {"workspaces": [ours["workspace_slug"]]}
    for other in (theirs, nobodys):
        assert person.get(f"/api/editor/workspaces/{other['workspace_slug']}/manifest").status_code == 403


def test_the_editors_other_accounts_and_pages_are_not_online(online):
    _, browser = online
    b = browser()
    for path in ("/onboarding", "/pricing", "/api/commercial/status", "/api/commercial/preflight", "/portal/x", "/studio/../dashboard2", "/assets/../../AGENTS.md"):
        r = b.get(path)
        assert r.status_code in (307, 404), path
    assert b.post("/api/commercial/auth/register", json={}).status_code in (404, 405)
    assert b.get("/studio/?workspace=a").headers["location"] == "/studio?workspace=a"
    assert b.get("/dashboard").headers["location"] == "/"
    assert b.post("/api/editor/workspaces/x/save", content=b"1" * (25 * 1024 * 1024 + 1)).status_code == 413


def test_everything_saved_goes_to_the_lasting_disk(tmp_path):
    code = ("import json,pb_vr_local_suite_server as v,pb_residential_ratebook_store as r,pb_company_ratebook as c,pb_ordered_review_security as o,pb_company_plan as p;"
            "p.vr_access_secret();print(json.dumps([str(x) for x in (v.VR_WORKSPACES_ROOT,r.DEFAULT_RATEBOOK_DB,c.company_ratebook_path(('1','2','a')),o.scoped_ratebook_path(('1','2','a')))]))")
    env = {**os.environ, "PLANREADER_DATA_DIR": str(tmp_path)}
    env.pop("PLANREADER_SESSION_SECRET", None)
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, check=True).stdout
    assert all(Path(p).is_relative_to(tmp_path) for p in json.loads(out.strip().splitlines()[-1]))
    assert (tmp_path / ".vr_access_secret").is_file()


@pytest.mark.parametrize("bridge_up", [False, True])
def test_online_nobody_gets_in_when_sign_in_cannot_be_checked(tmp_path, monkeypatch, bridge_up):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("PLANREADER_ENV", "production")
    monkeypatch.setenv("PLANREADER_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("PLANREADER_PASSWORD", raising=False)
    bridge = "type('B',(),{'table_names':lambda s:(_ for _ in ()).throw(OSError())})()" if bridge_up else "None"
    page = AppTest.from_string(f"import pb_planreader_3d_app as a\na.login_screen({bridge})", default_timeout=60).run()
    assert page.error and not page.button


def test_ten_wrong_passwords_close_a_username_for_a_while(tmp_path, monkeypatch):
    import sqlite3

    from streamlit.testing.v1 import AppTest
    import pb_planreader_3d_app as a

    db = tmp_path / "jobhub.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE app_users (id INTEGER PRIMARY KEY, username TEXT, password_hash TEXT, role TEXT, organization_id INTEGER)")
    import hashlib
    con.execute("INSERT INTO app_users VALUES (1,'Ann',?,'admin',7)", (hashlib.sha256(b"right").hexdigest(),))
    con.commit()
    con.close()
    bridge = a.JobHubBridge("sqlite", str(db))
    assert a.authenticate_jobhub_user(bridge, "ann", "right")["company_id"] == 7      # so their own ratebook opens
    a._sign_in_tries().clear()
    page = AppTest.from_string(f"import pb_planreader_3d_app as a\na.login_screen(a.JobHubBridge('sqlite', r'{db}'))", default_timeout=60).run()

    def attempt(name, password):
        page.text_input[0].set_value(name)
        page.text_input[1].set_value(password)
        page.button[0].click().run()
        return [e.value for e in page.error]

    for _ in range(10):
        assert attempt("Ann", "wrong") == ["Invalid username or password."]
    assert "15 minutes" in attempt("ann", "right")[0]
    assert "15 minutes" not in attempt("bob", "wrong")[0]
    a._sign_in_tries().clear()
    attempt("ann", "right")
    assert page.session_state["planreader_user"]["username"] == "Ann"
    assert "password_hash" not in page.session_state["planreader_user"]


def _jobhub(path):
    import hashlib
    import sqlite3

    con = sqlite3.connect(path)
    con.executescript("""CREATE TABLE app_users (id INTEGER PRIMARY KEY, username TEXT, password_hash TEXT, role TEXT, active INTEGER, organization_id INTEGER);
        CREATE TABLE organizations (id INTEGER PRIMARY KEY, subscription_status TEXT);
        CREATE TABLE organization_settings (organization_id INTEGER, setting_key TEXT, setting_value TEXT);
        CREATE TABLE jobs (id INTEGER PRIMARY KEY, job_no TEXT, job_name TEXT, organization_id INTEGER);
        INSERT INTO organizations VALUES (7,'Active'),(8,'Active');
        INSERT INTO jobs VALUES (1,'J1','Ours',7),(2,'J2','Theirs',8);""")
    con.execute("INSERT INTO app_users VALUES (1,'Ann',?,'admin',1,7)", (hashlib.sha256(b"right").hexdigest(),))
    con.commit()
    return con


def test_the_whole_app_signs_a_jobhub_login_in_to_its_own_jobs_and_out_when_switched_off(tmp_path, monkeypatch):
    """Through every wrapper the real start file puts on: one of them used to stop every JobHub sign-in."""
    con = _jobhub(tmp_path / "jobhub.db")
    code = f"""
import os
from streamlit.testing.v1 import AppTest
page = AppTest.from_file("pb_planreader_v133_app.py", default_timeout=100).run()
assert not page.exception and not page.sidebar.toggle, page.exception
page.text_input[0].set_value("ann"); page.text_input[1].set_value("right"); page.button[0].click().run()
assert not page.exception, page.exception
user = page.session_state["planreader_user"]
def signed_in():
    again = AppTest.from_file("pb_planreader_v133_app.py", default_timeout=100)      # the test page cannot redraw a form that has gone
    again.session_state["planreader_user"] = user
    return again.run()
page = signed_in()
shown = str([o for s in page.sidebar.selectbox for o in s.options])
assert "Ours" in shown and "Theirs" not in shown, shown
import sqlite3
c = sqlite3.connect(os.environ["JOBHUB_DB_PATH"]); c.execute("UPDATE app_users SET active=0"); c.commit()
page = signed_in()
assert "switched off" in page.error[0].value and not page.sidebar.selectbox
"""
    con.close()
    env = {k: v for k, v in os.environ.items() if k not in ("JOBHUB_DATABASE_URL", "DATABASE_URL")}
    env |= {"PLANREADER_ENV": "production", "PLANREADER_DATA_DIR": str(tmp_path / "disk"), "JOBHUB_DB_PATH": str(tmp_path / "jobhub.db"), "PYTHONUTF8": "1"}
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr[-3000:]


def test_a_house_goes_to_jobhub_at_the_price_of_its_take_off(online):
    """Sent unedited, the job costs what the plans were priced at. It used to be priced from the 3D model alone, which holds less than the take-off."""
    import pb_vr_local_suite_server as vr

    wall = {"id": "w1", "role": "external", "start": [0.0, 0.0], "end": [5.0, 0.0], "height": 2.4, "thickness": 0.11, "openings": []}
    draft = {"geometry": {"walls": [wall], "ceilings": [], "designStoreys": [], "floorFinishRegions": []}, "shell": {"roof": "off"}}
    lines = [{"rate_key": "external_facade_cladding", "trade": "External walls", "quantity": 200.0, "unit": "m2", "rate": 42.0, "line_total": 8400.0, "total_aud": 8400.0}]
    priced = {"lines": lines, "subtotal_ex_gst": 8400.0, "gst": 840.0, "grand_total_inc_gst": 9240.0}
    _, browser = online
    made = vr.publish_workspace_to_local_vr("house", manifest=dict(HOUSE), design_draft=draft, base_live_costing=priced, organization_id=7, workspaces_root=vr.VR_WORKSPACES_ROOT)
    builder = browser()
    builder.get(_path(made["desktop_url"]))
    at = f"/api/editor/workspaces/{made['workspace_slug']}"
    shown = builder.post(at + "/recalculate", json=draft).json()["grand_total_inc_gst"]
    sent = builder.post(at + "/publish-jobhub", json={"draft": draft})
    assert sent.status_code == 200 and sent.json()["grand_total_inc_gst"] == shown == 9240.0


def test_publish_vr_handoff_to_jobhub_db_inserts_into_postgres_queue(monkeypatch):
    import types
    import pb_vr_local_suite_server as vr

    assert vr.publish_vr_handoff_to_jobhub_db({"job_id": "JH-1", "organization_id": 7}, database_url="") is False

    executed = []
    committed = []

    class _FakeCursor:
        def execute(self, sql, params=()):
            executed.append((sql, params))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _FakeConn:
        def cursor(self):
            return _FakeCursor()

        def commit(self):
            committed.append(True)

        def close(self):
            pass

    monkeypatch.setitem(sys.modules, "psycopg2", types.SimpleNamespace(connect=lambda *a, **kw: _FakeConn()))
    ok = vr.publish_vr_handoff_to_jobhub_db(
        {
            "job_id": "JH-HOUSE-001",
            "organization_id": 7,
            "workspace": "house",
            "client_name": "Jane",
            "builder_name": "Builder Co",
            "walls": 10,
            "rooms": 4,
            "subtotal_ex_gst": 50000.0,
            "gst_amount": 5000.0,
            "grand_total_inc_gst": 55000.0,
            "published_at": "2027-01-02T00:00:00Z",
        },
        database_url="postgresql://u:p@host/db?sslmode=require",
    )
    assert ok is True
    assert committed == [True]
    assert any("CREATE TABLE IF NOT EXISTS planreader_vr_handoffs" in sql for sql, _ in executed)
    assert any("INSERT INTO planreader_vr_handoffs" in sql and params[0] == "JH-HOUSE-001" and params[1] == 7 for sql, params in executed)


def test_a_house_that_could_not_reach_jobhub_is_not_reported_as_sent(online, monkeypatch):
    import pb_vr_local_suite_server as vr

    def unreachable(_record):
        raise OSError("no database")

    draft = {"geometry": {"walls": [], "ceilings": [], "designStoreys": [], "floorFinishRegions": []}, "shell": {"roof": "off"}}
    priced = {"lines": [], "subtotal_ex_gst": 0.0, "gst": 0.0, "grand_total_inc_gst": 0.0}
    _, browser = online
    made = vr.publish_workspace_to_local_vr("unsent", manifest=dict(HOUSE), design_draft=draft, base_live_costing=priced, organization_id=7, workspaces_root=vr.VR_WORKSPACES_ROOT)
    builder = browser()
    builder.get(_path(made["desktop_url"]))
    queue = vr.VR_WORKSPACES_ROOT.parent / "jobhub_handoffs" / "jobs.jsonl"
    before = queue.read_text(encoding="utf-8") if queue.exists() else ""
    monkeypatch.setattr(vr, "publish_vr_handoff_to_jobhub_db", unreachable)
    sent = builder.post(f"/api/editor/workspaces/{made['workspace_slug']}/publish-jobhub", json={"draft": draft})
    assert sent.status_code == 503 and "nothing was sent" in sent.json()["error"]
    assert (queue.read_text(encoding="utf-8") if queue.exists() else "") == before
