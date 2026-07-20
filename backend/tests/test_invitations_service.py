from datetime import datetime, timedelta

import pytest

from app.models import MembershipRole
from app.services import entitlements as entitlements_service
from app.services import workspaces as workspaces_service
from app.services.entitlements import EntitlementLimitError
from app.services.workspaces import AuthError


async def _register(session, email, password="correct-horse-1"):
    return await workspaces_service.register_user(session, email, password)


async def test_create_and_accept_invitation_as_new_user(session, workspace_id):
    owner = await _register(session, "alice@example.com")
    invitation = await workspaces_service.create_invitation(
        session, workspace_id, owner.id, "carol@example.com"
    )
    assert invitation.role == MembershipRole.member
    assert workspaces_service.invitation_is_valid(invitation)

    new_user = await workspaces_service.accept_invitation_as_new_user(
        session, invitation.token, "carols-secret-1"
    )
    assert new_user.email == "carol@example.com"

    membership = await workspaces_service.get_membership(session, new_user.id, workspace_id)
    assert membership is not None
    assert membership.role == MembershipRole.member


async def test_accept_invitation_as_new_user_rejects_existing_email(session, workspace_id):
    owner = await _register(session, "alice@example.com")
    await _register(session, "carol@example.com")  # already has an account

    invitation = await workspaces_service.create_invitation(
        session, workspace_id, owner.id, "carol@example.com"
    )
    with pytest.raises(AuthError):
        await workspaces_service.accept_invitation_as_new_user(session, invitation.token, "whatever-1")


async def test_accept_invitation_as_current_user_attaches_existing_account(session, workspace_id):
    owner = await _register(session, "alice@example.com")
    bob = await _register(session, "bob@example.com")  # owns a different workspace

    invitation = await workspaces_service.create_invitation(session, workspace_id, owner.id, "bob@example.com")
    membership = await workspaces_service.accept_invitation_as_current_user(session, invitation.token, bob)

    assert membership.workspace_id == workspace_id
    assert membership.role == MembershipRole.member

    memberships = await workspaces_service.list_memberships(session, bob.id)
    workspace_ids = {m.workspace_id for m in memberships}
    assert workspace_id in workspace_ids
    assert len(memberships) == 2  # bob's own workspace + the one he joined


async def test_accept_invitation_twice_is_idempotent_for_current_user(session, workspace_id):
    owner = await _register(session, "alice@example.com")
    bob = await _register(session, "bob@example.com")

    invitation = await workspaces_service.create_invitation(session, workspace_id, owner.id, "bob@example.com")
    await workspaces_service.accept_invitation_as_current_user(session, invitation.token, bob)
    # Same invitation, accepted again - must not raise or duplicate the membership.
    await workspaces_service.accept_invitation_as_current_user(session, invitation.token, bob)

    memberships = await workspaces_service.list_memberships(session, bob.id)
    assert len([m for m in memberships if m.workspace_id == workspace_id]) == 1


async def test_accept_invitation_rejects_expired_token(session, workspace_id):
    owner = await _register(session, "alice@example.com")
    invitation = await workspaces_service.create_invitation(session, workspace_id, owner.id, "carol@example.com")
    invitation.expires_at = datetime.utcnow() - timedelta(days=1)
    await session.commit()

    with pytest.raises(AuthError):
        await workspaces_service.accept_invitation_as_new_user(session, invitation.token, "whatever-1")


async def test_accept_invitation_rejects_already_accepted_token(session, workspace_id):
    owner = await _register(session, "alice@example.com")
    invitation = await workspaces_service.create_invitation(session, workspace_id, owner.id, "carol@example.com")
    await workspaces_service.accept_invitation_as_new_user(session, invitation.token, "carols-secret-1")

    with pytest.raises(AuthError):
        await workspaces_service.accept_invitation_as_new_user(session, invitation.token, "different-pw-1")


async def test_accept_invitation_rejects_unknown_token(session):
    assert await workspaces_service.get_invitation_by_token(session, "not-a-real-token") is None


async def test_list_members_and_remove_member(session, workspace_id):
    owner = await _register(session, "alice@example.com")
    invitation = await workspaces_service.create_invitation(session, workspace_id, owner.id, "carol@example.com")
    carol = await workspaces_service.accept_invitation_as_new_user(session, invitation.token, "carols-secret-1")

    members = await workspaces_service.list_members(session, workspace_id)
    assert {m.user_id for m in members} == {owner.id, carol.id}

    removed = await workspaces_service.remove_member(session, workspace_id, carol.id)
    assert removed is True

    members = await workspaces_service.list_members(session, workspace_id)
    assert {m.user_id for m in members} == {owner.id}


async def test_remove_member_rejects_removing_last_owner(session, workspace_id):
    owner = await _register(session, "alice@example.com")
    with pytest.raises(AuthError):
        await workspaces_service.remove_member(session, workspace_id, owner.id)


async def test_remove_member_not_found_returns_false(session, workspace_id):
    await _register(session, "alice@example.com")
    assert await workspaces_service.remove_member(session, workspace_id, 999999) is False


# --- Entitlement enforcement (Phase 8) ---


async def _set_max_members(session, workspace_id, max_members):
    await entitlements_service.set_entitlements(
        session,
        workspace_id,
        plan_name="solo",
        max_members=max_members,
        mcp_enabled=True,
        storage_quota_bytes=None,
    )


