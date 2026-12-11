"""Source-scoped issue intake. Proposals never authorize geometry or quantities."""
import datetime as dt
import json
import math
import re
import sqlite3
from pathlib import Path

KINDS = set("wall roof gutter opening finish lighting ceiling floor fixture fascia downpipe other".split())
OPERATIONS = dict(unclassified="classify_issue",missing="recover_source_component",extra="exclude_false_positive",incorrect_position="reconcile_source_position",incorrect_size="reconcile_source_dimensions",incorrect_type="reclassify_source_component",incorrect_material="reconcile_finish_specification")
EVIDENCE = dict(wall="native wall faces, junctions and opening hosts",roof="roof plan, elevation, pitch and ridge",gutter="roof edge and drainage layout",opening="opening symbol, schedule and wall host",finish="finish schedule and surface identity",lighting="electrical/RCP symbols and ceiling hosts",ceiling="RCP boundary and section height",floor="floor boundary and finish schedule",fixture="fixture plan and mounting position",fascia="roof edge and elevation",downpipe="drainage and elevation",other="original drawing and component")
def scope_for_manifest(manifest):
    s=manifest["scope"]
    return json.dumps([s[k] for k in ("workspaceId","projectId","documentId","revisionId","snapshotId","sourceSha256","modelRevision")],separators=(",",":"),ensure_ascii=False)

def stamp(v):
    if not isinstance(v,str) or len(v)>40: raise ValueError("timestamp")
    p=dt.datetime.fromisoformat(v.replace("Z","+00:00"))
    if p.tzinfo is None: raise ValueError("timezone")
    return p.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")

def point(v):
    if not isinstance(v,list) or len(v)!=3 or any(type(x) not in (int,float) or not math.isfinite(x) or abs(x)>10000 for x in v): raise ValueError("point")
    return v

def mark_shape(m):
    if not isinstance(m,dict): raise ValueError("mark")
    kind,ref,pts=m.get("kind"),m.get("reference"),m.get("points")
    if not isinstance(pts,list) or not 1<=len(pts)<=64:raise ValueError("mark points")
    pts=[point(p) for p in pts]
    if kind=="object-box":
        if ref!="rendered-object" or len(pts)!=2 or any(a>b for a,b in zip(*pts)):raise ValueError("object box")
    else:
        if ref!="storey-plan" or any(abs(p[1]-pts[0][1])>.001 for p in pts):raise ValueError("mark plane")
        if kind=="plan-point" and len(pts)==1:pass
        elif kind=="plan-line" and len(pts)==2 and math.dist(pts[0],pts[1])>=.05:pass
        elif kind=="plan-area" and len(pts)>=3:
            n=len(pts)
            def cross(a,b,c):return (b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0])
            for i,a in enumerate(pts):
                b=pts[(i+1)%n]
                if math.dist(a,b)<.05:raise ValueError("duplicate corner")
                for j in range(i+2,n):
                    if i==0 and j==n-1:continue
                    c,d=pts[j],pts[(j+1)%n]
                    if cross(a,b,c)*cross(a,b,d)<=0 and cross(c,d,a)*cross(c,d,b)<=0 and all(max(min(a[k],b[k]),min(c[k],d[k]))<=min(max(a[k],b[k]),max(c[k],d[k])) for k in (0,2)):raise ValueError("self-intersecting area")
            if abs(sum(a[0]*pts[(i+1)%n][2]-pts[(i+1)%n][0]*a[2] for i,a in enumerate(pts)))<.02:raise ValueError("zero area")
        else:raise ValueError("mark kind/count")
    return dict(kind=kind,reference=ref,points=pts)

