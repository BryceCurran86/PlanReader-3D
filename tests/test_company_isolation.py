"""Companies stay strictly apart across PlanReader workspaces, VR 3D houses, and handoff records."""
from __future__ import annotations

import http.server
import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

import pb_company_plan as cp
import pb_vr_local_suite_server as vr_srv
from pb_planreader_3d_app import (
    JobHubBridge,
    create_linked_jobhub_job,
    create_standalone_workspace,
    init_local_db,
    open_jobhub_workspace,
)
from planreader_commercial.api_router import CommercialApiRouter


def _sample_manifest_and_draft(ws: str) -> tuple[dict, dict]:
    manifest = {
        "scope": {
            "workspaceId": ws,
            "projectId": "P1",
            "documentId": "D1",
            "revisionId": "R1",
            "snapshotId": "S1",
            "sourceSha256": "a" * 64,
            "modelRevision": "M1",
        },
        "objects": [{"id": "w1", "objectType": "room"}],
    }
    draft = {
        "source": {"workspaceId": ws},
        "geometry": {
            "walls": [{"id": "w1", "start": [0, 0], "end": [4, 0]}],
            "ceilings": [{"id": "c1", "polygon": [[0, 0], [4, 0], [4, 4], [0, 4]]}],
        },
        "catalogue": {"items": []},
    }
    return manifest, draft


def _req(url: str, *, method: str = "GET", body: dict | None = None, headers: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    hdrs = dict(headers or {})
    if data is not None:
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_planreader_workspaces_keep_companies_and_local_mode_separate(tmp_path: Path, monkeypatch) -> None:
    import pb_planreader_3d_app as app

    db_path = tmp_path / "planreader.db"
    ws_dir = tmp_path / "workspaces"
    monkeypatch.setattr(app, "DB_PATH", db_path)
    monkeypatch.setattr(app, "WORKSPACE_DIR", ws_dir)
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state={"company_id": 2}))
    init_local_db()

    # Same JobHub job id in two different companies must not collide.
    ws_a = open_jobhub_workspace({"id": 10, "job_no": "J1", "job_name": "Alpha", "organization_id": 2})
    ws_a_standalone = create_standalone_workspace("S1", "Alpha Standalone", "B", "1 St", organization_id=2)
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state={"company_id": 3}))
    ws_b = open_jobhub_workspace({"id": 10, "job_no": "J1", "job_name": "Beta", "organization_id": 3})
    ws_local = create_standalone_workspace("L1", "Local House", "L", "2 St", organization_id=None)
    # Explicitly passing None uses session company 3; check direct SQL check for unowned row:
    app.lexecute("UPDATE workspaces SET organization_id=NULL WHERE id=?", (ws_local,))

    assert len({ws_a, ws_a_standalone, ws_b, ws_local}) == 4
    all_ws = app.lquery("SELECT * FROM workspaces ORDER BY id")

    assert {w["id"] for w in cp.company_workspaces(2, all_ws)} == {ws_a, ws_a_standalone}
    assert {w["id"] for w in cp.company_workspaces(3, all_ws)} == {ws_b}
    assert {w["id"] for w in cp.company_workspaces(None, all_ws)} == {ws_local}

    # current_workspace() refuses another company's id even if placed in session state.
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state={"company_id": 3, "workspace_id": ws_a}))
    assert app.current_workspace() is None
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state={"company_id": 2, "workspace_id": ws_a}))
    assert app.current_workspace()["id"] == ws_a

    # Linked JobHub job creation scopes job_no uniqueness and stamps organization_id.
    bridge = JobHubBridge("sqlite", str(tmp_path / "jobhub.db"))
    bridge.execute(
        "CREATE TABLE jobs(id INTEGER PRIMARY KEY AUTOINCREMENT, organization_id INTEGER, job_no TEXT, "
        "job_name TEXT, site_address TEXT, status TEXT, notes TEXT, start_date TEXT, end_date TEXT)"
    )
    id_a = create_linked_jobhub_job(bridge, "J100", "A Job", "1 Rd", organization_id=2)
    id_b = create_linked_jobhub_job(bridge, "J100", "B Job", "2 Rd", organization_id=3)
    assert id_a is not None and id_b is not None and id_a != id_b
    rows = bridge.query("SELECT id, organization_id, job_no FROM jobs ORDER BY id")
    assert [(r["id"], r["organization_id"], r["job_no"]) for r in rows] == [(id_a, 2, "J100"), (id_b, 3, "J100")]


