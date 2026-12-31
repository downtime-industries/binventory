"""The Relevan search API (https://api.relevan.dev/openapi), which ranks search
on the hosted product. Off unless RELEVAN_API_KEY is set."""

import asyncio
import logging
import time
from typing import Any, Optional
from urllib.parse import quote

import httpx

from ..core import config

logger = logging.getLogger(__name__)

SEARCH_TIMEOUT_SECONDS = 3
SYNC_TIMEOUT_SECONDS = 30
# After a failed search, others don't wait for it again until this has passed.
REST_SECONDS = 30
MAPPING_WAIT_SECONDS = 180

_LABEL = {"use": ["searchable", "filterable"], "kind": "text", "language": "none"}
_PLACE = {"use": ["filterable"], "kind": "id"}
_NUMBER = {"use": ["filterable", "sortable"], "kind": "number"}
_DATE = {"use": ["filterable", "sortable"], "kind": "date"}
_FLAG = {"use": ["filterable"], "kind": "boolean"}

# Has to name every field that search_index.build_documents sends.
MAPPING = {
    "fields": {
        "workspace_id": {"use": ["filterable"], "kind": "id"},
        "name": {"use": ["searchable", "autocompletable", "highlightable"], "kind": "text"},
        "description": {"use": ["searchable"], "kind": "text"},
        "also_called": {"use": ["searchable"], "kind": "text"},
        "brand": _LABEL,
        "model": _LABEL,
        # A list matches only whole tags, so the words in them go separately.
        "tags": {"use": ["filterable"], "kind": "array"},
        "tag_words": {"use": ["searchable"], "kind": "text"},
        "place": {"use": ["searchable"], "kind": "text"},
        "area": _PLACE,
        "container": _PLACE,
        "bin": _PLACE,
        "available": _NUMBER,
        "checked_out": _FLAG,
        "has_photo": _FLAG,
        "checkouts_90d": _NUMBER,
        "last_checked_out_at": _DATE,
        "created_at": _DATE,
        "updated_at": _DATE,
    }
}


class RelevanError(Exception):
    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status

    @property
    def temporary(self) -> bool:
        return self.status is None or self.status == 429 or self.status >= 500


_client: Optional[httpx.AsyncClient] = None
_org: Optional[str] = None
_resting_until = 0.0


def enabled() -> bool:
    return bool(config.RELEVAN_API_KEY)


async def _request(method: str, path: str, body: Any = None, timeout: float = SYNC_TIMEOUT_SECONDS) -> Any:
    global _client
    if _client is None:
        _client = httpx.AsyncClient()
    try:
        response = await _client.request(
            method,
            f"{config.RELEVAN_API_URL}/v1{path}",
            json=body,
            headers={"x-api-key": config.RELEVAN_API_KEY},
            timeout=timeout,
        )
        if response.is_success:
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise RelevanError(f"{method} failed: {type(exc).__name__}") from exc
    # The reply can quote someone's item, so only its status is reported.
    raise RelevanError(f"{method} answered {response.status_code}", response.status_code)


async def close() -> None:
    global _client
    client, _client = _client, None
    if client is not None:
        await client.aclose()


async def index_path(timeout: float = SYNC_TIMEOUT_SECONDS) -> str:
    """The key belongs to one organization, so it says which."""
    global _org
    if _org is None:
        _org = (await _request("GET", "/organizations", timeout=timeout))[0]["slug"]
    return f"/{_org}/indexes/{config.RELEVAN_INDEX}"


async def search(body: dict, timeout: float = SEARCH_TIMEOUT_SECONDS) -> Optional[dict]:
    """None if it can't be reached, which callers answer with local search."""
    global _resting_until
    if not enabled() or time.monotonic() < _resting_until:
        return None
    try:
        async with asyncio.timeout(timeout):
            return await _request("POST", f"{await index_path(timeout)}/search", body, timeout)
    except (RelevanError, TimeoutError) as exc:
        # A refused query says nothing about the next one, and neither does
        # missing a shorter limit than usual. An outage does.
        if timeout >= SEARCH_TIMEOUT_SECONDS and (not isinstance(exc, RelevanError) or exc.temporary):
            _resting_until = time.monotonic() + REST_SECONDS
        logger.warning("Relevan search failed, so using local search: %s", exc or "timed out")
        return None


async def send_feedback(body: dict) -> None:
    await _request("POST", f"{await index_path()}/feedback", body, timeout=10)


async def put_documents(documents: list[dict]) -> None:
    await _request("POST", f"{await index_path()}/documents/_bulk", {"documents": documents})


async def delete_document(document_id: str) -> None:
    try:
        await _request("DELETE", f"{await index_path()}/documents/{quote(document_id, safe='')}")
    except RelevanError as exc:
        if exc.status != 404:
            raise


def _shape(mapping: dict) -> dict:
    return {name: (f.get("kind"), sorted(f["use"])) for name, f in mapping["fields"].items()}


async def prepare_index() -> bool:
    """Creates the index if there is none, and brings its mapping up to date.
    Returns whether it was created."""
    path, created = await index_path(), False
    try:
        await _request("GET", path)
    except RelevanError as exc:
        if exc.status != 404:
            raise
        await _request(
            "POST",
            path.rpartition("/")[0],
            {"name": config.RELEVAN_INDEX, "displayName": "Binventory items"},
        )
        created = True

    async def newest() -> Optional[dict]:
        return max(await _request("GET", f"{path}/mappings"), key=lambda m: m["revision"], default=None)

    mapping = await newest()
    if mapping is None or _shape(mapping["relevanMapping"]) != _shape(MAPPING):
        await _request("POST", f"{path}/mappings", MAPPING)
        mapping = await newest()
    deadline = time.monotonic() + MAPPING_WAIT_SECONDS
    while (status := (mapping.get("deployment") or {}).get("status")) != "succeeded":
        if status in ("failed", "canceled") or time.monotonic() > deadline:
            raise RelevanError(f"The search mapping wasn't deployed: {status}")
        await asyncio.sleep(2)
        mapping = await newest()
    return created
