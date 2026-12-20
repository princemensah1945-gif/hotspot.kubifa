"""SMSEOnlineGH adapter (v5 REST API, API-key authentication).

The provider contract (dev.smsonlinegh.com/docs/v5/http/rest) is:

    POST https://api.smsonlinegh.com/v5/message/sms/send
    Authorization: key <SMS_API_KEY>
    Content-Type: application/json

    {"text": "...", "type": 0, "sender": "Dioresa Con",
     "destinations": ["0544329567"]}

Configured from:
  SMS_API_KEY
  SMS_SENDER_ID
  SMS_BASE_URL  (defaults to the provider's send endpoint)
  SMS_TIMEOUT_SECONDS

The adapter deliberately returns `SmsResult(ok=False, ...)` for provider or
network failures so alert creation is never blocked by an SMS outage.
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import Settings, get_settings
from app.sms.domain.ports.sms_port import SmsResult

try:  # pragma: no cover - exercised through real delivery
    import httpx
except ModuleNotFoundError:  # pragma: no cover
    httpx = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

DEFAULT_ENDPOINT = "https://api.smsonlinegh.com/v5/message/sms/send"


class SmsOnlineGhAdapter:
    """Sends a single SMS through the SMSEOnlineGH REST API."""

    def __init__(
        self,
        *,
        api_key: str,
        sender_id: str,
        endpoint: str = DEFAULT_ENDPOINT,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._api_key = (api_key or "").strip()
        self._sender_id = (sender_id or "").strip()
        self._endpoint = (endpoint or DEFAULT_ENDPOINT).strip()
        self._timeout = timeout_seconds

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "SmsOnlineGhAdapter":
        settings = settings or get_settings()
        return cls(
            api_key=settings.sms_api_key,
            sender_id=settings.sms_sender_id,
            endpoint=settings.sms_base_url or DEFAULT_ENDPOINT,
            timeout_seconds=settings.sms_timeout_seconds,
        )

    def send(self, *, recipient: str, message: str) -> SmsResult:
        to = (recipient or "").strip()
        text = (message or "").strip()
        if not self._api_key:
            return SmsResult(ok=False, detail="SMS_API_KEY is not configured.")
        if not to:
            return SmsResult(ok=False, detail="SMS recipient is missing.")
        if not text:
            return SmsResult(ok=False, detail="SMS message is empty.")
        if httpx is None:  # pragma: no cover
            return SmsResult(ok=False, detail="httpx is not installed.")

        payload = {
            "text": text,
            "type": 0,  # GSM default encoding
            "sender": self._sender_id,
            "destinations": [to],
        }
        headers = {
            "Authorization": f"key {self._api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

        try:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.post(
                    self._endpoint, json=payload, headers=headers
                )
        except httpx.HTTPError as exc:
            logger.warning("SMSEOnlineGH request failed: %s", exc)
            return SmsResult(ok=False, detail=f"SMS provider unreachable: {exc}")

        if response.status_code >= 400:
            detail = f"SMSEOnlineGH HTTP {response.status_code}: {response.text[:200]}"
            logger.warning(detail)
            return SmsResult(ok=False, detail=detail)

        payload_json = _json_payload(response)
        handshake = payload_json.get("handshake") if payload_json else None
        if not isinstance(handshake, dict) or handshake.get("label") != "HSHK_OK":
            detail = f"SMSEOnlineGH rejected the message: {response.text[:200]}"
            logger.warning(detail)
            return SmsResult(ok=False, detail=detail)

        provider_id = _provider_id(payload_json)
        return SmsResult(ok=True, provider_id=provider_id)


def _json_payload(response: "httpx.Response") -> dict[str, Any] | None:
    if not response.content:
        return None
    try:
        data: Any = response.json()
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _provider_id(data: dict[str, Any] | None) -> str | None:
    if not data:
        return None
    body = data.get("data")
    if not isinstance(body, dict):
        return None
    batch = body.get("batch")
    if batch:
        return str(batch)
    destinations = body.get("destinations")
    if isinstance(destinations, list) and destinations:
        first = destinations[0]
        if isinstance(first, dict) and first.get("id"):
            return str(first["id"])
    return None
