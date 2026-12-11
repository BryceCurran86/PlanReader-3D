"""Serve the private local VR review with persistent, scoped issue intake."""
from __future__ import annotations
import argparse
import base64
import hmac
import http.server
import json
import os
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pb_vr_review_issue_store import ReviewIssueStore, scope_for_manifest

MAX_BODY=1024*1024

def handler_for(root, source, manifests, store, username, password, realm="Private PlanReader review"):
    allowed_scopes={scope_for_manifest(json.loads(Path(p).read_text(encoding="utf-8"))) for p in manifests}
    expected="Basic "+base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self,*a,**kw):super().__init__(*a,directory=str(root),**kw)
        def end_headers(self):
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            super().end_headers()
        def authorized(self):
            if hmac.compare_digest(self.headers.get("Authorization",""),expected):return True
            self.send_response(401)
            self.send_header("WWW-Authenticate",'Basic realm="'+realm+'"')
            self.end_headers()
            return False
        def json_reply(self,status,data):
            b=json.dumps(data,ensure_ascii=False).encode()
            self.send_response(status);self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
        def do_GET(self):
            if not self.authorized():return
            p=urllib.parse.urlsplit(self.path).path
            if p in ("/private/review_scene.json","/private/editable_design_copy.json"):
                data=(source/p.rsplit("/",1)[-1]).read_bytes()
                self.send_response(200);self.send_header("Content-Type","application/json")
                self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data);return
            if p.startswith("/api/"):
                self.json_reply(404,{"error":"unknown_route"});return
            super().do_GET()
        def do_HEAD(self):
            if self.authorized():super().do_HEAD()
        def do_POST(self):
            if not self.authorized():return
            if urllib.parse.urlsplit(self.path).path!="/api/review-issues":
                self.json_reply(404,{"error":"unknown_route"});return
            origin=self.headers.get("Origin")
            host=self.headers.get("Host","")
            if self.headers.get("Sec-Fetch-Site")=="cross-site" or (origin and origin not in ("http://"+host,"https://"+host)):
                self.json_reply(403,{"error":"cross_origin"});return
            if self.headers.get_content_type()!="application/json":
                self.json_reply(415,{"error":"json_required"});return
            try:
                size=int(self.headers.get("Content-Length","0"))
                if size<=0 or size>MAX_BODY:raise ValueError("body_length")
                data=json.loads(self.rfile.read(size))
                if not isinstance(data,dict) or not isinstance(data.get("scope"),str) or data["scope"] not in allowed_scopes:
                    self.json_reply(403,{"error":"unknown_source_scope"});return
                flags=store.sync(data["scope"],data.get("flags"))
            except (ValueError,TypeError,KeyError,OverflowError) as exc:
                self.json_reply(400,{"error":"invalid_issue_batch"});return
            self.json_reply(200,{"scope":data["scope"],"flags":flags,"reviewOnly":True})
        def list_directory(self,path):
            self.send_error(403);return None
        def log_message(self,fmt,*args):pass
    return Handler

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--manifest",type=Path,action="append",default=[])
    p.add_argument("--database",type=Path,required=True)
    p.add_argument("--username",required=True)
    p.add_argument("--password-file",type=Path)
    p.add_argument("--port",type=int,default=4183)
    p.add_argument("--realm",default="Private PlanReader review")
    args=p.parse_args()
    password=args.password_file.read_text(encoding="utf-8").strip() if args.password_file else os.environ.get("PLANREADER_VR_PASSWORD","")
    if not password:raise SystemExit("Existing private server credential must be configured")
    root,source=args.root.resolve(),args.source.resolve()
    if args.database.resolve().is_relative_to(root):raise SystemExit("Database must stay outside web root")
    store=ReviewIssueStore(args.database)
    manifests=[source/"review_scene.json",*args.manifest]
    handler=handler_for(root,source,manifests,store,args.username,password,args.realm)
    with http.server.ThreadingHTTPServer(("127.0.0.1",args.port),handler) as server:
        print("VR_REVIEW_SERVER_READY port="+str(args.port),flush=True)
        server.serve_forever()
if __name__=="__main__":main()
