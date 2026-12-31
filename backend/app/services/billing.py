"""Asks the separate billing site to cancel plans. This app never talks to a
payment provider itself."""

import logging

import httpx

from ..auth.billing_handoff import create_billing_close_token
from ..core import config

logger = logging.getLogger(__name__)


class BillingError(RuntimeError):
    pass


async def cancel_plans(workspace_ids: list[int]) -> None:
    """Returns once nothing will be charged for these workspaces again, and
    raises BillingError if that isn't certain. Repeating it is harmless."""
    if not config.BILLING_HANDOFF_SECRET or not workspace_ids:
        return
    try:
        async with httpx.AsyncClient(timeout=30) as http:
            reply = await http.post(
                f"{config.BILLING_INTERNAL_URL}/billing/close",
                json={"token": create_billing_close_token(workspace_ids)},
            )
            reply.raise_for_status()
            if reply.json() != {"closed": True}:
                raise ValueError("unexpected reply")
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        logger.error("Couldn't cancel plans for workspaces %s: %r", workspace_ids, exc)
        raise BillingError("Couldn't reach billing") from exc
