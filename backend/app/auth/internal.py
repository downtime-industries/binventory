import secrets

from fastapi import Header, HTTPException, status

from ..core.config import INTERNAL_API_TOKEN


async def require_internal_token(x_internal_token: str = Header(default="", alias="X-Internal-Token")) -> None:
    """Gates the internal entitlements API - the one thing the private
    billing control plane is allowed to call. Not a user credential at all;
    a single shared secret, like the existing API_TOKEN pattern for machine
    clients. Fails closed if INTERNAL_API_TOKEN isn't configured (the
    default for every self-hosted install), so there's no way to
    accidentally expose this by forgetting to set a token.
    """
    if not INTERNAL_API_TOKEN or not secrets.compare_digest(x_internal_token, INTERNAL_API_TOKEN):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid internal token")
