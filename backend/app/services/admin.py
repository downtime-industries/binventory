"""Site-wide figures for the operator. Counts and account metadata only: never
return what people store, or anything that grants access."""

from datetime import datetime, time, timedelta
from typing import Optional

from sqlalchemy import func, or_, select, union
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.oauth import API_TOKEN_USERNAME
from ..models import (
    AgentEvent,
    Attachment,
    Item,
    MCPCredential,
    Membership,
    MembershipRole,
    User,
    Workspace,
    WorkspaceClaim,
)
from ..schemas.admin import (
    AdminAgentClient,
    AdminAgentPeriod,
    AdminDay,
    AdminOverview,
    AdminUser,
    AdminUserList,
    AdminWorkspace,
    AdminWorkspaceList,
)
from .entitlements import get_plan_names

CHART_DAYS = 30
AGENT_PERIODS = (7, 30)
CLIENT_LIMIT = 5

# The static API token's row in users isn't a person's account.
_IS_ACCOUNT = User.username != API_TOKEN_USERNAME


async def _scalar(session: AsyncSession, stmt) -> int:
    return (await session.execute(stmt)).scalar_one()


async def _daily(session: AsyncSession, since: datetime) -> list[AdminDay]:
    # date() gives text on SQLite and a date on Postgres, hence str() below.
    signup_day = func.date(User.created_at)
    signup_rows = await session.execute(
        select(signup_day, func.count()).where(User.created_at >= since, _IS_ACCOUNT).group_by(signup_day)
    )
    signups = {str(day): count for day, count in signup_rows}

    activity = union(
        *(
            select(func.date(column).label("day"), column.class_.workspace_id.label("workspace_id")).where(
                column >= since
            )
            for column in (Item.created_at, Item.updated_at, Attachment.created_at)
        )
    ).subquery()
    active_rows = await session.execute(select(activity.c.day, func.count()).group_by(activity.c.day))
    active = {str(day): count for day, count in active_rows}

    days = [since.date() + timedelta(days=n) for n in range(CHART_DAYS)]
    return [
        AdminDay(date=day, signups=signups.get(str(day), 0), active_workspaces=active.get(str(day), 0))
        for day in days
    ]


async def _agent_period(session: AsyncSession, now: datetime, days: int) -> AdminAgentPeriod:
    since = now - timedelta(days=days)
    rows = await session.execute(
        select(AgentEvent.kind, func.count()).where(AgentEvent.created_at >= since).group_by(AgentEvent.kind)
    )
    counts = {kind: count for kind, count in rows}
    starts = counts.get("keyless_start", 0)
    claimed_since = await _scalar(
        session,
        select(func.count())
        .select_from(WorkspaceClaim)
        .where(WorkspaceClaim.created_at >= since, WorkspaceClaim.claimed_at.is_not(None)),
    )
    return AdminAgentPeriod(
        days=days,
        keyless_starts=starts,
        claims=counts.get("claim", 0),
        expired=counts.get("expired", 0),
        claim_rate=min(1.0, claimed_since / starts) if starts else None,
    )


async def get_overview(session: AsyncSession) -> AdminOverview:
    now = datetime.utcnow()
    chart_start = datetime.combine(now.date() - timedelta(days=CHART_DAYS - 1), time.min)

    starts = func.count().label("starts")
    client_rows = await session.execute(
        select(AgentEvent.client_name, starts)
        .where(AgentEvent.kind == "keyless_start", AgentEvent.created_at >= now - timedelta(days=30))
        .group_by(AgentEvent.client_name)
        .order_by(starts.desc(), AgentEvent.client_name)
        .limit(CLIENT_LIMIT)
    )

    return AdminOverview(
        user_count=await _scalar(session, select(func.count()).select_from(User).where(_IS_ACCOUNT)),
        workspace_count=await _scalar(session, select(func.count()).select_from(Workspace)),
        item_count=await _scalar(session, select(func.count()).select_from(Item)),
        storage_bytes=await _scalar(session, select(func.coalesce(func.sum(Attachment.size_bytes), 0))),
        days=await _daily(session, chart_start),
        agent_periods=[await _agent_period(session, now, days) for days in AGENT_PERIODS],
        unclaimed_count=await _scalar(
            session,
            select(func.count())
            .select_from(WorkspaceClaim)
            .where(WorkspaceClaim.claimed_at.is_(None), WorkspaceClaim.expires_at > now),
        ),
        agent_clients=[AdminAgentClient(name=name, keyless_starts=count) for name, count in client_rows],
    )


