from __future__ import annotations

import base64
import hashlib
import json
import os
import smtplib
import time
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from .config import is_placeholder, load_app_config


class NotificationService:
    _slack_recent_keys: set[str] = set()

    def __init__(self):
        cfg = load_app_config()

        self.slack_url = cfg.slack_webhook_url
        self.discord_url = cfg.discord_webhook_url

        self.resend_api_key = cfg.resend_api_key

        self.email_backend = (cfg.email_backend or "smtp_with_resend_fallback").strip().lower()
        self.default_email_from = cfg.email_from or "Meetify Notifications <no-reply@meetify.local>"
        self.default_email_to = cfg.email_to
        self.fallback_email_from = cfg.email_from_fallback

        self.smtp_host = cfg.smtp_host
        self.smtp_port = cfg.smtp_port
        self.smtp_user = cfg.smtp_user
        self.smtp_pass = cfg.smtp_pass
        self.smtp_from = cfg.smtp_from or self.default_email_from
        self.smtp_to = cfg.smtp_to or self.default_email_to
        self.smtp_tls = cfg.smtp_tls
        self.smtp_timeout_seconds = cfg.smtp_timeout_seconds

        self.slack_notify_mode = os.getenv("SLACK_NOTIFY_MODE", "consolidated").strip().lower()

    def _split_recipients(self, raw_value: Optional[str]) -> List[str]:
        if not raw_value:
            return []
        return [item.strip() for item in str(raw_value).split(",") if item.strip()]

    def _is_verifier_message(self, message: str) -> bool:
        lowered = message.lower()
        return "verifier" in lowered or "completed" in lowered

    def notify_slack(self, message: str, pdf_path: Optional[str] = None, force: bool = False) -> Dict[str, Any]:
        if not self.slack_url:
            return {"ok": False, "skipped": True, "reason": "SLACK_WEBHOOK_URL not configured"}

        if self.slack_notify_mode == "consolidated" and not force and not self._is_verifier_message(message):
            return {
                "ok": True,
                "skipped": True,
                "reason": "consolidated mode suppresses per-meeting Slack messages",
            }

        dedupe_key = hashlib.sha256(message.encode("utf-8")).hexdigest()
        if dedupe_key in self._slack_recent_keys:
            return {"ok": True, "skipped": True, "reason": "duplicate slack message suppressed"}

        payload = {"text": message}
        try:
            response = requests.post(self.slack_url, json=payload, timeout=15)
            if 200 <= response.status_code < 300:
                self._slack_recent_keys.add(dedupe_key)
            return {
                "ok": 200 <= response.status_code < 300,
                "status_code": response.status_code,
                "body": response.text,
                "pdf_path": pdf_path,
            }
        except Exception as exc:
            return {"ok": False, "status_code": None, "error": str(exc), "pdf_path": pdf_path}

    def notify_discord(self, message: str, pdf_path: Optional[str] = None) -> Dict[str, Any]:
        if not self.discord_url or is_placeholder(self.discord_url):
            return {"ok": True, "skipped": True, "reason": "DISCORD webhook intentionally skipped"}

        try:
            if pdf_path and os.path.exists(pdf_path):
                with open(pdf_path, "rb") as pdf_file:
                    payload = {"content": message}
                    response = requests.post(
                        self.discord_url,
                        data=payload,
                        files={"file": (os.path.basename(pdf_path), pdf_file, "application/pdf")},
                        timeout=20,
                    )
            else:
                response = requests.post(self.discord_url, json={"content": message}, timeout=15)

            return {
                "ok": 200 <= response.status_code < 300,
                "status_code": response.status_code,
                "body": response.text,
            }
        except Exception as exc:
            return {"ok": False, "status_code": None, "error": str(exc)}

    def _build_resend_payload(
        self,
        from_email: str,
        recipients: List[str],
        subject: str,
        html_content: str,
        pdf_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "from": from_email,
            "to": recipients,
            "subject": subject,
            "html": html_content,
        }

        if pdf_path and os.path.exists(pdf_path):
            with open(pdf_path, "rb") as file_handle:
                encoded = base64.b64encode(file_handle.read()).decode("ascii")
            payload["attachments"] = [
                {
                    "filename": os.path.basename(pdf_path),
                    "content": encoded,
                }
            ]

        return payload

    def _send_resend(self, payload: Dict[str, Any], from_email: str) -> Dict[str, Any]:
        if not self.resend_api_key:
            return {
                "provider": "resend",
                "accepted": False,
                "ok": False,
                "skipped": True,
                "reason": "RESEND_API_KEY not configured",
                "from": from_email,
            }

        headers = {
            "Authorization": f"Bearer {self.resend_api_key}",
            "Content-Type": "application/json",
        }

        try:
            response = requests.post(
                "https://api.resend.com/emails",
                json=payload,
                headers=headers,
                timeout=20,
            )
            return {
                "provider": "resend",
                "accepted": 200 <= response.status_code < 300,
                "ok": 200 <= response.status_code < 300,
                "http_status": response.status_code,
                "body": response.text,
                "from": from_email,
            }
        except Exception as exc:
            return {
                "provider": "resend",
                "accepted": False,
                "ok": False,
                "http_status": None,
                "error": str(exc),
                "from": from_email,
            }

    def _send_smtp(
        self,
        recipients: List[str],
        subject: str,
        html_content: str,
        pdf_path: Optional[str],
    ) -> Dict[str, Any]:
        if not self.smtp_host:
            return {
                "provider": "smtp",
                "accepted": False,
                "ok": False,
                "reason": "SMTP_HOST not configured",
            }

        message = MIMEMultipart()
        message["Subject"] = subject
        message["From"] = self.smtp_from
        message["To"] = ", ".join(recipients)
        message.attach(MIMEText(html_content, "html"))

        if pdf_path and os.path.exists(pdf_path):
            with open(pdf_path, "rb") as file_handle:
                attachment = MIMEApplication(file_handle.read(), _subtype="pdf")
                attachment.add_header(
                    "Content-Disposition",
                    "attachment",
                    filename=os.path.basename(pdf_path),
                )
                message.attach(attachment)

        try:
            server: smtplib.SMTP
            if self.smtp_tls:
                server = smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=self.smtp_timeout_seconds)
                server.ehlo()
                server.starttls()
                server.ehlo()
            else:
                server = smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=self.smtp_timeout_seconds)

            if self.smtp_user:
                server.login(self.smtp_user, self.smtp_pass or "")

            send_result = server.sendmail(self.smtp_from, recipients, message.as_string())
            server.quit()

            # sendmail returns dict of failed recipients; empty means success.
            accepted = len(send_result) == 0
            return {
                "provider": "smtp",
                "accepted": accepted,
                "ok": accepted,
                "smtp_code": 250 if accepted else None,
                "failed_recipients": send_result,
            }
        except Exception as exc:
            return {
                "provider": "smtp",
                "accepted": False,
                "ok": False,
                "error": str(exc),
            }

    def _store_local_outbox(
        self,
        recipients: List[str],
        subject: str,
        html_content: str,
        pdf_path: Optional[str],
    ) -> Dict[str, Any]:
        outbox = Path(__file__).resolve().parents[1] / "output" / "email-outbox"
        outbox.mkdir(parents=True, exist_ok=True)

        filename = f"mail_{int(time.time() * 1000)}.json"
        target = outbox / filename
        payload = {
            "from": self.smtp_from,
            "to": recipients,
            "subject": subject,
            "html": html_content,
            "attachment": pdf_path,
        }
        target.write_text(json.dumps(payload, indent=2), encoding="utf-8")

        return {
            "provider": "local_outbox",
            "accepted": True,
            "ok": True,
            "artifact": str(target),
        }

    def notify_email(
        self,
        recipient_email: Optional[str],
        subject: str,
        html_content: str,
        pdf_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        recipients = self._split_recipients(recipient_email) or self._split_recipients(self.smtp_to)
        if not recipients:
            return {"ok": False, "accepted": False, "reason": "No recipient email configured"}

        attempts: List[Dict[str, Any]] = []

        # SMTP is the primary transport.
        if self.email_backend in {
            "smtp",
            "smtp_only",
            "smtp_with_resend_fallback",
            "smtp_with_local_fallback",
            "local_outbox",
        }:
            smtp_result = self._send_smtp(recipients, subject, html_content, pdf_path)
            attempts.append(smtp_result)
            if smtp_result.get("ok"):
                return {"ok": True, "accepted": True, "attempts": attempts, "provider": "smtp"}

        if self.email_backend == "smtp_with_local_fallback" or self.email_backend == "local_outbox":
            local_result = self._store_local_outbox(recipients, subject, html_content, pdf_path)
            attempts.append(local_result)
            return {"ok": True, "accepted": True, "attempts": attempts, "provider": "local_outbox"}

        # Resend is the fallback if SMTP failed OR if explicitly requested
        if self.email_backend == "smtp_with_resend_fallback" or self.email_backend == "resend":
            primary_from = self.default_email_from
            resend_payload = self._build_resend_payload(
                from_email=primary_from,
                recipients=recipients,
                subject=subject,
                html_content=html_content,
                pdf_path=pdf_path,
            )
            resend_result = self._send_resend(resend_payload, from_email=primary_from)
            attempts.append(resend_result)
            if resend_result.get("ok"):
                return {"ok": True, "accepted": True, "attempts": attempts, "provider": "resend"}

            fallback_from = self.fallback_email_from
            if fallback_from and fallback_from != primary_from:
                fallback_payload = self._build_resend_payload(
                    from_email=fallback_from,
                    recipients=recipients,
                    subject=subject,
                    html_content=html_content,
                    pdf_path=pdf_path,
                )
                fallback_result = self._send_resend(fallback_payload, from_email=fallback_from)
                attempts.append(fallback_result)
                if fallback_result.get("ok"):
                    return {"ok": True, "accepted": True, "attempts": attempts, "provider": "resend"}

        return {"ok": False, "accepted": False, "attempts": attempts}


if __name__ == "__main__":
    notifier = NotificationService()
    print(notifier.notify_slack("Meetify notification smoke test", force=True))
