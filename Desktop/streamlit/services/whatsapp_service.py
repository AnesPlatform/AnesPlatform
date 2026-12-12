from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import requests


@dataclass
class SendResult:
    ok: bool
    message: str
    raw: Any = None


class WhatsAppService:
    """Configurable outbound adapter.

    No credentials are hard-coded. `webhook` mode is suitable for the existing n8n/Meta
    integration; `cloud_api` can send text directly when Meta credentials are supplied.
    """

    def __init__(self, mode: str = "webhook", webhook_url: str = "", phone_number_id: str = "", access_token: str = "", api_version: str = "v22.0"):
        self.mode = mode
        self.webhook_url = webhook_url
        self.phone_number_id = phone_number_id
        self.access_token = access_token
        self.api_version = api_version

    def send_text(self, to: str, text: str, metadata: dict[str, Any] | None = None) -> SendResult:
        if self.mode == "disabled":
            return SendResult(False, "WhatsApp integration disabled")
        try:
            if self.mode == "cloud_api":
                if not self.phone_number_id or not self.access_token:
                    return SendResult(False, "Meta Cloud API credentials are incomplete")
                url = f"https://graph.facebook.com/{self.api_version}/{self.phone_number_id}/messages"
                payload = {"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text}}
                r = requests.post(url, json=payload, headers={"Authorization": f"Bearer {self.access_token}"}, timeout=20)
            else:
                if not self.webhook_url:
                    return SendResult(False, "WhatsApp webhook URL is not configured")
                payload = {"to": to, "text": text, "metadata": metadata or {}}
                r = requests.post(self.webhook_url, json=payload, timeout=20)
            if 200 <= r.status_code < 300:
                return SendResult(True, "sent", r.json() if r.content else None)
            return SendResult(False, f"HTTP {r.status_code}: {r.text[:300]}")
        except Exception as exc:
            return SendResult(False, str(exc))
