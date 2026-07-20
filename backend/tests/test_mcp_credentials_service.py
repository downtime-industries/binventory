import pytest

from app.auth.mcp_tokens import hash_mcp_token
from app.models import MCPCredentialScope
from app.services import entitlements as entitlements_service
from app.services import mcp_credentials
from app.services.entitlements import EntitlementLimitError


async def test_create_credential_returns_raw_token_matching_stored_hash(session, workspace_id):
    credential, token = await mcp_credentials.create_credential(
        session, workspace_id, "agent", MCPCredentialScope.read_write
    )
    assert credential.token_hash == hash_mcp_token(token)
    assert token.startswith(credential.token_prefix)
    assert credential.token_hash != token  # never store the raw secret


async def test_get_credential_by_token_round_trips(session, workspace_id):
    credential, token = await mcp_credentials.create_credential(
        session, workspace_id, "agent", MCPCredentialScope.read_only
    )
    found = await mcp_credentials.get_credential_by_token(session, token)
    assert found is not None
    assert found.id == credential.id
    assert found.last_used_at is not None  # opportunistically recorded on lookup


async def test_get_credential_by_token_rejects_unknown_token(session, workspace_id):
    await mcp_credentials.create_credential(session, workspace_id, "agent", MCPCredentialScope.read_write)
    found = await mcp_credentials.get_credential_by_token(session, "bvmcp_not-a-real-token")
    assert found is None


async def test_list_credentials_is_workspace_scoped(session, workspace_id, other_workspace_id):
    await mcp_credentials.create_credential(session, workspace_id, "mine", MCPCredentialScope.read_write)
    await mcp_credentials.create_credential(session, other_workspace_id, "theirs", MCPCredentialScope.read_write)

    mine = await mcp_credentials.list_credentials(session, workspace_id)
    assert [c.name for c in mine] == ["mine"]

    theirs = await mcp_credentials.list_credentials(session, other_workspace_id)
    assert [c.name for c in theirs] == ["theirs"]


async def test_revoke_credential_deletes_row_and_disables_lookup(session, workspace_id):
    credential, token = await mcp_credentials.create_credential(
        session, workspace_id, "agent", MCPCredentialScope.read_write
    )
    revoked = await mcp_credentials.revoke_credential(session, workspace_id, credential.id)
    assert revoked is True

    found = await mcp_credentials.get_credential_by_token(session, token)
    assert found is None


async def test_revoke_credential_is_workspace_scoped(session, workspace_id, other_workspace_id):
    """A credential belonging to workspace A must not be revocable by
    passing workspace B's id, even with the correct credential id."""
    credential, token = await mcp_credentials.create_credential(
        session, workspace_id, "agent", MCPCredentialScope.read_write
    )
    revoked = await mcp_credentials.revoke_credential(session, other_workspace_id, credential.id)
    assert revoked is False

    # Still usable - the cross-workspace revoke attempt had no effect.
    found = await mcp_credentials.get_credential_by_token(session, token)
    assert found is not None


async def test_revoke_credential_returns_false_for_unknown_id(session, workspace_id):
    revoked = await mcp_credentials.revoke_credential(session, workspace_id, 999999)
    assert revoked is False


# --- Entitlement enforcement (Phase 8) ---


async def test_create_credential_rejects_when_mcp_disabled(session, workspace_id):
    await entitlements_service.set_entitlements(
        session, workspace_id, plan_name="free", max_members=None, mcp_enabled=False, storage_quota_bytes=None
    )
    with pytest.raises(EntitlementLimitError):
        await mcp_credentials.create_credential(session, workspace_id, "agent", MCPCredentialScope.read_write)


async def test_create_credential_allowed_when_mcp_enabled_explicitly(session, workspace_id):
    await entitlements_service.set_entitlements(
        session, workspace_id, plan_name="team", max_members=None, mcp_enabled=True, storage_quota_bytes=None
    )
    credential, token = await mcp_credentials.create_credential(
        session, workspace_id, "agent", MCPCredentialScope.read_write
    )
    assert credential is not None and token is not None
