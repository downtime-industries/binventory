"""Apps that reach a workspace over OAuth: their codes and tokens.

Tokens are random and only their hashes are stored, so disconnecting an app
takes effect on its next request.
"""

import base64
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import delete, exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import ConnectedApp, ConnectedAppToken, Membership, MembershipRole, User

ACCESS_PREFIX = "bvat_"
_PREFIXES = {"code": "bvac_", "access": ACCESS_PREFIX, "refresh": "bvrt_"}
CODE_MINUTES = 5
ACCESS_MINUTES = 60
REFRESH_DAYS = 90
# An app that never got our reply will send the same refresh token again.
REFRESH_RETRY_SECONDS = 60


class InvalidGrantError(ValueError):
    pass


@dataclass
class IssuedTokens:
    access_token: str
    refresh_token: str
    expires_in: int
    can_write: bool


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


def _add_token(session: AsyncSession, app_id: int, kind: str, lifetime: timedelta, **extra) -> str:
    token = _PREFIXES[kind] + secrets.token_urlsafe(32)
    session.add(
        ConnectedAppToken(
            app_id=app_id, kind=kind, token_hash=_hash(token), expires_at=datetime.utcnow() + lifetime, **extra
        )
    )
    return token


def _is_member():
    return exists().where(
        Membership.user_id == ConnectedApp.user_id, Membership.workspace_id == ConnectedApp.workspace_id
    )


async def _find(
    session: AsyncSession, kind: str, token: str
) -> Optional[tuple[ConnectedAppToken, ConnectedApp]]:
    """An unexpired token whose owner still belongs to the workspace."""
    stmt = (
        select(ConnectedAppToken, ConnectedApp)
        .join(ConnectedApp, ConnectedApp.id == ConnectedAppToken.app_id)
        .where(
            ConnectedAppToken.token_hash == _hash(token),
            ConnectedAppToken.kind == kind,
            ConnectedAppToken.expires_at > datetime.utcnow(),
            _is_member(),
        )
        .execution_options(populate_existing=True)
    )
    return (await session.execute(stmt)).tuples().one_or_none()


async def approve(
    session: AsyncSession,
    *,
    user_id: int,
    workspace_id: int,
    client_id: str,
    name: str,
    can_write: bool,
    redirect_uri: str,
    code_challenge: str,
) -> str:
    """Returns the one-time code the app trades for tokens."""
    app = ConnectedApp(
        user_id=user_id,
        workspace_id=workspace_id,
        client_id=client_id,
        name=name,
        can_write=can_write,
        created_at=datetime.utcnow(),
    )
    session.add(app)
    await session.flush()
    code = _add_token(
        session,
        app.id,
        "code",
        timedelta(minutes=CODE_MINUTES),
        redirect_uri=redirect_uri,
        code_challenge=code_challenge,
    )
    await session.commit()
    return code


def _verifier_matches(verifier: str, challenge: str) -> bool:
    if not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier):
        return False
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return hmac.compare_digest(digest, challenge)


async def _use_once(session: AsyncSession, token: ConnectedAppToken) -> bool:
    """False if it had been used, even by a request at the same moment."""
    stmt = (
        update(ConnectedAppToken)
        .where(ConnectedAppToken.id == token.id, ConnectedAppToken.used_at.is_(None))
        .values(used_at=datetime.utcnow())
        .execution_options(synchronize_session=False)
    )
    return (await session.execute(stmt)).rowcount == 1


async def _disconnect(session: AsyncSession, app_id: int) -> None:
    await session.execute(
        delete(ConnectedApp).where(ConnectedApp.id == app_id).execution_options(synchronize_session=False)
    )
    await session.commit()


async def _issue(session: AsyncSession, app: ConnectedApp) -> IssuedTokens:
    tokens = IssuedTokens(
        access_token=_add_token(session, app.id, "access", timedelta(minutes=ACCESS_MINUTES)),
        refresh_token=_add_token(session, app.id, "refresh", timedelta(days=REFRESH_DAYS)),
        expires_in=ACCESS_MINUTES * 60,
        can_write=app.can_write,
    )
    await session.commit()
    return tokens


