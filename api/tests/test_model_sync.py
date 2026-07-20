"""Tests for the optional S3 model-sync behaviour (issue #1).

These tests never require real AWS credentials: the happy path uses moto's
in-memory S3, and the failure paths patch the boto3 client with
``unittest.mock``. They import ``model_sync`` directly so the heavy
``MappingPipeline`` is never loaded.

Coverage:
- (a) sync disabled -> no S3 calls made, local files untouched;
- (b) sync enabled + S3 succeeds -> all three artefacts land in MODEL_DIR;
- (c) sync enabled + S3 fails (bad creds / missing objects) -> graceful
      fallback, no crash, warning logged.
"""

from __future__ import annotations

import logging
from pathlib import Path
from unittest import mock

import boto3
import pytest
from botocore.exceptions import ClientError, NoCredentialsError
from moto import mock_aws

import model_sync
from model_sync import (
    MODEL_ARTIFACTS,
    S3_BUCKET,
    maybe_sync_model,
    model_version,
    s3_bucket,
    sync_enabled,
    sync_model_from_s3,
)

_TEST_REGION = "us-east-1"


@pytest.fixture(autouse=True)
def _clear_sync_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Why: keep each test hermetic from the developer's real environment.
    What: removes all sync-related env vars before every test.
    Test: implicit — every test starts from a known-clean env.
    """
    for var in (
        model_sync.ENV_SYNC_ENABLED,
        model_sync.ENV_MODEL_VERSION,
        model_sync.ENV_S3_BUCKET,
    ):
        monkeypatch.delenv(var, raising=False)


# --------------------------------------------------------------------------- #
# Gate / config helpers
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("true", True),
        ("TRUE", True),
        ("1", True),
        ("yes", True),
        ("on", True),
        ("false", False),
        ("0", False),
        ("", False),
        ("nope", False),
    ],
)
def test_sync_enabled_reads_env(
    monkeypatch: pytest.MonkeyPatch, value: str, expected: bool
) -> None:
    """Why: the feature gate must behave predictably across truthy spellings.
    What: SYNC_MODEL_FROM_S3 maps to the expected boolean.
    Test: parametrized truthy/falsey strings.
    """
    monkeypatch.setenv(model_sync.ENV_SYNC_ENABLED, value)
    assert sync_enabled() is expected


def test_sync_enabled_defaults_false() -> None:
    """Why: default (unset) must be off so local dev is unaffected.
    What: sync_enabled() is False when the env var is absent.
    Test: env cleared by autouse fixture.
    """
    assert sync_enabled() is False


def test_model_version_default_and_override(monkeypatch: pytest.MonkeyPatch) -> None:
    """Why: deployments pin a published model via MODEL_VERSION.
    What: defaults to 'latest', returns the env value when set.
    Test: assert default then override.
    """
    assert model_version() == "latest"
    monkeypatch.setenv(model_sync.ENV_MODEL_VERSION, "v3")
    assert model_version() == "v3"


def test_s3_bucket_default_and_override(monkeypatch: pytest.MonkeyPatch) -> None:
    """Why: bucket must default to prod but be overridable for other envs.
    What: defaults to S3_BUCKET, returns env override when set.
    Test: assert default then override.
    """
    assert s3_bucket() == S3_BUCKET
    monkeypatch.setenv(model_sync.ENV_S3_BUCKET, "other-bucket")
    assert s3_bucket() == "other-bucket"


# --------------------------------------------------------------------------- #
# (a) sync disabled -> no S3 calls, local files unchanged
# --------------------------------------------------------------------------- #
def test_maybe_sync_disabled_makes_no_s3_calls(tmp_path: Path) -> None:
    """Why: when the gate is off the API must not touch S3 at all.
    What: maybe_sync_model returns False and never imports/constructs a client.
    Test: patch boto3.client to explode if called; assert it is not called and
    no files are written.
    """
    with mock.patch("boto3.client", side_effect=AssertionError("S3 was called")) as m:
        result = maybe_sync_model(tmp_path)

    assert result is False
    m.assert_not_called()
    assert list(tmp_path.iterdir()) == []  # local dir untouched


def test_maybe_sync_disabled_preserves_existing_local_files(tmp_path: Path) -> None:
    """Why: disabled sync must leave any pre-existing local model in place.
    What: an existing artefact file is not modified when sync is off.
    Test: seed a file, run disabled sync, assert bytes unchanged.
    """
    existing = tmp_path / MODEL_ARTIFACTS[0]
    existing.write_bytes(b"local-model")

    assert maybe_sync_model(tmp_path) is False
    assert existing.read_bytes() == b"local-model"


# --------------------------------------------------------------------------- #
# (b) sync enabled + S3 succeeds -> files downloaded into MODEL_DIR
# --------------------------------------------------------------------------- #
@mock_aws
def test_sync_success_downloads_all_artifacts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Why: the happy path must place every artefact into MODEL_DIR.
    What: with objects present in (moto) S3, all three artefacts are downloaded
    with matching contents and the function returns True.
    Test: seed moto S3, enable the gate, call maybe_sync_model, assert files.
    """
    version = "latest"
    client = boto3.client("s3", region_name=_TEST_REGION)
    client.create_bucket(Bucket=S3_BUCKET)
    for artefact in MODEL_ARTIFACTS:
        client.put_object(
            Bucket=S3_BUCKET,
            Key=f"{model_sync.MODEL_PREFIX}/{version}/{artefact}",
            Body=f"contents-of-{artefact}".encode(),
        )

    monkeypatch.setenv(model_sync.ENV_SYNC_ENABLED, "true")

    result = maybe_sync_model(tmp_path)

    assert result is True
    for artefact in MODEL_ARTIFACTS:
        target = tmp_path / artefact
        assert target.exists(), f"{artefact} was not downloaded"
        assert target.read_bytes() == f"contents-of-{artefact}".encode()


