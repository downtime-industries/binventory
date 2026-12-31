import asyncio
import shutil
from pathlib import Path

from .base import StorageBackend


class LocalStorageBackend(StorageBackend):
    """Self-hosted default - writes under a directory on the same volume
    the database lives on, so a single data-directory backup covers both."""

    def __init__(self, base_dir: Path):
        self.base_dir = base_dir.resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _path_for(self, key: str) -> Path:
        path = (self.base_dir / key).resolve()
        # Storage keys are generated server-side (see services/attachments.py),
        # never taken verbatim from a client - this is a defense-in-depth
        # guard against path traversal, not the primary safeguard.
        if self.base_dir not in path.parents and path != self.base_dir:
            raise ValueError(f"Invalid storage key: {key!r}")
        return path

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path_for(key)

        def _write():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

        await asyncio.to_thread(_write)

    async def get(self, key: str) -> bytes:
        path = self._path_for(key)
        if not path.is_file():
            raise FileNotFoundError(key)
        return await asyncio.to_thread(path.read_bytes)

    async def delete(self, key: str) -> None:
        path = self._path_for(key)
        try:
            await asyncio.to_thread(path.unlink)
        except FileNotFoundError:
            pass

    async def delete_prefix(self, prefix: str) -> None:
        path = self._path_for(prefix)
        if not prefix.endswith("/") or path == self.base_dir:
            raise ValueError(f"Invalid storage prefix: {prefix!r}")
        if path.is_dir():
            await asyncio.to_thread(shutil.rmtree, path)
