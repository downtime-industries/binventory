import base64
import hashlib
import hmac
import json
import time

from ..core.config import BILLING_HANDOFF_SECRET

_TOKEN_TTL_SECONDS = 5 * 60


def create_billing_handoff_token(email: str) -> str:
    """A short-lived, HMAC-signed token asserting the current user's email -
    backs the "Billing" nav link's handoff to the separate marketing/billing
    site. Proves who's logged in without sharing this app's own session
    token across origins, and without that site having to just trust
    whatever email a visitor types into a form (stdlib HMAC, not a JWT
    library, since the verifying side - a separate repo - shouldn't need a
    new dependency just for this)."""
    payload = json.dumps({"email": email, "exp": int(time.time()) + _TOKEN_TTL_SECONDS}).encode()
    payload_b64 = base64.urlsafe_b64encode(payload).rstrip(b"=")
    signature = hmac.new(BILLING_HANDOFF_SECRET.encode(), payload_b64, hashlib.sha256).hexdigest()
    return f"{payload_b64.decode()}.{signature}"
