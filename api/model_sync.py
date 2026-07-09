"""Optional sync of the trained model artefacts from S3 at startup.

Why: keeps this API's local model in sync with the canonical artefacts that an
external training job publishes to S3, without a human running the sibling
repo's manual ``scripts/model_sync.py`` step. The behaviour is gated behind an
environment variable so the default local-dev flow (``USE_TRAINED=true``,
loading from the local ``.trained_model/``) is completely unchanged when the
gate is unset.
What: downloads ``classifier.joblib``, ``label_encoder.joblib`` and
``code_to_name.joblib`` from ``s3://<bucket>/models/<version>/`` into the target
model directory *before* the pipeline loads them. Fails gracefully — missing
credentials, a missing bucket/object, or a missing ``boto3`` install all log a
warning and fall back to whatever model files already exist locally, never
crashing the app.
Test: see ``api/tests/test_model_sync.py`` (moto-mocked S3 for the happy path
plus ``unittest.mock`` for failure/fallback paths); no real AWS creds required.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

logger = logging.getLogger("api.model_sync")

# S3 layout — mirrors scripts/model_sync.py in the sibling training repo:
#   s3://hotstats-llm-mapping/models/<version>/<artefact>
S3_BUCKET = "hotstats-llm-mapping"
MODEL_PREFIX = "models"
MODEL_ARTIFACTS: tuple[str, ...] = (
    "classifier.joblib",
    "label_encoder.joblib",
    "code_to_name.joblib",
)

# Environment variable names (kept here so callers and tests share one source).
ENV_SYNC_ENABLED = "SYNC_MODEL_FROM_S3"
ENV_MODEL_VERSION = "MODEL_VERSION"
ENV_S3_BUCKET = "MODEL_S3_BUCKET"

DEFAULT_MODEL_VERSION = "latest"
_TRUTHY = {"true", "1", "yes", "on"}


def sync_enabled() -> bool:
    """Return whether S3 model sync is switched on.

    Why: single source of truth for the feature gate so startup and tests agree.
    What: True when ``SYNC_MODEL_FROM_S3`` is a truthy string (true/1/yes/on),
    case-insensitive; False (default) otherwise.
    Test: monkeypatch the env var and assert True for "true"/"1" and False when
    unset or "false".
    """
    return os.getenv(ENV_SYNC_ENABLED, "").strip().lower() in _TRUTHY


def model_version() -> str:
    """Return the S3 model version/prefix to pull.

    Why: lets deployments pin a specific published model without code changes.
    What: value of ``MODEL_VERSION`` env var, defaulting to ``"latest"``.
    Test: assert default is "latest" and that a set env var is returned verbatim.
    """
    return os.getenv(ENV_MODEL_VERSION, DEFAULT_MODEL_VERSION).strip() or DEFAULT_MODEL_VERSION


def s3_bucket() -> str:
    """Return the S3 bucket holding model artefacts.

    Why: overridable for testing/alternate environments while defaulting to the
    shared production bucket.
    What: value of ``MODEL_S3_BUCKET`` env var, defaulting to ``S3_BUCKET``.
    Test: assert default equals S3_BUCKET and env override is honoured.
    """
    return os.getenv(ENV_S3_BUCKET, S3_BUCKET).strip() or S3_BUCKET


def sync_model_from_s3(
    model_dir: str | os.PathLike[str],
    *,
    bucket: str | None = None,
    version: str | None = None,
    artifacts: tuple[str, ...] = MODEL_ARTIFACTS,
) -> bool:
    """Download model artefacts from S3 into ``model_dir``.

    Why: refreshes the local model with the canonical S3 copy before it is
    loaded, while guaranteeing S3 problems never take the API down.
    What: downloads each artefact from ``s3://<bucket>/models/<version>/`` into
    ``model_dir`` (created if needed). Returns True only if every artefact was
    downloaded; on any failure (no boto3, no credentials, missing object) it
    logs a warning and returns False, leaving any pre-existing local files in
    place.
    Test: happy path verified with moto; failure paths verified by mocking the
    boto3 client to raise ``NoCredentialsError`` / ``ClientError``.
    """
    version = version or model_version()
    bucket = bucket or s3_bucket()
    dest = Path(model_dir)

    try:
        import boto3
        from botocore.exceptions import (
            BotoCoreError,
            ClientError,
            NoCredentialsError,
        )
    except ImportError:
        logger.warning(
            "boto3 is not installed; skipping S3 model sync and using local "
            "model files. Install it via the 'aws' extra (pip install '.[aws]')."
        )
        return False

    try:
        client = boto3.client("s3")
    except (BotoCoreError, NoCredentialsError, ValueError) as exc:
        logger.warning(
            "Could not create an S3 client (%s); falling back to local model "
            "files.",
            exc,
        )
        return False

    dest.mkdir(parents=True, exist_ok=True)

    for artefact in artifacts:
        key = f"{MODEL_PREFIX}/{version}/{artefact}"
        target = dest / artefact
        try:
            logger.info("Syncing s3://%s/%s -> %s", bucket, key, target)
            client.download_file(bucket, key, str(target))
        except (BotoCoreError, ClientError, NoCredentialsError) as exc:
            logger.warning(
                "Failed to download s3://%s/%s (%s); falling back to local "
                "model files.",
                bucket,
                key,
                exc,
            )
            return False

    logger.info(
        "S3 model sync complete (bucket=%s, version=%s, %d artefacts).",
        bucket,
        version,
        len(artifacts),
    )
    return True


def maybe_sync_model(model_dir: str | os.PathLike[str]) -> bool:
    """Sync the model from S3 only when the feature gate is enabled.

    Why: keeps the gating decision in one place so the startup path stays a
    single call and disabled deployments make no S3 calls at all.
    What: returns False immediately (no boto3 import, no network) when
    ``SYNC_MODEL_FROM_S3`` is unset/false; otherwise delegates to
    :func:`sync_model_from_s3` and returns its success flag.
    Test: with the gate off, assert boto3 is never touched; with it on, assert
    the download path runs.
    """
    if not sync_enabled():
        logger.debug(
            "S3 model sync disabled (%s not truthy); using local model files.",
            ENV_SYNC_ENABLED,
        )
        return False
    return sync_model_from_s3(model_dir)
