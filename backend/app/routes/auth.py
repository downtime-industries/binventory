from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth.billing_handoff import create_billing_handoff_token
from ..auth.confirm import confirm_code, too_many_attempts
from ..auth.oauth import create_session_token, get_current_user
from ..auth.throttle import client_ip, login_throttle
from ..auth.workspace import require_owner
from ..core.config import BILLING_HANDOFF_SECRET
from ..database import get_session
from ..models import User
from ..schemas import BillingTokenOut, LoginRequest, RegisterRequest, Token
from ..services.workspaces import AuthError

router = APIRouter()


def _issue_token(user: User) -> Token:
    return Token(access_token=create_session_token(user), token_type="bearer")


@router.post("/register", response_model=Token)
async def register(
    data: RegisterRequest,
    session: AsyncSession = Depends(get_session),
):
    try:
        user = await services.workspaces.register_user(session, data.email, data.password)
    except AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _issue_token(user)


@router.post("/login", response_model=Token)
async def login(
    data: LoginRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    ip = client_ip(request)
    if not login_throttle.attempt(data.email, ip):
        raise too_many_attempts()
    try:
        user = await services.workspaces.authenticate_user(session, data.email, data.password)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
    if user.totp_secret:
        # Still counted as an attempt until the code is right too.
        if not data.code.strip():
            raise HTTPException(status_code=403, detail="Enter the code from your authenticator app.")
        if not await confirm_code(session, user, data.code):
            raise HTTPException(status_code=401, detail="That code isn't right, or it was already used.")
    login_throttle.succeeded(data.email, ip)
    return _issue_token(user)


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
