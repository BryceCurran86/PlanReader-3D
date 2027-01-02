"""PlanReader 3D Local VR Suite Server (T68, T72, T77, AG20).

Serves built ``vr-editor/dist`` over Desktop HTTP (8765) and Meta Quest 3 WebXR HTTPS (8443),
dynamically discovers any workspace published under ``planreader_data/vr_workspaces/``, and exposes:
  - GET  /api/workspaces
  - GET  /api/editor/workspaces/<ws>/manifest
  - GET  /api/editor/workspaces/<ws>/draft
  - POST /api/editor/workspaces/<ws>/recalculate   (live VR edit -> 17-trade AUD delta)
"""
from __future__ import annotations

import gzip
import hashlib
import http.cookies
import http.server
import json
import mimetypes
import os
import re
import socket
import ssl
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Mapping, Optional

from pb_company_plan import (
    clean_vr_slug,
    make_vr_access_token,
    normalize_company_id,
    read_vr_owner,
    verify_vr_access_token,
    vr_owner_allowed,
    vr_workspace_slug,
    write_vr_owner,
)
from pb_data_dir import planreader_data_dir, public_studio_url, vr_hosted

REPO_ROOT = Path(__file__).resolve().parent
DIST_DIR = REPO_ROOT / "vr-editor" / "dist"
VR_WORKSPACES_ROOT = planreader_data_dir() / "vr_workspaces"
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


_CO_PRESENCE_CLIENT_COLORS = ("#38bdf8", "#10b981", "#f43f5e", "#a855f7", "#14b8a6", "#ec4899")


