import pytest

from app.models import MembershipRole
from app.services import workspaces as workspaces_service
from app.services.workspaces import AuthError


async def test_register_bootstraps_sole_unclaimed_workspace(session, workspace_id):
    """workspace_id fixture creates one workspace with zero members - the
    exact "fresh self-hosted install" signal register_user looks for."""
    user = await workspaces_service.register_user(session, "alice@example.com", "correct-horse-1")

    memberships = await workspaces_service.list_memberships(session, user.id)
    assert len(memberships) == 1
    assert memberships[0].workspace_id == workspace_id
    assert memberships[0].role == MembershipRole.owner


async def test_second_registrant_gets_their_own_workspace_not_the_first_users(session, workspace_id):
    """Regression test for the real bug this phase fixed: a second
    self-service registrant must NOT become a co-owner of the first
    person's already-claimed workspace."""
    alice = await workspaces_service.register_user(session, "alice@example.com", "correct-horse-1")
    bob = await workspaces_service.register_user(session, "bob@example.com", "another-secret-1")

    alice_memberships = await workspaces_service.list_memberships(session, alice.id)
    bob_memberships = await workspaces_service.list_memberships(session, bob.id)

    assert alice_memberships[0].workspace_id == workspace_id
    assert bob_memberships[0].workspace_id != workspace_id
    assert bob_memberships[0].role == MembershipRole.owner
    assert len(bob_memberships) == 1


async def test_register_with_no_workspaces_at_all_creates_one(session):
    user = await workspaces_service.register_user(session, "alice@example.com", "correct-horse-1")
    memberships = await workspaces_service.list_memberships(session, user.id)
    assert len(memberships) == 1
    assert memberships[0].role == MembershipRole.owner


async def test_register_rejects_duplicate_email(session):
    await workspaces_service.register_user(session, "alice@example.com", "correct-horse-1")
    with pytest.raises(AuthError):
        await workspaces_service.register_user(session, "alice@example.com", "different-pw-1")


async def test_register_rejects_weak_password(session):
    with pytest.raises(AuthError):
        await workspaces_service.register_user(session, "alice@example.com", "short")


async def test_register_rejects_invalid_email(session):
    with pytest.raises(AuthError):
        await workspaces_service.register_user(session, "not-an-email", "correct-horse-1")


async def test_authenticate_user_succeeds_with_correct_password(session):
    await workspaces_service.register_user(session, "alice@example.com", "correct-horse-1")
    user = await workspaces_service.authenticate_user(session, "alice@example.com", "correct-horse-1")
    assert user.email == "alice@example.com"


async def test_authenticate_user_rejects_wrong_password(session):
    await workspaces_service.register_user(session, "alice@example.com", "correct-horse-1")
    with pytest.raises(AuthError):
        await workspaces_service.authenticate_user(session, "alice@example.com", "wrong-password")


async def test_authenticate_user_rejects_unknown_email(session):
    with pytest.raises(AuthError):
        await workspaces_service.authenticate_user(session, "nobody@example.com", "whatever-1")


async def test_authenticate_user_rejects_github_only_account(session):
    """A GitHub-authenticated user has no password_hash - password login
    for that email must fail cleanly, not crash on a None hash."""
    user = await workspaces_service.get_or_create_user(session, "some-github-login")
    user.email = "githubuser@example.com"
    await session.commit()

    with pytest.raises(AuthError):
        await workspaces_service.authenticate_user(session, "githubuser@example.com", "anything-1")
