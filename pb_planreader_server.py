"""Starts PlanReader and its 3D editor on one web address: ``streamlit run pb_planreader_server.py``.

The pages are those of ``pb_planreader_v133_app.py``; the 3D editor is at ``/studio``. They have to be one service, because the editor reads the
houses PlanReader publishes and a disk online belongs to one service only. The editor's own server listens on this machine alone, and only the
paths listed here are passed on to it: the separate builder accounts and dashboard it also carries are not put online.
"""
import http.client
import http.server
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
os.environ["PLANREADER_VR_HOSTED"] = "1"

import streamlit as st  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402
from starlette.responses import JSONResponse, RedirectResponse, StreamingResponse  # noqa: E402
from starlette.routing import Route  # noqa: E402

MAX_BODY = 25 * 1024 * 1024
_PASS_ON = ("accept", "accept-encoding", "content-type", "cookie", "if-none-match")
_NOT_BACK = {"connection", "keep-alive", "transfer-encoding", "server", "date"}
_PICTURES = ("/architectural-assets/", "/basis/", "/compressed-assets/", "/furniture-assets/")
_editor: list[http.server.ThreadingHTTPServer] = []
_starting = threading.Lock()


def _editor_port() -> int:
    with _starting:
        if not _editor:
            from pb_vr_local_suite_server import create_vr_handler

            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), create_vr_handler())
            threading.Thread(target=server.serve_forever, daemon=True).start()
            _editor.append(server)
    return _editor[0].server_address[1]


async def editor(request):
    """Pass one call on to the 3D editor's server and its answer back."""
    path = request.scope["raw_path"].decode("latin-1").split("?")[0]
    if path == "/studio":
        path = "/"
    if request.url.query:
        path += "?" + request.url.query
    body = b""
    if request.method == "POST":
        parts, size = [], 0
        async for part in request.stream():
            size += len(part)
            if size > MAX_BODY:
                return JSONResponse({"error": "That is too large to save."}, status_code=413)
            parts.append(part)
        body = b"".join(parts)
    headers = {k: request.headers[k] for k in _PASS_ON if k in request.headers}

    def ask():
        link = http.client.HTTPConnection("127.0.0.1", _editor_port(), timeout=120)
        link.request(request.method, path, body=body if request.method == "POST" else None, headers=headers)
        return link, link.getresponse()

    link, answer = await run_in_threadpool(ask)

    def chunks():
        try:
            while part := answer.read(65536):
                yield part
        finally:
            link.close()

    reply = StreamingResponse(chunks(), status_code=answer.status)
    secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    reply.raw_headers = [(k.lower().encode("latin-1"), (v + "; Secure" if secure and k.lower() == "set-cookie" else v).encode("latin-1"))
                         for k, v in answer.getheaders() if k.lower() not in _NOT_BACK]
    if answer.status == 200 and path.startswith(_PICTURES):      # big, and the same for everybody: not downloaded again on every visit
        reply.headers["cache-control"] = "public, max-age=86400"
    return reply


async def without_slash(request):      # the page's own files are beside it, so /studio/ would look for them in the wrong place
    return RedirectResponse("/studio" + (f"?{request.url.query}" if request.url.query else ""))


async def back_to_planreader(request):
    return RedirectResponse("/")


_GET = ("/studio", "/api/health", "/api/workspaces", "/api/vr-studio/{rest:path}", "/api/editor/{rest:path}", "/assets/{rest:path}",
        "/architectural-assets/{rest:path}", "/basis/{rest:path}", "/compressed-assets/{rest:path}", "/furniture-assets/{rest:path}")
_POST = ("/api/vr-studio/{rest:path}", "/api/editor/{rest:path}", "/api/review-issues")

ROUTES = [
    Route("/dashboard", back_to_planreader),
    Route("/studio/", without_slash),
    *[Route(p, editor, methods=["GET"]) for p in _GET],
    *[Route(p, editor, methods=["POST"]) for p in _POST],
]
app = st.App(ROOT / "pb_planreader_v133_app.py", routes=ROUTES)
