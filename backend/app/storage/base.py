from abc import ABC, abstractmethod


class StorageBackend(ABC):
    """Where attachment bytes actually live. Callers only ever deal in
    opaque storage keys - never a public URL, a signed URL, or an
    absolute local path - so swapping backends (local -> S3, or one S3
    provider -> another) never touches anything that references an
    attachment by id.
    """

    @abstractmethod
    async def put(self, key: str, data: bytes, content_type: str) -> None: ...

    @abstractmethod
    async def get(self, key: str) -> bytes:
        """Raises FileNotFoundError if the key doesn't exist."""
        ...

    @abstractmethod
    async def delete(self, key: str) -> None:
        """Idempotent - deleting a key that doesn't exist is not an error."""
        ...

    @abstractmethod
    async def delete_prefix(self, prefix: str) -> None:
        """Deletes every key under `prefix`, which must end in "/" so that
        workspaces/1/ can't also match workspaces/12/."""
        ...
