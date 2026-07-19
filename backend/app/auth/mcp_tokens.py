import hashlib
import secrets

TOKEN_PREFIX = "bvmcp_"
_DISPLAY_PREFIX_LEN = len(TOKEN_PREFIX) + 8


def generate_mcp_token() -> str:
    """A high-entropy random secret, not a user-chosen password - a fast
    hash (below) is the right tool here, not a slow KDF like argon2."""
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def hash_mcp_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def display_prefix(token: str) -> str:
    """The leading slice of a token, safe to store/show in cleartext so an
    owner can tell credentials apart without ever seeing the full secret
    again after creation."""
    return token[:_DISPLAY_PREFIX_LEN]
