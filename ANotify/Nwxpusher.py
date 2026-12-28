"""Personal plain-text notifications via WxPusher Simple Push."""

import re

import requests

from ._http import DEFAULT_TIMEOUT
from ._result import AuthenticationError, DeliveryResult, ProviderError, TransportError

_CHANNEL = "wxpusher"
_ENDPOINT = "https://wxpusher.zjiecode.com/api/send/message/simple-push"


def _check_result(item, scope):
    # The common delivery_result helper treats code 1000 as an error.
    code = item.get("code") if isinstance(item, dict) else None
    if type(code) is not int:
        raise ProviderError(_CHANNEL, f"Invalid WxPusher {scope} result", status_code=200)
    if code != 1000 or item.get("success", True) is not True:
        raise ProviderError(
            _CHANNEL, f"WxPusher rejected the {scope} (code {code})", status_code=200
        )


class WxPusherNotify:
    """Send to one personal Simple Push Token (SPT)."""

    def __init__(self, spt):
        if not isinstance(spt, str) or not re.fullmatch(r"SPT_[A-Za-z0-9_-]+", spt.strip()):
            raise AuthenticationError(_CHANNEL, "One WxPusher Simple Push Token is required")
        self._spt = spt.strip()

    def send_msg(self, title, content):
        """Return a DeliveryResult on acceptance, not a guarantee of device receipt."""
        if not isinstance(title, str) or not isinstance(content, str) or not content.strip():
            raise ValueError("WxPusher requires a text title and a non-empty text body")
        text = title.strip() + "\n\n" + content if title.strip() else content
        # No redirects, retries or logging of remote error text for this credential-bearing POST.
        try:
            response = requests.post(
                _ENDPOINT,
                json={"spt": self._spt, "contentType": 1, "content": text},
                timeout=DEFAULT_TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException:
            raise TransportError(_CHANNEL, "WxPusher request failed") from None

        status = response.status_code
        if status in (401, 403):
            raise AuthenticationError(
                _CHANNEL, "WxPusher authentication failed", status_code=status
            )
        if status != 200:
            raise TransportError(_CHANNEL, f"WxPusher returned HTTP {status}", status_code=status)
        try:
            result = response.json()
        except (ValueError, RecursionError):
            raise ProviderError(_CHANNEL, "Invalid WxPusher response", status_code=status) from None

        _check_result(result, "request")
        items = result.get("data")
        if not isinstance(items, list) or len(items) != 1:
            raise ProviderError(_CHANNEL, "Expected one WxPusher recipient", status_code=status)
        _check_result(items[0], "recipient")

        # Never return the recipient details or a response that might echo the token.
        provider_id = None
        for field in ("messageContentId", "messageId"):
            value = items[0].get(field)
            if type(value) in (int, str) and re.fullmatch(r"[0-9]+", str(value)):
                provider_id = str(value)
                break
        return DeliveryResult(
            channel=_CHANNEL,
            accepted=True,
            status_code=status,
            provider_id=provider_id,
        )
