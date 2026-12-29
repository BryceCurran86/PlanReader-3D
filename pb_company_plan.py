"""Holds a JobHub company to its monthly plan inside PlanReader: whose jobs it sees, how many plans a month, and VR.

JobHub keeps each company's plan. People sign in here with their JobHub login, so the plan is read from JobHub's database, and the plans
read are written back there for JobHub to show. One plan is one job's whole drawing set: more drawings, revisions and reading it again are
not counted again, and a job already started is never stopped. A sign-in with no company, or a company with no plan, has no limits.
"""

from __future__ import annotations

import os
import re
import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from planreader_commercial.billing import PLAN_TIERS, TRIAL_PLANS_PER_MONTH, next_plan

_PLAN_FILES = (".pdf", ".png", ".jpg", ".jpeg", ".webp")


def _now() -> datetime:
    return datetime.now(ZoneInfo(os.getenv("JOBHUB_TIMEZONE") or "Australia/Brisbane"))


def company_of(bridge: Any, user: dict[str, Any] | None) -> int | None:
    """The JobHub company this person signs in to, or None for a local sign-in or a JobHub from before companies."""
    if not bridge or not (user or {}).get("id") or "organization_id" not in bridge.columns("app_users"):
        return None
    rows = bridge.query("SELECT organization_id FROM app_users WHERE id=? AND lower(username)=lower(?)", (int(user["id"]), str(user.get("username") or "")))
    return int(rows[0]["organization_id"]) if rows and rows[0]["organization_id"] is not None else None


def company_plan(bridge: Any, company: int | None) -> dict[str, Any] | None:
    """What the company is on: its plan, plans a month (0 is no limit), VR, and why it is locked out if it is."""
    if company is None or not {"organizations", "organization_settings"} <= set(bridge.table_names()):
        return None
    rows = bridge.query("SELECT subscription_status FROM organizations WHERE id=?", (company,))
    status = str((rows[0]["subscription_status"] if rows else "") or "Active").strip().lower()
    saved = {str(r["setting_key"]): str(r["setting_value"] or "").strip() for r in bridge.query(
        "SELECT setting_key,setting_value FROM organization_settings WHERE organization_id=? AND setting_key IN ('plan_code','plan_after_trial','trial_ends_at')", (company,))}
    trial, ends = status == "trial", saved.get("trial_ends_at", "")
    closed = ""
    if status in ("suspended", "cancelled"):
        closed = f"This company's JobHub account is {status}. Contact JobHub support."
    elif trial and re.fullmatch(r"\d{4}-\d{2}-\d{2}", ends) and _now().strftime("%Y-%m-%d") > ends:
        closed = f"This company's trial ended on {ends}. Contact JobHub support to start your plan."
    code = saved.get("plan_code", "") if trial else saved.get("plan_after_trial") or saved.get("plan_code", "")
    tier = PLAN_TIERS.get(code)
    if tier is None:
        return {"company": company, "tier": None, "plans_a_month": 0, "vr": True, "closed": closed} if closed else None
    return {"company": company, "tier": tier, "plans_a_month": TRIAL_PLANS_PER_MONTH if trial else tier["monthly_plan_analyses"],
            "vr": tier["vr_editor_enabled"], "closed": closed}


def company_jobs(bridge: Any, company: int | None, jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Only this company's jobs."""
    if company is None or "organization_id" not in bridge.columns("jobs"):
        return jobs
    own = {int(r["id"]) for r in bridge.query("SELECT id FROM jobs WHERE organization_id=?", (company,))}
    return [j for j in jobs if int(j["id"]) in own]


def _move_up(plan: dict[str, Any]) -> str:
    after = next_plan(plan["tier"]["code"])
    return f" Move up to {after['name']} (${after['monthly_aud']:,.0f}/month + GST) in JobHub." if after else ""


def count_plan(bridge: Any, plan: dict[str, Any] | None, workspace_id: int, file_names: list[str]) -> str:
    """Count this job's drawings against the month. Returns why they cannot be added, or "" when they can."""
    if plan is None or plan["tier"] is None or not any(str(n).lower().endswith(_PLAN_FILES) for n in file_names):
        return ""
    bridge.execute("CREATE TABLE IF NOT EXISTS plan_reads (organization_id INTEGER NOT NULL, job_key TEXT NOT NULL, read_month TEXT NOT NULL, "
                   "first_read_at TEXT NOT NULL, PRIMARY KEY (organization_id, job_key))")
    key, now = f"planreader-{int(workspace_id)}", _now()
    if bridge.query("SELECT 1 AS found FROM plan_reads WHERE organization_id=? AND job_key=?", (plan["company"], key)):
        return ""
    limit = plan["plans_a_month"]
    used = int(bridge.query("SELECT COUNT(*) AS c FROM plan_reads WHERE organization_id=? AND read_month=?", (plan["company"], now.strftime("%Y-%m")))[0]["c"])
    if limit and used >= limit:
        return f"You have used all {limit} plans for this month. Jobs you have already started still work." + _move_up(plan)
    bridge.execute("INSERT INTO plan_reads(organization_id,job_key,read_month,first_read_at) VALUES(?,?,?,?) ON CONFLICT DO NOTHING",
                   (plan["company"], key, now.strftime("%Y-%m"), now.strftime("%Y-%m-%d %H:%M:%S")))
    return ""


def vr_not_included(st: Any) -> str:
    """Why this person cannot open the 3D and VR editor, or "" when they can. The app keeps the signed-in company's plan in the session."""
    plan = st.session_state.get("company_plan") if hasattr(st, "session_state") else None
    return "" if not plan or plan["vr"] else f"The 3D and VR editor is not part of the {plan['tier']['name']} plan." + _move_up(plan)


def signed_in_plan(st: Any, bridge: Any, user: dict[str, Any] | None) -> dict[str, Any] | None:
    """The signed-in company's plan, looked up once a minute. While JobHub cannot be reached the last answer stands."""
    kept, who = st.session_state.get("company_plan_seen"), (user or {}).get("username")
    if kept and kept[0] == who and time.monotonic() - kept[1] < 60:
        return st.session_state.get("company_plan")
    if not kept or kept[0] != who:
        st.session_state["company_id"] = st.session_state["company_plan"] = None
    try:
        company = company_of(bridge, user)
        plan = company_plan(bridge, company)
    except Exception:
        return st.session_state.get("company_plan")
    st.session_state["company_id"], st.session_state["company_plan"] = company, plan
    st.session_state["company_plan_seen"] = (who, time.monotonic())
    return plan
