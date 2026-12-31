"""An account's password and second factor. Changing either signs the account
out everywhere, because sessions are tied to both (see auth/oauth.py)."""

from typing import Optional

from sqlalchemy import or_, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import two_factor
from ..auth.password import hash_password
from ..models import User

MIN_PASSWORD_LENGTH = 8


class SecurityError(ValueError):
    """User-facing: what they entered can't be accepted."""


async def use_code(session: AsyncSession, user: User, code: str) -> bool:
    """Accepts a code from the app, or a recovery code. Each works once, even
    for two sign-ins at the same moment."""
    step = two_factor.matching_step(user.totp_secret, code) if user.totp_secret else None
    if step is not None:
        change = (
            update(User)
            .where(User.id == user.id, or_(User.totp_last_step.is_(None), User.totp_last_step < step))
            .values(totp_last_step=step)
        )
    else:
        stored = user.recovery_codes or ""
        used = two_factor.recovery_hash(code)
        if used not in stored.split():
            return False
        left = " ".join(h for h in stored.split() if h != used)
        change = update(User).where(User.id == user.id, User.recovery_codes == stored).values(recovery_codes=left)
    accepted = (await session.execute(change.execution_options(synchronize_session=False))).rowcount == 1
    await session.commit()
    await session.refresh(user)
    return accepted


async def turn_on_two_factor(session: AsyncSession, user: User, secret: str, code: str) -> list[str]:
    """Returns the recovery codes, which can't be shown again."""
    if user.totp_secret:
        raise SecurityError("Two-factor sign-in is already on.")
    step = two_factor.matching_step(secret, code) if two_factor.is_secret(secret) else None
    if step is None:
        raise SecurityError("That code isn't right. Check that your phone's clock is correct, then try the newest code.")
    codes = two_factor.new_recovery_codes()
    user.totp_secret = secret
    user.totp_last_step = step
    user.recovery_codes = " ".join(two_factor.recovery_hash(c) for c in codes)
    await session.commit()
    return codes


async def turn_off_two_factor(session: AsyncSession, user: User) -> None:
    user.totp_secret = user.totp_last_step = user.recovery_codes = None
    await session.commit()


async def set_password(session: AsyncSession, user: User, password: str, forget_two_factor: bool = False) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise SecurityError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    user.password_hash = hash_password(password)
    if forget_two_factor:
        user.totp_secret = user.totp_last_step = user.recovery_codes = None
    await session.commit()


def recovery_codes_left(user: Optional[User]) -> int:
    return len((user.recovery_codes or "").split()) if user else 0
