"""
Thin client around the PayHero REST API.

Docs: https://docs.payhero.co.ke/
Endpoint used here: POST https://backend.payhero.co.ke/api/v2/payments  (STK Push)

PayHero's own docs are the source of truth — if they change field names or
add new required parameters, update PAYMENTS_ENDPOINT / build_payload below.
"""
import base64
import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

BASE_URL = "https://backend.payhero.co.ke/api/v2"
PAYMENTS_ENDPOINT = f"{BASE_URL}/payments"
TRANSACTION_STATUS_ENDPOINT = f"{BASE_URL}/transaction-status"

REQUEST_TIMEOUT = getattr(settings, "PAYHERO_REQUEST_TIMEOUT", 30)


class PayHeroError(Exception):
    """Raised when PayHero rejects a request or is unreachable."""


class PayHeroClient:
    """
    Usage:
        credential = PayHeroCredential.get_active()
        client = PayHeroClient(credential)
        response = client.initiate_stk_push(
            amount=100,
            phone_number="0712345678",
            external_reference="INV-1",
            customer_name="Jane Doe",
        )
    """

    def __init__(self, credential):
        if credential is None:
            raise PayHeroError(
                "No active PayHero credential configured. Set one up in /admin."
            )
        self.credential = credential

    def _auth_header(self) -> str:
        raw = f"{self.credential.api_username}:{self.credential.api_password}"
        token = base64.b64encode(raw.encode("utf-8")).decode("utf-8")
        return f"Basic {token}"

    def _headers(self) -> dict:
        return {
            "Content-Type": "application/json",
            "Authorization": self._auth_header(),
        }

    @staticmethod
    def normalize_phone(phone_number: str) -> str:
        """Normalize common Kenyan phone formats to 07xxxxxxxx / 01xxxxxxxx."""
        phone = phone_number.strip().replace(" ", "").replace("-", "")
        if phone.startswith("+254"):
            phone = "0" + phone[4:]
        elif phone.startswith("254"):
            phone = "0" + phone[3:]
        return phone

    def initiate_stk_push(
        self, amount, phone_number, external_reference, customer_name
    ) -> dict:
        payload = {
            "amount": float(amount),
            "phone_number": self.normalize_phone(phone_number),
            "channel_id": self.credential.channel_id,
            "provider": self.credential.provider,
            "external_reference": str(external_reference),
            "customer_name": customer_name,
            "callback_url": self.credential.callback_url,
        }
        if self.credential.credential_id:
            payload["credential_id"] = self.credential.credential_id

        try:
            resp = requests.post(
                PAYMENTS_ENDPOINT,
                json=payload,
                headers=self._headers(),
                timeout=REQUEST_TIMEOUT,
            )
        except requests.RequestException as exc:
            logger.exception("PayHero STK push request failed")
            raise PayHeroError(f"Could not reach PayHero: {exc}") from exc

        try:
            data = resp.json()
        except ValueError:
            data = {"raw": resp.text}

        if resp.status_code >= 400:
            logger.error("PayHero STK push error %s: %s", resp.status_code, data)
            raise PayHeroError(
                data.get("error_message") or data.get("message") or "PayHero request failed"
            )

        return data

    def get_transaction_status(self, reference: str) -> dict:
        try:
            resp = requests.get(
                TRANSACTION_STATUS_ENDPOINT,
                params={"reference": reference},
                headers=self._headers(),
                timeout=REQUEST_TIMEOUT,
            )
        except requests.RequestException as exc:
            logger.exception("PayHero status check failed")
            raise PayHeroError(f"Could not reach PayHero: {exc}") from exc

        try:
            data = resp.json()
        except ValueError:
            data = {"raw": resp.text}

        if resp.status_code >= 400:
            raise PayHeroError(
                data.get("error_message") or data.get("message") or "PayHero status check failed"
            )
        return data