async def list_users(
    session: AsyncSession, search: Optional[str] = None, skip: int = 0, limit: int = 25
) -> AdminUserList:
    where = [_IS_ACCOUNT]
    if search:
        where.append(
            or_(User.username.icontains(search, autoescape=True), User.email.icontains(search, autoescape=True))
        )

    workspace_count = (
        select(func.count()).where(Membership.user_id == User.id).correlate(User).scalar_subquery()
    )
    rows = await session.execute(
        select(
            User.id,
            User.username,
            User.email,
            User.created_at,
            User.password_hash.is_not(None).label("has_password"),
            workspace_count.label("workspace_count"),
        )
        .where(*where)
        .order_by(User.id.desc())
        .offset(skip)
        .limit(limit)
    )
    return AdminUserList(
        users=[
            AdminUser(
                id=row.id,
                username=row.username,
                email=row.email,
                created_at=row.created_at,
                workspace_count=row.workspace_count,
                sign_in="password" if row.has_password else "github",
            )
            for row in rows
        ],
        total=await _scalar(session, select(func.count()).select_from(User).where(*where)),
    )


async def list_workspaces(
    session: AsyncSession, search: Optional[str] = None, skip: int = 0, limit: int = 25
) -> AdminWorkspaceList:
    where = []
    if search:
        owned_by_match = (
            select(Membership.workspace_id)
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.role == MembershipRole.owner,
                or_(
                    User.username.icontains(search, autoescape=True),
                    User.email.icontains(search, autoescape=True),
                ),
            )
        )
        where.append(or_(Workspace.name.icontains(search, autoescape=True), Workspace.id.in_(owned_by_match)))

    page = (
        await session.execute(
            select(Workspace.id, Workspace.name, Workspace.created_at, WorkspaceClaim.expires_at, WorkspaceClaim.claimed_at)
            .outerjoin(WorkspaceClaim, WorkspaceClaim.workspace_id == Workspace.id)
            .where(*where)
            .order_by(Workspace.id.desc())
            .offset(skip)
            .limit(limit)
        )
    ).all()
    ids = [row.id for row in page]

    async def per_workspace(model, *columns) -> dict[int, tuple]:
        rows = await session.execute(
            select(model.workspace_id, *columns)
            .where(model.workspace_id.in_(ids))
            .group_by(model.workspace_id)
        )
        return {row[0]: tuple(row[1:]) for row in rows}

    items = await per_workspace(Item, func.count(), func.max(Item.updated_at))
    photos = await per_workspace(Attachment, func.sum(Attachment.size_bytes), func.max(Attachment.created_at))
    agents = await per_workspace(MCPCredential, func.max(MCPCredential.last_used_at))
    members = await per_workspace(Membership, func.count())
    plans = await get_plan_names(session, ids)
    owner_rows = await session.execute(
        select(Membership.workspace_id, func.coalesce(User.email, User.username))
        .join(User, User.id == Membership.user_id)
        .where(Membership.workspace_id.in_(ids), Membership.role == MembershipRole.owner)
        .order_by(Membership.user_id.desc())
    )
    # Ordered so that the earliest account wins if there are several owners.
    owners = {workspace_id: name for workspace_id, name in owner_rows}

    result = []
    for row in page:
        item_count, last_item = items.get(row.id, (0, None))
        storage_bytes, last_photo = photos.get(row.id, (0, None))
        (last_agent,) = agents.get(row.id, (None,))
        (member_count,) = members.get(row.id, (0,))
        unclaimed = row.expires_at is not None and row.claimed_at is None
        result.append(
            AdminWorkspace(
                id=row.id,
                name=row.name,
                owner=owners.get(row.id),
                member_count=member_count,
                item_count=item_count,
                storage_bytes=storage_bytes,
                plan_name=plans[row.id],
                created_at=row.created_at,
                last_activity_at=max(t for t in (row.created_at, last_item, last_photo, last_agent) if t),
                unclaimed=unclaimed,
                expires_at=row.expires_at if unclaimed else None,
            )
        )
    return AdminWorkspaceList(
        workspaces=result,
        total=await _scalar(session, select(func.count()).select_from(Workspace).where(*where)),
    )
