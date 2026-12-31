import os
import secrets
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

# Load environment variables from a .env file at the project root, if present.
_root_dir = Path(__file__).resolve().parents[3]
load_dotenv(_root_dir / ".env")

DATA_DIR = Path(os.environ.get("DATA_DIR", _root_dir))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite+aiosqlite:///{DATA_DIR}/binventory.db")

FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:3000")

GITHUB_CLIENT_ID = os.environ.get("GITHUB_CLIENT_ID", "")
GITHUB_CLIENT_SECRET = os.environ.get("GITHUB_CLIENT_SECRET", "")

ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24  # 1 day
JWT_ALGORITHM = "HS256"

# A static bearer token for machine clients (MCP server / custom harnesses) that
# can't do an interactive GitHub OAuth redirect. Optional - if unset, only
# GitHub-issued JWTs are accepted.
API_TOKEN = os.environ.get("API_TOKEN")

# Attachment storage. "local" (default, self-hosted) writes under
# ATTACHMENTS_DIR; "s3" talks to any S3-compatible endpoint (real AWS S3,
# or MinIO/etc. locally via S3_ENDPOINT_URL) - same code path either way.
STORAGE_BACKEND = os.environ.get("STORAGE_BACKEND", "local").lower()
ATTACHMENTS_DIR = Path(os.environ.get("ATTACHMENTS_DIR", str(DATA_DIR / "attachments")))
S3_BUCKET = os.environ.get("S3_BUCKET")
S3_ENDPOINT_URL = os.environ.get("S3_ENDPOINT_URL")
S3_REGION = os.environ.get("S3_REGION", "us-east-1")
S3_ACCESS_KEY_ID = os.environ.get("S3_ACCESS_KEY_ID")
S3_SECRET_ACCESS_KEY = os.environ.get("S3_SECRET_ACCESS_KEY")

MAX_ATTACHMENT_SIZE_BYTES = int(os.environ.get("MAX_ATTACHMENT_SIZE_BYTES", str(10 * 1024 * 1024)))

# Shared secret for the internal entitlements API (backend/app/routes/internal.py)
# - the *only* thing the private billing control plane is allowed to call.
# Unset by default, which fails every request closed (no self-hosted install
# ever needs to set this; only the hosted deployment, alongside the control
# plane, does).
INTERNAL_API_TOKEN = os.environ.get("INTERNAL_API_TOKEN")

# Separate shared secret (never reused from INTERNAL_API_TOKEN, so a leak of
# one doesn't compromise the other) that signs short-lived billing-handoff
# tokens - see auth/billing_handoff.py. Lets the "Billing" nav link prove
# who's logged in to the separate marketing/billing site without that site
# ever seeing this app's session token, and without the billing site having
# to just trust whatever email a visitor types in. Unset by default; the
# nav link itself is hidden unless VITE_MARKETING_URL is set at build time.
BILLING_HANDOFF_SECRET = os.environ.get("BILLING_HANDOFF_SECRET")

# Where this server reaches that same site, to cancel plans when someone
# deletes their account. Needed wherever BILLING_HANDOFF_SECRET is set.
BILLING_INTERNAL_URL = os.environ.get("BILLING_INTERNAL_URL", "").rstrip("/")


def _persistent_secret_key() -> str:
    """Return SECRET_KEY from the environment, or a value persisted on disk.

    Generating a fresh random secret on every process start (the old behavior)
    silently invalidates every session and JWT each time the server restarts.
    """
    env_value = os.environ.get("SECRET_KEY")
    if env_value:
        return env_value

    secret_file = DATA_DIR / ".secret_key"
    if secret_file.exists():
        return secret_file.read_text().strip()

    generated = secrets.token_urlsafe(32)
    secret_file.write_text(generated)
    return generated


SECRET_KEY = _persistent_secret_key()


# Lets an agent start an inventory over MCP with no account (see
# services/keyless.py). Off by default: a self-hosted install shouldn't
# accept anonymous writes unless its operator asks for that.
KEYLESS_ENABLED = os.environ.get("KEYLESS_ENABLED", "").lower() in ("1", "true", "yes")


