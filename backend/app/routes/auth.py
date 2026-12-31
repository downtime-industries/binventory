from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.billing_handoff import create_billing_handoff_token
from ..auth.oauth import ACCESS_TOKEN_EXPIRE_MINUTES, create_access_token, get_current_user
from ..auth.throttle import WINDOW_SECONDS, client_ip, login_throttle
from ..auth.workspace import require_owner
from ..core.config import BILLING_HANDOFF_SECRET
from ..database import get_session
from ..schemas import BillingTokenOut, LoginRequest, RegisterRequest, Token
from ..services.workspaces import AuthError

router = APIRouter()


def _issue_token(username: str) -> Token:
    access_token = create_access_token(
        data={"sub": username}, expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    return Token(access_token=access_token, token_type="bearer")


@router.post("/register", response_model=Token)
async def register(
    data: RegisterRequest,
    session: AsyncSession = Depends(get_session),
):
    try:
        user = await services.workspaces.register_user(session, data.email, data.password)
    except AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _issue_token(user.username)


@router.post("/login", response_model=Token)
async def login(
    data: LoginRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    ip = client_ip(request)
    if not login_throttle.attempt(data.email, ip):
        raise HTTPException(
            status_code=429,
            detail=f"Too many attempts. Wait {WINDOW_SECONDS // 60} minutes, then try again.",
            headers={"Retry-After": str(WINDOW_SECONDS)},
        )
    try:
        user = await services.workspaces.authenticate_user(session, data.email, data.password)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    login_throttle.succeeded(data.email, ip)
    return _issue_token(user.username)


@router.get("/billing-token", response_model=BillingTokenOut)
async def billing_token(
    session: AsyncSession = Depends(get_session),
    username: str = Depends(get_current_user),
    workspace_id: int = Depends(require_owner),
):
    """A short-lived signed token proving who's logged in and which workspace
    they're paying for, for the handoff to the separate marketing/billing
    site - see auth/billing_handoff.py. Owners only: it can change the plan."""
    if not BILLING_HANDOFF_SECRET:
        raise HTTPException(status_code=501, detail="Billing is not configured for this deployment")

    user = await services.workspaces.get_or_create_user(session, username)
    if not user.email:
        raise HTTPException(status_code=400, detail="No email on file for this account")
    workspace = await services.workspaces.get_workspace(session, workspace_id)

    return BillingTokenOut(token=create_billing_handoff_token(user.email, workspace.id, workspace.name))