async def test_create_invitation_rejects_when_at_member_limit(session, workspace_id):
    owner = await _register(session, "alice@example.com")
    invitation = await workspaces_service.create_invitation(session, workspace_id, owner.id, "carol@example.com")
    await workspaces_service.accept_invitation_as_new_user(session, invitation.token, "carols-secret-1")

    await _set_max_members(session, workspace_id, 1)

    with pytest.raises(EntitlementLimitError):
        await workspaces_service.create_invitation(session, workspace_id, owner.id, "dave@example.com")


async def test_create_invitation_allowed_when_below_limit(session, workspace_id):
    owner = await _register(session, "alice@example.com")
    await _set_max_members(session, workspace_id, 5)

    invitation = await workspaces_service.create_invitation(session, workspace_id, owner.id, "carol@example.com")
    assert invitation is not None


async def test_accept_invitation_as_new_user_rejects_when_at_member_limit(session, workspace_id):
    owner = await _register(session, "alice@example.com")  # bootstraps in as workspace_id's owner - 1 slot used
    invitation1 = await workspaces_service.create_invitation(session, workspace_id, owner.id, "carol@example.com")
    invitation2 = await workspaces_service.create_invitation(session, workspace_id, owner.id, "dave@example.com")

    await _set_max_members(session, workspace_id, 2)  # room for owner + carol, not owner + carol + dave
    await workspaces_service.accept_invitation_as_new_user(session, invitation1.token, "carols-secret-1")

    with pytest.raises(EntitlementLimitError):
        await workspaces_service.accept_invitation_as_new_user(session, invitation2.token, "daves-secret-1")

    assert await workspaces_service.get_user_by_email(session, "dave@example.com") is None


async def test_accept_invitation_as_current_user_rejects_when_at_member_limit(session, workspace_id):
    owner = await _register(session, "alice@example.com")  # bootstraps in as workspace_id's owner - 1 slot used
    bob = await _register(session, "bob@example.com")
    invitation1 = await workspaces_service.create_invitation(session, workspace_id, owner.id, "carol@example.com")
    invitation2 = await workspaces_service.create_invitation(session, workspace_id, owner.id, "bob-invite@example.com")

    await _set_max_members(session, workspace_id, 2)  # room for owner + carol, not owner + carol + bob
    await workspaces_service.accept_invitation_as_new_user(session, invitation1.token, "carols-secret-1")

    with pytest.raises(EntitlementLimitError):
        await workspaces_service.accept_invitation_as_current_user(session, invitation2.token, bob)

    memberships = await workspaces_service.list_memberships(session, bob.id)
    assert workspace_id not in {m.workspace_id for m in memberships}


async def test_accept_invitation_twice_is_idempotent_even_at_member_limit(session, workspace_id):
    owner = await _register(session, "alice@example.com")  # bootstraps in as workspace_id's owner - 1 slot used
    bob = await _register(session, "bob@example.com")
    invitation = await workspaces_service.create_invitation(session, workspace_id, owner.id, "bob@example.com")

    await _set_max_members(session, workspace_id, 2)  # room for owner + bob
    await workspaces_service.accept_invitation_as_current_user(session, invitation.token, bob)
    # Now at the cap - re-accepting the SAME invitation must still no-op,
    # not raise, since the already-a-member short-circuit takes priority.
    await workspaces_service.accept_invitation_as_current_user(session, invitation.token, bob)

    memberships = await workspaces_service.list_memberships(session, bob.id)
    assert len([m for m in memberships if m.workspace_id == workspace_id]) == 1


async def test_accept_invitation_succeeds_after_limit_raised(session, workspace_id):
    owner = await _register(session, "alice@example.com")  # bootstraps in as workspace_id's owner - 1 slot used
    invitation1 = await workspaces_service.create_invitation(session, workspace_id, owner.id, "carol@example.com")
    invitation2 = await workspaces_service.create_invitation(session, workspace_id, owner.id, "dave@example.com")

    await _set_max_members(session, workspace_id, 2)  # room for owner + carol, not owner + carol + dave
    await workspaces_service.accept_invitation_as_new_user(session, invitation1.token, "carols-secret-1")

    with pytest.raises(EntitlementLimitError):
        await workspaces_service.accept_invitation_as_new_user(session, invitation2.token, "daves-secret-1")

    # Raise the cap - the same still-valid invitation now succeeds, proving
    # the check is live rather than decided/cached at invite-creation time.
    await _set_max_members(session, workspace_id, 5)
    dave = await workspaces_service.accept_invitation_as_new_user(session, invitation2.token, "daves-secret-1")
    assert dave.email == "dave@example.com"


async def test_create_invitation_allowed_after_removing_member_frees_slot(session, workspace_id):
    owner = await _register(session, "alice@example.com")  # bootstraps in as workspace_id's owner - 1 slot used
    invitation = await workspaces_service.create_invitation(session, workspace_id, owner.id, "carol@example.com")
    carol = await workspaces_service.accept_invitation_as_new_user(session, invitation.token, "carols-secret-1")

    await _set_max_members(session, workspace_id, 2)  # owner + carol now exactly fill it
    with pytest.raises(EntitlementLimitError):
        await workspaces_service.create_invitation(session, workspace_id, owner.id, "dave@example.com")

    await workspaces_service.remove_member(session, workspace_id, carol.id)
    invitation2 = await workspaces_service.create_invitation(session, workspace_id, owner.id, "dave@example.com")
    assert invitation2 is not None
