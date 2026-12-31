"""One-time codes from an authenticator app (TOTP, RFC 6238), and the recovery
codes for when the phone is lost."""

import base64
import hashlib
import hmac
import re
import secrets
import time
from typing import Optional
from urllib.parse import quote, urlencode

import segno

STEP_SECONDS = 30
RECOVERY_CODES = 8


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def is_secret(secret: str) -> bool:
    """The shape new_secret makes: 20 bytes need no padding."""
    return re.fullmatch(r"[A-Z2-7]{32}", secret) is not None


def code_at(secret: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(secret), step.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f"{(int.from_bytes(digest[offset:offset + 4], 'big') & 0x7FFFFFFF) % 1_000_000:06d}"


def matching_step(secret: str, code: str) -> Optional[int]:
    """Which 30 seconds the code belongs to, allowing for a phone's clock being
    one step off. None if it isn't right."""
    code = re.sub(r"\s", "", code)
    now = int(time.time()) // STEP_SECONDS
    for step in (now, now - 1, now + 1):
        if hmac.compare_digest(code_at(secret, step).encode(), code.encode()):
            return step
    return None


def setup_uri(secret: str, account: str) -> str:
    return f"otpauth://totp/{quote(f'Binventory:{account}')}?{urlencode({'secret': secret, 'issuer': 'Binventory'})}"


def qr_image(uri: str) -> str:
    """As a data: address, so the secret never appears in a URL we serve."""
    return segno.make(uri, error="m").svg_data_uri(scale=5, border=3, dark="#000", light="#fff")


def new_recovery_codes() -> list[str]:
    # 80 bits each, so storing them as a plain hash is safe.
    raw = [base64.b32encode(secrets.token_bytes(10)).decode().lower() for _ in range(RECOVERY_CODES)]
    return ["-".join(code[i : i + 4] for i in range(0, 16, 4)) for code in raw]


def recovery_hash(code: str) -> str:
    return hashlib.sha256(re.sub(r"[\s-]", "", code).lower().encode()).hexdigest()
