"""Conversion-ready SaaS Pricing/ROI Page & Live Builder Pipeline Dashboard (Unified Studio Theme)."""
from __future__ import annotations

import html
from typing import Any

from .billing import PLAN_TIERS

_SHARED_CSS = """
:root{--navy:#0f1d27;--navy2:#162a38;--teal:#0f766e;--teal-bright:#14b8a6;--amber:#d97706;--bg:#f5f7fa;--card:#ffffff;--ink:#0f172a;--muted:#475569;--border:#e2e8f0}
*{box-sizing:border-box}
body{margin:0;font-family:Inter,Segoe UI,system-ui,-apple-system,sans-serif;color:var(--ink);background:var(--bg);line-height:1.55}
.topbar{background:linear-gradient(135deg,var(--navy) 0%,var(--navy2) 100%);color:#f8fafc;padding:14px 24px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;border-bottom:2px solid var(--teal-bright)}
.brand{font-size:18px;font-weight:800;letter-spacing:-0.02em;display:flex;align-items:center;gap:8px}
.brand-dot{width:10px;height:10px;border-radius:999px;background:var(--teal-bright);display:inline-block}
.topbar nav{display:flex;gap:8px;flex-wrap:wrap}
.topbar nav a{color:#cbd5e1;text-decoration:none;font-size:13px;font-weight:600;padding:6px 12px;border-radius:8px;transition:all .15s}
.topbar nav a:hover,.topbar nav a.active{background:rgba(20,184,166,.18);color:#99f6e4}
.wrap{max-width:1080px;margin:28px auto;padding:0 20px 48px}
.hero{background:linear-gradient(135deg,#ffffff 0%,#f0fdfa 100%);border:1px solid #ccfbf1;border-radius:16px;padding:28px;margin-bottom:24px;box-shadow:0 4px 20px rgba(15,23,42,.05)}
.hero h1{margin:0 0 8px;font-size:28px;letter-spacing:-0.03em;color:var(--navy)}
.hero p{margin:0;color:var(--muted);max-width:680px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:18px}
.kpi-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px;margin:18px 0 26px}
.card,.kpi,.ws-card{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:22px;box-shadow:0 4px 16px rgba(15,23,42,.04)}
.kpi small{color:var(--muted);font-weight:600;text-transform:uppercase;font-size:11px;letter-spacing:.06em;display:block;margin-bottom:4px}
.kpi strong{font-size:24px;color:var(--navy)}
.price{font-size:34px;font-weight:800;margin:10px 0;color:var(--navy)}
.price span{font-size:13px;font-weight:500;color:var(--muted)}
ul{padding-left:18px;line-height:1.9;color:#334155}
.btn{display:inline-block;padding:10px 16px;border:none;border-radius:9px;background:var(--teal);color:#fff;font-weight:600;font-size:14px;cursor:pointer;text-decoration:none;transition:background .15s}
.btn:hover{background:#0d9488}
.btn-full{width:100%;text-align:center}
.btn-outline{background:#fff;color:var(--teal);border:1px solid #99f6e4}
.btn-outline:hover{background:#f0fdfa}
.badge{background:var(--amber);color:#fff;padding:3px 9px;border-radius:999px;font-size:11px;font-weight:700}
.roi{background:linear-gradient(135deg,var(--navy) 0%,#134e4a 100%);color:#f8fafc;border-radius:16px;padding:24px;margin-top:24px}
.actions{margin-top:14px;display:flex;gap:10px;flex-wrap:wrap}
"""


def _topbar(active: str) -> str:
    links = [
        ("/dashboard", "Builder Dashboard", "dashboard"),
        ("/onboarding", "Onboarding", "onboarding"),
        ("/pricing", "Pricing & ROI", "pricing"),
        ("/", "Open 3D & VR Studio", "vr"),
    ]
    nav = "".join(
        f"<a href='{href}' class='{'active' if key == active else ''}'>{label}</a>"
        for href, label, key in links
    )
    return f"<header class='topbar'><div class='brand'><span class='brand-dot'></span>PlanReader 3D</div><nav>{nav}</nav></header>"


