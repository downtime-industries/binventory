import base64
import hashlib
import hmac
import json
import time

from ..core.config import BILLING_HANDOFF_SECRET

_TOKEN_TTL_SECONDS = 5 * 60


def _sign(fields: dict) -> str:
    payload = json.dumps({**fields, "exp": int(time.time()) + _TOKEN_TTL_SECONDS}).encode()
    payload_b64 = base64.urlsafe_b64encode(payload).rstrip(b"=")
    signature = hmac.new(BILLING_HANDOFF_SECRET.encode(), payload_b64, hashlib.sha256).hexdigest()
    return f"{payload_b64.decode()}.{signature}"


def create_billing_handoff_token(email: str, workspace_id: int, workspace_name: str) -> str:
    """A short-lived, HMAC-signed token asserting who the current user is and
    which workspace they own and want to pay for -
    backs the "Billing" nav link's handoff to the separate marketing/billing
    site. Proves who's logged in without sharing this app's own session
    token across origins, and without that site having to just trust
    whatever email or workspace a visitor sends it (stdlib HMAC, not a JWT
    library, since the verifying side - a separate repo - shouldn't need a
    new dependency just for this)."""
    return _sign({"email": email, "workspace_id": workspace_id, "workspace_name": workspace_name})


def create_billing_close_token(workspace_ids: list[int]) -> str:
    """Tells the billing site these workspaces are being deleted. Only ever
    sent from this server, never given to a browser."""
    return _sign({"purpose": "close", "workspace_ids": workspace_ids})
