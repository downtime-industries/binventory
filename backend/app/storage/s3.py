from typing import Optional

import aioboto3
from botocore.exceptions import ClientError

from .base import StorageBackend


class S3StorageBackend(StorageBackend):
    """Any S3-compatible object store - real AWS S3, or MinIO/etc. locally
    via endpoint_url. This is what the hosted deployment uses; it's also
    exactly what the eventual AWS migration needs unchanged (real S3 is
    just "no endpoint_url override")."""

    def __init__(
        self,
        bucket: str,
        endpoint_url: Optional[str] = None,
        region: Optional[str] = None,
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
    ):
        self.bucket = bucket
        self._session = aioboto3.Session()
        self._client_kwargs = {
            "endpoint_url": endpoint_url,
            "region_name": region,
            "aws_access_key_id": access_key,
            "aws_secret_access_key": secret_key,
        }

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        async with self._session.client("s3", **self._client_kwargs) as s3:
            await s3.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    async def get(self, key: str) -> bytes:
        async with self._session.client("s3", **self._client_kwargs) as s3:
            try:
                response = await s3.get_object(Bucket=self.bucket, Key=key)
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                    raise FileNotFoundError(key) from exc
                raise
            async with response["Body"] as stream:
                return await stream.read()

    async def delete(self, key: str) -> None:
        async with self._session.client("s3", **self._client_kwargs) as s3:
            # S3 DeleteObject is idempotent by design - no error on a
            # missing key, matching the StorageBackend contract already.
            await s3.delete_object(Bucket=self.bucket, Key=key)

    async def delete_prefix(self, prefix: str) -> None:
        if not prefix.strip("/") or not prefix.endswith("/"):
            raise ValueError(f"Invalid storage prefix: {prefix!r}")
        async with self._session.client("s3", **self._client_kwargs) as s3:
            pages = s3.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=prefix)
            async for page in pages:
                # One at a time: not every S3-compatible store accepts the bulk call.
                for found in page.get("Contents", []):
                    await s3.delete_object(Bucket=self.bucket, Key=found["Key"])
