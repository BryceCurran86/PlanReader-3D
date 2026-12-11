import json
import sqlite3
import threading
import urllib.request
import urllib.error
import base64
from pathlib import Path
import http.server
import pytest
from pb_vr_review_issue_store import ReviewIssueStore,scope_for_manifest
from tools.serve_vr_review import handler_for

SCOPE=json.dumps(["1","test","1","rev","snapshot","a"*64,0],separators=(",",":"))
def flag(**changes):
    return dict({"id":"flag1","scope":SCOPE,"kind":"wall","center":[1,2,3],"normal":[0,1,0],"radiusM":.5,"levelId":"l","createdAt":"2026-12-11T00:00:00Z","resolved":False,"note":""},**changes)
def test_legacy_intake_classification_replay_and_isolation(tmp_path):
    store=ReviewIssueStore(tmp_path/"issues.sqlite")
    legacy=store.sync(SCOPE,[flag()])[0]
    assert legacy["issueType"]=="unclassified"
    assert store.queue()[0]["status"]=="needs_classification"
    extra=flag(issueType="extra",updatedAt="2026-12-11T00:00:01Z")
    assert store.sync(SCOPE,[extra])[0]["issueType"]=="extra"
    row=store.queue()[0]
    assert row["proposal"]["operation"]=="exclude_false_positive" and row["proposal"]["autoApplied"] is False
    assert store.sync(SCOPE,[flag()])[0]["issueType"]=="extra"
    assert store.sync(SCOPE,[extra])[0]["issueType"]=="extra"
    with sqlite3.connect(store.path) as c:assert c.execute("SELECT count(*) FROM review_issue_events").fetchone()[0]==2
    with pytest.raises(ValueError):store.sync(SCOPE,[flag(center=[99,2,3],updatedAt="2026-12-11T00:00:02Z")])
    with pytest.raises(ValueError):store.sync(SCOPE,[flag(radiusM=float("nan"))])
    assert len(store.queue())==1
    assert store.sync(SCOPE,[flag(issueType="extra",updatedAt="2026-12-11T00:00:02Z",resolved=True)])[0]["resolved"]
    assert store.queue()==[]
def test_authenticated_http_and_scope(tmp_path):
    root=tmp_path/"www";root.mkdir()
    source=tmp_path/"source";source.mkdir()
    m={"scope":dict(zip(("workspaceId","projectId","documentId","revisionId","snapshotId","sourceSha256","modelRevision"),json.loads(SCOPE)))}
    mp=source/"review_scene.json";mp.write_text(json.dumps(m))
    assert scope_for_manifest(m)==SCOPE
    store=ReviewIssueStore(tmp_path/"issues.sqlite")
    handler=handler_for(root,source,[mp],store,"test","dummy-test-only")
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),handler)
    th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
    url=f"http://127.0.0.1:{server.server_port}/api/review-issues"
    auth="Basic "+base64.b64encode(b"test:dummy-test-only").decode()
    def request(data,authenticated=True,origin=None):
        headers={"Content-Type":"application/json"}
        if authenticated:headers["Authorization"]=auth
        if origin:headers["Origin"]=origin
        req=urllib.request.Request(url,json.dumps(data).encode(),headers)
        try:
            with urllib.request.urlopen(req) as r:return r.status,json.loads(r.read())
        except urllib.error.HTTPError as exc:return exc.code,None
    try:
        assert request({"scope":SCOPE,"flags":[flag()]},False)[0]==401
        assert request({"scope":SCOPE,"flags":[flag()]},origin="https://foreign.example")[0]==403
        assert request({"scope":SCOPE.replace("test","other"),"flags":[]})[0]==403
        code,result=request({"scope":SCOPE,"flags":[flag(issueType="missing")]})
        assert code==200 and result["flags"][0]["issueType"]=="missing"
        assert request({"scope":SCOPE,"flags":[]})[1]["flags"][0]["id"]=="flag1"
    finally:
        server.shutdown();server.server_close();th.join()