def render_pricing_html() -> str:
    """Render the PlanReader 3D Australian Residential Builder Pricing & ROI page (/pricing)."""
    cards = []
    for code, t in PLAN_TIERS.items():
        highlight = "border:2px solid #0f766e;box-shadow:0 10px 28px rgba(15,118,110,.14)" if code == "pro" else ""
        cards.append(
            f"<div class='card' style='{highlight}'>"
            f"<div style='display:flex;justify-content:space-between;align-items:center'><h3 style='margin:0'>{html.escape(t['name'])}</h3></div>"
            f"<p class='price'>${t['monthly_aud']:,.0f}<span> /mo AUD + GST</span></p>"
            f"<ul>"
            f"<li>All of JobHub and PlanReader{' for one trade, chosen when you sign up' if t['one_trade_only'] else ', any trade or builder'}</li>"
            f"<li><strong>{t['max_seats'] or 'Unlimited'}</strong> admin team {'seat' if t['max_seats'] == 1 else 'seats'}</li>"
            f"<li><strong>{t['max_employees'] or 'Unlimited'}</strong> employees</li>"
            f"<li><strong>{t['monthly_plan_analyses'] or 'Unlimited'}</strong> plans / month</li>"
            f"<li>3D &amp; Meta Quest 3 VR Studio: <strong>{'Included' if t['vr_editor_enabled'] else '—'}</strong></li>"
            f"<li>Client E-Sign Quote Portal: <strong>{'Included' if t['client_portal_enabled'] else '—'}</strong></li>"
            f"<li>Xero / MYOB / Buildxact / Simpro: <strong>{'Included' if t['accounting_exports_enabled'] else 'Upgrade'}</strong></li>"
            f"<li>API Keys: <strong>{'Included' if t['api_access_enabled'] else '—'}</strong></li>"
            f"</ul>"
            f"<button class='btn btn-full' onclick=\"startCheckout('{code}')\">Start {html.escape(t['name'])}</button>"
            f"</div>"
        )

    return f"""<!doctype html><html><head><meta charset="utf-8"><title>PlanReader 3D — Pricing &amp; ROI</title>
    <style>{_SHARED_CSS}</style></head><body>
    {_topbar('pricing')}
    <div class="wrap">
      <div class="hero">
        <h1>Built for Australian Residential Builders</h1>
        <p>Upload architectural PDFs, get authenticated 17-trade take-offs in minutes, walk homeowners through 3D &amp; Meta Quest 3 VR, and issue branded e-sign quotes.</p>
      </div>
      <div class="grid">{''.join(cards)}</div>
      <p id="checkoutStatus" style="font-weight:700;margin-top:16px;color:#0f766e"></p>
      <div class="roi">
        <h2 style="margin-top:0">Builder ROI &amp; Estimating Time-Saved Calculator</h2>
        <label>Residential plans quoted per month: <strong id="plansLbl">12</strong>
          <input id="plansRange" type="range" min="2" max="60" value="12" style="width:100%;margin-top:8px" oninput="calcRoi()"/>
        </label>
        <p id="roiOut" style="font-size:19px;font-weight:700;color:#99f6e4;margin-bottom:0"></p>
      </div>
    </div>
    <script>
    function calcRoi(){{
      const n = Number(document.getElementById('plansRange').value);
      document.getElementById('plansLbl').textContent = n;
      const hrs = n * 6.5;
      const saved = hrs * 110;
      document.getElementById('roiOut').textContent = 'Estimated savings: ' + hrs.toFixed(0) + ' estimator hours/month (~$' + saved.toLocaleString('en-AU') + ' AUD/month value)';
    }}
    calcRoi();
    async function startCheckout(planCode){{
      const res = await fetch('/api/commercial/billing/checkout', {{
        method:'POST', headers:{{'Content-Type':'application/json'}},
        body: JSON.stringify({{plan_code: planCode, company_id: 'trial-company'}})
      }});
      const d = await res.json();
      document.getElementById('checkoutStatus').textContent = res.ok
        ? ('Checkout session ready: ' + d.session_id + ' (' + d.plan_name + ' · $' + d.monthly_aud + '/mo AUD)')
        : ('Error: ' + (d.error || res.status));
    }}
    </script></body></html>"""


