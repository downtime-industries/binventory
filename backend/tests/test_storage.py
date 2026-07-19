"""Exercises whichever StorageBackend the `storage_backend` fixture
provides - local filesystem always, plus a real MinIO/S3-compatible
backend too when TEST_S3_ENDPOINT_URL is set (see conftest.py)."""

import pytest


async def test_put_then_get_roundtrips(storage_backend):
    await storage_backend.put("some/key.txt", b"hello world", "text/plain")
    assert await storage_backend.get("some/key.txt") == b"hello world"


async def test_get_missing_key_raises_file_not_found(storage_backend):
    with pytest.raises(FileNotFoundError):
        await storage_backend.get("does/not/exist.txt")


async def test_delete_is_idempotent(storage_backend):
    await storage_backend.put("a/key.txt", b"data", "text/plain")
    await storage_backend.delete("a/key.txt")
    with pytest.raises(FileNotFoundError):
        await storage_backend.get("a/key.txt")

    # Deleting again (already gone) must not raise.
    await storage_backend.delete("a/key.txt")


async def test_put_overwrites_existing_key(storage_backend):
    await storage_backend.put("k.txt", b"first", "text/plain")
    await storage_backend.put("k.txt", b"second", "text/plain")
    assert await storage_backend.get("k.txt") == b"second"


async def test_nested_keys_work(storage_backend):
    key = "workspaces/1/attachments/abc123.jpg"
    await storage_backend.put(key, b"\xff\xd8\xff", "image/jpeg")
    assert await storage_backend.get(key) == b"\xff\xd8\xff"


async def test_local_backend_rejects_path_traversal(tmp_path):
    from app.storage.local import LocalStorageBackend

    backend = LocalStorageBackend(base_dir=tmp_path / "attachments")
    with pytest.raises(ValueError):
        await backend.put("../../etc/passwd", b"pwned", "text/plain")