def normalize(f,scope):
    if not isinstance(f,dict) or f.get("scope")!=scope: raise ValueError("scope")
    fid=f.get("id")
    if not isinstance(fid,str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}",fid): raise ValueError("id")
    kind,issue=f.get("kind"),f.get("issueType","unclassified")
    if not isinstance(kind,str) or not isinstance(issue,str) or kind not in KINDS or issue not in OPERATIONS: raise ValueError("classification")
    center,normal=point(f.get("center")),point(f.get("normal"))
    if abs(math.hypot(*normal)-1)>.01: raise ValueError("normal")
    radius=f.get("radiusM")
    if type(radius) not in (int,float) or not math.isfinite(radius) or not .1<=radius<=10: raise ValueError("radius")
    note,level,target=f.get("note",""),f.get("levelId"),f.get("targetId")
    if not isinstance(note,str) or len(note)>2000 or any(x is not None and (not isinstance(x,str) or len(x)>512) for x in (level,target)): raise ValueError("metadata")
    if type(f.get("resolved")) is not bool: raise ValueError("resolved")
    created=stamp(f.get("createdAt"))
    updated=stamp(f.get("updatedAt",created))
    if updated<created: raise ValueError("time order")
    result=dict(id=fid,scope=scope,kind=kind,issueType=issue,center=center,normal=normal,radiusM=radius,levelId=level,targetId=target,note=note,createdAt=created,updatedAt=updated,resolved=f["resolved"])
    if "mark" in f:result["mark"]=mark_shape(f["mark"])
    if "removed" in f:
        if type(f["removed"]) is not bool:raise ValueError("removed")
        if f["removed"]:result.update(removed=True,resolved=True)
    return result

def proposal(f):
    return dict(operation=OPERATIONS[f["issueType"]],requiredEvidence=EVIDENCE[f["kind"]],targetId=f["targetId"],mark=f.get("mark"),center=f["center"],radiusM=f["radiusM"],levelId=f["levelId"],requiresSourceVerification=True,commercialAuthority=False,autoApplied=False)

