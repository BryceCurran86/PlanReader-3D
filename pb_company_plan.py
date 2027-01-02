"""Holds a JobHub company to its monthly plan inside PlanReader: whose jobs it sees, how many plans a month, and VR.

JobHub keeps each company's plan. People sign in here with their JobHub login, so the plan is read from JobHub's database, and the plans
read are written back there for JobHub to show. One plan is one job's whole drawing set: more drawings, revisions and reading it again are
not counted again, and a job already started is never stopped. A sign-in with no company, or a company with no plan, has no limits.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from pb_data_dir import planreader_data_dir
from pb_region import company_region, current
from planreader_commercial.billing import PLAN_TIERS, TRIAL_PLANS_PER_MONTH, next_plan

_PLAN_FILES = (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
VR_OWNER_FILE = "owner.json"


def _now() -> datetime:
    return datetime.now(ZoneInfo(os.getenv("JOBHUB_TIMEZONE") or "Australia/Brisbane"))


def company_of(bridge: Any, user: dict[str, Any] | None) -> int | None:
    """The JobHub company this person signs in to, or None for a local sign-in, a JobHub from before companies, or a login since switched off."""
    columns = bridge.columns("app_users") if bridge and (user or {}).get("id") else []
    if "organization_id" not in columns:
        return None
    rows = bridge.query("SELECT organization_id FROM app_users WHERE id=? AND lower(username)=lower(?)" + (" AND COALESCE(active,1)=1" if "active" in columns else ""), (int(user["id"]), str(user.get("username") or "")))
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
    return f" Move up to {after['name']} ({'' if current().code == 'AU' else 'A'}${after['monthly_aud']:,.0f}/month{' + GST' if current().code == 'AU' else ''}) in JobHub." if after else ""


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


def _no_company(why: str) -> dict[str, Any]:
    """Shut out, not let in as a local sign-in: that would list the jobs that belong to no company."""
    return {"company": None, "tier": None, "plans_a_month": 0, "vr": True, "closed": why}


def signed_in_plan(st: Any, bridge: Any, user: dict[str, Any] | None) -> dict[str, Any] | None:
    """The signed-in company's plan, looked up once a minute. While JobHub cannot be reached the last answer stands;
    somebody JobHub knows is never treated as a local sign-in just because their company could not be read."""
    kept, who = st.session_state.get("company_plan_seen"), (user or {}).get("username")
    if kept and kept[0] == who and time.monotonic() - kept[1] < 60:
        return st.session_state.get("company_plan")
    if not kept or kept[0] != who:
        st.session_state["company_id"] = st.session_state["company_plan"] = None
        st.session_state.pop("workspace_id", None)
    try:
        company = company_of(bridge, user)
        plan = company_plan(bridge, company)
        if company is None and (user or {}).get("id") and bridge and "organization_id" in bridge.columns("app_users"):
            plan = _no_company("Your JobHub sign-in is switched off or not linked to a company. Ask your JobHub admin to fix it.")
    except Exception:
        if (user or {}).get("id") and st.session_state.get("company_id") is None:
            return _no_company("JobHub cannot be reached, so your company's jobs cannot be opened yet. Try again in a minute.")
        return st.session_state.get("company_plan")
    if st.session_state.get("company_id") != company:
        st.session_state.pop("workspace_id", None)
    st.session_state["company_id"], st.session_state["company_plan"] = company, plan
    st.session_state["company_region"] = company_region(bridge, company)
    st.session_state["company_plan_seen"] = (who, time.monotonic())
    return plan


def normalize_company_id(company: Any) -> str | None:
    """Canonical non-empty company ID string, or None for local/unscoped access."""
    if company is None:
        return None
    text = str(company).strip()
    return text or None


def workspace_allowed(company: Any, workspace: dict[str, Any] | None) -> bool:
    """Whether a caller belonging to ``company`` (None = local open mode) may access ``workspace``."""
    if workspace is None:
        return False
    return normalize_company_id(workspace.get("organization_id")) == normalize_company_id(company)


def company_workspaces(company: Any, workspaces: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Only this company's saved workspaces (or only unowned local workspaces when ``company`` is None)."""
    return [w for w in workspaces if workspace_allowed(company, w)]


