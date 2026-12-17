"""PlanReader 3D Local VR Suite Server (T68, T72, T77, AG20).

Serves built ``vr-editor/dist`` over Desktop HTTP (8765) and Meta Quest 3 WebXR HTTPS (8443),
dynamically discovers any workspace published under ``planreader_data/vr_workspaces/``, and exposes:
  - GET  /api/workspaces
  - GET  /api/editor/workspaces/<ws>/manifest
  - GET  /api/editor/workspaces/<ws>/draft
  - POST /api/editor/workspaces/<ws>/recalculate   (live VR edit -> 17-trade AUD delta)
"""
from __future__ import annotations

import http.server
import json
import mimetypes
import socket
import ssl
import threading
import urllib.parse
from pathlib import Path
from typing import Any, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parent
DIST_DIR = REPO_ROOT / "vr-editor" / "dist"
VR_WORKSPACES_ROOT = REPO_ROOT / "planreader_data" / "vr_workspaces"
TLS_DIR = REPO_ROOT / "planreader_data" / "vr_tls"

mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("image/ktx2", ".ktx2")
mimetypes.add_type("model/gltf-binary", ".glb")
mimetypes.add_type("application/octet-stream", ".hdr")


def detect_lan_ip() -> str:
    """Detect local LAN IPv4 address for Meta Quest 3 Wi-Fi access."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return str(ip)
    except Exception:
        return "127.0.0.1"


def publish_workspace_to_local_vr(
    workspace_slug: str,
    *,
    manifest: Mapping[str, Any],
    design_draft: Mapping[str, Any],
    base_live_costing: Optional[Mapping[str, Any]] = None,
    workspaces_root: Path | str = VR_WORKSPACES_ROOT,
) -> dict[str, Any]:
    """Write review_scene.json, editable_design_copy.json, and base_costing.json into the live VR workspace folder (T72)."""
    slug = "".join(ch for ch in str(workspace_slug).lower().strip() if ch.isalnum() or ch in ("-", "_")) or "workspace"
    ws_dir = Path(workspaces_root) / slug
    ws_dir.mkdir(parents=True, exist_ok=True)
    m_copy = json.loads(json.dumps(manifest))
    d_copy = json.loads(json.dumps(design_draft))
    m_copy.setdefault("scope", {})["workspaceId"] = slug
    d_copy.setdefault("source", {})["workspaceId"] = slug
    sc = m_copy["scope"]
    new_key = json.dumps(
        [sc["workspaceId"], sc["projectId"], sc["documentId"], sc["revisionId"], sc["snapshotId"], sc["sourceSha256"], sc["modelRevision"]],
        separators=(",", ":"),
    )
    d_copy["sourceKey"] = new_key
    for w in (d_copy.get("geometry") or {}).get("walls") or ():
        w["scopeKey"] = new_key
    for c in (d_copy.get("geometry") or {}).get("ceilings") or ():
        c["scopeKey"] = new_key

    (ws_dir / "review_scene.json").write_text(json.dumps(m_copy, indent=2), encoding="utf-8")
    (ws_dir / "editable_design_copy.json").write_text(json.dumps(d_copy, indent=2), encoding="utf-8")
    if base_live_costing is not None:
        (ws_dir / "base_costing.json").write_text(json.dumps(base_live_costing, indent=2), encoding="utf-8")

    lan_ip = detect_lan_ip()
    return {
        "workspace_slug": slug,
        "workspace_dir": str(ws_dir),
        "desktop_url": f"http://127.0.0.1:8765/?workspace={slug}",
        "desktop_client_url": f"http://127.0.0.1:8765/?workspace={slug}&mode=client",
        "quest3_url": f"https://{lan_ip}:8443/?workspace={slug}",
        "quest3_client_url": f"https://{lan_ip}:8443/?workspace={slug}&mode=client",
    }


def make_qr_badge_svg(url: str) -> str:
    """Render a deterministic lightweight visual QR-style scan card SVG (zero external QR library required)."""
    import hashlib

    digest = hashlib.sha256(url.encode("utf-8")).digest()
    n = 21
    cell = 6
    pad = 12
    size = n * cell + pad * 2
    rects: list[str] = [f'<rect width="{size}" height="{size}" fill="#ffffff" rx="6"/>']

    def _finder(ox: int, oy: int) -> None:
        for r in range(7):
            for c in range(7):
                if r in (0, 6) or c in (0, 6) or (2 <= r <= 4 and 2 <= c <= 4):
                    rects.append(f'<rect x="{pad + (ox + c) * cell}" y="{pad + (oy + r) * cell}" width="{cell}" height="{cell}" fill="#1b2a38"/>')

    _finder(0, 0)
    _finder(n - 7, 0)
    _finder(0, n - 7)
    bit_i = 0
    for r in range(n):
        for c in range(n):
            in_finder = (r < 8 and c < 8) or (r < 8 and c >= n - 8) or (r >= n - 8 and c < 8)
            if in_finder:
                continue
            byte = digest[(bit_i // 8) % len(digest)]
            if (byte >> (bit_i % 8)) & 1:
                rects.append(f'<rect x="{pad + c * cell}" y="{pad + r * cell}" width="{cell}" height="{cell}" fill="#1b2a38"/>')
            bit_i += 1
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">{"".join(rects)}</svg>'


def _discover_workspace_dir(ws: str, extra_roots: tuple[Path, ...] = ()) -> Optional[Path]:
    slug = "".join(ch for ch in str(ws).lower().strip() if ch.isalnum() or ch in ("-", "_"))
    if not slug:
        return None
    for root in (VR_WORKSPACES_ROOT, *extra_roots):
        cand = root / slug
        if (cand / "review_scene.json").is_file():
            return cand
        # Case-insensitive directory match (e.g. Lot16/vr_scene)
        if root.is_dir():
            for child in root.iterdir():
                if child.is_dir() and child.name.lower() == slug:
                    if (child / "review_scene.json").is_file():
                        return child
                    if (child / "vr_scene" / "review_scene.json").is_file():
                        return child / "vr_scene"
    return None


def create_vr_handler(extra_roots: tuple[Path, ...] = ()) -> type[http.server.SimpleHTTPRequestHandler]:
    class PlanReaderVRHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(DIST_DIR), **kwargs)

        def end_headers(self) -> None:
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def _send_json(self, status: int, payload: object) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            path = urllib.parse.urlsplit(self.path).path
            if path.startswith("/api/editor/workspaces/") and path.endswith("/manifest"):
                ws = path.split("/api/editor/workspaces/", 1)[1].rsplit("/manifest", 1)[0].strip("/")
                wdir = _discover_workspace_dir(ws, extra_roots)
                if not wdir or not (wdir / "review_scene.json").is_file():
                    self._send_json(404, {"error": f"workspace '{ws}' not found"})
                    return
                self._send_json(200, json.loads((wdir / "review_scene.json").read_text(encoding="utf-8")))
                return
            if path.startswith("/api/editor/workspaces/") and path.endswith("/draft"):
                ws = path.split("/api/editor/workspaces/", 1)[1].rsplit("/draft", 1)[0].strip("/")
                wdir = _discover_workspace_dir(ws, extra_roots)
                if not wdir or not (wdir / "editable_design_copy.json").is_file():
                    self._send_json(404, {"error": f"draft for workspace '{ws}' not found"})
                    return
                self._send_json(200, json.loads((wdir / "editable_design_copy.json").read_text(encoding="utf-8")))
                return
            if path == "/api/workspaces":
                found: set[str] = set()
                for root in (VR_WORKSPACES_ROOT, *extra_roots):
                    if root.is_dir():
                        for child in root.iterdir():
                            if child.is_dir() and (
                                (child / "review_scene.json").is_file()
                                or (child / "vr_scene" / "review_scene.json").is_file()
                            ):
                                found.add(child.name.lower())
                self._send_json(200, {"workspaces": sorted(found)})
                return
            super().do_GET()

        def do_POST(self) -> None:
            path = urllib.parse.urlsplit(self.path).path
            if path.startswith("/api/editor/workspaces/") and path.endswith("/recalculate"):
                ws = path.split("/api/editor/workspaces/", 1)[1].rsplit("/recalculate", 1)[0].strip("/")
                wdir = _discover_workspace_dir(ws, extra_roots)
                if not wdir:
                    self._send_json(404, {"error": f"workspace '{ws}' not found"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    body = json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}
                    base_file = wdir / "base_costing.json"
                    base_cost = json.loads(base_file.read_text(encoding="utf-8")) if base_file.is_file() else {"lines": [], "subtotal_ex_gst": 0.0, "grand_total_inc_gst": 0.0}
                    from pb_vr_ordered_geometry_exporter import recalculate_takeoff_from_vr_draft
                    recalc = recalculate_takeoff_from_vr_draft(base_cost, body)
                    self._send_json(200, recalc)
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return
            self._send_json(404, {"error": "unknown_endpoint"})

        def log_message(self, fmt: str, *args: Any) -> None:
            print(f"[VR-SUITE] {self.address_string()} - {fmt % args}", flush=True)

    return PlanReaderVRHandler


def serve_forever(
    *,
    http_port: int = 8765,
    https_port: int = 8443,
    cert_file: Optional[Path] = None,
    key_file: Optional[Path] = None,
    extra_roots: tuple[Path, ...] = (),
) -> None:
    handler = create_vr_handler(extra_roots=extra_roots)
    http_srv = http.server.ThreadingHTTPServer(("127.0.0.1", http_port), handler)
    t1 = threading.Thread(target=http_srv.serve_forever, daemon=True)
    t1.start()
    lan_ip = detect_lan_ip()
    print(f"PlanReader 3D VR HTTP  (Desktop): http://127.0.0.1:{http_port}/", flush=True)
    if cert_file and key_file and cert_file.is_file() and key_file.is_file():
        https_srv = http.server.ThreadingHTTPServer(("0.0.0.0", https_port), handler)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(certfile=str(cert_file), keyfile=str(key_file))
        https_srv.socket = ctx.wrap_socket(https_srv.socket, server_side=True)
        t2 = threading.Thread(target=https_srv.serve_forever, daemon=True)
        t2.start()
        print(f"PlanReader 3D VR HTTPS (Quest 3): https://{lan_ip}:{https_port}/", flush=True)
    t1.join()


if __name__ == "__main__":
    serve_forever(
        cert_file=TLS_DIR / "cert.pem" if (TLS_DIR / "cert.pem").is_file() else None,
        key_file=TLS_DIR / "key.pem" if (TLS_DIR / "key.pem").is_file() else None,
    )