def test_repair_receipt_is_revision_bound(tmp_path):
    store=ReviewIssueStore(tmp_path/"issues.sqlite")
    saved=store.sync(SCOPE,[flag(issueType="missing")])[0]
    receipt=dict(scope=SCOPE,issueId="flag1",issueUpdatedAt=saved["updatedAt"],sourceSha256="a"*64,outcome="tested",change="restore source wall boundary",sourceEvidence=["page 2 native faces"],validation="source replay and regression tests passed",commitSha="b"*40)
    with pytest.raises(ValueError):store.record_repair({**receipt,"sourceSha256":"c"*64})
    with pytest.raises(ValueError):store.record_repair({**receipt,"sourceEvidence":[]})
    assert store.record_repair(receipt)["ownerAccepted"] is False
    assert store.queue()[0]["status"]=="repair_tested_awaiting_owner"
    assert store.queue()[0]["repairReceipt"]["commitSha"]=="b"*40
    store.record_repair(receipt)
    with sqlite3.connect(store.path) as c:assert c.execute("SELECT count(*) FROM review_repair_receipts").fetchone()[0]==1
    store.sync(SCOPE,[flag(issueType="extra",updatedAt="2026-12-11T00:00:02Z")])
    assert store.queue()[0]["status"]=="pending_source_review"
    assert store.queue()[0]["repairReceipt"] is None
    with pytest.raises(ValueError):store.record_repair(receipt)

def test_precise_marker_roundtrip_preserves_legacy_flags(tmp_path):
    store=ReviewIssueStore(tmp_path/"issues.sqlite")
    store.sync(SCOPE,[flag()])
    mark=dict(kind="plan-area",reference="storey-plan",points=[[1,0,1],[4,0,1],[4,0,4],[1,0,4]])
    f=flag(id="ceiling1",kind="ceiling",issueType="missing",mark=mark,targetId=None)
    result=store.sync(SCOPE,[f])
    assert len(result)==2
    assert result[0]["mark"]==mark
    assert "mark" not in result[1]
    q=next(r for r in store.queue() if r["flag"]["id"]=="ceiling1")
    assert q["proposal"]["mark"]==mark and q["proposal"]["autoApplied"] is False
    with pytest.raises(ValueError):store.sync(SCOPE,[flag(id="bad",mark={**mark,"points":[[1,0,1],[4,0,4],[4,0,1],[1,0,4]]})])
    with pytest.raises(ValueError):store.sync(SCOPE,[{**f,"mark":{**mark,"points":[[0,0,0],[4,0,1],[4,0,4],[1,0,4]]},"updatedAt":"2026-12-11T00:01:00Z"}])

def test_removed_flags_stay_removed_and_legacy_clear_is_scoped(tmp_path):
    store=ReviewIssueStore(tmp_path/"issues.sqlite")
    mark=dict(kind="plan-line",reference="storey-plan",points=[[1,0,1],[4,0,1]])
    old=flag()
    precise=flag(id="precise",mark=mark,issueType="missing")
    store.sync(SCOPE,[old,precise])
    assert store.clear_legacy_circles(SCOPE)==1
    assert store.clear_legacy_circles(SCOPE)==0
    assert len(store.queue())==1 and store.queue()[0]["flag"]["id"]=="precise"
    rows=store.sync(SCOPE,[{**old,"updatedAt":"2027-01-01T00:00:00Z"},flag(id="late-circle")])
    assert all(r.get("removed") and r["resolved"] for r in rows if r["id"]!="precise")
    store.sync(SCOPE,[{**precise,"removed":True,"updatedAt":"2026-12-11T00:01:00Z"}])
    assert store.queue()==[]
    assert all(r.get("removed") for r in store.sync(SCOPE,[{**precise,"updatedAt":"2027-01-01T00:00:00Z"}]))
    scope2=SCOPE.replace("test","different")
    store.sync(scope2,[{**old,"scope":scope2}])
    assert len(store.queue())==1
