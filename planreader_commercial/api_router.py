"""Commercial REST API Router, Live Client Quote Portal Page, Rate Limiter & API Keys (C36–C40, C55)."""
from __future__ import annotations

import html
import json
import os
import secrets
import time
from collections import deque
from pathlib import Path
from typing import Any

from pb_company_plan import normalize_company_id, vr_owner_allowed

from .audit import CommercialAuditLog
from .auth import CommercialAuthStore
from .billing import CommercialBillingStore, plan_tier
from .email_service import TransactionalEmailService
from .pg_store import probe_database_health
from .preflight import run_preflight_checks
from .quotes_and_exports import ClientQuotePortal, build_branded_client_quote
from .saas_pages import render_dashboard_html, render_pricing_html
from .takeoff_quote_bridge import render_quote_pdf_bytes


SECURITY_HEADERS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


class TokenBucketRateLimiter:
    """Per-IP sliding-window rate limiter for auth & webhook routes (C39)."""

    def __init__(self, max_requests: int = 60, window_seconds: int = 60) -> None:
        self.max_requests = max(1, int(max_requests))
        self.window_seconds = max(1, int(window_seconds))
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str) -> bool:
        now = time.time()
        q = self._hits.setdefault(key, deque())
        while q and now - q[0] > self.window_seconds:
            q.popleft()
        if len(q) >= self.max_requests:
            return False
        q.append(now)
        return True


