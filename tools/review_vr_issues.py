"""Read the durable, source-bound repair queue without changing drawings or quantities."""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pb_vr_review_issue_store import ReviewIssueStore
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database",required=True,type=Path)
    p.add_argument("--source-sha")
    p.add_argument("--summary",action="store_true")
    p.add_argument("--repair-receipt",type=Path)
    a=p.parse_args()
    if not a.database.is_file():raise SystemExit("Issue database not found")
    store=ReviewIssueStore(a.database)
    if a.repair_receipt:
        print(json.dumps(store.record_repair(json.loads(a.repair_receipt.read_text(encoding="utf-8"))),indent=2));return
    rows=store.queue()
    if a.source_sha: rows=[r for r in rows if json.loads(r["flag"]["scope"])[5]==a.source_sha]
    if a.summary:
        from collections import Counter
        print(json.dumps({"pending":len(rows),"classification":dict(Counter(r["flag"]["issueType"] for r in rows)),"status":dict(Counter(r["status"] for r in rows))},indent=2))
    else: print(json.dumps(rows,indent=2,ensure_ascii=True))
if __name__=="__main__":main()