def render_dashboard_html(
    *,
    workspaces: list[str],
    status_payload: dict[str, Any],
    workspace_cards: list[dict[str, Any]] | None = None,
) -> str:
    """Render the live Builder Dashboard & Project Pipeline UI (/dashboard)."""
    cards_data = workspace_cards if workspace_cards is not None else [
        {"workspace": ws, "quote_inc_gst": 0.0, "walls": 0, "rooms": 0, "items": 0, "approval_id": None, "approved_client": None, "jobhub_id": None}
        for ws in workspaces
    ]
    total_pipeline = sum(float(c.get("quote_inc_gst") or 0.0) for c in cards_data)
    approved_count = sum(1 for c in cards_data if c.get("approval_id"))
    jobhub_count = sum(1 for c in cards_data if c.get("jobhub_id"))

    card_html_parts: list[str] = []
    for c in cards_data:
        ws = str(c["workspace"])
        ws_esc = html.escape(ws)
        quote = float(c.get("quote_inc_gst") or 0.0)
        quote_str = f"${quote:,.2f} inc GST" if quote > 0 else "Estimate ready on open"
        stats = f"{int(c.get('walls') or 0)} walls · {int(c.get('rooms') or 0)} rooms · {int(c.get('items') or 0)} items"
        approval_id = c.get("approval_id")
        jobhub_id = c.get("jobhub_id")
        status_badge = (
            f"<span class='badge' style='background:#059669'>✓ {html.escape(str(approval_id))}</span>"
            if approval_id
            else "<span class='badge' style='background:#0f766e'>READY</span>"
        )
        jh_badge = (
            f"<span class='badge' style='background:#2563eb;margin-left:6px'>JobHub: {html.escape(str(jobhub_id))}</span>"
            if jobhub_id
            else ""
        )
        card_html_parts.append(
            f"<div class='ws-card'>"
            f"<div style='display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap'>"
            f"<strong style='font-size:17px'>{ws_esc.upper()}</strong>"
            f"<div>{status_badge}{jh_badge}</div></div>"
            f"<div style='font-size:20px;font-weight:800;color:#0f1d27;margin:8px 0 2px'>{html.escape(quote_str)}</div>"
            f"<div style='font-size:12px;color:#475569;margin-bottom:10px'>{html.escape(stats)}</div>"
            f"<div class='actions'>"
            f"<a class='btn' href='/?workspace={ws_esc}'>Open 3D &amp; VR</a>"
            f"<a class='btn btn-outline' href='/?workspace={ws_esc}&mode=client'>Client Tour</a>"
            f"<a class='btn btn-outline' href='/?workspace={ws_esc}&room={ws_esc.upper()}&role=builder'>Multi-VR</a>"
            f"<button class='btn btn-outline' type='button' onclick=\"sendToJobHub('{ws_esc}', this)\">Send to JobHub</button>"
            f"</div></div>"
        )
    ws_cards = "".join(card_html_parts) or "<p>No published VR workspaces yet. Start from a Blank Block in VR Studio!</p>"

    db = status_payload.get("database") or {}
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>PlanReader 3D — Builder Dashboard</title>
    <style>{_SHARED_CSS}</style></head><body>
    {_topbar('dashboard')}
    <div class="wrap">
      <div class="hero">
        <h1>Builder Pipeline Dashboard</h1>
        <p>Launch verified residential 3D &amp; VR models, walk homeowners through multi-headset Quest 3 tours, capture client sign-offs, and publish directly to JobHub.</p>
        <div class="actions">
          <a class="btn" href="/">+ Build a House From Scratch</a>
          <a class="btn btn-outline" href="/onboarding">Onboard New Company</a>
          <a class="btn btn-outline" href="/pricing">Plans &amp; ROI</a>
        </div>
      </div>
      <div class="kpi-grid">
        <div class="kpi"><small>Active Pipeline (inc GST)</small><strong style="color:#0f766e">${total_pipeline:,.0f}</strong></div>
        <div class="kpi"><small>Published VR Plans</small><strong>{len(workspaces)}</strong></div>
        <div class="kpi"><small>Client Sign-Offs</small><strong style="color:#059669">{approved_count}</strong></div>
        <div class="kpi"><small>JobHub Published</small><strong style="color:#2563eb">{jobhub_count}</strong></div>
        <div class="kpi"><small>Platform Health</small><strong style="color:#0f766e">{html.escape(str(status_payload.get('status', 'ok')).upper())} · {html.escape(str(db.get('backend', 'sqlite')).upper())}</strong></div>
      </div>
      <p id="jhStatus" style="font-weight:700;color:#0f766e"></p>
      <h2>Active Residential 3D &amp; VR Projects</h2>
      <div class="grid">{ws_cards}</div>
    </div>
    <script>
    async function sendToJobHub(ws, btn){{
      btn.disabled = true; btn.textContent = 'Publishing…';
      try {{
        const res = await fetch('/api/editor/workspaces/' + encodeURIComponent(ws) + '/publish-jobhub', {{
          method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: JSON.stringify({{source: 'dashboard'}})
        }});
        const d = await res.json();
        if (!res.ok) throw new Error(d.error || ('HTTP ' + res.status));
        btn.textContent = '✓ ' + d.job_id;
        document.getElementById('jhStatus').textContent = 'Published ' + ws.toUpperCase() + ' to JobHub (' + d.job_id + ' · $' + Number(d.grand_total_inc_gst || 0).toLocaleString('en-AU', {{minimumFractionDigits:2}}) + ' inc GST)';
      }} catch (err) {{
        btn.disabled = false; btn.textContent = 'Send to JobHub';
        document.getElementById('jhStatus').textContent = 'JobHub publish error: ' + err.message;
      }}
    }}
    </script></body></html>"""
