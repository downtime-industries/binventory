from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.workspace import require_owner
from ..database import get_session
from ..models import Webhook
from ..schemas import WebhookCreate, WebhookCreated, WebhookOut, WebhookTest
from ..services.entitlements import EntitlementLimitError
from ..services.keyless import RateLimiter
from ..services.webhooks import WebhookError

router = APIRouter()

TESTS_PER_MINUTE = 10
_tests = RateLimiter(60)

WebhookId = Path(ge=1, le=2**31 - 1)


def _to_dict(webhook: Webhook) -> dict:
    fields = ("id", "url", "created_at", "last_success_at", "last_error", "last_error_at")
    return {**{field: getattr(webhook, field) for field in fields}, "events": webhook.events.split()}


@router.post("/webhooks", response_model=WebhookCreated)
async def create_webhook(
    data: WebhookCreate,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(require_owner),
):
    try:
        webhook = await services.webhooks.create_webhook(session, workspace_id, data.url, data.events)
    except WebhookError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except EntitlementLimitError as exc:
        raise HTTPException(status_code=402, detail=str(exc))
    return {**_to_dict(webhook), "secret": webhook.secret}


@router.get("/webhooks", response_model=list[WebhookOut])
async def list_webhooks(
    session: AsyncSession = Depends(get_session), workspace_id: int = Depends(require_owner)
):
    return [_to_dict(w) for w in await services.webhooks.list_webhooks(session, workspace_id)]


@router.delete("/webhooks/{webhook_id}")
async def delete_webhook(
    webhook_id: int = WebhookId,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(require_owner),
):
    if not await services.webhooks.delete_webhook(session, workspace_id, webhook_id):
        raise HTTPException(status_code=404, detail="Webhook not found")
    return {"message": "Webhook removed"}


@router.post("/webhooks/{webhook_id}/test", response_model=WebhookTest)
async def test_webhook(
    webhook_id: int = WebhookId,
    session: AsyncSession = Depends(get_session),
    workspace_id: int = Depends(require_owner),
):
    """Sends a `ping` now and says how it went."""
    webhook = await services.webhooks.get_webhook(session, workspace_id, webhook_id)
    if webhook is None:
        raise HTTPException(status_code=404, detail="Webhook not found")
    if _tests.wait_seconds(workspace_id, TESTS_PER_MINUTE):
        raise HTTPException(status_code=429, detail="Too many tests. Wait a minute, then try again.")
    _tests.record(workspace_id)
    error = await services.webhooks.send_test(session, webhook)
    return {"ok": error is None, "error": error}