@mock_aws
def test_sync_respects_model_version(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Why: MODEL_VERSION must select the matching S3 prefix.
    What: artefacts under models/v2/ are pulled when MODEL_VERSION=v2.
    Test: seed only the v2 prefix, set MODEL_VERSION, assert success.
    """
    client = boto3.client("s3", region_name=_TEST_REGION)
    client.create_bucket(Bucket=S3_BUCKET)
    for artefact in MODEL_ARTIFACTS:
        client.put_object(
            Bucket=S3_BUCKET,
            Key=f"{model_sync.MODEL_PREFIX}/v2/{artefact}",
            Body=b"v2",
        )

    monkeypatch.setenv(model_sync.ENV_SYNC_ENABLED, "true")
    monkeypatch.setenv(model_sync.ENV_MODEL_VERSION, "v2")

    assert maybe_sync_model(tmp_path) is True
    assert (tmp_path / MODEL_ARTIFACTS[0]).read_bytes() == b"v2"


@mock_aws
def test_sync_creates_model_dir_if_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Why: a fresh deploy may not have MODEL_DIR yet.
    What: the destination directory is created before download.
    Test: point at a non-existent subdir and assert files land there.
    """
    dest = tmp_path / "does-not-exist-yet"
    client = boto3.client("s3", region_name=_TEST_REGION)
    client.create_bucket(Bucket=S3_BUCKET)
    for artefact in MODEL_ARTIFACTS:
        client.put_object(
            Bucket=S3_BUCKET,
            Key=f"{model_sync.MODEL_PREFIX}/latest/{artefact}",
            Body=b"x",
        )

    monkeypatch.setenv(model_sync.ENV_SYNC_ENABLED, "true")

    assert maybe_sync_model(dest) is True
    assert dest.is_dir()
    assert (dest / MODEL_ARTIFACTS[0]).exists()


# --------------------------------------------------------------------------- #
# (c) sync enabled + S3 fails -> graceful fallback, no crash, warning logged
# --------------------------------------------------------------------------- #
@mock_aws
def test_sync_missing_objects_falls_back_gracefully(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Why: a missing published model must not crash the API.
    What: with the bucket present but no objects, sync returns False, keeps any
    existing local file, and logs a warning.
    Test: create empty bucket, seed a local file, run enabled sync.
    """
    client = boto3.client("s3", region_name=_TEST_REGION)
    client.create_bucket(Bucket=S3_BUCKET)  # bucket exists, but no artefacts

    local = tmp_path / MODEL_ARTIFACTS[0]
    local.write_bytes(b"stale-but-usable")

    monkeypatch.setenv(model_sync.ENV_SYNC_ENABLED, "true")

    with caplog.at_level(logging.WARNING, logger="api.model_sync"):
        result = maybe_sync_model(tmp_path)

    assert result is False
    assert local.read_bytes() == b"stale-but-usable"  # untouched local fallback
    assert any("Failed to download" in r.message for r in caplog.records)


def test_sync_missing_credentials_falls_back_gracefully(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Why: absent/invalid AWS creds must degrade gracefully, not crash.
    What: a client whose download raises NoCredentialsError -> returns False and
    logs a warning.
    Test: patch boto3.client to a mock raising NoCredentialsError on download.
    """
    fake_client = mock.Mock()
    fake_client.download_file.side_effect = NoCredentialsError()

    monkeypatch.setenv(model_sync.ENV_SYNC_ENABLED, "true")

    with mock.patch("boto3.client", return_value=fake_client), caplog.at_level(
        logging.WARNING, logger="api.model_sync"
    ):
        result = maybe_sync_model(tmp_path)

    assert result is False
    assert any("Failed to download" in r.message for r in caplog.records)


def test_sync_client_creation_failure_falls_back(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Why: misconfigured boto3 (e.g. bad region) can fail at client creation.
    What: a ValueError from boto3.client -> returns False, warns, no crash.
    Test: patch boto3.client to raise ValueError.
    """
    monkeypatch.setenv(model_sync.ENV_SYNC_ENABLED, "true")

    with mock.patch(
        "boto3.client", side_effect=ValueError("bad config")
    ), caplog.at_level(logging.WARNING, logger="api.model_sync"):
        result = maybe_sync_model(tmp_path)

    assert result is False
    assert any("Could not create an S3 client" in r.message for r in caplog.records)


def test_sync_partial_failure_returns_false(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Why: an incomplete download set must be reported as failure.
    What: first artefact succeeds, second raises ClientError -> returns False.
    Test: mock client whose download_file succeeds once then raises.
    """
    error = ClientError(
        {"Error": {"Code": "NoSuchKey", "Message": "missing"}}, "GetObject"
    )
    fake_client = mock.Mock()
    fake_client.download_file.side_effect = [None, error]

    monkeypatch.setenv(model_sync.ENV_SYNC_ENABLED, "true")

    with mock.patch("boto3.client", return_value=fake_client):
        result = sync_model_from_s3(tmp_path)

    assert result is False
    assert fake_client.download_file.call_count == 2


def test_sync_missing_boto3_falls_back(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Why: the 'aws' extra is optional; a missing boto3 must not crash startup.
    What: when importing boto3 raises ImportError, sync returns False and warns.
    Test: force the boto3 import to fail via a meta-path hook.
    """
    import builtins

    real_import = builtins.__import__

    def _fake_import(name: str, *args: object, **kwargs: object) -> object:
        if name == "boto3":
            raise ImportError("No module named 'boto3'")
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setenv(model_sync.ENV_SYNC_ENABLED, "true")

    with mock.patch("builtins.__import__", side_effect=_fake_import), caplog.at_level(
        logging.WARNING, logger="api.model_sync"
    ):
        result = maybe_sync_model(tmp_path)

    assert result is False
    assert any("boto3 is not installed" in r.message for r in caplog.records)
