from app.services import entitlements


async def test_get_effective_entitlements_defaults_to_unlimited(session, workspace_id):
    effective = await entitlements.get_effective_entitlements(session, workspace_id)
    assert effective.plan_name == "self-hosted"
    assert effective.max_members is None
    assert effective.mcp_enabled is True
    assert effective.storage_quota_bytes is None


async def test_set_entitlements_then_get_effective_reflects_it(session, workspace_id):
    await entitlements.set_entitlements(
        session, workspace_id, plan_name="pro", max_members=5, mcp_enabled=True, storage_quota_bytes=10_000_000_000
    )
    effective = await entitlements.get_effective_entitlements(session, workspace_id)
    assert effective.plan_name == "pro"
    assert effective.max_members == 5
    assert effective.storage_quota_bytes == 10_000_000_000


async def test_set_entitlements_is_an_upsert(session, workspace_id):
    await entitlements.set_entitlements(
        session, workspace_id, plan_name="pro", max_members=5, mcp_enabled=True, storage_quota_bytes=None
    )
    await entitlements.set_entitlements(
        session, workspace_id, plan_name="business", max_members=20, mcp_enabled=True, storage_quota_bytes=None
    )

    row = await entitlements.get_entitlements(session, workspace_id)
    assert row.plan_name == "business"
    assert row.max_members == 20


async def test_set_entitlements_is_workspace_scoped(session, workspace_id, other_workspace_id):
    await entitlements.set_entitlements(
        session, workspace_id, plan_name="pro", max_members=5, mcp_enabled=True, storage_quota_bytes=None
    )
    other_effective = await entitlements.get_effective_entitlements(session, other_workspace_id)
    assert other_effective.plan_name == "self-hosted"  # untouched - still the unlimited default


async def test_clear_entitlements_falls_back_to_unlimited(session, workspace_id):
    await entitlements.set_entitlements(
        session, workspace_id, plan_name="pro", max_members=5, mcp_enabled=True, storage_quota_bytes=None
    )
    cleared = await entitlements.clear_entitlements(session, workspace_id)
    assert cleared is True

    effective = await entitlements.get_effective_entitlements(session, workspace_id)
    assert effective.plan_name == "self-hosted"
    assert effective.max_members is None


async def test_clear_entitlements_returns_false_when_nothing_to_clear(session, workspace_id):
    cleared = await entitlements.clear_entitlements(session, workspace_id)
    assert cleared is False