def _int_env(name: str, default: int) -> int:
    return int(os.environ.get(name) or default)


# Caps on an inventory until someone claims it.
KEYLESS_CLAIM_DAYS = _int_env("KEYLESS_CLAIM_DAYS", 7)
KEYLESS_MAX_ITEMS = _int_env("KEYLESS_MAX_ITEMS", 200)
KEYLESS_MAX_LOCATIONS = _int_env("KEYLESS_MAX_LOCATIONS", 100)
KEYLESS_MAX_TAGS = _int_env("KEYLESS_MAX_TAGS", 200)
KEYLESS_REQUESTS_PER_MINUTE = _int_env("KEYLESS_REQUESTS_PER_MINUTE", 60)
# The address comes from a header that can be forged by anyone who reaches the
# app without going through Cloudflare, hence the site-wide limits as well.
KEYLESS_CREATIONS_PER_IP_PER_HOUR = _int_env("KEYLESS_CREATIONS_PER_IP_PER_HOUR", 20)
KEYLESS_CREATIONS_PER_HOUR = _int_env("KEYLESS_CREATIONS_PER_HOUR", 100)
KEYLESS_MAX_UNCLAIMED = _int_env("KEYLESS_MAX_UNCLAIMED", 500)

# Webhooks only go to public https addresses, so that nobody can aim this
# server at its own network. Self-hosting, turn this on to reach things at
# home, such as Home Assistant or n8n.
WEBHOOK_ALLOW_PRIVATE = os.environ.get("WEBHOOK_ALLOW_PRIVATE", "").strip().lower() in ("1", "true", "yes")

# How often one token may call the REST API.
API_REQUESTS_PER_MINUTE = _int_env("API_REQUESTS_PER_MINUTE", 300)

# Who may open the site-wide admin page, as comma-separated account emails.
# Empty by default, which means nobody.
ADMIN_EMAILS = frozenset(
    email.strip().lower() for email in os.environ.get("ADMIN_EMAILS", "").split(",") if email.strip()
)


def _optional_int(name: str) -> Optional[int]:
    value = os.environ.get(name, "").strip()
    return int(value) if value else None


# Limits for a workspace with no plan assigned. Unset means unlimited, which
# is right for self-hosting; only the hosted product sets these.
FREE_MAX_MEMBERS = _optional_int("FREE_MAX_MEMBERS")
FREE_STORAGE_QUOTA_BYTES = _optional_int("FREE_STORAGE_QUOTA_BYTES")
FREE_AUTOFILL_MONTHLY_LIMIT = _optional_int("FREE_AUTOFILL_MONTHLY_LIMIT")
# Whether the insurance report has photos in it.
FREE_REPORT_PHOTOS = os.environ.get("FREE_REPORT_PHOTOS", "true").strip().lower() != "false"

# Fills in an item from a product link (services/autofill.py). Firecrawl
# fetches the page; without its key the feature is off and hidden.
FIRECRAWL_API_KEY = os.environ.get("FIRECRAWL_API_KEY", "")
FIRECRAWL_API_URL = (os.environ.get("FIRECRAWL_API_URL") or "https://api.firecrawl.dev").rstrip("/")
# Any OpenAI-compatible chat API, up to but not including /chat/completions.
# Optional: without it, only details the page labels for machines are used.
AUTOFILL_AI_URL = os.environ.get("AUTOFILL_AI_URL", "").rstrip("/")
AUTOFILL_AI_KEY = os.environ.get("AUTOFILL_AI_KEY", "")
AUTOFILL_AI_MODEL = os.environ.get("AUTOFILL_AI_MODEL", "")

# Ranks search with Relevan (services/relevan.py), which means sending it the
# text of every item. Without a write key, search is local.
RELEVAN_API_KEY = os.environ.get("RELEVAN_API_KEY", "")
RELEVAN_API_URL = (os.environ.get("RELEVAN_API_URL") or "https://api.relevan.dev").rstrip("/")
RELEVAN_INDEX = os.environ.get("RELEVAN_INDEX") or "binventory-items"
