"""The hosted free plan: what a workspace gets when no plan is assigned."""

import pytest

from app import imaging
from app.core import config
from app.models import Attachment
from app.services import attachments, entitlements, workspaces
from app.services.entitlements import EntitlementLimitError
from tests.image_helpers import make_jpeg


@pytest.fixture
def hosted(monkeypatch):
    monkeypatch.setattr(config, "FREE_MAX_MEMBERS", 1)
    monkeypatch.setattr(config, "FREE_STORAGE_QUOTA_BYTES", 2_000_000_000)


async def _owner(session):
    user = await workspaces.register_user(session, "owner@example.com", "long-enough-1")
    return user, (await workspaces.list_memberships(session, user.id))[0].workspace_id


async def _use_storage(session, workspace_id, item_id, size):
    session.add(
        Attachment(
            workspace_id=workspace_id, item_id=item_id, storage_key="a", thumbnail_storage_key="b",
            content_type="image/jpeg", size_bytes=size, width=1, height=1,
        )
    )
    await session.commit()


async def _set_plan(session, workspace_id):
    await entitlements.set_entitlements(
        session, workspace_id, plan_name="team", max_members=5, mcp_enabled=True, storage_quota_bytes=50_000_000_000
    )


async def test_free_plan_includes_mcp(session, workspace_id, hosted):
    effective = await entitlements.get_effective_entitlements(session, workspace_id)
    assert effective == entitlements.EffectiveEntitlements("free", 1, True, 2_000_000_000)


async def test_second_member_is_refused_until_there_is_a_plan(session, hosted):
    owner, workspace_id = await _owner(session)
    with pytest.raises(EntitlementLimitError, match="includes 1 member. Upgrade"):
        await workspaces.create_invitation(session, workspace_id, owner.id, "b@example.com")

    await _set_plan(session, workspace_id)
    invitation = await workspaces.create_invitation(session, workspace_id, owner.id, "b@example.com")

    # An invitation sent on a paid plan can't be used after it lapses.
    await entitlements.clear_entitlements(session, workspace_id)
    with pytest.raises(EntitlementLimitError):
        await workspaces.accept_invitation_as_new_user(session, invitation.token, "long-enough-1")
    assert len(await workspaces.list_members(session, workspace_id)) == 1


async def test_going_back_to_free_removes_nobody(session, hosted):
    owner, workspace_id = await _owner(session)
    await _set_plan(session, workspace_id)
    invitation = await workspaces.create_invitation(session, workspace_id, owner.id, "b@example.com")
    await workspaces.accept_invitation_as_new_user(session, invitation.token, "long-enough-1")
    await entitlements.clear_entitlements(session, workspace_id)
    assert len(await workspaces.list_members(session, workspace_id)) == 2


@pytest.mark.parametrize("room, allowed", [(-1, False), (0, True)])
async def test_storage_stops_at_the_quota(session, workspace_id, hosted, monkeypatch, tmp_path, room, allowed):
    from app.schemas import ItemCreate
    from app.services import items
    from app.storage.local import LocalStorageBackend

    monkeypatch.setattr(attachments, "get_storage_backend", lambda: LocalStorageBackend(tmp_path))
    item = await items.create_item(session, workspace_id, ItemCreate(name="Drill"))
    photo = make_jpeg()
    size = len(imaging.process_upload(photo, "image/jpeg").display_bytes)
    await _use_storage(session, workspace_id, item.id, 2_000_000_000 - size - room)

    upload = attachments.create_attachment(session, workspace_id, photo, "image/jpeg", "a.jpg", item_id=item.id)
    if allowed:
        assert (await upload).id
    else:
        with pytest.raises(EntitlementLimitError, match="storage quota"):
            await upload


async def test_self_hosted_stays_unlimited(session):
    owner, workspace_id = await _owner(session)
    for n in range(3):
        invitation = await workspaces.create_invitation(session, workspace_id, owner.id, f"m{n}@example.com")
        await workspaces.accept_invitation_as_new_user(session, invitation.token, "long-enough-1")
    effective = await entitlements.get_effective_entitlements(session, workspace_id)
    assert effective is entitlements.UNLIMITED


async def test_admin_plan_names_say_free(session, workspace_id, other_workspace_id, hosted):
    await _set_plan(session, other_workspace_id)
    names = await entitlements.get_plan_names(session, [workspace_id, other_workspace_id])
    assert names == {workspace_id: "free", other_workspace_id: "team"}