class CommercialApiRouter:
    """Mounts /api/commercial/* and /portal/<token> cleanly into PlanReader's HTTP server."""

    def __init__(self, data_dir: Path | str, *, session_secret: str | None = None) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.started_at = time.time()
        db = self.data_dir / "commercial_platform.db"
        secret = session_secret or os.environ.get("PLANREADER_SESSION_SECRET") or "local-dev-commercial-secret-" + "0" * 16
        self.auth = CommercialAuthStore(db, session_secret=secret)
        self.billing = CommercialBillingStore(db)
        self.audit = CommercialAuditLog(db)
        self.portal = ClientQuotePortal(portal_secret=secret)
        self.email = TransactionalEmailService(outbox_dir=self.data_dir / "outbox")
        self.rate_limiter = TokenBucketRateLimiter(max_requests=120, window_seconds=60)
        self._api_keys: dict[str, dict[str, str]] = {}

    def issue_enterprise_api_key(self, *, company_id: str, label: str = "default") -> dict[str, Any]:
        """Issue a scoped API key on the plans that include one (C40)."""
        ent = self.billing.get_entitlements(company_id)
        if not ent.get("api_access_enabled"):
            raise PermissionError("API keys need the Business or Unlimited plan.")
        key = f"pr_live_{secrets.token_urlsafe(24)}"
        self._api_keys[key] = {"company_id": company_id, "label": label}
        return {"api_key": key, "company_id": company_id, "label": label}

    def verify_api_key(self, api_key: str) -> dict[str, str]:
        meta = self._api_keys.get(api_key)
        if not meta:
            raise PermissionError("Invalid or revoked API key.")
        return meta

    def handle_get(self, path: str, *, client_ip: str = "127.0.0.1", company_id: Any = None) -> tuple[int, str, bytes] | None:
        if path == "/api/commercial/status" or path == "/api/commercial/health":
            pf = run_preflight_checks(data_dir=self.data_dir)
            db_health = probe_database_health(sqlite_fallback_path=self.data_dir / "commercial_platform.db")
            payload = {
                "status": "ok" if (pf["ready"] and db_health["ok"]) else "degraded",
                "service": "planreader-commercial-api",
                "uptime_seconds": round(time.time() - self.started_at, 1),
                "preflight_ok": pf["ready"],
                "failed_checks": pf["failed_count"],
                "database": db_health,
                "email_provider": self.email.active_provider(),
            }
            return 200, "application/json; charset=utf-8", json.dumps(payload).encode("utf-8")

        if path == "/onboarding":
            return 200, "text/html; charset=utf-8", self._render_onboarding_html().encode("utf-8")

        if path == "/pricing":
            return 200, "text/html; charset=utf-8", render_pricing_html().encode("utf-8")

        if path == "/dashboard":
            pf = run_preflight_checks(data_dir=self.data_dir)
            db_health = probe_database_health(sqlite_fallback_path=self.data_dir / "commercial_platform.db")
            caller_company = normalize_company_id(company_id)
            ws_dir = self.data_dir / "vr_workspaces"
            workspaces = sorted(
                p.name.lower()
                for p in ws_dir.iterdir()
                if ws_dir.is_dir() and p.is_dir() and (p / "review_scene.json").is_file() and vr_owner_allowed(p, caller_company)
            ) if ws_dir.is_dir() else []
            jobhub_by_ws: dict[str, dict[str, Any]] = {}
            jh_file = self.data_dir / "jobhub_handoffs" / "jobs.jsonl"
            if jh_file.is_file():
                for line in jh_file.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                        if normalize_company_id(rec.get("organization_id")) != caller_company:
                            continue
                        if rec.get("workspace"):
                            jobhub_by_ws[str(rec["workspace"])] = rec
                    except Exception:
                        continue
            workspace_cards: list[dict[str, Any]] = []
            for ws in workspaces:
                wdir = ws_dir / ws
                quote_inc_gst = 0.0
                walls_cnt = 0
                rooms_cnt = 0
                items_cnt = 0
                approval_id = None
                approved_client = None
                try:
                    bc = wdir / "base_costing.json"
                    if bc.is_file():
                        quote_inc_gst = float(json.loads(bc.read_text(encoding="utf-8")).get("grand_total_inc_gst") or 0.0)
                except Exception:
                    pass
                try:
                    ed = wdir / "editable_design_copy.json"
                    if ed.is_file():
                        djson = json.loads(ed.read_text(encoding="utf-8"))
                        geom = djson.get("geometry") or {}
                        walls_cnt = len(geom.get("walls") or [])
                        rooms_cnt = len(geom.get("ceilings") or [])
                        items_cnt = len(((djson.get("catalogue") or {}).get("items")) or [])
                except Exception:
                    pass
                try:
                    sf = wdir / "client_signoffs.jsonl"
                    if sf.is_file():
                        lines = [ln.strip() for ln in sf.read_text(encoding="utf-8").splitlines() if ln.strip()]
                        if lines:
                            last = json.loads(lines[-1])
                            approval_id = last.get("approval_id")
                            approved_client = last.get("client_name")
                except Exception:
                    pass
                jh = jobhub_by_ws.get(ws)
                workspace_cards.append({
                    "workspace": ws,
                    "quote_inc_gst": quote_inc_gst,
                    "walls": walls_cnt,
                    "rooms": rooms_cnt,
                    "items": items_cnt,
                    "approval_id": approval_id,
                    "approved_client": approved_client,
                    "jobhub_id": jh.get("job_id") if jh else None,
                })
            status_payload = {
                "status": "ok" if (pf["ready"] and db_health["ok"]) else "degraded",
                "database": db_health,
                "email_provider": self.email.active_provider(),
            }
            return 200, "text/html; charset=utf-8", render_dashboard_html(
                workspaces=workspaces,
                status_payload=status_payload,
                workspace_cards=workspace_cards,
            ).encode("utf-8")

        if path.startswith("/api/commercial/portal/") and path.endswith("/pdf"):
            token = path.split("/api/commercial/portal/", 1)[1].rsplit("/pdf", 1)[0].strip("/")
            try:
                q = self.portal.verify_share_token(token)
                pdf_bytes = render_quote_pdf_bytes(q)
                return 200, "application/pdf", pdf_bytes
            except PermissionError as exc:
                return 403, "application/json; charset=utf-8", json.dumps({"error": str(exc)}).encode("utf-8")

        if path == "/api/commercial/preflight":
            pf = run_preflight_checks(data_dir=self.data_dir)
            return 200, "application/json; charset=utf-8", json.dumps(pf).encode("utf-8")

        if path.startswith("/api/commercial/portal/"):
            token = path.split("/api/commercial/portal/", 1)[1].strip("/")
            try:
                q = self.portal.verify_share_token(token)
                safe_q = {k: v for k, v in q.items() if k != "html"}
                return 200, "application/json; charset=utf-8", json.dumps(safe_q).encode("utf-8")
            except PermissionError as exc:
                return 403, "application/json; charset=utf-8", json.dumps({"error": str(exc)}).encode("utf-8")

        if path.startswith("/portal/"):
            token = path.split("/portal/", 1)[1].strip("/")
            try:
                q = self.portal.verify_share_token(token)
                return 200, "text/html; charset=utf-8", self._render_portal_html(q, token).encode("utf-8")
            except PermissionError as exc:
                return 403, "text/html; charset=utf-8", f"<h1>Quote Link Unavailable</h1><p>{html.escape(str(exc))}</p>".encode("utf-8")

        return None

    def handle_post(
        self,
        path: str,
        raw_body: bytes,
        *,
        headers: dict[str, str] | None = None,
        client_ip: str = "127.0.0.1",
    ) -> tuple[int, str, bytes] | None:
        hdrs = {k.lower(): v for k, v in (headers or {}).items()}
        if not path.startswith("/api/commercial/") and not path.startswith("/portal/"):
            return None
        if not self.rate_limiter.allow(client_ip):
            return 429, "application/json; charset=utf-8", json.dumps({"error": "rate_limit_exceeded"}).encode("utf-8")

        try:
            if path == "/api/commercial/billing/stripe-webhook":
                secret = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
                sig = hdrs.get("stripe-signature", "")
                res = self.billing.process_stripe_webhook(payload_bytes=raw_body, signature_header=sig, webhook_secret=secret)
                return 200, "application/json; charset=utf-8", json.dumps(res).encode("utf-8")

            body = json.loads(raw_body.decode("utf-8")) if raw_body else {}

            if path == "/api/commercial/billing/checkout":
                plan_code = str(body.get("plan_code") or "pro")
                tier = plan_tier(plan_code)
                if tier is None:
                    raise ValueError(f"Unknown plan_code '{plan_code}'")
                plan_code = tier["code"]
                sess_id = f"cs_planreader_{secrets.token_hex(8)}"
                return 200, "application/json; charset=utf-8", json.dumps({
                    "session_id": sess_id,
                    "plan_code": plan_code,
                    "plan_name": tier["name"],
                    "monthly_aud": tier["monthly_aud"],
                    "mode": "live" if os.environ.get("STRIPE_SECRET_KEY") else "sandbox",
                    "checkout_url": f"/onboarding?plan={plan_code}&session={sess_id}",
                }).encode("utf-8")

            if path == "/api/commercial/auth/register":
                co = self.auth.create_company(
                    name=str(body.get("company_name") or "New Builder"),
                    abn=str(body.get("abn") or ""),
                    builder_licence=str(body.get("builder_licence") or ""),
                )
                usr = self.auth.create_user(
                    company_id=co["company_id"],
                    email=str(body["email"]),
                    full_name=str(body.get("full_name") or "Owner"),
                    password=str(body["password"]),
                    role="owner",
                )
                sess = self.auth.authenticate(email=str(body["email"]), password=str(body["password"]))
                return 201, "application/json; charset=utf-8", json.dumps({"company": co, "user": usr, "session": sess}).encode("utf-8")

            if path == "/api/commercial/auth/login":
                sess = self.auth.authenticate(email=str(body["email"]), password=str(body["password"]))
                return 200, "application/json; charset=utf-8", json.dumps(sess).encode("utf-8")

            if path == "/api/commercial/quotes":
                authz = hdrs.get("authorization", "")
                token = authz.replace("Bearer ", "").strip()
                claims = self.auth.require_permission(token, "quote.publish")
                co = self.auth.get_company(claims["cid"])
                q = build_branded_client_quote(
                    company=co,
                    project_name=str(body["project_name"]),
                    client_name=str(body["client_name"]),
                    client_email=str(body.get("client_email") or ""),
                    trade_lines=list(body["trade_lines"]),
                    estimator_name=str(body.get("estimator_name") or "Estimator"),
                    signoff_hash=str(body["signoff_hash"]),
                )
                link = self.portal.publish_share_link(q)
                email_receipt = None
                if q.get("client_email"):
                    email_receipt = self.email.send_quote_portal_invite(
                        to_email=q["client_email"],
                        client_name=q["client_name"],
                        company_name=q["company_name"],
                        quote_number=q["quote_number"],
                        total_inc_gst_aud=q["total_inc_gst_aud"],
                        portal_url=f"/portal/{link['share_token']}",
                    )
                self.audit.record(
                    company_id=claims["cid"],
                    actor_user_id=claims["uid"],
                    action="quote.published",
                    resource_type="quote",
                    resource_id=q["quote_number"],
                    payload={"total_inc_gst_aud": q["total_inc_gst_aud"]},
                )
                return 201, "application/json; charset=utf-8", json.dumps({"quote": {k: v for k, v in q.items() if k != "html"}, "portal": link, "email": email_receipt}).encode("utf-8")

            if path.startswith("/api/commercial/portal/") and path.endswith("/accept"):
                share_token = path.split("/api/commercial/portal/", 1)[1].rsplit("/accept", 1)[0].strip("/")
                rec = self.portal.accept_quote(
                    share_token=share_token,
                    signer_name=str(body.get("signer_name") or ""),
                    signer_ip=client_ip,
                )
                return 200, "application/json; charset=utf-8", json.dumps(rec).encode("utf-8")

            return 404, "application/json; charset=utf-8", json.dumps({"error": "unknown_commercial_endpoint"}).encode("utf-8")
        except PermissionError as exc:
            return 403, "application/json; charset=utf-8", json.dumps({"error": str(exc)}).encode("utf-8")
        except Exception as exc:
            return 400, "application/json; charset=utf-8", json.dumps({"error": str(exc)}).encode("utf-8")

    @staticmethod
    def _render_portal_html(quote: dict[str, Any], token: str) -> str:
        """Interactive homeowner Quote Portal & E-Signature Acceptance page (C38)."""
        base = quote.get("html") or ""
        accept_widget = f"""
        <div style="margin-top:28px;padding:18px;border:2px solid #0f766e;border-radius:10px;background:#f0fdfa">
          <h3 style="margin-top:0;color:#0f766e">Client E-Signature Acceptance</h3>
          <p><a href="/api/commercial/portal/{html.escape(token)}/pdf" style="color:#0f766e;font-weight:600">Download Printable A4 PDF Quote</a></p>
          <p>By typing your full name and clicking Accept, you approve Quotation <strong>{html.escape(quote['quote_number'])}</strong> for <strong>${float(quote['total_inc_gst_aud']):,.2f} AUD (inc GST)</strong>.</p>
          <input id="signer" type="text" placeholder="Type your full legal name" style="padding:8px 12px;width:280px;font-size:15px" />
          <button id="acceptBtn" style="padding:9px 18px;background:#0f766e;color:#fff;border:none;border-radius:6px;font-size:15px;cursor:pointer;margin-left:8px">Accept &amp; E-Sign Quote</button>
          <p id="statusMsg" style="font-weight:600;margin-top:10px"></p>
        </div>
        <script>
        document.getElementById('acceptBtn').onclick = async () => {{
          const signer = document.getElementById('signer').value.trim();
          if (!signer) {{ document.getElementById('statusMsg').textContent = 'Please enter your full name.'; return; }}
          const res = await fetch('/api/commercial/portal/{html.escape(token)}/accept', {{
            method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: JSON.stringify({{signer_name: signer}})
          }});
          const d = await res.json();
          document.getElementById('statusMsg').textContent = res.ok
            ? 'Accepted! Receipt SHA-256: ' + d.acceptance_receipt_hash.slice(0, 16)
            : ('Error: ' + (d.error || res.status));
        }};
        </script>
        """
        return base.replace("</body>", accept_widget + "</body>") if "</body>" in base else (base + accept_widget)

    @staticmethod
    def _render_onboarding_html() -> str:
        """Interactive SaaS Builder Onboarding Wizard (/onboarding)."""
        from .saas_pages import _SHARED_CSS, _topbar

        return f"""<!doctype html><html><head><meta charset="utf-8"><title>PlanReader 3D — Builder Onboarding</title>
        <style>{_SHARED_CSS}
        label{{display:block;font-size:13px;font-weight:600;margin-top:12px;color:#334155}}
        input{{width:100%;padding:9px 12px;margin-top:4px;border:1px solid #cbd5e1;border-radius:8px;font-size:14px}}
        </style></head><body>
        {_topbar('onboarding')}
        <div class="wrap">
          <div class="hero">
            <h1>Welcome to PlanReader 3D</h1>
            <p>Set up your Australian builder profile to unlock branded A4 quotes, homeowner e-sign portals, and Meta Quest 3 VR walkthroughs.</p>
          </div>
          <div class="grid">
            <div class="card">
              <h3 style="margin-top:0">1. Create Builder Workspace</h3>
              <label>Company Name<input id="co" value="Coastal Homes Pty Ltd"/></label>
              <label>ABN<input id="abn" value="12 345 678 901"/></label>
              <label>Builder Licence (QBCC / NSW / VBA)<input id="lic" value="QBCC 1500001"/></label>
              <label>Owner Email<input id="email" type="email" value="builder@example.com.au"/></label>
              <label>Password (min 8 chars)<input id="pw" type="password" value="BuilderPass123!"/></label>
              <button class="btn btn-full" id="regBtn" style="margin-top:16px">Create Account &amp; Launch</button>
              <p id="regOut" style="font-weight:700;color:#0f766e"></p>
            </div>
            <div class="card">
              <h3 style="margin-top:0">2. Explore Live Residential 3D &amp; VR Plans</h3>
              <p style="color:#475569">Jump straight into a verified residential house or start a blank Australian lot from scratch:</p>
              <div class="actions" style="flex-direction:column">
                <a class="btn" href="/?workspace=lot16">Open Lot 16 Residence (60 walls · 4 raked ceilings)</a>
                <a class="btn" href="/?workspace=3laurel">Open 3 Laurel Dual-Occ (84 walls · 46 openings)</a>
                <a class="btn" href="/?workspace=q5446">Open Q5446 Two-Storey (266 walls · 39 openings · 22.5° roof)</a>
                <a class="btn btn-outline" href="/">Start Blank Block / Starter House</a>
              </div>
            </div>
          </div>
        </div>
        <script>
        document.getElementById('regBtn').onclick = async () => {{
          const res = await fetch('/api/commercial/auth/register', {{
            method: 'POST', headers: {{'Content-Type':'application/json'}},
            body: JSON.stringify({{
              company_name: document.getElementById('co').value,
              abn: document.getElementById('abn').value,
              builder_licence: document.getElementById('lic').value,
              email: document.getElementById('email').value,
              password: document.getElementById('pw').value,
            }})
          }});
          const d = await res.json();
          document.getElementById('regOut').textContent = res.ok
            ? ('Workspace ready: ' + d.company.name + ' (' + d.company.company_id + ')')
            : ('Error: ' + (d.error || res.status));
        }};
        </script></body></html>"""
