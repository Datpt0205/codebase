"""Object-storage wiring.

One MinIO client for the knowledge artifacts' bucket (indexed, retrievable,
tenant-prefixed by the gateway). The feedback screenshots' bucket left the API
with the feedback routes; the worker's offboarding lane still
purges what it holds.
"""

from __future__ import annotations

from minio import Minio

from dw_api.settings import ApiSettings
from dw_knowledge.ports import ObjectStoragePort


def build_minio_client(settings: ApiSettings) -> Minio | None:
    if not settings.s3_endpoint_url:
        return None
    endpoint = settings.s3_endpoint_url.replace("http://", "").replace("https://", "")
    return Minio(
        endpoint,
        access_key=settings.s3_access_key or "",
        secret_key=settings.s3_secret_key or "",
        secure=settings.s3_endpoint_url.startswith("https://"),
    )


def build_object_storage(client: Minio | None, settings: ApiSettings) -> ObjectStoragePort | None:
    if client is None:
        return None
    from dw_knowledge.adapters.minio_storage import MinioObjectStorageAdapter

    return MinioObjectStorageAdapter(client=client, bucket=settings.s3_bucket)
