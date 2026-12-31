"""Telling other services when something in a workspace changes.

A message is saved in the same transaction as the change, so neither can
happen without the other, and a background task sends it. One can arrive
twice, so each has an id that stays the same between attempts.
"""

import asyncio
import hashlib
import hmac
import json
import logging
import secrets
import time
import uuid
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Optional
from urllib.parse import urlsplit

import httpx
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import oauth_clients
from ..core import config
from ..models import Webhook, WebhookDelivery
from ..schemas import ItemOut, LoanOut
from .entitlements import EntitlementLimitError, get_effective_entitlements

logger = logging.getLogger(__name__)

MAX_WEBHOOKS = 10
TIMEOUT_SECONDS = 10
POLL_SECONDS = 5
OVERDUE_CHECK_SECONDS = 600
WEBHOOKS_AT_ONCE = 20
MESSAGES_PER_TURN = 20
# How long to wait after each failed attempt. After the last one we give up.
RETRY_MINUTES = (1, 5, 30, 120, 720)
MAX_AGE = timedelta(days=3)


class WebhookError(ValueError):
    pass


class DeliveryError(Exception):
    """Shown to the owner. `refused` means the address answered, but not with
    success, so others waiting for it may still get through."""

    def __init__(self, message: str, refused: bool = False):
        super().__init__(message)
        self.refused = refused


# --- Managing them ---


def check_url(url: str) -> str:
    url = url.strip()
    try:
        parts = oauth_clients._split(url)
    except oauth_clients.ClientError:
        parts = None
    if parts is None or parts.scheme not in ("http", "https"):
        raise WebhookError("Enter a full web address starting with https://, with no username or password in it")
    if not config.WEBHOOK_ALLOW_PRIVATE and (parts.scheme != "https" or parts.port not in (None, 443)):
        raise WebhookError("The address must start with https:// and use the usual port")
    return url


async def create_webhook(session: AsyncSession, workspace_id: int, url: str, events: list[str]) -> Webhook:
    effective = await get_effective_entitlements(session, workspace_id)
    if not effective.mcp_enabled:
        raise EntitlementLimitError("Connecting other services isn't included in this workspace's current plan.")
    url = check_url(url)
    count = await session.scalar(
        select(func.count()).select_from(Webhook).where(Webhook.workspace_id == workspace_id)
    )
    if count >= MAX_WEBHOOKS:
        raise WebhookError(f"A workspace can have up to {MAX_WEBHOOKS} webhooks. Remove one first.")
    webhook = Webhook(
        workspace_id=workspace_id,
        url=url,
        events=" ".join(dict.fromkeys(events)),
        secret="whsec_" + secrets.token_urlsafe(32),
        created_at=datetime.utcnow(),
    )
    session.add(webhook)
    await session.commit()
    return webhook


async def list_webhooks(session: AsyncSession, workspace_id: int) -> list[Webhook]:
    stmt = select(Webhook).where(Webhook.workspace_id == workspace_id).order_by(Webhook.id)
    return list((await session.scalars(stmt)).all())


async def get_webhook(session: AsyncSession, workspace_id: int, webhook_id: int) -> Optional[Webhook]:
    return await session.scalar(
        select(Webhook).where(Webhook.id == webhook_id, Webhook.workspace_id == workspace_id)
    )


async def delete_webhook(session: AsyncSession, workspace_id: int, webhook_id: int) -> bool:
    webhook = await get_webhook(session, workspace_id, webhook_id)
    if webhook is None:
        return False
    await session.delete(webhook)
    await session.commit()
    return True


# --- Queueing ---


def _message(event: str, workspace_id: int, data: dict) -> str:
    return json.dumps(
        {
            "id": f"evt_{uuid.uuid4().hex}",
            "event": event,
            "created_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
            "workspace_id": workspace_id,
            "data": data,
        }
    )


