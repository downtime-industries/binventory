"""Webhooks: what's sent, how it's signed, retries, and where it may go."""

import hashlib
import hmac
import json
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core import config
from app.models import Webhook, WebhookDelivery
from app.schemas import ItemCreate, ItemUpdate
from app.services import entitlements, items, lending, webhooks
from app.auth import oauth_clients  # isort: skip - services has to load first
from app.services.lending import Borrower
from app.services.webhooks import DeliveryError, WebhookError

EVERYTHING = ["item.created", "item.updated", "item.deleted", "item.checked_out", "item.returned", "item.overdue"]


@pytest.fixture
def factory(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
def sent(monkeypatch):
    """Messages that were sent. Put an exception in `sent.fail` to fail them."""

    class Sent(list):
        fail = None

    calls = Sent()

    async def fake(url, secret, event, body):
        calls.append((url, event, json.loads(body)))
        if calls.fail:
            raise calls.fail

    monkeypatch.setattr(webhooks, "send", fake)
    return calls


async def _hook(session, workspace_id, events=EVERYTHING, url="https://hooks.example/a"):
    return await webhooks.create_webhook(session, workspace_id, url, events)


async def _waiting(session):
    session.expire_all()
    return await session.scalar(select(func.count()).select_from(WebhookDelivery))


async def _due_now(session):
    await session.execute(update(WebhookDelivery).values(next_attempt_at=datetime.utcnow() - timedelta(seconds=1)))
    await session.commit()


async def test_every_kind_of_change_is_sent(session, workspace_id, factory, sent):
    await _hook(session, workspace_id)
    item = await items.create_item(session, workspace_id, ItemCreate(name="Drill", area="Shop"))
    await items.update_item(session, workspace_id, item.id, ItemUpdate(name="Big drill"))
    await items.check_out_item(session, workspace_id, item.id, Borrower(name="Sam"))
    await items.check_in_item(session, workspace_id, item.id)
    await items.delete_item(session, workspace_id, item.id)
    await webhooks.send_waiting(factory)

    assert [event for _, event, _ in sent] == [
        "item.created", "item.updated", "item.checked_out", "item.returned", "item.deleted"
    ]
    bodies = [body for *_, body in sent]
    assert bodies[1]["data"]["item"]["name"] == "Big drill"
    assert bodies[2]["data"]["loan"]["borrower_name"] == "Sam"
    assert bodies[3]["data"]["loan"]["returned_at"] and bodies[3]["data"]["item"]["location"]["area"]["name"] == "Shop"
    assert len({b["id"] for b in bodies}) == 5 and {b["workspace_id"] for b in bodies} == {workspace_id}
    assert await _waiting(session) == 0
    assert (await webhooks.list_webhooks(session, workspace_id))[0].last_success_at


async def test_only_what_was_asked_for_and_only_from_that_workspace(session, workspace_id, other_workspace_id, factory, sent):
    await _hook(session, workspace_id, ["item.checked_out"])
    await items.create_item(session, workspace_id, ItemCreate(name="Quiet"))
    theirs = await items.create_item(session, other_workspace_id, ItemCreate(name="Theirs"))
    await items.check_out_item(session, other_workspace_id, theirs.id)
    await webhooks.send_waiting(factory)
    assert sent == []


async def test_nothing_is_sent_for_a_change_that_failed(session, workspace_id):
    await _hook(session, workspace_id)
    await items.create_item(session, workspace_id, ItemCreate(name="Undone"), commit=False)
    await session.rollback()
    assert await _waiting(session) == 0


async def test_retries_then_gives_up(session, workspace_id, factory, sent):
    await _hook(session, workspace_id)
    await items.create_item(session, workspace_id, ItemCreate(name="Drill"))
    sent.fail = DeliveryError("The address answered with status 500")
    await webhooks.send_waiting(factory)
    await webhooks.send_waiting(factory)
    assert len(sent) == 1  # The second turn is too soon.
    for _ in webhooks.RETRY_MINUTES:
        await _due_now(session)
        await webhooks.send_waiting(factory)
    assert len(sent) == 1 + len(webhooks.RETRY_MINUTES)
    assert len({body["id"] for *_, body in sent}) == 1
    assert await _waiting(session) == 0
    [hook] = await webhooks.list_webhooks(session, workspace_id)
    assert "500" in hook.last_error

    sent.fail = None
    await items.create_item(session, workspace_id, ItemCreate(name="Saw"))
    await webhooks.send_waiting(factory)
    session.expire_all()
    [hook] = await webhooks.list_webhooks(session, workspace_id)
    assert hook.last_error is None


async def test_one_dead_address_is_tried_once_a_turn_and_holds_up_nobody(session, workspace_id, factory, monkeypatch):
    tried = []

    async def fake(url, *_):
        tried.append(url)
        if "dead" in url:
            raise DeliveryError("Couldn't connect to the address")

    monkeypatch.setattr(webhooks, "send", fake)
    await _hook(session, workspace_id, url="https://dead.example")
    await _hook(session, workspace_id, url="https://fine.example")
    for name in "abc":
        await items.create_item(session, workspace_id, ItemCreate(name=name))
    await webhooks.send_waiting(factory)
    assert sorted(tried) == ["https://dead.example"] + ["https://fine.example"] * 3


async def test_a_refused_message_does_not_hold_up_the_rest(session, workspace_id, factory, sent):
    await _hook(session, workspace_id)
    for name in "abc":
        await items.create_item(session, workspace_id, ItemCreate(name=name))
    sent.fail = DeliveryError("The address answered with status 422", refused=True)
    await webhooks.send_waiting(factory)
    assert len(sent) == 3


async def test_old_messages_are_dropped(session, workspace_id, factory):
    await _hook(session, workspace_id)
    await items.create_item(session, workspace_id, ItemCreate(name="Drill"))
    await session.execute(update(WebhookDelivery).values(created_at=datetime.utcnow() - timedelta(days=4)))
    await session.commit()
    await webhooks._forget_old(factory)
    assert await _waiting(session) == 0


async def test_overdue_is_said_once(session, workspace_id, factory, sent):
    await _hook(session, workspace_id, ["item.overdue"])
    item = await items.create_item(session, workspace_id, ItemCreate(name="Drill"))
    await items.check_out_item(session, workspace_id, item.id, Borrower(name="Sam"))
    (await lending.get_open_loans(session, workspace_id, item.id))[0].due_on = date(2020, 1, 1)
    await session.commit()
    for _ in range(2):
        await webhooks.queue_overdue(factory)
        await webhooks.send_waiting(factory)
    [(_, event, body)] = sent
    assert event == "item.overdue" and body["data"]["loan"]["overdue"] is True


async def test_removing_a_webhook_drops_what_is_waiting(session, workspace_id, other_workspace_id):
    hook = await _hook(session, workspace_id)
    await items.create_item(session, workspace_id, ItemCreate(name="Drill"))
    assert not await webhooks.delete_webhook(session, other_workspace_id, hook.id)
    assert await webhooks.delete_webhook(session, workspace_id, hook.id)
    assert await _waiting(session) == 0


async def test_limits(session, workspace_id):
    for _ in range(webhooks.MAX_WEBHOOKS):
        await _hook(session, workspace_id)
    with pytest.raises(WebhookError):
        await _hook(session, workspace_id)
    await entitlements.set_entitlements(session, workspace_id, "none", None, False, None)
    with pytest.raises(entitlements.EntitlementLimitError):
        await _hook(session, workspace_id)


# --- Where they may go ---


@pytest.mark.parametrize(
    "url",
    ["", "hooks.example", "ftp://hooks.example", "http://hooks.example", "https://hooks.example:8443",
     "https://me:secret@hooks.example", "https://hooks.example\\@10.0.0.1/", "https://hooks.example/a b", "https:///x"],
)
def test_addresses_that_are_refused(url):
    with pytest.raises(WebhookError):
        webhooks.check_url(url)


@pytest.mark.parametrize(
    "address", ["127.0.0.1", "10.0.0.5", "172.18.0.2", "192.168.1.9", "169.254.169.254", "::1", "::ffff:10.0.0.5", "fd00::1"]
)
async def test_never_reaches_a_private_network(monkeypatch, address):
    async def resolve(_host):
        return ["93.184.216.34", address]

    monkeypatch.setattr(oauth_clients, "_resolve", resolve)
    with pytest.raises(DeliveryError, match="public internet"):
        await webhooks.send("https://hooks.example/a", "s", "ping", "{}")


async def test_connects_to_the_address_that_was_checked(monkeypatch):
    async def resolve(_host):
        return ["93.184.216.34"]

    monkeypatch.setattr(oauth_clients, "_resolve", resolve)
    target, headers, extensions = await webhooks._target("https://hooks.example/a?b=1")
    assert target == "https://93.184.216.34/a?b=1"
    assert headers == {"Host": "hooks.example"} and extensions == {"sni_hostname": "hooks.example"}


# --- Over a real connection ---


@pytest.fixture
def receiver():
    """A real server that keeps what it got and answers with `status`."""
    got = []

    class Handler(BaseHTTPRequestHandler):
        status = 200

        def do_POST(self):
            got.append((dict(self.headers), self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(Handler.status)
            self.send_header("Location", "/elsewhere")
            self.end_headers()

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/in", got, Handler
    server.shutdown()
    server.server_close()


async def test_signature_can_be_checked_by_the_receiver(session, workspace_id, factory, receiver, monkeypatch):
    url, got, _ = receiver
    monkeypatch.setattr(config, "WEBHOOK_ALLOW_PRIVATE", True)
    hook = await _hook(session, workspace_id, url=url)
    await items.create_item(session, workspace_id, ItemCreate(name="Émile's drill"))
    await webhooks.send_waiting(factory)
    [(headers, body)] = got
    parts = dict(p.split("=") for p in headers["Binventory-Signature"].split(","))
    expected = hmac.new(hook.secret.encode(), f"{parts['t']}.".encode() + body, hashlib.sha256).hexdigest()
    assert parts["v1"] == expected and headers["Binventory-Event"] == "item.created"
    assert json.loads(body)["data"]["item"]["name"] == "Émile's drill"


async def test_a_test_message_reports_what_happened(session, workspace_id, receiver, monkeypatch):
    url, got, handler = receiver
    monkeypatch.setattr(config, "WEBHOOK_ALLOW_PRIVATE", True)
    hook = await _hook(session, workspace_id, url=url)
    assert await webhooks.send_test(session, hook) is None
    # A redirect isn't followed: it could lead somewhere that wasn't checked.
    handler.status = 302
    assert "302" in await webhooks.send_test(session, hook)
    assert len(got) == 2
    monkeypatch.setattr(config, "WEBHOOK_ALLOW_PRIVATE", False)
    assert "https://" in await webhooks.send_test(session, hook) and len(got) == 2


async def test_the_background_task_sends(session, workspace_id, factory, sent):
    import asyncio

    await _hook(session, workspace_id)
    await items.create_item(session, workspace_id, ItemCreate(name="Drill"))
    async with webhooks.delivery_task(factory):
        for _ in range(100):
            if sent:
                break
            await asyncio.sleep(0.05)
    assert len(sent) == 1


async def test_webhook_rows_are_kept_apart(session, workspace_id, other_workspace_id):
    hook = await _hook(session, workspace_id)
    assert await webhooks.get_webhook(session, other_workspace_id, hook.id) is None
    assert (await session.scalar(select(func.count()).select_from(Webhook))) == 1