def test_open_jobhub_workspace_refuses_other_companys_job(tmp_path: Path, monkeypatch) -> None:
    import pb_planreader_3d_app as app

    monkeypatch.setattr(app, "DB_PATH", tmp_path / "planreader.db")
    monkeypatch.setattr(app, "WORKSPACE_DIR", tmp_path / "workspaces")
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state={"company_id": 2}))
    init_local_db()
    with pytest.raises(PermissionError):
        open_jobhub_workspace({"id": 77, "job_no": "J77", "job_name": "Other", "organization_id": 9})


def test_signed_in_plan_clears_active_workspace_when_company_changes(tmp_path: Path) -> None:
    bridge = JobHubBridge("sqlite", str(tmp_path / "jobhub.db"))
    bridge.execute("CREATE TABLE app_users(id INTEGER, username TEXT, organization_id INTEGER)")
    bridge.execute("INSERT INTO app_users VALUES(1,'alice',2),(2,'bob',3)")
    bridge.execute("CREATE TABLE organizations(id INTEGER, subscription_status TEXT)")
    bridge.execute("INSERT INTO organizations VALUES(2,'Active'),(3,'Active')")
    bridge.execute("CREATE TABLE organization_settings(organization_id INTEGER, setting_key TEXT, setting_value TEXT)")
    st = SimpleNamespace(session_state={"workspace_id": 42})
    cp.signed_in_plan(st, bridge, {"id": 1, "username": "alice"})
    assert st.session_state["company_id"] == 2
    cp.signed_in_plan(st, bridge, {"id": 2, "username": "bob"})
    assert st.session_state["company_id"] == 3
    assert "workspace_id" not in st.session_state