async def queue(
    session: AsyncSession, workspace_id: int, event: str, item: ItemOut, loan: Optional[LoanOut] = None
) -> None:
    """Adds the messages to the caller's transaction. Doesn't commit."""
    webhooks = [w for w in await list_webhooks(session, workspace_id) if event in w.events.split()]
    if not webhooks:
        return
    data = {"item": item.model_dump(mode="json")}
    if loan is not None:
        data["loan"] = loan.model_dump(mode="json", exclude={"mine"})
    body, now = _message(event, workspace_id, data), datetime.utcnow()
    for webhook in webhooks:
        session.add(
            WebhookDelivery(webhook_id=webhook.id, event=event, body=body, created_at=now, next_attempt_at=now)
        )


# --- Sending ---


def sign(secret: str, timestamp: int, body: str) -> str:
    return hmac.new(secret.encode(), f"{timestamp}.{body}".encode(), hashlib.sha256).hexdigest()


async def _target(url: str) -> tuple[str, dict, dict]:
    """The address to connect to, with the headers and extensions it needs.

    Anyone with a workspace can make us send here, so unless the operator
    allows it, it must never reach our own network: every address the name has
    must be public, and we connect to the one we checked instead of looking
    the name up again."""
    if config.WEBHOOK_ALLOW_PRIVATE:
        return url, {}, {}
    parts = urlsplit(url)
    addresses = await oauth_clients._resolve(parts.hostname)
    if not addresses or not all(oauth_clients.is_public_address(a) for a in addresses):
        raise DeliveryError("The address isn't on the public internet")
    address = next((a for a in addresses if ":" not in a), f"[{addresses[0]}]")
    target = f"https://{address}{parts.path or '/'}" + (f"?{parts.query}" if parts.query else "")
    # The certificate still has to be for the name, not the address.
    return target, {"Host": parts.hostname}, {"sni_hostname": parts.hostname}


async def send(url: str, secret: str, event: str, body: str) -> None:
    """Raises DeliveryError unless the reply is a 2xx."""
    timestamp = int(time.time())
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            target, headers, extensions = await _target(check_url(url))
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=TIMEOUT_SECONDS) as http:
                # Streamed so that a huge reply is never read.
                async with http.stream(
                    "POST",
                    target,
                    content=body.encode(),
                    headers={
                        **headers,
                        "Content-Type": "application/json",
                        "User-Agent": "Binventory-Webhooks",
                        "Binventory-Event": event,
                        "Binventory-Signature": f"t={timestamp},v1={sign(secret, timestamp, body)}",
                    },
                    extensions=extensions,
                ) as response:
                    status = response.status_code
    except WebhookError as exc:
        raise DeliveryError(str(exc))
    except TimeoutError:
        raise DeliveryError(f"No answer within {TIMEOUT_SECONDS} seconds")
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError):
        raise DeliveryError("Couldn't connect to the address")
    if not 200 <= status < 300:
        raise DeliveryError(f"The address answered with status {status}", refused=status < 500 and status != 429)


def _record(webhook: Webhook, error: Optional[DeliveryError]) -> None:
    now = datetime.utcnow()
    if error is None:
        webhook.last_success_at, webhook.last_error, webhook.last_error_at = now, None, None
    else:
        webhook.last_error, webhook.last_error_at = str(error), now


async def send_test(session: AsyncSession, webhook: Webhook) -> Optional[str]:
    """Sends a message now. Returns what went wrong, or None."""
    try:
        await send(webhook.url, webhook.secret, "ping", _message("ping", webhook.workspace_id, {}))
        error = None
    except DeliveryError as exc:
        error = exc
    _record(webhook, error)
    await session.commit()
    return error and str(error)


