"""Tests for the optional S3 model-sync logic in ``api/model_sync.py``.

These tests never touch real AWS: they either assert the disabled fast-path
(no boto3 calls) or use moto to mock S3 entirely. No credentials or network
access are required.
"""

from __future__ import annotations

import logging

import boto3
import pytest
from moto import mock_aws

from model_sync import (
    MODEL_ARTIFACTS,
    S3_BUCKET,
    S3_MODEL_PREFIX,
    sync_enabled,
    sync_model_from_s3,
)

# Dummy credentials/region so any accidental boto3 client construction inside
# moto is deterministic and offline.
_FAKE_AWS_ENV = {
    "AWS_DEFAULT_REGION": "us-east-1",
    "AWS_ACCESS_KEY_ID": "testing",
    "AWS_SECRET_ACCESS_KEY": "testing",
    "AWS_SESSION_TOKEN": "testing",
}


def _set_fake_aws_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in _FAKE_AWS_ENV.items():
        monkeypatch.setenv(key, value)


def _seed_bucket(version: str) -> None:
    """Create the shared bucket and upload the three artefacts under ``version``."""
    client = boto3.client("s3", region_name="us-east-1")
    client.create_bucket(Bucket=S3_BUCKET)
    for artifact in MODEL_ARTIFACTS:
        client.put_object(
            Bucket=S3_BUCKET,
            Key=f"{S3_MODEL_PREFIX}/{version}/{artifact}",
            Body=b"payload-" + artifact.encode(),
        )


# --- sync_enabled truthiness -------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("true", True),
        ("TRUE", True),
        ("True", True),
        ("1", True),
        (" 1 ", True),
        ("false", False),
        ("0", False),
        ("", False),
        ("yes", False),
    ],
)
def test_sync_enabled_truthiness(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: bool
) -> None:
    monkeypatch.setenv("SYNC_MODEL_FROM_S3", value)
    assert sync_enabled() is expected


def test_sync_enabled_defaults_to_false(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SYNC_MODEL_FROM_S3", raising=False)
    assert sync_enabled() is False


# --- (a) disabled by default -> no boto3 calls -------------------------------


def test_sync_disabled_makes_no_boto3_calls(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """With the flag unset, sync is a no-op and never touches boto3."""
    monkeypatch.delenv("SYNC_MODEL_FROM_S3", raising=False)

    calls: list[tuple] = []

    def _boom(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("boto3.client must not be called when sync is disabled")

    monkeypatch.setattr(boto3, "client", _boom)

    result = sync_model_from_s3(str(tmp_path / "model_dir"))

    assert result is False
    assert calls == []
    # No directory should have been created either.
    assert not (tmp_path / "model_dir").exists()


# --- (b) enabled + successful download ---------------------------------------


@mock_aws
def test_sync_enabled_downloads_artifacts(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    _set_fake_aws_env(monkeypatch)
    monkeypatch.setenv("SYNC_MODEL_FROM_S3", "true")
    monkeypatch.setenv("MODEL_VERSION", "v3")
    _seed_bucket("v3")

    model_dir = tmp_path / "nested" / "model_dir"  # must be created by the sync

    result = sync_model_from_s3(str(model_dir))

    assert result is True
    assert model_dir.is_dir()
    for artifact in MODEL_ARTIFACTS:
        downloaded = model_dir / artifact
        assert downloaded.exists()
        assert downloaded.read_bytes() == b"payload-" + artifact.encode()


@mock_aws
def test_sync_defaults_to_latest_version(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """When MODEL_VERSION is unset the sync pulls from the 'latest' prefix."""
    _set_fake_aws_env(monkeypatch)
    monkeypatch.setenv("SYNC_MODEL_FROM_S3", "1")
    monkeypatch.delenv("MODEL_VERSION", raising=False)
    _seed_bucket("latest")

    result = sync_model_from_s3(str(tmp_path))

    assert result is True
    for artifact in MODEL_ARTIFACTS:
        assert (tmp_path / artifact).exists()


# --- (c) enabled + boto3 error / missing creds -> warning, no crash ----------


@mock_aws
def test_sync_missing_bucket_logs_warning_and_returns_false(
    monkeypatch: pytest.MonkeyPatch, tmp_path, caplog: pytest.LogCaptureFixture
) -> None:
    """Bucket/objects absent -> boto3 raises, we log a warning and return False."""
    _set_fake_aws_env(monkeypatch)
    monkeypatch.setenv("SYNC_MODEL_FROM_S3", "true")
    monkeypatch.setenv("MODEL_VERSION", "v1")
    # Note: no bucket is created, so download_file will raise.

    with caplog.at_level(logging.WARNING):
        result = sync_model_from_s3(str(tmp_path))

    assert result is False
    assert any("Skipping S3 model sync" in record.message for record in caplog.records)


def test_sync_missing_credentials_does_not_crash(
    monkeypatch: pytest.MonkeyPatch, tmp_path, caplog: pytest.LogCaptureFixture
) -> None:
    """A boto3 error (e.g. missing credentials) is swallowed with a warning."""
    from botocore.exceptions import NoCredentialsError

    monkeypatch.setenv("SYNC_MODEL_FROM_S3", "true")

    class _FailingClient:
        def download_file(self, *args, **kwargs):
            raise NoCredentialsError()

    monkeypatch.setattr(boto3, "client", lambda *a, **k: _FailingClient())

    with caplog.at_level(logging.WARNING):
        result = sync_model_from_s3(str(tmp_path))

    assert result is False
    assert any("Skipping S3 model sync" in record.message for record in caplog.records)


def test_sync_missing_boto3_dependency_does_not_crash(
    monkeypatch: pytest.MonkeyPatch, tmp_path, caplog: pytest.LogCaptureFixture
) -> None:
    """If boto3 isn't installed, the lazy import fails but startup survives."""
    import builtins

    monkeypatch.setenv("SYNC_MODEL_FROM_S3", "true")
    real_import = builtins.__import__

    def _fake_import(name, *args, **kwargs):
        if name == "boto3":
            raise ImportError("No module named 'boto3'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _fake_import)

    with caplog.at_level(logging.WARNING):
        result = sync_model_from_s3(str(tmp_path))

    assert result is False
    assert any("Skipping S3 model sync" in record.message for record in caplog.records)