class VRCoPresenceHub:
    """Thread-safe multi-user VR room relay for Builder + multiple Clients."""

    def __init__(self, ttl_seconds: float = 8.0) -> None:
        self._ttl = float(ttl_seconds)
        self._lock = threading.Lock()
        self._rooms: dict[str, dict[str, Any]] = {}

    @staticmethod
    def _clean_room(room: str) -> str:
        cleaned = "".join(ch for ch in str(room).upper().strip() if ch.isalnum() or ch in ("-", "_"))
        return cleaned[:40] or "DEFAULT"

    def _prune_locked(self, room_data: dict[str, Any], now: float) -> None:
        stale = [pid for pid, p in room_data["peers"].items() if now - float(p.get("lastSeen", 0.0)) > self._ttl]
        for pid in stale:
            room_data["peers"].pop(pid, None)

    def update_presence(self, room: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        room_key = self._clean_room(room)
        now = time.time()
        peer_id = str(payload.get("peerId") or "").strip()[:64]
        if not peer_id:
            raise ValueError("peerId is required")
        role = "builder" if str(payload.get("role", "client")).lower() == "builder" else "client"
        name = str(payload.get("name") or ("Builder" if role == "builder" else "Client")).strip()[:40]
        with self._lock:
            room_data = self._rooms.setdefault(
                room_key,
                {"peers": {}, "sharedDraft": None, "sharedDraftRevision": 0, "colorIndex": 0},
            )
            self._prune_locked(room_data, now)
            existing = room_data["peers"].get(peer_id)
            if existing and existing.get("color"):
                color = str(existing["color"])
            elif role == "builder":
                color = "#f59e0b"
            else:
                idx = int(room_data["colorIndex"])
                room_data["colorIndex"] = idx + 1
                color = _CO_PRESENCE_CLIENT_COLORS[idx % len(_CO_PRESENCE_CLIENT_COLORS)]
            peer_record: dict[str, Any] = {
                "peerId": peer_id,
                "name": name,
                "role": role,
                "color": color,
                "workspace": str(payload.get("workspace") or ""),
                "inVr": bool(payload.get("inVr", False)),
                "head": payload.get("head") if isinstance(payload.get("head"), list) else [0.0, 1.65, 0.0],
                "yaw": float(payload.get("yaw", 0.0) or 0.0),
                "pitch": float(payload.get("pitch", 0.0) or 0.0),
                "leftHand": payload.get("leftHand") if isinstance(payload.get("leftHand"), list) else None,
                "rightHand": payload.get("rightHand") if isinstance(payload.get("rightHand"), list) else None,
                "laser": payload.get("laser") if isinstance(payload.get("laser"), dict) else None,
                "lastSeen": now,
            }
            room_data["peers"][peer_id] = peer_record
            incoming_rev = int(payload.get("draftRevision", 0) or 0)
            if role == "builder" and payload.get("draft") is not None and incoming_rev > int(room_data["sharedDraftRevision"]):
                room_data["sharedDraft"] = payload.get("draft")
                room_data["sharedDraftRevision"] = incoming_rev
            known_rev = int(payload.get("knownDraftRevision", 0) or 0)
            include_draft = (
                room_data["sharedDraft"] is not None
                and int(room_data["sharedDraftRevision"]) > known_rev
                and role != "builder"
            )
            peers_list = list(room_data["peers"].values())
            return {
                "room": room_key,
                "serverTime": now,
                "count": len(peers_list),
                "peers": peers_list,
                "sharedDraftRevision": int(room_data["sharedDraftRevision"]),
                "sharedDraft": room_data["sharedDraft"] if include_draft else None,
            }

    def get_state(self, room: str) -> dict[str, Any]:
        room_key = self._clean_room(room)
        now = time.time()
        with self._lock:
            room_data = self._rooms.get(room_key)
            if not room_data:
                return {"room": room_key, "serverTime": now, "count": 0, "peers": [], "sharedDraftRevision": 0}
            self._prune_locked(room_data, now)
            peers_list = list(room_data["peers"].values())
            return {
                "room": room_key,
                "serverTime": now,
                "count": len(peers_list),
                "peers": peers_list,
                "sharedDraftRevision": int(room_data["sharedDraftRevision"]),
            }

    def leave(self, room: str, peer_id: str) -> dict[str, Any]:
        room_key = self._clean_room(room)
        pid = str(peer_id or "").strip()
        with self._lock:
            room_data = self._rooms.get(room_key)
            if room_data and pid in room_data["peers"]:
                room_data["peers"].pop(pid, None)
            if room_data and "signals" in room_data:
                room_data["signals"].pop(pid, None)
            count = len(room_data["peers"]) if room_data else 0
            return {"room": room_key, "left": pid, "count": count}

    def push_signal(self, room: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        room_key = self._clean_room(room)
        to_peer = str(payload.get("to") or "").strip()[:64]
        from_peer = str(payload.get("from") or "").strip()[:64]
        kind = str(payload.get("kind") or "").strip()
        if not to_peer or not from_peer or kind not in ("offer", "answer", "ice"):
            raise ValueError("Invalid WebRTC signal payload")
        with self._lock:
            room_data = self._rooms.setdefault(
                room_key,
                {"peers": {}, "sharedDraft": None, "sharedDraftRevision": 0, "colorIndex": 0},
            )
            queues = room_data.setdefault("signals", {})
            q = queues.setdefault(to_peer, [])
            q.append({"from": from_peer, "to": to_peer, "kind": kind, "data": payload.get("data")})
            if len(q) > 64:
                del q[:-64]
            return {"queued": True, "room": room_key, "to": to_peer}

    def drain_signals(self, room: str, peer_id: str) -> dict[str, Any]:
        room_key = self._clean_room(room)
        pid = str(peer_id or "").strip()[:64]
        with self._lock:
            room_data = self._rooms.get(room_key)
            if not room_data or "signals" not in room_data:
                return {"room": room_key, "signals": []}
            msgs = room_data["signals"].pop(pid, [])
            return {"room": room_key, "signals": msgs}


def _render_qr_svg(data: str) -> bytes:
    """Render an ISO-standard scannable QR code SVG using segno (with clean SVG fallback)."""
    text = str(data or "").strip()[:512]
    try:
        import io
        import segno  # type: ignore

        buf = io.BytesIO()
        segno.make(text, error="m").save(buf, kind="svg", scale=4, border=2, dark="#0f172a", light="#ffffff")
        return buf.getvalue()
    except Exception:
        import html as _html

        safe = _html.escape(text)
        return (
            f"<svg xmlns='http://www.w3.org/2000/svg' width='180' height='60' viewBox='0 0 180 60'>"
            f"<rect width='180' height='60' fill='#ffffff' stroke='#0f172a'/>"
            f"<text x='10' y='26' font-family='sans-serif' font-size='10' fill='#0f172a'>Open on Quest 3:</text>"
            f"<text x='10' y='44' font-family='monospace' font-size='8' fill='#334155'>{safe[:28]}</text></svg>"
        ).encode("utf-8")


_GLOBAL_CO_PRESENCE_HUB = VRCoPresenceHub()


def publish_workspace_to_local_vr(
    workspace_slug: str,
    *,
    manifest: Mapping[str, Any],
    design_draft: Mapping[str, Any],
    base_live_costing: Optional[Mapping[str, Any]] = None,
    workspaces_root: Path | str = VR_WORKSPACES_ROOT,
    organization_id: int | str | None = None,
    plan_picture: Optional[tuple[Optional[Mapping[str, Any]], Mapping[str, bytes]]] = None,
) -> dict[str, Any]:
    """Write review_scene.json, editable_design_copy.json, and base_costing.json into the live VR workspace folder (T72)."""
    org = normalize_company_id(organization_id)
    raw_clean = clean_vr_slug(workspace_slug)
    ws_root = Path(workspaces_root)
    if raw_clean:
        raw_dir = ws_root / raw_clean
        raw_owner = read_vr_owner(raw_dir) if raw_dir.is_dir() else None
        if raw_owner is not None and raw_owner != org:
            raise PermissionError("This 3D house belongs to another company.")
    slug = vr_workspace_slug(workspace_slug, org)
    ws_dir = ws_root / slug
    existing_owner = read_vr_owner(ws_dir)
    if existing_owner is not None and existing_owner != org:
        raise PermissionError("This 3D house belongs to another company.")
    ws_dir.mkdir(parents=True, exist_ok=True)
    if not (design_draft.get("geometry") or {}).get("walls") and (ws_dir / "editable_design_copy.json").exists():
        try:
            saved = json.loads((ws_dir / "editable_design_copy.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        if (saved.get("geometry") or {}).get("walls"):
            raise ValueError("The new model has no walls (the wall height may still need confirming), so the saved building was kept.")
    m_copy = json.loads(json.dumps(manifest))
    d_copy = json.loads(json.dumps(design_draft))
    m_copy.setdefault("scope", {})["workspaceId"] = slug
    if org is not None:
        m_copy["scope"]["organizationId"] = int(org) if org.isdigit() else org
    d_copy.setdefault("source", {})["workspaceId"] = slug
    from pb_region import current, for_the_editor
    if country := for_the_editor():
        m_copy["region"] = {**country, "taxPercent": (base_live_costing or {}).get("gst_pct", current().tax_percent)}
        base_live_costing = {"currency": current().currency, "gst_pct": current().tax_percent, **(base_live_costing or {})}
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

    from planreader_performance.parallel_and_serializer import quantize_vr_payload

    write_vr_owner(ws_dir, org)
    for old in ws_dir.glob("plan_picture_*.png"):                    # the last plan's
        old.unlink(missing_ok=True)
    m_copy.pop("planPicture", None)
    laid = None
    if plan_picture and plan_picture[0]:
        from pb_plan_picture_for_the_editor import picture_url

        for name, png in plan_picture[1].items():
            (ws_dir / name).write_bytes(png)
        laid = {"storeys": [{**s, "url": picture_url(slug, s["page"])} for s in plan_picture[0]["storeys"]]}
    scene = quantize_vr_payload(m_copy, decimals=3, strip_nulls=False)
    if laid:                                     # the size of a dot is a few thousandths of a metre: rounded, the plan would not fit the house
        scene = json.dumps({**json.loads(scene), "planPicture": laid}, separators=(",", ":"))
    (ws_dir / "review_scene.json").write_text(scene, encoding="utf-8")
    (ws_dir / "editable_design_copy.json").write_text(quantize_vr_payload(d_copy, decimals=3, strip_nulls=False), encoding="utf-8")
    (ws_dir / PUBLISHED_DESIGN).unlink(missing_ok=True)
    if base_live_costing is not None:
        (ws_dir / "base_costing.json").write_text(quantize_vr_payload(dict(base_live_costing), decimals=3, strip_nulls=False), encoding="utf-8")

    access = f"&access={make_vr_access_token(slug, org, data_dir=ws_root.parent)}" if org is not None else ""
    to_look = f"&access={make_vr_access_token(slug, org, data_dir=ws_root.parent, view_only=True)}" if org is not None else ""
    here, headset = (public_studio_url(),) * 2 if vr_hosted() else ("http://127.0.0.1:8765/", f"https://{detect_lan_ip()}:8443/")
    return {
        "workspace_slug": slug,
        "workspace_dir": str(ws_dir),
        "organization_id": org,
        "desktop_url": f"{here}?workspace={slug}{access}",
        "desktop_client_url": f"{here}?workspace={slug}&mode=client{to_look}",
        "quest3_url": f"{headset}?workspace={slug}{access}",
        "quest3_client_url": f"{headset}?workspace={slug}&mode=client{to_look}",
    }


def make_qr_badge_svg(url: str) -> str:
    """Render a scannable QR code for the exact VR launch URL."""
    import cv2

    matrix = cv2.QRCodeEncoder_create().encode(url)
    padding = 4
    size = int(matrix.shape[0]) + 2 * padding
    rects = [
        f'<rect x="{column + padding}" y="{row + padding}" width="1" height="1"/>'
        for row, values in enumerate(matrix)
        for column, value in enumerate(values)
        if value == 0
    ]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="150" height="150" '
        f'viewBox="0 0 {size} {size}" shape-rendering="crispEdges">'
        f'<rect width="{size}" height="{size}" fill="#fff"/>'
        f'<g fill="#000">{"".join(rects)}</g></svg>'
    )


PUBLISHED_DESIGN = "published_design_copy.json"      # the model as it came off the plans, kept once an edited one is saved over it


def _published_design(wdir: Optional[Path]) -> Optional[dict[str, Any]]:
    for name in (PUBLISHED_DESIGN, "editable_design_copy.json"):
        if wdir and (wdir / name).is_file():
            return json.loads((wdir / name).read_text(encoding="utf-8"))
    return None


def _money_by_trade(costing: dict[str, Any]) -> dict[str, float]:
    out: dict[str, float] = {}
    for ln in costing.get("lines") or ():
        money = next((ln[k] for k in ("line_total", "subtotal_ex_gst", "total_aud") if ln.get(k) is not None), 0.0)
        name = str(ln.get("trade") or ln.get("item") or "General")
        out[name] = round(out.get(name, 0.0) + float(money), 2)
    return out


def publish_vr_handoff_to_jobhub_db(
    job_record: Mapping[str, Any],
    *,
    database_url: str | None = None,
) -> bool:
    """Persist a VR Studio publish-jobhub record into the shared JobHub PostgreSQL queue when configured."""
    url = str(database_url if database_url is not None else (os.environ.get("JOBHUB_DATABASE_URL") or os.environ.get("DATABASE_URL") or "")).strip()
    if not url.startswith(("postgres://", "postgresql://")):
        return False
    org_raw = job_record.get("organization_id")
    if org_raw is None or not str(org_raw).strip().isdigit():
        return False
    org_id = int(str(org_raw).strip())
    job_code = str(job_record.get("job_id") or "").strip()
    if not job_code:
        return False
    import psycopg2

    payload_json = json.dumps(dict(job_record), ensure_ascii=False)
    conn = psycopg2.connect(url, connect_timeout=int(os.environ.get("PGCONNECT_TIMEOUT", "10") or "10"), sslmode="require")
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS planreader_vr_handoffs (
                    id SERIAL PRIMARY KEY,
                    job_code TEXT NOT NULL,
                    organization_id INTEGER NOT NULL,
                    workspace TEXT,
                    client_name TEXT,
                    builder_name TEXT,
                    approval_id TEXT,
                    walls INTEGER DEFAULT 0,
                    rooms INTEGER DEFAULT 0,
                    subtotal_ex_gst DOUBLE PRECISION DEFAULT 0,
                    gst_amount DOUBLE PRECISION DEFAULT 0,
                    grand_total_inc_gst DOUBLE PRECISION DEFAULT 0,
                    payload_json TEXT NOT NULL,
                    published_at TEXT NOT NULL,
                    imported_job_id INTEGER,
                    imported_at TEXT,
                    UNIQUE(organization_id, job_code)
                )
                """
            )
            cur.execute(
                """
                INSERT INTO planreader_vr_handoffs (
                    job_code, organization_id, workspace, client_name, builder_name,
                    approval_id, walls, rooms, subtotal_ex_gst, gst_amount,
                    grand_total_inc_gst, payload_json, published_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (organization_id, job_code) DO UPDATE SET
                    workspace = EXCLUDED.workspace,
                    client_name = EXCLUDED.client_name,
                    builder_name = EXCLUDED.builder_name,
                    approval_id = EXCLUDED.approval_id,
                    walls = EXCLUDED.walls,
                    rooms = EXCLUDED.rooms,
                    subtotal_ex_gst = EXCLUDED.subtotal_ex_gst,
                    gst_amount = EXCLUDED.gst_amount,
                    grand_total_inc_gst = EXCLUDED.grand_total_inc_gst,
                    payload_json = EXCLUDED.payload_json,
                    published_at = EXCLUDED.published_at
                """,
                (
                    job_code,
                    org_id,
                    str(job_record.get("workspace") or ""),
                    str(job_record.get("client_name") or ""),
                    str(job_record.get("builder_name") or ""),
                    str(job_record.get("approval_id") or ""),
                    int(job_record.get("walls") or 0),
                    int(job_record.get("rooms") or 0),
                    float(job_record.get("subtotal_ex_gst") or 0.0),
                    float(job_record.get("gst_amount") or 0.0),
                    float(job_record.get("grand_total_inc_gst") or 0.0),
                    payload_json,
                    str(job_record.get("published_at") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())),
                ),
            )
        conn.commit()
        return True
    finally:
        conn.close()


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


def _allowed_cors_origin(origin: str) -> str:
    raw = os.environ.get("PLANREADER_VR_CORS_ORIGINS", "")
    allowed = [o.strip() for o in raw.split(",") if o.strip()]
    if not origin:
        return ""
    if origin in allowed or origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:"):
        return origin
    return ""


def create_vr_handler(
    extra_roots: tuple[Path, ...] = (),
    commercial_router: Any = None,
) -> type[http.server.SimpleHTTPRequestHandler]:
    from planreader_commercial.api_router import CommercialApiRouter, SECURITY_HEADERS

    router = commercial_router or CommercialApiRouter(VR_WORKSPACES_ROOT.parent)
    ws_cache: dict[str, Any] = {"ts": 0.0, "workspaces": []}

    class PlanReaderVRHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self._custom_cache_control: str | None = None
            self._pending_cookies: list[str] = []
            super().__init__(*args, directory=str(DIST_DIR), **kwargs)

        def _caller_company(self) -> tuple[bool, str | None]:
            authz = self.headers.get("Authorization", "") if hasattr(self, "headers") and self.headers else ""
            if not authz.strip():
                return True, None
            token = authz.replace("Bearer ", "", 1).strip() if authz.lower().startswith("bearer ") else ""
            if not token:
                return False, None
            try:
                claims = router.auth.verify_session_token(token)
                return True, normalize_company_id(claims.get("cid"))
            except Exception:
                pass
            try:
                meta = router.verify_api_key(token)
                return True, normalize_company_id(meta.get("company_id"))
            except Exception:
                return False, None

        def _query_params(self) -> dict[str, list[str]]:
            return urllib.parse.parse_qs(urllib.parse.urlsplit(getattr(self, "path", "") or "").query)

        def _access_token(self, slug: str) -> str:
            qp = self._query_params()
            if qp.get("access"):
                return str(qp["access"][0]).strip()
            raw_cookie = self.headers.get("Cookie", "") if hasattr(self, "headers") and self.headers else ""
            if raw_cookie:
                jar = http.cookies.SimpleCookie()
                try:
                    jar.load(raw_cookie)
                except http.cookies.CookieError:
                    return ""
                morsel = jar.get(f"pr_ws_{clean_vr_slug(slug)}")
                if morsel:
                    return morsel.value
            return ""

        def _verify_ws_token(self, slug: str, owner: str, token: str, wdir: Path, *, to_change: bool = False) -> bool:
            """A full link opens the house and saves it; a client's opens it only."""
            if not token:
                return False
            return any(verify_vr_access_token(slug, owner, token, view_only=look, **key)
                       for look in ((False,) if to_change else (False, True))
                       for key in ({"secret": router.auth._secret}, {"data_dir": wdir.parent.parent}, {"data_dir": VR_WORKSPACES_ROOT.parent}))

        def _cookie_token(self, slug: str) -> str:
            jar = http.cookies.SimpleCookie()
            try:
                jar.load(self.headers.get("Cookie", "") if hasattr(self, "headers") and self.headers else "")
            except http.cookies.CookieError:
                return ""
            name = f"pr_ws_{clean_vr_slug(slug)}"
            return jar[name].value if name in jar else ""

        def _houses_with_a_link(self) -> list[str]:
            """Online nobody is told which houses there are: only the ones this browser has opened with a good link."""
            jar = http.cookies.SimpleCookie()
            try:
                jar.load(self.headers.get("Cookie", "") if hasattr(self, "headers") and self.headers else "")
            except http.cookies.CookieError:
                return []
            slugs = [clean_vr_slug(k[len("pr_ws_"):]) for k in jar if k.startswith("pr_ws_")]
            return sorted(s for s in slugs if (d := _discover_workspace_dir(s, extra_roots)) and self._authorize_workspace(s, d)[0])

        def _authorize_workspace(self, ws: str, wdir: Optional[Path], *, to_change: bool = False) -> tuple[bool, str | None]:
            ok, caller = self._caller_company()
            if not ok:
                return False, None
            if wdir is None:
                return True, caller
            owner = read_vr_owner(wdir)
            if owner == "__unreadable_owner__":
                return False, None
            if owner is None:
                return (caller is None and not vr_hosted()), caller
            if caller is not None and caller == owner:
                return True, owner
            token = self._access_token(wdir.name)
            if self._verify_ws_token(wdir.name, owner, token, wdir, to_change=to_change):
                return True, owner
            return False, None

        def _open_house(self) -> str:
            """The house this browser last opened, from the cookie set on landing."""
            jar = http.cookies.SimpleCookie()
            try:
                jar.load(self.headers.get("Cookie", "") if hasattr(self, "headers") and self.headers else "")
            except http.cookies.CookieError:
                return ""
            return clean_vr_slug(jar["pr_house"].value) if "pr_house" in jar else ""

        def _room_company(self, house: str = "") -> tuple[bool, str | None]:
            """Whose rooms this caller is in: the company of the house it can open. The editor sends no sign-in with its calls,
            so without this every company would share the rooms of the unsigned local mode."""
            ok, caller = self._caller_company()
            house = house or self._open_house()
            if vr_hosted() and caller is None and not house:
                return False, None
            if not ok or caller is not None or not house:
                return ok, caller
            wdir = _discover_workspace_dir(house, extra_roots)
            return (False, None) if wdir is None and vr_hosted() else self._authorize_workspace(house, wdir)

        def _client_access(self) -> str:
            """The look-only link key of the open house, for the links its builder sends to clients."""
            house = self._open_house()
            wdir = _discover_workspace_dir(house, extra_roots) if house else None
            owner = read_vr_owner(wdir) if wdir else None
            if not owner or not self._authorize_workspace(house, wdir, to_change=True)[0]:
                return ""
            return make_vr_access_token(wdir.name, owner, data_dir=wdir.parent.parent, view_only=True)

        def _room_key(self, room: str, company: str | None) -> str:
            return f"co-{clean_vr_slug(company)}-{room}" if company else room

        def end_headers(self) -> None:
            cc = self._custom_cache_control
            if cc is None:
                req_path = urllib.parse.urlsplit(getattr(self, "path", "") or "").path
                if req_path.startswith(("/assets/", "/architectural-assets/", "/ktx2/", "/furniture-assets/")):
                    cc = "public, max-age=31536000, immutable"
                else:
                    cc = "no-store"
            self.send_header("Cache-Control", cc)
            for cookie_val in self._pending_cookies:
                self.send_header("Set-Cookie", cookie_val)
            self._pending_cookies.clear()
            for hk, hv in SECURITY_HEADERS.items():
                self.send_header(hk, hv)
            origin = self.headers.get("Origin", "") if hasattr(self, "headers") and self.headers else ""
            cors = _allowed_cors_origin(origin)
            if cors:
                self.send_header("Access-Control-Allow-Origin", cors)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, Stripe-Signature")
            super().end_headers()

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self.end_headers()

        def _accepts_gzip(self) -> bool:
            enc = self.headers.get("Accept-Encoding", "") if hasattr(self, "headers") and self.headers else ""
            return "gzip" in enc.lower()

        def _send_bytes(self, status: int, content_type: str, raw: bytes, *, cache_control: str = "no-store", allow_etag: bool = False) -> None:
            self._custom_cache_control = cache_control
            if allow_etag:
                etag = f'"{hashlib.md5(raw, usedforsecurity=False).hexdigest()}"'
                if (self.headers.get("If-None-Match", "") if self.headers else "").strip() == etag:
                    self.send_response(304)
                    self.send_header("ETag", etag)
                    self.end_headers()
                    return
            body = raw
            compressed = False
            if self._accepts_gzip() and len(raw) >= 512 and any(t in content_type for t in ("json", "javascript", "css", "html", "svg", "text")):
                body = gzip.compress(raw, compresslevel=5)
                compressed = True
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            if allow_etag:
                self.send_header("ETag", f'"{hashlib.md5(raw, usedforsecurity=False).hexdigest()}"')
            if compressed:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: int, payload: object) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", raw, cache_control="no-store")

        def _list_workspaces(self, company: str | None = None) -> list[str]:
            if vr_hosted() and company is None:
                return self._houses_with_a_link()
            now = time.time()
            cache_key = company or "__local__"
            cached = ws_cache.get(cache_key)
            if cached and now - cached["ts"] < 3.0:
                return list(cached["workspaces"])
            found: set[str] = set()
            for root in (VR_WORKSPACES_ROOT, *extra_roots):
                if root.is_dir():
                    for child in root.iterdir():
                        if not child.is_dir():
                            continue
                        wdir = child if (child / "review_scene.json").is_file() else (child / "vr_scene" if (child / "vr_scene" / "review_scene.json").is_file() else None)
                        if wdir is not None and vr_owner_allowed(wdir, company):
                            found.add(child.name.lower())
            result = sorted(found)
            ws_cache[cache_key] = {"ts": now, "workspaces": result}
            return result

        def do_GET(self) -> None:
            path = urllib.parse.urlsplit(self.path).path
            auth_ok, caller_company = self._caller_company()
            if path in ("/", "/index.html"):
                qp = self._query_params()
                ws_param = str(qp["workspace"][0]).strip() if qp.get("workspace") else ""
                tok_param = str(qp["access"][0]).strip() if qp.get("access") else ""
                if ws_param and tok_param:
                    wdir = _discover_workspace_dir(ws_param, extra_roots)
                    owner = read_vr_owner(wdir) if wdir else None
                    if wdir and owner and owner != "__unreadable_owner__" and self._verify_ws_token(wdir.name, owner, tok_param, wdir):
                        cname = f"pr_ws_{clean_vr_slug(wdir.name)}"
                        if not self._verify_ws_token(wdir.name, owner, self._cookie_token(wdir.name), wdir, to_change=True):      # a client's link never takes the builder's own away
                            self._pending_cookies.append(f"{cname}={tok_param}; Path=/; HttpOnly; SameSite=Lax")
                if clean_vr_slug(ws_param):
                    self._pending_cookies.append(f"pr_house={clean_vr_slug(ws_param)}; Path=/; HttpOnly; SameSite=Lax")
            comm = router.handle_get(
                path,
                client_ip=self.client_address[0] if self.client_address else "127.0.0.1",
                company_id=caller_company if auth_ok else "__denied__",
            )
            if comm is not None:
                status, ctype, raw = comm
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if path == "/api/health":
                workspaces = self._list_workspaces(caller_company if auth_ok else None)
                self._send_json(
                    200,
                    {
                        "status": "ok",
                        "service": "planreader-vr-studio",
                        "dist_ready": (DIST_DIR / "index.html").is_file(),
                        "workspaces_count": len(workspaces),
                        "quest_https_url": public_studio_url() if vr_hosted() else f"https://{detect_lan_ip()}:8443",
                        "client_access": self._client_access(),
                    },
                )
                return
            if path == "/api/vr-studio/qr.svg":
                qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                target = (qs.get("data") or [""])[0]
                svg_bytes = _render_qr_svg(target)
                self._send_bytes(200, "image/svg+xml; charset=utf-8", svg_bytes, cache_control="no-store")
                return
            if path.startswith("/api/vr-studio/session/") and path.endswith("/signals"):
                room_ok, room_company = self._room_company()
                if not room_ok:
                    self._send_json(403, {"error": "Invalid company authorization."})
                    return
                room = path.split("/api/vr-studio/session/", 1)[1].rsplit("/signals", 1)[0].strip("/")
                qs = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                peer_id = (qs.get("peerId") or [""])[0]
                self._send_json(200, _GLOBAL_CO_PRESENCE_HUB.drain_signals(self._room_key(room, room_company), peer_id))
                return
            if path.startswith("/api/vr-studio/session/") and path.endswith("/state"):
                room_ok, room_company = self._room_company()
                if not room_ok:
                    self._send_json(403, {"error": "Invalid company authorization."})
                    return
                room = path.split("/api/vr-studio/session/", 1)[1].rsplit("/state", 1)[0].strip("/")
                self._send_json(200, _GLOBAL_CO_PRESENCE_HUB.get_state(self._room_key(room, room_company)))
                return
            if path.startswith("/api/editor/workspaces/") and path.endswith("/manifest"):
                ws = path.split("/api/editor/workspaces/", 1)[1].rsplit("/manifest", 1)[0].strip("/")
                wdir = _discover_workspace_dir(ws, extra_roots)
                allowed, _ = self._authorize_workspace(ws, wdir)
                if not allowed:
                    self._send_json(403, {"error": "This 3D house belongs to another company."})
                    return
                if not wdir or not (wdir / "review_scene.json").is_file():
                    self._send_json(404, {"error": f"workspace '{ws}' not found"})
                    return
                self._send_json(200, json.loads((wdir / "review_scene.json").read_text(encoding="utf-8")))
                return
            picture = re.fullmatch(r"/api/editor/workspaces/([^/]+)/plan-picture/(\d{1,4})", path)
            if picture:
                wdir = _discover_workspace_dir(picture[1], extra_roots)
                allowed, _ = self._authorize_workspace(picture[1], wdir)
                if not allowed:
                    self._send_json(403, {"error": "This 3D house belongs to another company."})
                    return
                shown = wdir / f"plan_picture_{int(picture[2])}.png" if wdir else None
                if shown is None or not shown.is_file():
                    self._send_json(404, {"error": "No picture of that plan."})
                    return
                self._send_bytes(200, "image/png", shown.read_bytes(), cache_control="private, no-cache")
                return
            if path.startswith("/api/editor/workspaces/") and path.endswith("/draft"):
                ws = path.split("/api/editor/workspaces/", 1)[1].rsplit("/draft", 1)[0].strip("/")
                wdir = _discover_workspace_dir(ws, extra_roots)
                allowed, _ = self._authorize_workspace(ws, wdir)
                if not allowed:
                    self._send_json(403, {"error": "This 3D house belongs to another company."})
                    return
                if not wdir or not (wdir / "editable_design_copy.json").is_file():
                    self._send_json(404, {"error": f"draft for workspace '{ws}' not found"})
                    return
                self._send_json(200, json.loads((wdir / "editable_design_copy.json").read_text(encoding="utf-8")))
                return
            if path.startswith("/api/editor/workspaces/") and path.endswith("/revisions"):
                ws = path.split("/api/editor/workspaces/", 1)[1].rsplit("/revisions", 1)[0].strip("/")
                wdir = _discover_workspace_dir(ws, extra_roots)
                allowed, _ = self._authorize_workspace(ws, wdir)
                if not allowed:
                    self._send_json(403, {"error": "This 3D house belongs to another company."})
                    return
                if not wdir:
                    self._send_json(404, {"error": f"workspace '{ws}' not found"})
                    return
                rev_dir = wdir / "saved_revisions"
                revisions: list[dict[str, Any]] = []
                if rev_dir.is_dir():
                    for f in sorted(rev_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]:
                        try:
                            data = json.loads(f.read_text(encoding="utf-8"))
                            geom = data.get("geometry") or {}
                            revisions.append({
                                "revision_id": f.stem,
                                "saved_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(f.stat().st_mtime)),
                                "walls": len(geom.get("walls") or []),
                                "ceilings": len(geom.get("ceilings") or []),
                                "items": len(((data.get("catalogue") or {}).get("items")) or []),
                            })
                        except Exception:
                            continue
                signoffs: list[dict[str, Any]] = []
                sf = wdir / "client_signoffs.jsonl"
                if sf.is_file():
                    for line in sf.read_text(encoding="utf-8").splitlines():
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            signoffs.append(json.loads(line))
                        except Exception:
                            continue
                    signoffs.reverse()
                self._send_json(200, {"workspace": ws, "revisions": revisions, "signoffs": signoffs[:20]})
                return
            if path.startswith("/api/editor/workspaces/") and "/revisions/" in path:
                rest = path.split("/api/editor/workspaces/", 1)[1]
                ws, rev_id = rest.split("/revisions/", 1)
                ws = ws.strip("/")
                rev_clean = "".join(ch for ch in rev_id.strip("/") if ch.isalnum() or ch in ("-", "_"))
                wdir = _discover_workspace_dir(ws, extra_roots)
                allowed, _ = self._authorize_workspace(ws, wdir)
                if not allowed:
                    self._send_json(403, {"error": "This 3D house belongs to another company."})
                    return
                target = (wdir / "saved_revisions" / f"{rev_clean}.json") if (wdir and rev_clean) else None
                if not target or not target.is_file():
                    self._send_json(404, {"error": f"revision '{rev_clean}' not found"})
                    return
                self._send_json(200, json.loads(target.read_text(encoding="utf-8")))
                return
            if path == "/api/editor/jobhub/jobs":
                if not auth_ok:
                    self._send_json(403, {"error": "Invalid company authorization."})
                    return
                jh_file = VR_WORKSPACES_ROOT.parent / "jobhub_handoffs" / "jobs.jsonl"
                jobs: list[dict[str, Any]] = []
                if jh_file.is_file():
                    for line in jh_file.read_text(encoding="utf-8").splitlines():
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            rec = json.loads(line)
                            if normalize_company_id(rec.get("organization_id")) == caller_company:
                                jobs.append(rec)
                        except Exception:
                            continue
                    jobs.reverse()
                self._send_json(200, {"count": len(jobs), "jobs": jobs[:50]})
                return
            if path == "/api/workspaces":
                if not auth_ok:
                    self._send_json(403, {"error": "Invalid company authorization."})
                    return
                self._send_json(200, {"workspaces": self._list_workspaces(caller_company)})
                return
            # Serve gzip + ETag for hashed JS/CSS/HTML static assets
            rel = path.lstrip("/") or "index.html"
            candidate = (DIST_DIR / rel).resolve()
            if candidate.is_file() and str(candidate).startswith(str(DIST_DIR.resolve())) and candidate.suffix.lower() in {".js", ".css", ".html", ".svg", ".json"}:
                ctype, _ = mimetypes.guess_type(str(candidate))
                immutable = path.startswith(("/assets/", "/architectural-assets/", "/ktx2/", "/furniture-assets/"))
                self._send_bytes(
                    200,
                    (ctype or "application/octet-stream") + "; charset=utf-8",
                    candidate.read_bytes(),
                    cache_control="public, max-age=31536000, immutable" if immutable else "no-cache",
                    allow_etag=True,
                )
                return
            if path in ("/", "/index.html") and not (DIST_DIR / "index.html").is_file():
                fallback = (
                    "<!doctype html><html><head><meta charset='utf-8'><title>PlanReader 3D</title></head>"
                    "<body><h1>PlanReader 3D &amp; VR Studio</h1>"
                    "<p>VR Studio bundle not yet built on this host. Run <code>npm run build</code> in <code>vr-editor/</code>.</p>"
                    "<p><a href='/dashboard'>Builder Dashboard</a> | <a href='/onboarding'>Onboarding</a> | <a href='/pricing'>Pricing</a></p>"
                    "</body></html>"
                ).encode("utf-8")
                self._send_bytes(200, "text/html; charset=utf-8", fallback, cache_control="no-store")
                return
            super().do_GET()

        def do_POST(self) -> None:
            path = urllib.parse.urlsplit(self.path).path
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length) if length > 0 else b"{}"
            comm = router.handle_post(
                path,
                raw_body,
                headers=dict(self.headers.items()) if self.headers else {},
                client_ip=self.client_address[0] if self.client_address else "127.0.0.1",
            )
            if comm is not None:
                status, ctype, raw = comm
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            auth_ok, caller_company = self._caller_company()
            if path.startswith("/api/vr-studio/session/") and path.endswith("/signal"):
                room_ok, room_company = self._room_company()
                if not room_ok:
                    self._send_json(403, {"error": "Invalid company authorization."})
                    return
                room = path.split("/api/vr-studio/session/", 1)[1].rsplit("/signal", 1)[0].strip("/")
                try:
                    body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
                    self._send_json(200, _GLOBAL_CO_PRESENCE_HUB.push_signal(self._room_key(room, room_company), body))
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return
            if path.startswith("/api/vr-studio/session/") and path.endswith("/presence"):
                if not auth_ok:
                    self._send_json(403, {"error": "Invalid company authorization."})
                    return
                room = path.split("/api/vr-studio/session/", 1)[1].rsplit("/presence", 1)[0].strip("/")
                try:
                    body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
                    ws_name = str(body.get("workspace") or "").strip()
                    if ws_name:
                        allowed, _ = self._authorize_workspace(ws_name, _discover_workspace_dir(ws_name, extra_roots))
                        if not allowed:
                            self._send_json(403, {"error": "This 3D house belongs to another company."})
                            return
                    room_ok, room_company = self._room_company(ws_name)
                    if not room_ok:
                        self._send_json(403, {"error": "This 3D house belongs to another company."})
                        return
                    self._send_json(200, _GLOBAL_CO_PRESENCE_HUB.update_presence(self._room_key(room, room_company), body))
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return
            if path.startswith("/api/vr-studio/session/") and path.endswith("/leave"):
                room_ok, room_company = self._room_company()
                if not room_ok:
                    self._send_json(403, {"error": "Invalid company authorization."})
                    return
                room = path.split("/api/vr-studio/session/", 1)[1].rsplit("/leave", 1)[0].strip("/")
                try:
                    body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
                    self._send_json(200, _GLOBAL_CO_PRESENCE_HUB.leave(self._room_key(room, room_company), str(body.get("peerId") or "")))
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return
            if path == "/api/review-issues":
                if vr_hosted() and (length > 65536 or not self._room_company()[0]):
                    self._send_json(403, {"error": "Open a 3D house first."})
                    return
                try:
                    issue = json.loads(raw_body.decode("utf-8")) if raw_body else {}
                    issues_file = VR_WORKSPACES_ROOT.parent / "vr_review_issues.jsonl"
                    issues_file.parent.mkdir(parents=True, exist_ok=True)
                    with issues_file.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(issue, ensure_ascii=False) + "\n")
                    self._send_json(200, {"status": "recorded", "issue": issue})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return
            if path.startswith("/api/editor/workspaces/") and path.endswith("/publish-jobhub"):
                ws = path.split("/api/editor/workspaces/", 1)[1].rsplit("/publish-jobhub", 1)[0].strip("/")
                wdir = _discover_workspace_dir(ws, extra_roots)
                allowed, ws_owner = self._authorize_workspace(ws, wdir, to_change=True)
                if not allowed:
                    self._send_json(403, {"error": "This link can look at the house but not change it."})
                    return
                if not wdir:
                    self._send_json(404, {"error": f"workspace '{ws}' not found"})
                    return
                try:
                    body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
                    draft_file = wdir / "editable_design_copy.json"
                    draft_data = json.loads(draft_file.read_text(encoding="utf-8")) if draft_file.is_file() else {}
                    base_file = wdir / "base_costing.json"
                    base_cost = json.loads(base_file.read_text(encoding="utf-8")) if base_file.is_file() else {"lines": [], "subtotal_ex_gst": 0.0, "grand_total_inc_gst": 0.0}
                    from pb_vr_ordered_geometry_exporter import recalculate_takeoff_from_vr_draft
                    recalc = recalculate_takeoff_from_vr_draft(base_cost, body.get("draft") or draft_data, published_vr_draft=_published_design(wdir))
                    approval_id = None
                    sf = wdir / "client_signoffs.jsonl"
                    if sf.is_file():
                        lines = [ln.strip() for ln in sf.read_text(encoding="utf-8").splitlines() if ln.strip()]
                        if lines:
                            approval_id = json.loads(lines[-1]).get("approval_id")
                    geom = draft_data.get("geometry") or {}
                    job_id = f"JH-{ws.upper()}-{int(time.time()) % 100000:05d}"
                    job_record = {
                        "job_id": job_id,
                        "workspace": ws,
                        "organization_id": int(ws_owner) if (ws_owner and ws_owner.isdigit()) else ws_owner,
                        "status": "ready_for_schedule",
                        "published_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "approval_id": approval_id,
                        "client_name": str(body.get("clientName") or "").strip()[:120],
                        "builder_name": str(body.get("builderName") or "").strip()[:120],
                        "walls": len(geom.get("walls") or []),
                        "rooms": len(geom.get("ceilings") or []),
                        "trades_count": len(recalc.get("lines") or []),
                        "subtotal_ex_gst": float(recalc.get("subtotal_ex_gst") or 0.0),
                        "gst_amount": float(recalc.get("gst_amount") or 0.0),
                        "grand_total_inc_gst": float(recalc.get("grand_total_inc_gst") or 0.0),
                        "trades": list(recalc.get("lines") or []),
                    }
                    # The database first: if it cannot be reached, say so, or the builder thinks the house was sent.
                    try:
                        synced = publish_vr_handoff_to_jobhub_db(job_record)
                    except Exception as exc:
                        print(f"[VR-SUITE] JobHub handoff failed: {type(exc).__name__}", flush=True)
                        self._send_json(503, {"error": "JobHub could not be reached, so nothing was sent. Try again in a minute."})
                        return
                    jh_dir = VR_WORKSPACES_ROOT.parent / "jobhub_handoffs"
                    jh_dir.mkdir(parents=True, exist_ok=True)
                    with (jh_dir / "jobs.jsonl").open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(job_record, ensure_ascii=False) + "\n")
                    job_record["db_synced"] = synced
                    self._send_json(200, job_record)
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return
            if path.startswith("/api/editor/workspaces/") and path.endswith("/signoff"):
                ws = path.split("/api/editor/workspaces/", 1)[1].rsplit("/signoff", 1)[0].strip("/")
                wdir = _discover_workspace_dir(ws, extra_roots)
                allowed, _ = self._authorize_workspace(ws, wdir)
                if not allowed:
                    self._send_json(403, {"error": "This 3D house belongs to another company."})
                    return
                if not wdir:
                    self._send_json(404, {"error": f"workspace '{ws}' not found"})
                    return
                try:
                    body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
                    approval_id = f"APR-{ws.upper()}-{int(time.time()) % 100000:05d}"
                    record = {
                        "approval_id": approval_id,
                        "workspace": ws,
                        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "builder_name": str(body.get("builderName") or "").strip()[:120],
                        "builder_abn": str(body.get("builderAbn") or "").strip()[:40],
                        "client_name": str(body.get("clientName") or "").strip()[:120],
                        "client_email": str(body.get("clientEmail") or "").strip()[:120],
                        "notes": str(body.get("notes") or "").strip()[:1000],
                        "grand_total_inc_gst": float(body.get("grandTotalIncGst") or 0.0),
                        "revision_id": str(body.get("revisionId") or ""),
                    }
                    signoff_file = wdir / "client_signoffs.jsonl"
                    with signoff_file.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                    self._send_json(200, {"status": "approved", **record})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return
            if path.startswith("/api/editor/workspaces/") and path.endswith("/save"):
                ws = path.split("/api/editor/workspaces/", 1)[1].rsplit("/save", 1)[0].strip("/")
                wdir = _discover_workspace_dir(ws, extra_roots)
                allowed, _ = self._authorize_workspace(ws, wdir, to_change=True)
                if not allowed:
                    self._send_json(403, {"error": "This link can look at the house but not change it."})
                    return
                if not wdir:
                    self._send_json(404, {"error": f"workspace '{ws}' not found"})
                    return
                try:
                    draft = json.loads(raw_body.decode("utf-8"))
                    rev_dir = wdir / "saved_revisions"
                    rev_dir.mkdir(parents=True, exist_ok=True)
                    rev_id = f"rev_{int(time.time() * 1000)}"
                    (rev_dir / f"{rev_id}.json").write_text(json.dumps(draft, indent=2), encoding="utf-8")
                    design = wdir / "editable_design_copy.json"
                    if design.is_file() and not (wdir / PUBLISHED_DESIGN).is_file():
                        (wdir / PUBLISHED_DESIGN).write_bytes(design.read_bytes())
                    design.write_text(json.dumps(draft, indent=2), encoding="utf-8")
                    self._send_json(200, {"status": "saved", "workspace": ws, "revision_id": rev_id})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return
            if path.startswith("/api/editor/workspaces/") and path.endswith("/variation"):
                ws = path.split("/api/editor/workspaces/", 1)[1].rsplit("/variation", 1)[0].strip("/")
                wdir = _discover_workspace_dir(ws, extra_roots)
                allowed, _ = self._authorize_workspace(ws, wdir)
                if not allowed:
                    self._send_json(403, {"error": "This 3D house belongs to another company."})
                    return
                if not wdir:
                    self._send_json(404, {"error": f"workspace '{ws}' not found"})
                    return
                try:
                    body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
                    base_file = wdir / "base_costing.json"
                    base_cost = json.loads(base_file.read_text(encoding="utf-8")) if base_file.is_file() else {"lines": [], "subtotal_ex_gst": 0.0, "grand_total_inc_gst": 0.0}
                    from pb_vr_ordered_geometry_exporter import recalculate_takeoff_from_vr_draft
                    from planreader_commercial.quotes_and_exports import build_vr_variation_order
                    recalc = recalculate_takeoff_from_vr_draft(base_cost, body.get("draft", body), published_vr_draft=_published_design(wdir))
                    base_map, edit_map = _money_by_trade(base_cost), _money_by_trade(recalc)
                    vo = build_vr_variation_order(
                        variation_number=str(body.get("variation_number") or f"VO-{ws.upper()}-{int(time.time()) % 10000:04d}"),
                        project_name=str(body.get("project_name") or ws),
                        baseline_trades=base_map,
                        edited_trades=edit_map,
                        reason=str(body.get("reason") or "Client VR design modification"),
                    )
                    self._send_json(200, {"variation_order": vo, "recalculation": recalc})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return
            if path.startswith("/api/editor/workspaces/") and path.endswith("/recalculate"):
                ws = path.split("/api/editor/workspaces/", 1)[1].rsplit("/recalculate", 1)[0].strip("/")
                wdir = _discover_workspace_dir(ws, extra_roots)
                allowed, _ = self._authorize_workspace(ws, wdir)
                if not allowed:
                    self._send_json(403, {"error": "This 3D house belongs to another company."})
                    return
                try:
                    body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
                    base_file = (wdir / "base_costing.json") if wdir else None
                    base_cost = json.loads(base_file.read_text(encoding="utf-8")) if (base_file and base_file.is_file()) else {"lines": [], "subtotal_ex_gst": 0.0, "grand_total_inc_gst": 0.0}
                    from pb_vr_ordered_geometry_exporter import recalculate_takeoff_from_vr_draft
                    recalc = recalculate_takeoff_from_vr_draft(base_cost, body, published_vr_draft=_published_design(wdir))
                    self._send_json(200, recalc)
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return
            if path.startswith("/api/editor/workspaces/") and (path.endswith("/costing/preview") or path.endswith("/commands/preview")):
                try:
                    body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
                    self._send_json(200, {"status": "preview_ok", "preview": True, "request": body})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
                return
            self._send_json(404, {"error": "unknown_endpoint"})

        def log_message(self, fmt: str, *args: Any) -> None:
            print(f"[VR-SUITE] {self.address_string()} - {fmt % args}", flush=True)

    return PlanReaderVRHandler