async def _send_waiting(session_factory, webhook_id: int, delivery_ids: list[int]) -> None:
    async with session_factory() as session:
        for delivery_id in delivery_ids:
            webhook = await session.get(Webhook, webhook_id, populate_existing=True)
            delivery = await session.get(WebhookDelivery, delivery_id)
            if webhook is None or delivery is None:
                return
            url, secret, event, body = webhook.url, webhook.secret, delivery.event, delivery.body
            # Nothing is held open in the database while we wait for a reply.
            await session.commit()
            try:
                await send(url, secret, event, body)
                error = None
            except DeliveryError as exc:
                error = exc

            # It may have been removed in the meantime.
            webhook = await session.get(Webhook, webhook_id, populate_existing=True)
            if webhook is None:
                return
            _record(webhook, error)
            if error is None or delivery.attempts >= len(RETRY_MINUTES):
                await session.delete(delivery)
            else:
                delivery.next_attempt_at = datetime.utcnow() + timedelta(minutes=RETRY_MINUTES[delivery.attempts])
                delivery.attempts += 1
            if error is not None and not error.refused:
                # It's down, so the rest can wait a minute instead of each
                # finding that out for itself.
                now = datetime.utcnow()
                await session.flush()
                await session.execute(
                    update(WebhookDelivery)
                    .where(WebhookDelivery.webhook_id == webhook_id, WebhookDelivery.next_attempt_at <= now)
                    .values(next_attempt_at=now + timedelta(minutes=1))
                    .execution_options(synchronize_session=False)
                )
                await session.commit()
                return
            await session.commit()


async def send_waiting(session_factory) -> None:
    """One turn: a batch for each webhook with something waiting."""
    now = datetime.utcnow()
    waiting: dict[int, list[int]] = defaultdict(list)
    async with session_factory() as session:
        stmt = (
            select(WebhookDelivery.webhook_id)
            .where(WebhookDelivery.next_attempt_at <= now)
            .group_by(WebhookDelivery.webhook_id)
            .order_by(func.min(WebhookDelivery.next_attempt_at))
            .limit(WEBHOOKS_AT_ONCE)
        )
        for webhook_id in (await session.scalars(stmt)).all():
            messages = (
                select(WebhookDelivery.id)
                .where(WebhookDelivery.webhook_id == webhook_id, WebhookDelivery.next_attempt_at <= now)
                .order_by(WebhookDelivery.id)
                .limit(MESSAGES_PER_TURN)
            )
            waiting[webhook_id] = list((await session.scalars(messages)).all())
    results = await asyncio.gather(
        *(_send_waiting(session_factory, webhook_id, ids) for webhook_id, ids in waiting.items()),
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, Exception):
            logger.error("Couldn't send a webhook's messages", exc_info=result)


async def _forget_old(session_factory) -> None:
    async with session_factory() as session:
        await session.execute(
            delete(WebhookDelivery)
            .where(WebhookDelivery.created_at < datetime.utcnow() - MAX_AGE)
            .execution_options(synchronize_session=False)
        )
        await session.commit()


async def queue_overdue(session_factory) -> None:
    """Says once for each loan that it's overdue."""
    # Imported here because the items service imports this one.
    from . import items, lending

    async with session_factory() as session:
        while loans := await lending.newly_overdue(session):
            for loan in loans:
                loan.overdue_sent_at = datetime.utcnow()
                item = await items.get_item(session, loan.workspace_id, loan.item_id)
                if item is not None:
                    await queue(session, loan.workspace_id, "item.overdue", item, lending.to_loan_out(loan))
            await session.commit()


async def _run_forever(session_factory) -> None:
    next_check = 0.0
    while True:
        try:
            if time.monotonic() >= next_check:
                next_check = time.monotonic() + OVERDUE_CHECK_SECONDS
                await queue_overdue(session_factory)
                await _forget_old(session_factory)
            await send_waiting(session_factory)
        except Exception:
            logger.exception("Couldn't send webhooks; trying again shortly")
        await asyncio.sleep(POLL_SECONDS)


@asynccontextmanager
async def delivery_task(session_factory):
    task = asyncio.create_task(_run_forever(session_factory))
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
