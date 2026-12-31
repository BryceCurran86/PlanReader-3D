"""PlanReader holds a JobHub company to its plan: its own jobs only, plans a month, and VR."""

from types import SimpleNamespace

import pytest

import pb_company_plan as cp
from pb_planreader_3d_app import JobHubBridge
from planreader_commercial.billing import PLAN_TIERS, CommercialBillingStore, plan_tier
from planreader_commercial.saas_pages import render_pricing_html

USER = {"id": 5, "username": "Owner"}


@pytest.fixture
def jobhub(tmp_path):
    bridge = JobHubBridge("sqlite", str(tmp_path / "jobhub.db"))
    for sql in ("CREATE TABLE app_users(id INTEGER, username TEXT, organization_id INTEGER)", "INSERT INTO app_users VALUES(5,'owner',2)",
                "CREATE TABLE jobs(id INTEGER, organization_id INTEGER)", "INSERT INTO jobs VALUES(1,1),(2,2),(3,2)",
                "CREATE TABLE organizations(id INTEGER, subscription_status TEXT)", "INSERT INTO organizations VALUES(1,'Active'),(2,'Active')",
                "CREATE TABLE organization_settings(organization_id INTEGER, setting_key TEXT, setting_value TEXT)"):
        bridge.execute(sql)
    return bridge


def on(jobhub, status="Active", **settings):
    jobhub.execute("UPDATE organizations SET subscription_status=? WHERE id=2", (status,))
    jobhub.execute("DELETE FROM organization_settings")
    for key, value in settings.items():
        jobhub.execute("INSERT INTO organization_settings VALUES(2,?,?)", (key, value))
    return cp.company_plan(jobhub, cp.company_of(jobhub, USER))


def test_the_four_plans_and_the_pricing_page():
    assert [(t["monthly_aud"], t["vr_editor_enabled"], t["one_trade_only"], t["max_seats"], t["max_employees"], t["monthly_plan_analyses"])
            for t in PLAN_TIERS.values()] == [(299, False, True, 1, 8, 5), (599, True, False, 4, 20, 15), (999, True, False, 20, 100, 50), (1499, True, False, 0, 0, 0)]
    page = render_pricing_html()
    assert all(f"${price}<" in page for price in ("299", "599", "999", "1,499")) and "149" not in page.replace("1,499", "") and "MOST POPULAR" not in page
    assert [plan_tier(c)["code"] for c in ("starter", "builder_pro", "enterprise")] == ["trade", "pro", "business"]


def test_a_company_sees_only_its_own_jobs(jobhub):
    jobs = [{"id": 1}, {"id": 2}, {"id": 3}]
    assert cp.company_jobs(jobhub, 2, jobs) == [{"id": 2}, {"id": 3}]
    assert cp.company_jobs(jobhub, None, jobs) == jobs          # a local sign-in


def test_a_company_with_no_plan_and_a_local_sign_in_have_no_limits(jobhub):
    assert on(jobhub) is None and cp.company_of(jobhub, {"username": "local"}) is None and cp.company_of(None, USER) is None
    assert cp.count_plan(jobhub, None, 1, ["plans.pdf"]) == ""
    assert "plan_reads" not in jobhub.table_names()


def test_one_jobs_plans_count_once_and_the_sixth_job_is_refused(jobhub):
    plan = on(jobhub, plan_code="trade")
    for job in range(5):
        assert cp.count_plan(jobhub, plan, job, ["plans.pdf"]) == ""
    refused = cp.count_plan(jobhub, plan, 9, ["plans.pdf"])
    assert "all 5 plans" in refused and "Pro ($599/month + GST)" in refused
    assert cp.count_plan(jobhub, plan, 3, ["revision B.pdf"]) == ""             # a job already started
    assert cp.count_plan(jobhub, plan, 9, ["spec.docx"]) == ""                  # not drawings
    jobhub.execute("UPDATE plan_reads SET read_month='2020-01'")
    assert cp.count_plan(jobhub, plan, 9, ["plans.pdf"]) == ""                  # a new month


def test_unlimited_is_never_refused(jobhub):
    plan = on(jobhub, plan_code="unlimited")
    assert all(cp.count_plan(jobhub, plan, job, ["a.pdf"]) == "" for job in range(60))


def test_a_trial_has_vr_and_three_plans_then_the_plan_signed_up_for(jobhub):
    settings = dict(plan_code="pro", plan_after_trial="trade", trial_ends_at="2999-01-01")
    trial = on(jobhub, "Trial", **settings)
    assert (trial["vr"], trial["plans_a_month"], trial["closed"]) == (True, 3, "")
    after = on(jobhub, "Active", **settings)
    assert (after["vr"], after["plans_a_month"]) == (False, 5)
    assert "ended on 2020-01-01" in on(jobhub, "Trial", **{**settings, "trial_ends_at": "2020-01-01"})["closed"]
    assert "suspended" in on(jobhub, "Suspended")["closed"]


def test_the_vr_editor_is_refused_only_on_the_trade_plan(jobhub):
    assert "not part of the Trade plan" in cp.vr_not_included(SimpleNamespace(session_state={"company_plan": on(jobhub, plan_code="trade")}))
    assert cp.vr_not_included(SimpleNamespace(session_state={"company_plan": on(jobhub, plan_code="pro")})) == ""
    assert cp.vr_not_included(SimpleNamespace(session_state={})) == "" and cp.vr_not_included(SimpleNamespace()) == ""


def test_the_last_answer_stands_while_jobhub_cannot_be_reached(jobhub, monkeypatch):
    on(jobhub, plan_code="trade")
    st = SimpleNamespace(session_state={})
    assert cp.signed_in_plan(st, jobhub, USER)["tier"]["code"] == "trade" and st.session_state["company_id"] == 2
    st.session_state["company_plan_seen"] = ("Owner", -1000.0)
    monkeypatch.setattr(cp, "company_of", lambda *_: 1 / 0)
    assert cp.signed_in_plan(st, jobhub, USER)["tier"]["code"] == "trade"
    assert cp.signed_in_plan(st, jobhub, {"id": 6, "username": "someone else"})["closed"].startswith("JobHub cannot be reached")


def test_a_renewal_that_does_not_name_the_plan_keeps_it(tmp_path):
    import json

    from planreader_commercial.billing import build_stripe_signature_header

    store = CommercialBillingStore(tmp_path / "c.db")
    store.set_subscription(company_id="co", plan_code="trade")
    body = json.dumps({"id": "evt_1", "type": "invoice.paid", "data": {"object": {"metadata": {"company_id": "co"}}}}).encode()
    store.process_stripe_webhook(payload_bytes=body, signature_header=build_stripe_signature_header(body, "s"), webhook_secret="s")
    assert store.get_entitlements("co")["code"] == "trade"
    store.set_subscription(company_id="co", plan_code="unlimited")
    assert store.check_plan_analysis_quota("co")["allowed"]
    store.set_subscription(company_id="co", plan_code="unlimited", status="canceled")
    assert not store.check_plan_analysis_quota("co")["allowed"]
