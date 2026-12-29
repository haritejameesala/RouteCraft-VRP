"""Local and S3-compatible storage for immutable road graph artifacts."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

import boto3

from app.core.config import Settings


class ArtifactStorage:
    def __init__(self, settings: Settings):
        self.settings = settings

    def _client(self):
        options = {"region_name": self.settings.s3_region}
        if self.settings.s3_endpoint_url:
            options["endpoint_url"] = self.settings.s3_endpoint_url
        access_key = self.settings.s3_access_key_id
        secret_key = self.settings.s3_secret_access_key
        if bool(access_key) != bool(secret_key):
            raise ValueError("Both S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY must be configured together.")
        if access_key and secret_key:
            options["aws_access_key_id"] = access_key
            options["aws_secret_access_key"] = secret_key
        return boto3.client("s3", **options)

    def persist(self, local_path: str | Path, key: str) -> str:
        source = Path(local_path).resolve()
        if not source.is_file():
            raise FileNotFoundError(f"Graph artifact does not exist: {source}")
        bucket = self.settings.s3_bucket
        if not bucket:
            return str(source)
        self._client().upload_file(str(source), bucket, key)
        return "s3://" + bucket + "/" + key.lstrip("/")

    def materialize(self, artifact_uri: str, destination: str | Path) -> Path:
        target = Path(destination).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        if not artifact_uri.startswith("s3://"):
            source = Path(artifact_uri).resolve()
            if not source.is_file():
                raise FileNotFoundError(f"Graph artifact is unavailable: {source}")
            return source

        parsed = urlparse(artifact_uri)
        bucket = parsed.netloc
        key = parsed.path.lstrip("/")
        if not bucket or not key:
            raise ValueError("Graph artifact S3 URI is invalid.")
        self._client().download_file(bucket, key, str(target))
        return target

    def delete(self, artifact_uri: str) -> None:
        if artifact_uri.startswith("s3://"):
            parsed = urlparse(artifact_uri)
            bucket = parsed.netloc
            key = parsed.path.lstrip("/")
            if bucket and key:
                self._client().delete_object(Bucket=bucket, Key=key)
            return
        Path(artifact_uri).unlink(missing_ok=True)