def clean_vr_slug(slug: str) -> str:
    return "".join(ch for ch in str(slug).lower().strip() if ch.isalnum() or ch in ("-", "_"))


def vr_workspace_slug(slug: str, company: Any = None) -> str:
    """Company-namespaced VR folder slug so two companies can never collide on a published house."""
    base = clean_vr_slug(slug) or "workspace"
    co = normalize_company_id(company)
    if co is None:
        return base
    prefix = f"co-{clean_vr_slug(co)}-"
    return base if base.startswith(prefix) else f"{prefix}{base}"


def read_vr_owner(wdir: Path | None) -> str | None:
    """The owning company ID recorded inside a published VR house folder, or None for an unowned local house."""
    if wdir is None:
        return None
    path = Path(wdir) / VR_OWNER_FILE
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return normalize_company_id(raw.get("organization_id"))
    except (OSError, ValueError, AttributeError):
        # Corrupt owner stamp fails closed to a sentinel that matches no real caller.
        return "__unreadable_owner__"


def vr_owner_allowed(wdir: Path | None, company: Any) -> bool:
    """Strict isolation: a company sees only its own houses; local open mode sees only unowned houses."""
    if wdir is None:
        return False
    owner = read_vr_owner(wdir)
    if owner == "__unreadable_owner__":
        return False
    return owner == normalize_company_id(company)


def write_vr_owner(wdir: Path, company: Any) -> None:
    """Stamp ``owner.json`` on a published VR house, refusing to overwrite a house owned by another company."""
    co = normalize_company_id(company)
    path = Path(wdir) / VR_OWNER_FILE
    if path.is_file():
        existing = read_vr_owner(wdir)
        if existing != co:
            raise PermissionError("This 3D house belongs to another company.")
    if co is None:
        return
    Path(wdir).mkdir(parents=True, exist_ok=True)
    record = {"organization_id": int(co) if co.isdigit() else co, "updated_at": _now().strftime("%Y-%m-%dT%H:%M:%S%z")}
    path.write_text(json.dumps(record, indent=2), encoding="utf-8")


def vr_access_secret(data_dir: Path | str | None = None) -> bytes:
    """Shared secret for signed Quest 3 / Desktop VR house links."""
    env = os.environ.get("PLANREADER_SESSION_SECRET", "").strip()
    if env:
        return env.encode("utf-8")
    root = Path(data_dir) if data_dir is not None else planreader_data_dir()
    root.mkdir(parents=True, exist_ok=True)
    key_file = root / ".vr_access_secret"
    if key_file.is_file():
        existing = key_file.read_text(encoding="utf-8").strip()
        if existing:
            return existing.encode("utf-8")
    generated = secrets.token_hex(32)
    key_file.write_text(generated, encoding="utf-8")
    return generated.encode("utf-8")


def make_vr_access_token(slug: str, company: Any, *, data_dir: Path | str | None = None, secret: bytes | None = None, view_only: bool = False) -> str:
    """Deterministic HMAC-SHA256 link token bound to one published house slug and its owning company. ``view_only`` is the one for clients: it opens the house but cannot save over it."""
    co = normalize_company_id(company)
    if co is None:
        return ""
    clean = clean_vr_slug(slug)
    key = secret if secret is not None else vr_access_secret(data_dir)
    payload = json.dumps(["vr_house_view" if view_only else "vr_house", clean, co], separators=(",", ":")).encode("utf-8")
    return hmac.new(key, payload, hashlib.sha256).hexdigest()


def verify_vr_access_token(slug: str, company: Any, token: str, *, data_dir: Path | str | None = None, secret: bytes | None = None, view_only: bool = False) -> bool:
    """Constant-time verification that ``token`` grants access to ``slug`` for ``company``."""
    co = normalize_company_id(company)
    given = str(token or "").strip()
    if co is None or not given:
        return False
    expected = make_vr_access_token(slug, co, data_dir=data_dir, secret=secret, view_only=view_only)
    return bool(expected) and hmac.compare_digest(given, expected)
