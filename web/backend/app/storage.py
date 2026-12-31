"""Durable Supabase Storage artifacts with a bounded ephemeral local cache."""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx
import boto3

from app.core.config import Settings


class ArtifactStorage:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.cache_dir = Path("/tmp/routecraft-graphs")
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _supabase_headers(self) -> dict[str, str]:
        key = self.settings.supabase_service_role_key
        if not self.settings.supabase_url or not key:
            raise RuntimeError("Supabase Storage is not configured.")
        return {"apikey": key, "Authorization": f"Bearer {key}"}

    def _supabase_object_url(self, bucket: str, key: str) -> str:
        base = (self.settings.supabase_url or "").rstrip("/")
        return f"{base}/storage/v1/object/{quote(bucket, safe='')}/{quote(key.lstrip('/'), safe='/')}"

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
        if self.settings.supabase_url and self.settings.supabase_service_role_key:
            bucket = self.settings.supabase_storage_bucket
            url = self._supabase_object_url(bucket, key)
            headers = self._supabase_headers()
            headers.update({"Content-Type": "application/octet-stream", "x-upsert": "true"})
            with source.open("rb") as stream, httpx.Client(timeout=httpx.Timeout(120.0, connect=15.0)) as client:
                response = client.post(url, headers=headers, content=iter(lambda: stream.read(1024 * 1024), b""))
                response.raise_for_status()
            return f"supabase://{bucket}/{key.lstrip('/')}"
        bucket = self.settings.s3_bucket
        if bucket:
            self._client().upload_file(str(source), bucket, key)
            return "s3://" + bucket + "/" + key.lstrip("/")
        if self.settings.environment.lower() in {"production", "prod"}:
            raise RuntimeError("Durable graph storage is not configured in production.")
        return str(source)

    def materialize(self, artifact_uri: str, destination: str | Path) -> Path:
        target = Path(destination).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        if artifact_uri.startswith("supabase://"):
            parsed = urlparse(artifact_uri)
            bucket, key = parsed.netloc, parsed.path.lstrip("/")
            if not bucket or not key:
                raise ValueError("Supabase graph artifact URI is invalid.")
            cached = self.cache_dir / Path(key).name
            expected = Path(key).stem
            if cached.is_file():
                actual = hashlib.sha256(cached.read_bytes()).hexdigest()
                if len(expected) == 64 and actual != expected:
                    cached.unlink(missing_ok=True)
                else:
                    if target != cached:
                        shutil.copyfile(cached, target)
                    return target
            # Keep only one cached artifact to bound disk use.
            for stale in self.cache_dir.iterdir():
                if stale.is_file():
                    stale.unlink(missing_ok=True)
            url = self._supabase_object_url(bucket, key)
            digest = hashlib.sha256()
            temp = cached.with_suffix(cached.suffix + ".part")
            try:
                with httpx.stream("GET", url, headers=self._supabase_headers(), timeout=httpx.Timeout(120.0, connect=15.0)) as response:
                    response.raise_for_status()
                    with temp.open("wb") as output:
                        for chunk in response.iter_bytes(1024 * 1024):
                            output.write(chunk)
                            digest.update(chunk)
                temp.replace(cached)
            finally:
                temp.unlink(missing_ok=True)
            expected = Path(key).stem
            actual = digest.hexdigest()
            if len(expected) == 64 and actual != expected:
                cached.unlink(missing_ok=True)
                raise ValueError("Downloaded Supabase graph artifact failed SHA-256 verification.")
            if target != cached:
                shutil.copyfile(cached, target)
            return target
        if artifact_uri.startswith("s3://"):
            parsed = urlparse(artifact_uri)
            bucket, key = parsed.netloc, parsed.path.lstrip("/")
            if not bucket or not key:
                raise ValueError("Graph artifact S3 URI is invalid.")
            self._client().download_file(bucket, key, str(target))
            return target
        source = Path(artifact_uri).resolve()
        if not source.is_file():
            raise FileNotFoundError(f"Graph artifact is unavailable: {source}")
        return source

    def delete(self, artifact_uri: str) -> None:
        if artifact_uri.startswith("supabase://"):
            parsed = urlparse(artifact_uri)
            bucket, key = parsed.netloc, parsed.path.lstrip("/")
            if bucket and key:
                url = self._supabase_object_url(bucket, key)
                with httpx.Client(timeout=30.0) as client:
                    response = client.delete(url, headers=self._supabase_headers())
                    response.raise_for_status()
            return
        if artifact_uri.startswith("s3://"):
            parsed = urlparse(artifact_uri)
            bucket, key = parsed.netloc, parsed.path.lstrip("/")
            if bucket and key:
                self._client().delete_object(Bucket=bucket, Key=key)
            return
        Path(artifact_uri).unlink(missing_ok=True)
