from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .. import services
from ..auth import two_factor
from ..auth.confirm import confirm_code, confirm_password, current_account
from ..auth.oauth import create_session_token
from ..database import get_session
from ..models import User
from ..schemas import (
    PasswordChange,
    PasswordConfirm,
    Token,
    TwoFactorOff,
    TwoFactorOn,
    TwoFactorResult,
    TwoFactorSetup,
)
from ..services.security import SecurityError

router = APIRouter()


def _token(user: User) -> Token:
    return Token(access_token=create_session_token(user), token_type="bearer")


@router.post("/me/password", response_model=Token)
async def change_password(
    data: PasswordChange,
    request: Request,
    user: User = Depends(current_account),
    session: AsyncSession = Depends(get_session),
):
    """Signs out every other session."""
    confirm_password(user, data.password, request)
    try:
        await services.security.set_password(session, user, data.new_password)
    except SecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return _token(user)


@router.post("/me/two-factor/setup", response_model=TwoFactorSetup)
async def set_up_two_factor(data: PasswordConfirm, request: Request, user: User = Depends(current_account)):
    """A new secret to scan. Nothing is saved until a code from it comes back."""
    confirm_password(user, data.password, request)
    secret = two_factor.new_secret()
    return TwoFactorSetup(secret=secret, qr=two_factor.qr_image(two_factor.setup_uri(secret, user.username)))


@router.post("/me/two-factor", response_model=TwoFactorResult)
async def turn_on_two_factor(
    data: TwoFactorOn,
    request: Request,
    user: User = Depends(current_account),
    session: AsyncSession = Depends(get_session),
):
    confirm_password(user, data.password, request)
    try:
        codes = await services.security.turn_on_two_factor(session, user, data.secret, data.code)
    except SecurityError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return TwoFactorResult(access_token=create_session_token(user), recovery_codes=codes)


@router.post("/me/two-factor/off", response_model=Token)
async def turn_off_two_factor(
    data: TwoFactorOff,
    request: Request,
    user: User = Depends(current_account),
    session: AsyncSession = Depends(get_session),
):
    confirm_password(user, data.password, request)
    if not await confirm_code(session, user, data.code):
        raise HTTPException(status_code=400, detail="That code isn't right.")
    await services.security.turn_off_two_factor(session, user)
    return _token(user)
