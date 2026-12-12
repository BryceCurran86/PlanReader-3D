"""Replay pending issues against a private original PDF and preserve candidate artifacts."""
from pathlib import Path
import argparse,json,sqlite3,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pb_vr_review_issue_store import ReviewIssueStore,scope_for_manifest
from pb_vr_issue_replay import run_replay
def main():
    p=argparse.ArgumentParser()
    for key in ("pdf","manifest","design","database","output"):p.add_argument("--"+key,type=Path,required=True)
    a=p.parse_args()
    if a.output.exists():raise SystemExit("Choose a new output directory")
    manifest=json.loads(a.manifest.read_text(encoding="utf-8"));design=json.loads(a.design.read_text(encoding="utf-8"))
    scope=scope_for_manifest(manifest)
    store=ReviewIssueStore(a.database);flags=[r["flag"] for r in store.queue() if r["flag"]["scope"]==scope]
    if not flags:raise SystemExit("No pending issues for this exact model")
    print("Replaying",len(flags),"issues",flush=True)
    try:
        result=run_replay(a.pdf,manifest,design,flags,progress=lambda stage:print(stage,flush=True))
    except ValueError as exc:
        # An unavailable registration is a durable blocker, not an invented source fix.
        for f in flags:
            store.save_diagnostic(scope,f["id"],f["updatedAt"],dict(sourceSha256=manifest["scope"]["sourceSha256"],outcome="blocked",reason=str(exc),commercialAuthority=False,autoApplied=False,registrationVerified=False))
        raise
    a.output.mkdir(parents=True)
    (a.output/"replay.json").write_text(json.dumps(result,indent=2,allow_nan=False),encoding="utf-8")
    (a.output/"review_scene.json").write_text(json.dumps(result["candidateManifest"],indent=2),encoding="utf-8")
    (a.output/"editable_design_copy.json").write_text(json.dumps(result["candidateDesign"],indent=2),encoding="utf-8")
    stored=0
    for f in flags:
        try:store.save_diagnostic(scope,f["id"],f["updatedAt"],result["reports"][f["id"]]);stored+=1
        except ValueError as exc:
            if str(exc)!="stale diagnostic":raise
            print("Issue changed during replay:",f["id"],flush=True)
    store.link_scope(scope,result["childScope"],{**result["registration"],"candidateSha256":result["candidateSha256"]})
    from collections import Counter
    print(json.dumps({"diagnosed":len(flags),"stored":stored,"trace":result["traceReceipt"],"outcomes":dict(Counter(r["traceOutcome"] for r in result["reports"].values())),"candidateSha256":result["candidateSha256"],"commercialAuthority":False},indent=2))
if __name__=="__main__":main()
