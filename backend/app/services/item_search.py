"""Hosted item search: asking Relevan for the best order, and telling it what
people did with the results so that the order gets better.

The index only suggests ids. What's shown always comes from our own database,
limited to the caller's workspace, so a stale or misfiled document can't show
anyone something they shouldn't see.
"""

import asyncio
import hashlib
import hmac
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core import config
from ..models import SearchQuery
from . import relevan
from .search import Hit, SearchResult
from .search_index import document_id

logger = logging.getLogger(__name__)

PAGE = 100
MAX_RESULTS = 500
MAX_QUERY_CHARS = 500
AUTOCOMPLETE_TIMEOUT_SECONDS = 1
# A search this soon after the last one is part of the same visit.
SESSION_GAP = timedelta(minutes=30)
# Using something this soon after finding it counts as having looked for it.
ACTION_WINDOW = timedelta(hours=1)
FEEDBACK_RETRY_SECONDS = (1, 5, 25)

_sending: set[asyncio.Task] = set()


def searcher(workspace_id: int, user_id: Optional[int] = None, desk_id: Optional[int] = None) -> str:
    """Whose search it is. A token that isn't a person's shares one identity
    with the workspace's other such tokens."""
    if user_id is not None:
        return f"user:{user_id}"
    return f"desk:{desk_id}" if desk_id is not None else f"token:{workspace_id}"


def customer_id(who: str) -> str:
    """The same for every search a person makes, and meaningless to anyone else."""
    return hmac.new(config.SECRET_KEY.encode(), f"relevan:{who}".encode(), hashlib.sha256).hexdigest()[:32]


@dataclass
class Ranking:
    query_id: str
    # Best first.
    ids: list[int] = field(default_factory=list)


def _ids(response: dict) -> list[int]:
    return [int(hit["id"].removeprefix("item-")) for hit in response["results"]]


async def rank(session: AsyncSession, workspace_id: int, query: Optional[str], who: str) -> Optional[Ranking]:
    """None when search is local, or Relevan can't be reached."""
    query = (query or "").strip()[:MAX_QUERY_CHARS]
    if not query or not relevan.enabled():
        return None
    now = datetime.utcnow()
    session_id = await session.scalar(
        select(SearchQuery.session_id)
        .where(
            SearchQuery.workspace_id == workspace_id,
            SearchQuery.searcher == who,
            SearchQuery.created_at > now - SESSION_GAP,
        )
        .order_by(SearchQuery.created_at.desc())
        .limit(1)
    )
    # Nothing is held open in the database while we wait for a reply.
    await session.commit()
    body = {
        "query": query,
        "filters": [{"field": "workspace_id", "value": str(workspace_id)}],
        "size": PAGE,
        "fields": ["workspace_id"],
        "customerId": customer_id(who),
    }
    if session_id:
        body["sessionId"] = session_id
    first = await relevan.search(body)
    if first is None:
        return None
    context = first["searchContext"]
    ranking = Ranking(context["queryId"], _ids(first))
    session.add(
        SearchQuery(
            id=ranking.query_id,
            workspace_id=workspace_id,
            searcher=who,
            session_id=context["sessionId"],
            item_ids=" ".join(map(str, ranking.ids)),
            created_at=now,
        )
    )
    await session.commit()

    body["sessionId"] = context["sessionId"]
    starts = range(PAGE, min(context["totalHits"], MAX_RESULTS), PAGE)
    for page in await asyncio.gather(*(relevan.search({**body, "from": start}) for start in starts)):
        ranking.ids += _ids(page) if page else []
    ranking.ids = list(dict.fromkeys(ranking.ids))
    return ranking


async def complete_names(workspace_id: int, text: str, limit: int) -> list[str]:
    """Names of items for what's typed so far, best first."""
    if not text.strip():
        return []
    response = await relevan.search(
        {
            "query": text.strip()[:MAX_QUERY_CHARS],
            "mode": "autocomplete",
            "filters": [{"field": "workspace_id", "value": str(workspace_id)}],
            "size": min(limit, PAGE),
            "fields": ["name"],
        },
        timeout=AUTOCOMPLETE_TIMEOUT_SECONDS,
    )
    return [hit["document"]["name"] for hit in response["results"]] if response else []


def merge(found: SearchResult, ranking: Optional[Ranking]) -> SearchResult:
    """Agents are told how sure a match is, which only our own scoring knows.
    So that decides what counts as a match, and both orders count equally
    among matches we're equally sure of."""
    if ranking is None:
        return found
    theirs = {item_id: position for position, item_id in enumerate(ranking.ids)}
    ours = {hit.id: position for position, hit in enumerate(found.matches)}

    def order(hit: Hit) -> tuple:
        votes = 1 / (60 + ours[hit.id]) + (1 / (60 + theirs[hit.id]) if hit.id in theirs else 0)
        return hit.confidence != "high", -votes, ours[hit.id]

    suggestions = found.suggestions
    if not found.matches:
        known = {hit.id: hit for hit in suggestions}
        first = [known.get(i) or Hit(i, 0.0, "low", []) for i in ranking.ids]
        suggestions = first + [hit for hit in suggestions if hit.id not in theirs]
    return SearchResult(sorted(found.matches, key=order), suggestions, found.places)


# --- Feedback ---


async def _send(body: dict) -> None:
    for wait in (*FEEDBACK_RETRY_SECONDS, None):
        try:
            return await relevan.send_feedback(body)
        except relevan.RelevanError as exc:
            if wait is None or not exc.temporary:
                logger.warning("Search feedback wasn't taken: %s", exc)
                return
        except Exception:
            logger.exception("Couldn't send search feedback")
            return
        await asyncio.sleep(wait)


def _report(query: SearchQuery, item_id: int, action: str, label: Optional[str] = None) -> None:
    body = {
        "actionName": action,
        "queryId": query.id,
        "objectId": document_id(item_id),
        "position": query.item_ids.split().index(str(item_id)),
        "sessionId": query.session_id,
        "customerId": customer_id(query.searcher),
    }
    if label:
        body["label"] = label
    # Nobody waits for this.
    task = asyncio.create_task(_send(body))
    _sending.add(task)
    task.add_done_callback(_sending.discard)


async def clicked(session: AsyncSession, workspace_id: int, who: str, query_id: str, item_id: int) -> None:
    query = await session.get(SearchQuery, query_id)
    if query is None or query.workspace_id != workspace_id or query.searcher != who:
        return
    if str(item_id) in query.item_ids.split():
        _report(query, item_id, "click")


async def _found_in(session: AsyncSession, workspace_id: int, who: str, item_id: int) -> Optional[SearchQuery]:
    """The last search that turned this item up for them, if it was recent."""
    if not relevan.enabled():
        return None
    recent = await session.scalars(
        select(SearchQuery)
        .where(
            SearchQuery.workspace_id == workspace_id,
            SearchQuery.searcher == who,
            SearchQuery.created_at > datetime.utcnow() - ACTION_WINDOW,
        )
        .order_by(SearchQuery.created_at.desc())
        .limit(20)
    )
    return next((q for q in recent if str(item_id) in q.item_ids.split()), None)


async def used(session: AsyncSession, workspace_id: int, who: str, item_id: int, label: str) -> None:
    """They checked it out, returned it or moved it, so it's what they wanted."""
    if query := await _found_in(session, workspace_id, who, item_id):
        _report(query, item_id, "conversion", label)


async def opened_by_agent(session: AsyncSession, workspace_id: int, who: str, item_id: int) -> None:
    if query := await _found_in(session, workspace_id, who, item_id):
        _report(query, item_id, "llm_judgment")