async def exchange_code(
    session: AsyncSession, code: str, client_id: str, redirect_uri: Optional[str], verifier: str
) -> IssuedTokens:
    found = await _find(session, "code", code)
    if found is None:
        raise InvalidGrantError("The code is unknown or has expired.")
    token, app = found
    if (
        app.client_id != client_id
        or (redirect_uri is not None and redirect_uri != token.redirect_uri)
        or not _verifier_matches(verifier, token.code_challenge)
    ):
        raise InvalidGrantError("The code was issued for a different request.")
    if not await _use_once(session, token):
        # Someone has a copy, so whatever the first use handed out goes too.
        await _disconnect(session, app.id)
        raise InvalidGrantError("The code was already used.")
    app.connected_at = datetime.utcnow()
    await session.flush()
    await _forget_expired(session)
    return await _issue(session, app)


async def refresh(session: AsyncSession, refresh_token: str, client_id: str) -> IssuedTokens:
    found = await _find(session, "refresh", refresh_token)
    if found is None or found[1].client_id != client_id:
        raise InvalidGrantError("The refresh token is unknown or has expired.")
    token, app = found
    if not await _use_once(session, token):
        used_at = await session.scalar(select(ConnectedAppToken.used_at).where(ConnectedAppToken.id == token.id))
        if used_at is None:
            raise InvalidGrantError("The app was disconnected.")
        if used_at < datetime.utcnow() - timedelta(seconds=REFRESH_RETRY_SECONDS):
            await _disconnect(session, app.id)
            raise InvalidGrantError("The refresh token was already used.")
    return await _issue(session, app)


async def _forget_expired(session: AsyncSession) -> None:
    """Drops old tokens, then connections that have none left."""
    await session.execute(
        delete(ConnectedAppToken)
        .where(ConnectedAppToken.expires_at <= datetime.utcnow())
        .execution_options(synchronize_session=False)
    )
    await session.execute(
        delete(ConnectedApp)
        .where(~exists().where(ConnectedAppToken.app_id == ConnectedApp.id))
        .execution_options(synchronize_session=False)
    )


async def get_by_access_token(session: AsyncSession, token: str) -> Optional[ConnectedApp]:
    found = await _find(session, "access", token)
    if found is None:
        return None
    app = found[1]
    await session.execute(
        update(ConnectedApp)
        .where(ConnectedApp.id == app.id)
        .values(last_used_at=datetime.utcnow())
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return app


async def revoke_token(session: AsyncSession, token: str, client_id: str) -> None:
    """An app disconnecting itself."""
    stmt = (
        select(ConnectedApp.id)
        .join(ConnectedAppToken, ConnectedApp.id == ConnectedAppToken.app_id)
        .where(ConnectedAppToken.token_hash == _hash(token), ConnectedApp.client_id == client_id)
    )
    app_id = await session.scalar(stmt)
    if app_id is not None:
        await _disconnect(session, app_id)


def _visible_to(user_id: int, workspace_id: int):
    """Owners manage every connection to their workspace, members their own."""
    is_owner = exists().where(
        Membership.user_id == user_id,
        Membership.workspace_id == workspace_id,
        Membership.role == MembershipRole.owner,
    )
    return (
        (ConnectedApp.workspace_id == workspace_id)
        & ConnectedApp.connected_at.is_not(None)
        & (is_owner | (ConnectedApp.user_id == user_id))
    )


async def list_apps(session: AsyncSession, user_id: int, workspace_id: int) -> list[tuple[ConnectedApp, str]]:
    """Each connection, with the username of whoever made it."""
    still_works = exists().where(
        ConnectedAppToken.app_id == ConnectedApp.id, ConnectedAppToken.expires_at > datetime.utcnow()
    )
    stmt = (
        select(ConnectedApp, User.username)
        .join(User, User.id == ConnectedApp.user_id)
        .where(_visible_to(user_id, workspace_id), still_works, _is_member())
        .order_by(ConnectedApp.id)
    )
    return list((await session.execute(stmt)).tuples().all())


async def disconnect(session: AsyncSession, user_id: int, workspace_id: int, app_id: int) -> bool:
    stmt = select(ConnectedApp.id).where(ConnectedApp.id == app_id, _visible_to(user_id, workspace_id))
    if await session.scalar(stmt) is None:
        return False
    await _disconnect(session, app_id)
    return True