def test_published_3d_houses_are_isolated_across_companies_and_links(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    ws_root = data_dir / "vr_workspaces"
    ws_root.mkdir(parents=True)
    router = CommercialApiRouter(data_dir, session_secret="s" * 40)

    co_a = router.auth.create_company(name="Alpha Build")
    router.auth.create_user(company_id=co_a["company_id"], email="a@alpha.au", full_name="A", password="Password1!", role="owner")
    tok_a = router.auth.authenticate(email="a@alpha.au", password="Password1!")["token"]

    co_b = router.auth.create_company(name="Beta Build")
    router.auth.create_user(company_id=co_b["company_id"], email="b@beta.au", full_name="B", password="Password1!", role="owner")
    tok_b = router.auth.authenticate(email="b@beta.au", password="Password1!")["token"]

    # Local unowned legacy house
    m_leg, d_leg = _sample_manifest_and_draft("legacy")
    vr_srv.publish_workspace_to_local_vr("legacy", manifest=m_leg, design_draft=d_leg, workspaces_root=ws_root)

    # Both companies publish the same base slug "ws-1" without colliding.
    m_a, d_a = _sample_manifest_and_draft("ws-1")
    pub_a = vr_srv.publish_workspace_to_local_vr(
        "ws-1", manifest=m_a, design_draft=d_a, workspaces_root=ws_root, organization_id=co_a["company_id"]
    )
    m_b, d_b = _sample_manifest_and_draft("ws-1")
    pub_b = vr_srv.publish_workspace_to_local_vr(
        "ws-1", manifest=m_b, design_draft=d_b, workspaces_root=ws_root, organization_id=co_b["company_id"]
    )
    slug_a, slug_b = pub_a["workspace_slug"], pub_b["workspace_slug"]
    assert slug_a != slug_b

    # Refuses overwriting another company's folder.
    with pytest.raises(PermissionError):
        vr_srv.publish_workspace_to_local_vr(
            slug_a, manifest=m_b, design_draft=d_b, workspaces_root=ws_root, organization_id=co_b["company_id"]
        )
    with pytest.raises(PermissionError):
        vr_srv.publish_workspace_to_local_vr(
            slug_a, manifest=m_leg, design_draft=d_leg, workspaces_root=ws_root, organization_id=None
        )

    handler = vr_srv.create_vr_handler(extra_roots=(ws_root,), commercial_router=router)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        hdr_a = {"Authorization": f"Bearer {tok_a}"}
        hdr_b = {"Authorization": f"Bearer {tok_b}"}

        # /api/workspaces lists only caller's own houses.
        assert _req(f"{base}/api/workspaces")[1]["workspaces"] == ["legacy"]
        assert _req(f"{base}/api/workspaces", headers=hdr_a)[1]["workspaces"] == [slug_a]
        assert _req(f"{base}/api/workspaces", headers=hdr_b)[1]["workspaces"] == [slug_b]
        assert _req(f"{base}/api/workspaces", headers={"Authorization": "Bearer bogus"})[0] == 403

        # Unauthenticated /dashboard does not leak company-owned house names.
        with urllib.request.urlopen(f"{base}/dashboard", timeout=5) as resp:
            dash_html = resp.read().decode("utf-8")
        assert "legacy" in dash_html
        assert slug_a not in dash_html and slug_b not in dash_html

        # Cross-company read/write routes return 403.
        for suffix in ("manifest", "draft", "revisions"):
            assert _req(f"{base}/api/editor/workspaces/{slug_a}/{suffix}", headers=hdr_b)[0] == 403
            assert _req(f"{base}/api/editor/workspaces/{slug_a}/{suffix}")[0] == 403
            assert _req(f"{base}/api/editor/workspaces/{slug_a}/{suffix}", headers=hdr_a)[0] == 200
        # The plan laid under the house is as private as the house.
        picture = f"{base}/api/editor/workspaces/{slug_a}/plan-picture/0"
        (ws_root / slug_a / "plan_picture_0.png").write_bytes(b"\x89PNG")
        for who, answer in ((hdr_a, 200), (hdr_b, 403), ({}, 403)):
            try:
                with urllib.request.urlopen(urllib.request.Request(picture, headers=who), timeout=5) as resp:
                    got = resp.status
            except urllib.error.HTTPError as exc:
                got = exc.code
            assert got == answer
        assert _req(f"{base}/api/editor/workspaces/legacy/manifest", headers=hdr_a)[0] == 403
        assert _req(f"{base}/api/editor/workspaces/legacy/manifest")[0] == 200
        assert _req(f"{base}/api/editor/workspaces/{slug_a}/save", method="POST", body=d_a, headers=hdr_b)[0] == 403
        assert _req(f"{base}/api/editor/workspaces/{slug_a}/signoff", method="POST", body={"clientName": "X"}, headers=hdr_b)[0] == 403
        assert _req(f"{base}/api/editor/workspaces/{slug_a}/publish-jobhub", method="POST", body={"clientName": "X"}, headers=hdr_b)[0] == 403

        # Signed Quest 3 / Desktop link token grants access to its own house only (including via ?access=).
        access_a = urllib.parse.parse_qs(urllib.parse.urlsplit(pub_a["desktop_url"]).query)["access"][0]
        assert _req(f"{base}/api/editor/workspaces/{slug_a}/manifest?access={access_a}")[0] == 200
        assert _req(f"{base}/api/editor/workspaces/{slug_b}/manifest?access={access_a}")[0] == 403

        # Cookie auth set by landing URL works for follow-up fetches (no VR frontend rebuild required).
        req_landing = urllib.request.Request(f"{base}/?workspace={slug_a}&access={access_a}")
        try:
            with urllib.request.urlopen(req_landing, timeout=5) as resp:
                set_cookie = resp.headers.get("Set-Cookie", "")
        except urllib.error.HTTPError as exc:
            set_cookie = exc.headers.get("Set-Cookie", "")
        assert f"pr_ws_{slug_a}={access_a}" in set_cookie
        cookie_hdr = {"Cookie": set_cookie.split(";", 1)[0]}
        assert _req(f"{base}/api/editor/workspaces/{slug_a}/manifest", headers=cookie_hdr)[0] == 200
        assert _req(f"{base}/api/editor/workspaces/{slug_b}/manifest", headers=cookie_hdr)[0] == 403

        # Co-presence rooms are isolated by company.
        assert _req(
            f"{base}/api/vr-studio/session/MAIN/presence",
            method="POST",
            body={"peerId": "p1", "name": "Alice", "role": "builder", "workspace": slug_a},
            headers=hdr_a,
        )[0] == 200
        assert _req(
            f"{base}/api/vr-studio/session/MAIN/presence",
            method="POST",
            body={"peerId": "p2", "name": "Bob", "role": "builder", "workspace": slug_a},
            headers=hdr_b,
        )[0] == 403
        assert _req(f"{base}/api/vr-studio/session/MAIN/state", headers=hdr_b)[1]["count"] == 0
        assert _req(f"{base}/api/vr-studio/session/MAIN/state", headers=hdr_a)[1]["count"] == 1
    finally:
        srv.shutdown()
        srv.server_close()


def test_voice_signals_pass_between_two_people_in_a_room_and_need_a_valid_sign_in(tmp_path: Path) -> None:
    handler = vr_srv.create_vr_handler(extra_roots=(tmp_path,))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        room = f"http://127.0.0.1:{srv.server_address[1]}/api/vr-studio/session/signal-test"
        offer = {"to": "b", "from": "a", "kind": "offer", "data": {"sdp": "x"}}
        bad = {"Authorization": "Bearer not-a-real-token"}
        assert _req(f"{room}/signal", method="POST", body=offer, headers=bad)[0] == 403
        assert _req(f"{room}/signals?peerId=b", headers=bad)[0] == 403
        assert _req(f"{room}/signal", method="POST", body=offer)[0] == 200
        assert _req(f"{room}/signals?peerId=b")[1]["signals"] == [offer]
        assert _req(f"{room}/signals?peerId=b")[1]["signals"] == []
    finally:
        srv.shutdown()
        srv.server_close()


def test_a_jobhub_user_whose_company_is_unknown_is_stopped_not_treated_as_local(tmp_path: Path, monkeypatch) -> None:
    bridge = JobHubBridge("sqlite", str(tmp_path / "jobhub.db"))
    bridge.execute("CREATE TABLE app_users(id INTEGER, username TEXT, organization_id INTEGER)")
    bridge.execute("INSERT INTO app_users VALUES(1,'alice',NULL)")
    alice = {"id": 1, "username": "alice"}
    assert "not linked to a company" in cp.signed_in_plan(SimpleNamespace(session_state={}), bridge, alice)["closed"]
    assert cp.signed_in_plan(SimpleNamespace(session_state={}), bridge, {"username": "local"}) is None
    monkeypatch.setattr(cp, "company_of", lambda *_: 1 / 0)
    assert "cannot be reached" in cp.signed_in_plan(SimpleNamespace(session_state={}), bridge, alice)["closed"]


def test_a_shared_room_never_hands_a_house_to_someone_without_its_link(tmp_path: Path) -> None:
    """The editor sends no sign-in with its room calls, only the cookies set when the link was opened."""
    root = tmp_path / "data" / "vr_workspaces"
    root.mkdir(parents=True)
    pages = {}
    for company in (1, 2):
        manifest, draft = _sample_manifest_and_draft("ws-1")
        pages[company] = vr_srv.publish_workspace_to_local_vr("ws-1", manifest=manifest, design_draft=draft, workspaces_root=root, organization_id=company)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), vr_srv.create_vr_handler(extra_roots=(root,)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        room = f"{base}/api/vr-studio/session/SITE"

        def opened(link: str) -> dict[str, str]:
            try:
                headers = urllib.request.urlopen(f"{base}/?{link.split('?', 1)[1]}", timeout=5).headers
            except urllib.error.HTTPError as exc:
                headers = exc.headers
            return {"Cookie": "; ".join(c.split(";", 1)[0] for c in headers.get_all("Set-Cookie"))}

        one, two = opened(pages[1]["desktop_url"]), opened(pages[2]["desktop_url"])
        slug = pages[1]["workspace_slug"]
        join = {"peerId": "b", "role": "builder", "workspace": slug, "draft": {"house": "one"}, "draftRevision": 1}
        assert _req(f"{room}/presence", method="POST", body=join, headers=one)[0] == 200
        assert _req(f"{room}/presence", method="POST", body={"peerId": "c", "workspace": slug}, headers=one)[1]["sharedDraft"] == {"house": "one"}
        for stranger in ({}, two):
            assert not _req(f"{room}/presence", method="POST", body={"peerId": "x"}, headers=stranger)[1].get("sharedDraft")
        assert _req(f"{room}/presence", method="POST", body={"peerId": "x"}, headers={"Cookie": f"pr_house={slug}"})[0] == 403
        said = {"to": "c", "from": "b", "kind": "offer", "data": {}}
        assert _req(f"{room}/signal", method="POST", body=said, headers=one)[0] == 200
        assert _req(f"{room}/signals?peerId=c")[1]["signals"] == [] == _req(f"{room}/signals?peerId=c", headers=two)[1]["signals"]
        assert _req(f"{room}/signals?peerId=c", headers=one)[1]["signals"] == [said]
    finally:
        srv.shutdown()
        srv.server_close()
