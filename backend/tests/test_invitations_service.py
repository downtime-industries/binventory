from datetime import datetime, timedelta

import pytest

from app.models import MembershipRole
from app.services import workspaces as workspaces_service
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
