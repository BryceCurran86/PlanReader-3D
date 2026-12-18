"""Transactional Email Service (SMTP / Postmark / SendGrid / Sandbox Outbox) for PlanReader Commercial SaaS."""
from __future__ import annotations

import html
import json
import os
import smtplib
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any


class TransactionalEmailService:
    """Sends branded team invites, client quote portal links, variation orders & reminders.

    Supports:
      - ``postmark`` (POSTMARK_SERVER_TOKEN)
      - ``sendgrid`` (SENDGRID_API_KEY)
      - ``smtp`` (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS)
      - ``sandbox`` (default when no live provider env var is set; writes JSONL outbox for UAT/dev)
    """

    def __init__(
        self,
        *,
        from_email: str | None = None,
        from_name: str = "PlanReader 3D",
        outbox_dir: Path | str | None = None,
    ) -> None:
        self.from_email = from_email or os.environ.get("PLANREADER_FROM_EMAIL", "quotes@planreader3d.com.au")
        self.from_name = from_name
        self.outbox_dir = Path(outbox_dir) if outbox_dir else None

    def active_provider(self) -> str:
        if os.environ.get("POSTMARK_SERVER_TOKEN"):
            return "postmark"
        if os.environ.get("SENDGRID_API_KEY"):
            return "sendgrid"
        if os.environ.get("SMTP_HOST"):
            return "smtp"
        return "sandbox"

    def send(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str = "",
        tag: str = "transactional",
    ) -> dict[str, Any]:
        provider = self.active_provider()
        ts = datetime.now(timezone.utc).isoformat()
        record = {
            "ts": ts,
            "provider": provider,
            "from": f"{self.from_name} <{self.from_email}>",
            "to": to_email.strip(),
            "subject": subject,
            "tag": tag,
            "status": "sent",
        }

        if provider == "postmark":
            payload = json.dumps({
                "From": f"{self.from_name} <{self.from_email}>",
                "To": to_email.strip(),
                "Subject": subject,
                "HtmlBody": html_body,
                "TextBody": text_body or subject,
                "Tag": tag,
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://api.postmarkapp.com/email",
                data=payload,
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                    "X-Postmark-Server-Token": os.environ["POSTMARK_SERVER_TOKEN"],
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                record["http_status"] = resp.status
            return record

        if provider == "sendgrid":
            payload = json.dumps({
                "personalizations": [{"to": [{"email": to_email.strip()}]}],
                "from": {"email": self.from_email, "name": self.from_name},
                "subject": subject,
                "content": [
                    {"type": "text/plain", "value": text_body or subject},
                    {"type": "text/html", "value": html_body},
                ],
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://api.sendgrid.com/v3/mail/send",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {os.environ['SENDGRID_API_KEY']}",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                record["http_status"] = resp.status
            return record

        if provider == "smtp":
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = f"{self.from_name} <{self.from_email}>"
            msg["To"] = to_email.strip()
            msg.set_content(text_body or subject)
            msg.add_alternative(html_body, subtype="html")
            host = os.environ["SMTP_HOST"]
            port = int(os.environ.get("SMTP_PORT", "587"))
            with smtplib.SMTP(host, port, timeout=10) as smtp:
                if os.environ.get("SMTP_STARTTLS", "1") != "0":
                    smtp.starttls()
                user = os.environ.get("SMTP_USER", "")
                pw = os.environ.get("SMTP_PASS", "")
                if user and pw:
                    smtp.login(user, pw)
                smtp.send_message(msg)
            return record

        # Sandbox mode: persist clean outbox entry for local testing & auditability
        record["status"] = "queued_sandbox"
        if self.outbox_dir:
            self.outbox_dir.mkdir(parents=True, exist_ok=True)
            outbox_file = self.outbox_dir / "email_outbox.jsonl"
            with outbox_file.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({**record, "html_body": html_body, "text_body": text_body}) + "\n")
        return record

    def send_quote_portal_invite(
        self,
        *,
        to_email: str,
        client_name: str,
        company_name: str,
        quote_number: str,
        total_inc_gst_aud: float,
        portal_url: str,
    ) -> dict[str, Any]:
        subj = f"Quotation {quote_number} from {company_name} (${total_inc_gst_aud:,.2f} inc GST)"
        body = (
            f"<h2>{html.escape(company_name)}</h2>"
            f"<p>Hi {html.escape(client_name)},</p>"
            f"<p>Your residential building quotation <strong>{html.escape(quote_number)}</strong> "
            f"for <strong>${total_inc_gst_aud:,.2f} AUD (inc GST)</strong> is ready to review and e-sign online.</p>"
            f"<p><a href='{html.escape(portal_url)}' style='display:inline-block;padding:10px 18px;background:#0f766e;color:#fff;text-decoration:none;border-radius:6px'>View &amp; Accept Quotation</a></p>"
        )
        return self.send(to_email=to_email, subject=subj, html_body=body, text_body=f"{subj}\n{portal_url}", tag="quote_portal")

    def send_team_invite(
        self,
        *,
        to_email: str,
        company_name: str,
        role: str,
        invite_url: str,
    ) -> dict[str, Any]:
        subj = f"You're invited to join {company_name} on PlanReader 3D ({role})"
        body = (
            f"<h2>Join {html.escape(company_name)} on PlanReader 3D</h2>"
            f"<p>You have been invited as <strong>{html.escape(role)}</strong>.</p>"
            f"<p><a href='{html.escape(invite_url)}' style='display:inline-block;padding:10px 18px;background:#1d4ed8;color:#fff;text-decoration:none;border-radius:6px'>Accept Team Invite</a></p>"
        )
        return self.send(to_email=to_email, subject=subj, html_body=body, text_body=f"{subj}\n{invite_url}", tag="team_invite")