def serve_forever(
    *,
    host: str = "127.0.0.1",
    http_port: int = 8765,
    https_port: int = 8443,
    cert_file: Optional[Path] = None,
    key_file: Optional[Path] = None,
    extra_roots: tuple[Path, ...] = (),
) -> None:
    handler = create_vr_handler(extra_roots=extra_roots)
    http_srv = http.server.ThreadingHTTPServer((host, http_port), handler)
    t1 = threading.Thread(target=http_srv.serve_forever, daemon=True)
    t1.start()
    lan_ip = detect_lan_ip()
    print(f"PlanReader 3D VR HTTP  (Desktop): http://{host}:{http_port}/", flush=True)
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
    import argparse

    parser = argparse.ArgumentParser(description="PlanReader 3D VR Studio Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8765")))
    parser.add_argument("--https-port", type=int, default=8443)
    parser.add_argument("--no-https", action="store_true")
    args = parser.parse_args()
    serve_forever(
        host=args.host,
        http_port=args.port,
        https_port=args.https_port,
        cert_file=None if args.no_https else (TLS_DIR / "cert.pem" if (TLS_DIR / "cert.pem").is_file() else None),
        key_file=None if args.no_https else (TLS_DIR / "key.pem" if (TLS_DIR / "key.pem").is_file() else None),
    )
