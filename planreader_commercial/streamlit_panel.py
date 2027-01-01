"""Streamlit Commercial Workspace Panel — Auth, Quotes, Portal, Exports & Backups (C31–C32)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .audit import CommercialAuditLog
from .backup_and_privacy import create_verified_backup_archive
from .billing import CURRENT_LEGAL_TERMS_VERSION, CommercialBillingStore
from .preflight import run_preflight_checks
from .quotes_and_exports import build_branded_client_quote, export_accounting_formats, generate_subcontractor_rfq_packs
from .takeoff_quote_bridge import load_onboarding_sample_project, render_quote_pdf_bytes


def render_commercial_workspace_panel(st: Any, *, data_dir: Path | str | None = None) -> None:
    """Render the PlanReader Commercial Suite panel inside Streamlit without altering core take-off state."""
    root = Path(data_dir) if data_dir else Path(os.environ.get("PLANREADER_DATA_DIR", "planreader_data"))
    root.mkdir(parents=True, exist_ok=True)
    db_path = root / "commercial_platform.db"
    billing = CommercialBillingStore(db_path)
    audit = CommercialAuditLog(db_path)

    st.subheader("PlanReader Commercial Suite")
    st.caption("Branded Client Quotations · Subcontractor RFQs · Accounting Exports (Xero / MYOB / Buildxact / Simpro) · Backups")

    tabs = st.tabs(["Company & Quote Builder", "Accounting & RFQ Exports", "System Health & Backups"])

    with tabs[0]:
        col1, col2 = st.columns(2)
        with col1:
            company_name = st.text_input("Builder / Company Name", value="PlanReader Homes Pty Ltd", key="comm_co_name")
            abn = st.text_input("ABN", value="12 345 678 901", key="comm_abn")
            licence = st.text_input("Builder Licence (QBCC / NSW / VBA)", value="QBCC 1500001", key="comm_lic")
        with col2:
            client_name = st.text_input("Client Name", value="Jordan Client", key="comm_cli_name")
            client_email = st.text_input("Client Email", value="client@example.com", key="comm_cli_email")
            estimator_name = st.text_input("Estimator Sign-Off Name", value="Senior Estimator", key="comm_est_name")

        sample_choice = st.selectbox("Load Verified Sample Project (Onboarding)", ["lot16-residential", "3laurel-dual-occ"], key="comm_sample")
        sample = load_onboarding_sample_project(sample_choice)
        terms_ok = st.checkbox(f"Accept PlanReader Commercial Terms ({CURRENT_LEGAL_TERMS_VERSION})", value=True, key="comm_terms")

        if st.button("Generate Branded Client Quote & PDF", disabled=not terms_ok, key="comm_gen_quote"):
            quote = build_branded_client_quote(
                company={"company_id": "local-studio", "name": company_name, "abn": abn, "builder_licence": licence},
                project_name=sample["project_name"],
                client_name=client_name,
                client_email=client_email,
                trade_lines=sample["trade_lines"],
                estimator_name=estimator_name,
                signoff_hash=sample["signoff_hash"],
            )
            st.session_state["comm_last_quote"] = quote
            audit.record(
                company_id="local-studio",
                actor_user_id=estimator_name,
                action="quote.generated",
                resource_type="quote",
                resource_id=quote["quote_number"],
                payload={"total_inc_gst_aud": quote["total_inc_gst_aud"]},
            )
            st.success(f"Generated {quote['quote_number']} — Total inc GST: ${quote['total_inc_gst_aud']:,.2f} AUD")

        last_quote = st.session_state.get("comm_last_quote")
        if last_quote:
            pdf_bytes = render_quote_pdf_bytes(last_quote)
            st.download_button(
                label=f"Download Client Quote PDF ({last_quote['quote_number']})",
                data=pdf_bytes,
                file_name=f"{last_quote['quote_number']}.pdf",
                mime="application/pdf",
                key="comm_dl_pdf",
            )

    with tabs[1]:
        last_quote = st.session_state.get("comm_last_quote")
        if not last_quote:
            st.info("Generate a quote in the first tab to unlock Xero, MYOB, Buildxact, Simpro & Subcontractor RFQ exports.")
        else:
            exports = export_accounting_formats(quote=last_quote)
            c1, c2, c3, c4 = st.columns(4)
            c1.download_button("Xero CSV", exports["xero_csv"], f"{last_quote['quote_number']}_xero.csv", "text/csv", key="dl_xero")
            c2.download_button("MYOB CSV", exports["myob_csv"], f"{last_quote['quote_number']}_myob.csv", "text/csv", key="dl_myob")
            c3.download_button("Buildxact CSV", exports["buildxact_csv"], f"{last_quote['quote_number']}_buildxact.csv", "text/csv", key="dl_bx")
            c4.download_button("Simpro JSON", exports["simpro_json"], f"{last_quote['quote_number']}_simpro.json", "application/json", key="dl_simpro")
            rfqs = generate_subcontractor_rfq_packs(project_name=last_quote["project_name"], trade_lines=last_quote["lines"])
            st.download_button(
                "Download Subcontractor RFQ Packs (Zero Margin Leakage JSON)",
                json.dumps(rfqs, indent=2),
                f"{last_quote['quote_number']}_rfqs.json",
                "application/json",
                key="dl_rfqs",
            )

    with tabs[2]:
        pf = run_preflight_checks(data_dir=root)
        st.metric("Commercial Preflight Status", "READY" if pf["ready"] else "NEEDS ATTENTION", f"{pf['ok_count']} OK / {pf['warn_count']} Warn")
        if st.button("Create Verified SHA-256 Backup Archive", key="comm_backup_btn"):
            out_zip = root / "backups" / "planreader_verified_backup.zip"
            meta = create_verified_backup_archive(root, out_zip)
            st.success(f"Backup created ({meta['file_count']} files verified) at {out_zip}")
        st.caption(f"Audit chain valid: {audit.verify_chain('local-studio')['valid']} · Plan tier: {billing.get_entitlements('local-studio')['name']}")


def apply_commercial_suite(app_module: Any) -> None:
    """Attach the PlanReader Commercial Suite launcher cleanly to the Streamlit app sidebar (C32)."""
    if getattr(app_module, "_planreader_commercial_suite_applied", False):
        return
    if os.environ.get("PLANREADER_ENV", "").strip().lower() == "production":
        return      # one shared set of quotes and backups for the whole service, open to people who have not signed in: not for the internet
    orig_main = getattr(app_module, "main", None)
    if not callable(orig_main):
        return

    def _wrapped_main(*args: Any, **kwargs: Any) -> Any:
        import streamlit as st

        if st.sidebar.toggle("Commercial & Quotes Suite", value=False, key="planreader_commercial_suite_toggle"):
            render_commercial_workspace_panel(st)
            st.divider()
        return orig_main(*args, **kwargs)

    app_module.main = _wrapped_main
    app_module._planreader_commercial_suite_applied = True

