"""Conversion-ready SaaS Pricing/ROI Page & Live Builder Pipeline Dashboard (Items 1 & 4)."""
from __future__ import annotations

import html
from typing import Any

from .billing import PLAN_TIERS


def render_pricing_html() -> str:
    """Render the PlanReader 3D Australian Residential Builder Pricing & ROI page (/pricing)."""
    cards = []
    for code in ("starter", "builder_pro", "enterprise"):
        t = PLAN_TIERS[code]
        highlight = "border:2px solid #0f766e;box-shadow:0 8px 24px rgba(15,118,110,.15)" if code == "builder_pro" else "border:1px solid #cbd5e1"
        badge = "<span style='background:#0f766e;color:#fff;padding:2px 8px;border-radius:999px;font-size:11px'>MOST POPULAR</span>" if code == "builder_pro" else ""
        cards.append(
            f"<div class='card' style='{highlight}'>"
            f"<div style='display:flex;justify-content:space-between;align-items:center'><h3>{html.escape(t['name'])}</h3>{badge}</div>"
            f"<p class='price'>${t['monthly_aud']:.0f}<span>/mo AUD ex GST</span></p>"
            f"<ul>"
            f"<li>Up to <strong>{t['max_seats']}</strong> team seats</li>"
            f"<li><strong>{t['monthly_plan_analyses']}</strong> residential plans / month</li>"
            f"<li>3D &amp; Meta Quest 3 VR Studio: <strong>{'Included' if t['vr_editor_enabled'] else '—'}</strong></li>"
            f"<li>Client E-Sign Quote Portal: <strong>{'Included' if t['client_portal_enabled'] else '—'}</strong></li>"
            f"<li>Xero / MYOB / Buildxact / Simpro: <strong>{'Included' if t['accounting_exports_enabled'] else 'Upgrade'}</strong></li>"
            f"<li>Enterprise API Keys: <strong>{'Included' if t['api_access_enabled'] else '—'}</strong></li>"
            f"</ul>"
            f"<button onclick=\"startCheckout('{code}')\">Start {html.escape(t['name'])}</button>"
            f"</div>"
        )

    return f"""<!doctype html><html><head><meta charset="utf-8"><title>PlanReader 3D — Pricing &amp; ROI</title>
    <style>body{{font-family:Segoe UI,Arial,sans-serif;max-width:1040px;margin:28px auto;padding:0 16px;color:#0f172a;background:#f8fafc}}
    .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:18px;margin-top:20px}}
    .card{{background:#fff;border-radius:12px;padding:22px}}.price{{font-size:32px;font-weight:700;margin:8px 0}}
    .price span{{font-size:13px;font-weight:400;color:#64748b}}ul{{padding-left:18px;line-height:1.8}}
    button{{width:100%;padding:11px;border:none;border-radius:8px;background:#0f766e;color:#fff;font-weight:600;font-size:15px;cursor:pointer}}
    .roi{{background:#0f172a;color:#f8fafc;border-radius:12px;padding:22px;margin-top:24px}}
    nav a{{margin-right:16px;color:#0f766e;font-weight:600;text-decoration:none}}</style></head><body>
    <nav><a href="/onboarding">Onboarding</a><a href="/dashboard">Builder Dashboard</a><a href="/">3D &amp; VR Studio</a></nav>
    <h1>PlanReader 3D — Built for Australian Residential Builders</h1>
    <p>Upload architectural PDFs, get authenticated 17-trade take-offs in minutes, walk clients through 3D/VR on Meta Quest 3, and issue branded e-sign quotes.</p>
    <div class="grid">{''.join(cards)}</div>
    <p id="checkoutStatus" style="font-weight:600;margin-top:14px;color:#0f766e"></p>
    <div class="roi">
      <h2 style="margin-top:0">Builder ROI &amp; Estimating Time-Saved Calculator</h2>
      <label>Residential plans quoted per month: <strong id="plansLbl">12</strong>
        <input id="plansRange" type="range" min="2" max="60" value="12" style="width:100%" oninput="calcRoi()"/>
      </label>
      <p id="roiOut" style="font-size:18px;font-weight:600;color:#7dd3fc"></p>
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


def render_dashboard_html(*, workspaces: list[str], status_payload: dict[str, Any]) -> str:
    """Render the live Builder Dashboard & Project Pipeline UI (/dashboard)."""
    ws_cards = "".join(
        f"<div class='ws-card'><strong>{html.escape(ws.upper())}</strong>"
        f"<div class='actions'><a href='/?workspace={html.escape(ws)}'>Open 3D &amp; VR</a>"
        f"<a href='/api/editor/workspaces/{html.escape(ws)}/manifest'>Manifest JSON</a></div></div>"
        for ws in workspaces
    ) or "<p>No published VR workspaces yet. Start from a Blank Block in VR Studio!</p>"

    db = status_payload.get("database") or {}
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>PlanReader 3D — Builder Dashboard</title>
    <style>body{{font-family:Segoe UI,Arial,sans-serif;max-width:1040px;margin:28px auto;padding:0 16px;color:#0f172a;background:#f8fafc}}
    nav a{{margin-right:16px;color:#0f766e;font-weight:600;text-decoration:none}}
    .kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px;margin:18px 0}}
    .kpi{{background:#fff;border:1px solid #cbd5e1;border-radius:10px;padding:16px}}.kpi small{{color:#64748b;display:block}}.kpi strong{{font-size:22px}}
    .ws-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px}}
    .ws-card{{background:#fff;border:1px solid #cbd5e1;border-radius:10px;padding:16px}}
    .actions{{margin-top:10px;display:flex;gap:10px}}.actions a{{color:#0f766e;font-weight:600;text-decoration:none;font-size:13px}}</style></head><body>
    <nav><a href="/dashboard">Dashboard</a><a href="/onboarding">Onboarding</a><a href="/pricing">Pricing &amp; ROI</a><a href="/">3D &amp; VR Studio</a></nav>
    <h1>PlanReader 3D — Builder Pipeline Dashboard</h1>
    <div class="kpi-grid">
      <div class="kpi"><small>Platform Status</small><strong>{html.escape(str(status_payload.get('status', 'ok')).upper())}</strong></div>
      <div class="kpi"><small>Published VR Plans</small><strong>{len(workspaces)}</strong></div>
      <div class="kpi"><small>Database Backend</small><strong>{html.escape(str(db.get('backend', 'sqlite')).upper())}</strong></div>
      <div class="kpi"><small>Email Provider</small><strong>{html.escape(str(status_payload.get('email_provider', 'sandbox')).upper())}</strong></div>
    </div>
    <h2>Active Residential 3D &amp; VR Projects</h2>
    <div class="ws-grid">{ws_cards}</div>
    <h2 style="margin-top:26px">Quick Builder Actions</h2>
    <p><a href="/" style="color:#0f766e;font-weight:600">+ Build a House From Scratch (Blank Block)</a> &nbsp;|&nbsp;
       <a href="/onboarding" style="color:#0f766e;font-weight:600">Register / Onboard New Company</a> &nbsp;|&nbsp;
       <a href="/pricing" style="color:#0f766e;font-weight:600">Manage Subscription &amp; Seats</a></p>
    </body></html>"""