class ReviewIssueStore:
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS review_issues(scope TEXT NOT NULL, issue_id TEXT NOT NULL, source_sha256 TEXT NOT NULL,payload TEXT NOT NULL,proposal TEXT NOT NULL,updated_at TEXT NOT NULL,status TEXT NOT NULL,PRIMARY KEY(scope,issue_id));
            CREATE TABLE IF NOT EXISTS review_issue_events(event_id INTEGER PRIMARY KEY,scope TEXT NOT NULL,issue_id TEXT NOT NULL,recorded_at TEXT NOT NULL,event TEXT NOT NULL,payload TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS review_issues_status ON review_issues(status,source_sha256);
            CREATE TABLE IF NOT EXISTS review_circle_clear(scope TEXT PRIMARY KEY,recorded_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS review_repair_receipts(receipt_id INTEGER PRIMARY KEY,scope TEXT NOT NULL,issue_id TEXT NOT NULL,issue_updated_at TEXT NOT NULL,recorded_at TEXT NOT NULL,payload TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS review_repair_receipts_issue ON review_repair_receipts(scope,issue_id,receipt_id);
            CREATE TABLE IF NOT EXISTS review_diagnostics(diagnostic_id INTEGER PRIMARY KEY,scope TEXT NOT NULL,issue_id TEXT NOT NULL,issue_updated_at TEXT NOT NULL,recorded_at TEXT NOT NULL,payload TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS review_diagnostics_issue ON review_diagnostics(scope,issue_id,diagnostic_id);
            CREATE TABLE IF NOT EXISTS review_scope_lineage(parent_scope TEXT NOT NULL,child_scope TEXT NOT NULL,receipt TEXT NOT NULL,PRIMARY KEY(parent_scope,child_scope));
            CREATE TABLE IF NOT EXISTS review_acceptances(scope TEXT NOT NULL,issue_id TEXT NOT NULL,issue_updated_at TEXT NOT NULL,diagnostic_id INTEGER NOT NULL,recorded_at TEXT NOT NULL,PRIMARY KEY(scope,issue_id,issue_updated_at,diagnostic_id));
            """)
    def connect(self):
        return sqlite3.connect(self.path,timeout=10)
    def sync(self,scope,flags,*,return_rows=True):
        s=json.loads(scope)
        if not isinstance(s,list) or len(s)!=7 or not isinstance(s[5],str) or not re.fullmatch(r"[a-fA-F0-9]{64}",s[5]) or not isinstance(flags,list) or len(flags)>200: raise ValueError("scope/batch")
        fs=[normalize(f,scope) for f in flags]
        if len({f["id"] for f in fs})!=len(fs): raise ValueError("duplicate")
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            clear=c.execute("SELECT 1 FROM review_circle_clear WHERE scope=?",(scope,)).fetchone()
            for f in fs:
                old=c.execute("SELECT payload,updated_at,status FROM review_issues WHERE scope=? AND issue_id=?",(scope,f["id"])).fetchone()
                if old and old[2]=="owner_removed":continue
                if clear and not f.get("mark"):f.update(removed=True,resolved=True)
                if old and old[1]>=f["updatedAt"] and not f.get("removed"): continue
                if old and f.get("removed"):f["updatedAt"]=max(old[1],f["updatedAt"])
                if old:
                    previous=json.loads(old[0])
                    if any(previous.get(k)!=f.get(k) for k in ("center","normal","radiusM","levelId","createdAt","targetId","mark")): raise ValueError("immutable flag geometry")
                payload=json.dumps(f,sort_keys=True)
                status="owner_removed" if f.get("removed") else "owner_marked_resolved" if f["resolved"] else ("needs_classification" if f["issueType"]=="unclassified" else "pending_source_review")
                c.execute("INSERT INTO review_issues VALUES(?,?,?,?,?,?,?) ON CONFLICT(scope,issue_id) DO UPDATE SET payload=excluded.payload,proposal=excluded.proposal,updated_at=excluded.updated_at,status=excluded.status",(scope,f["id"],s[5],payload,json.dumps(proposal(f)),f["updatedAt"],status))
                c.execute("INSERT INTO review_issue_events(scope,issue_id,recorded_at,event,payload) VALUES(?,?,?,?,?)",(scope,f["id"],dt.datetime.now(dt.timezone.utc).isoformat(),"removed" if f.get("removed") else "updated" if old else "created",payload))
            if not return_rows:return []
            return [json.loads(r[0]) for r in c.execute("SELECT payload FROM review_issues WHERE scope=? ORDER BY issue_id",(scope,))]

    def page(self,scope,after="",limit=100):
        if not isinstance(after,str) or len(after)>128 or type(limit) is not int or not 1<=limit<=100:raise ValueError("page")
        with self.connect() as c:
            rows=c.execute("SELECT payload FROM review_issues WHERE scope=? AND issue_id>? ORDER BY issue_id LIMIT ?",(scope,after,limit+1)).fetchall()
            flags=[json.loads(r[0]) for r in rows[:limit]]
            return flags,flags[-1]["id"] if len(rows)>limit else None

    def save_diagnostic(self,scope,issue_id,updated_at,payload):
        """Trusted local replay output, append-only and revision-bound."""
        if not isinstance(payload,dict) or payload.get("commercialAuthority") is not False or payload.get("autoApplied") is not False:raise ValueError("diagnostic authority")
        if payload.get("sourceSha256")!=json.loads(scope)[5]:raise ValueError("diagnostic source")
        raw=json.dumps(payload,sort_keys=True,allow_nan=False)
        if len(raw)>256000:raise ValueError("diagnostic size")
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT updated_at,status FROM review_issues WHERE scope=? AND issue_id=?",(scope,issue_id)).fetchone()
            if not row or row[0]!=stamp(updated_at) or row[1] in ("owner_removed","owner_marked_resolved"):raise ValueError("stale diagnostic")
            previous=c.execute("SELECT diagnostic_id,payload FROM review_diagnostics WHERE scope=? AND issue_id=? AND issue_updated_at=? ORDER BY diagnostic_id DESC LIMIT 1",(scope,issue_id,row[0])).fetchone()
            if previous and previous[1]==raw:return previous[0]
            now=dt.datetime.now(dt.timezone.utc).isoformat()
            return c.execute("INSERT INTO review_diagnostics(scope,issue_id,issue_updated_at,recorded_at,payload) VALUES(?,?,?,?,?)",(scope,issue_id,row[0],now,raw)).lastrowid

    def diagnostic_page(self,scope,after="",limit=25):
        if not isinstance(after,str) or len(after)>128 or type(limit) is not int or not 1<=limit<=100:raise ValueError("page")
        with self.connect() as c:
            rows=c.execute("""SELECT i.issue_id,i.status,d.diagnostic_id,d.payload,
             EXISTS(SELECT 1 FROM review_acceptances a WHERE a.scope=i.scope AND a.issue_id=i.issue_id AND a.issue_updated_at=i.updated_at AND a.diagnostic_id=d.diagnostic_id)
             FROM review_issues i JOIN review_diagnostics d ON d.diagnostic_id=(SELECT max(q.diagnostic_id) FROM review_diagnostics q WHERE q.scope=i.scope AND q.issue_id=i.issue_id AND q.issue_updated_at=i.updated_at)
             WHERE i.scope=? AND i.issue_id>? AND i.status!='owner_removed' ORDER BY i.issue_id LIMIT ?""",(scope,after,limit+1)).fetchall()
            results=[dict(issueId=i,status=s,diagnosticId=d,diagnostic=json.loads(p),ownerAccepted=bool(a)) for i,s,d,p,a in rows[:limit]]
            return results,results[-1]["issueId"] if len(rows)>limit else None

    def accept_diagnostic(self,scope,issue_id,diagnostic_id):
        """Acceptance concerns the tested preview, never commercial authority."""
        if type(diagnostic_id) is not int or diagnostic_id<1:raise ValueError("diagnostic id")
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("""SELECT i.updated_at,i.status,d.payload FROM review_issues i JOIN review_diagnostics d ON d.scope=i.scope AND d.issue_id=i.issue_id AND d.issue_updated_at=i.updated_at
             WHERE i.scope=? AND i.issue_id=? AND d.diagnostic_id=? AND d.diagnostic_id=(SELECT max(q.diagnostic_id) FROM review_diagnostics q WHERE q.scope=i.scope AND q.issue_id=i.issue_id AND q.issue_updated_at=i.updated_at)""",(scope,issue_id,diagnostic_id)).fetchone()
            if not row or row[1] in ("owner_removed","owner_marked_resolved"):raise ValueError("stale acceptance")
            report=json.loads(row[2])
            if report.get("outcome")!="tested_preview" or report.get("registrationVerified") is not True or report.get("traceOutcome")!="applied" or not re.fullmatch(r"[a-f0-9]{64}",str(report.get("previewSha256",""))) or not re.fullmatch(r"[a-f0-9]{64}",str(report.get("candidateSha256",""))):raise ValueError("preview not tested")
            c.execute("INSERT OR IGNORE INTO review_acceptances VALUES(?,?,?,?,?)",(scope,issue_id,row[0],diagnostic_id,dt.datetime.now(dt.timezone.utc).isoformat()))
            return {"ownerAccepted":True,"commercialAuthority":False,"autoApplied":False}

    def link_scope(self,parent,child,receipt):
        a,b=json.loads(parent),json.loads(child)
        if len(a)!=7 or len(b)!=7 or a[:4]!=b[:4] or a[5]!=b[5] or parent==child:raise ValueError("unrelated scope")
        if receipt.get("sourceSha256")!=a[5] or receipt.get("registrationVerified") is not True or not receipt.get("candidateSha256"):raise ValueError("unregistered successor")
        with self.connect() as c:
            c.execute("INSERT OR IGNORE INTO review_scope_lineage VALUES(?,?,?)",(parent,child,json.dumps(receipt,sort_keys=True)))
    def historical_page(self,scope,parent,after="",limit=100):
        if not isinstance(parent,str) or not any(h["scope"]==parent for h in self.history(scope)):raise ValueError("unrelated history")
        return self.page(parent,after,limit)
    def history(self,scope):
        # Expose historical counts, not coordinate migration, across same original source.
        a=json.loads(scope)
        with self.connect() as c:
            rows=c.execute("SELECT scope,count(*) FROM review_issues GROUP BY scope").fetchall()
            parents={p for p, in c.execute("SELECT parent_scope FROM review_scope_lineage WHERE child_scope=?",(scope,))}
            return [dict(scope=s,count=n,registered=s in parents) for s,n in rows if s!=scope and json.loads(s)[:4]==a[:4] and json.loads(s)[5]==a[5]]

    def clear_legacy_circles(self,scope):
        """Archive old circle-only flags for this exact scope, including late offline sync."""
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            now=dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")
            c.execute("INSERT OR IGNORE INTO review_circle_clear VALUES(?,?)",(scope,now))
            rows=c.execute("SELECT issue_id,payload,updated_at FROM review_issues WHERE scope=? AND status!='owner_removed'",(scope,)).fetchall()
            n=0
            for fid,raw,updated in rows:
                f=json.loads(raw)
                if f.get("mark"):continue
                f.update(removed=True,resolved=True,updatedAt=max(now,updated))
                payload=json.dumps(f,sort_keys=True)
                c.execute("UPDATE review_issues SET payload=?,updated_at=?,status='owner_removed' WHERE scope=? AND issue_id=?",(payload,f["updatedAt"],scope,fid))
                c.execute("INSERT INTO review_issue_events(scope,issue_id,recorded_at,event,payload) VALUES(?,?,?,?,?)",(scope,fid,now,"legacy_circle_removed",payload));n+=1
            return n
    def record_repair(self,receipt):
        """Save a source-bound repair report; not authority to change geometry."""
        if not isinstance(receipt,dict):raise ValueError("receipt")
        scope,fid=receipt.get("scope"),receipt.get("issueId")
        if not isinstance(scope,str) or not isinstance(fid,str):raise ValueError("identity")
        outcome=receipt.get("outcome")
        if outcome not in ("proposed","tested","blocked"):raise ValueError("outcome")
        change,evidence,validation,commit=(receipt.get(k) for k in ("change","sourceEvidence","validation","commitSha"))
        if not isinstance(change,str) or not change.strip() or len(change)>4000:raise ValueError("change")
        if not isinstance(evidence,list) or len(evidence)>50 or any(not isinstance(x,str) or not x.strip() or len(x)>1000 for x in evidence):raise ValueError("evidence")
        if not isinstance(validation,str) or len(validation)>4000:raise ValueError("validation")
        if commit is not None and (not isinstance(commit,str) or not re.fullmatch(r"[0-9a-f]{40}",commit)):raise ValueError("commit")
        if outcome=="tested" and (not evidence or not validation.strip() or not commit):raise ValueError("tested report requires evidence, validation and commit")
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT payload,updated_at,source_sha256,status FROM review_issues WHERE scope=? AND issue_id=?",(scope,fid)).fetchone()
            if not row or row[3] in ("owner_marked_resolved","owner_removed"):raise ValueError("issue unavailable")
            if receipt.get("sourceSha256")!=row[2] or stamp(receipt.get("issueUpdatedAt"))!=row[1]:raise ValueError("stale receipt")
            if json.loads(row[0])["issueType"]=="unclassified":raise ValueError("classify first")
            clean=dict(scope=scope,issueId=fid,issueUpdatedAt=row[1],sourceSha256=row[2],outcome=outcome,change=change,sourceEvidence=evidence,validation=validation,commitSha=commit,commercialAuthority=False,ownerAccepted=False)
            payload=json.dumps(clean,sort_keys=True)
            previous=c.execute("SELECT payload FROM review_repair_receipts WHERE scope=? AND issue_id=? ORDER BY receipt_id DESC LIMIT 1",(scope,fid)).fetchone()
            if previous and previous[0]==payload:return clean
            recorded=dt.datetime.now(dt.timezone.utc).isoformat()
            c.execute("INSERT INTO review_repair_receipts(scope,issue_id,issue_updated_at,recorded_at,payload) VALUES(?,?,?,?,?)",(scope,fid,row[1],recorded,payload))
            status={"proposed":"repair_proposed","tested":"repair_tested_awaiting_owner","blocked":"repair_blocked"}[outcome]
            c.execute("UPDATE review_issues SET status=? WHERE scope=? AND issue_id=?",(status,scope,fid))
            c.execute("INSERT INTO review_issue_events(scope,issue_id,recorded_at,event,payload) VALUES(?,?,?,?,?)",(scope,fid,recorded,status,payload))
            return clean
    def queue(self):
        with self.connect() as c:
            rows=c.execute("SELECT i.payload,i.proposal,i.status,(SELECT r.payload FROM review_repair_receipts r WHERE r.scope=i.scope AND r.issue_id=i.issue_id AND r.issue_updated_at=i.updated_at ORDER BY r.receipt_id DESC LIMIT 1) FROM review_issues i WHERE i.status NOT IN ('owner_marked_resolved','owner_removed') ORDER BY i.updated_at,i.issue_id").fetchall()
            return [dict(flag=json.loads(f),proposal=json.loads(p),status=s,repairReceipt=json.loads(r) if r else None) for f,p,s,r in rows]
