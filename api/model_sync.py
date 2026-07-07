"""Optional S3 sync of the shared trained model into the local ``MODEL_DIR``.

This module is only exercised at startup when ``SYNC_MODEL_FROM_S3`` is truthy.
When enabled it downloads the three trained-model artefacts from the shared S3
bucket into ``MODEL_DIR`` so this backend can load the same model that the
sibling ``llm-mapping-experiment`` repo trains/uploads. When disabled (the
default) nothing here runs, preserving the existing local-dev behaviour.

``boto3`` is an optional dependency (installed via the ``aws`` extra). It is
imported lazily inside :func:`sync_model_from_s3` so the app runs without it
whenever S3 sync is turned off.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

# S3 location of the shared trained model. Kept as module-level constants (not
# inlined) so the bucket/prefix are easy to find and change. This mirrors the
# bucket/layout used by the sibling repo's scripts/model_sync.py:
#   s3://hotstats-llm-mapping/models/<version>/<artefact>
S3_BUCKET = "hotstats-llm-mapping"
S3_MODEL_PREFIX = "models"

# The three artefacts that ``TrainedClassifier`` loads from ``MODEL_DIR`` via
# ``joblib.load()``.
MODEL_ARTIFACTS: tuple[str, ...] = (
    "classifier.joblib",
    "label_encoder.joblib",
    "code_to_name.joblib",
)

# Env var names and defaults, centralised to avoid magic strings.
ENV_SYNC_ENABLED = "SYNC_MODEL_FROM_S3"
ENV_MODEL_VERSION = "MODEL_VERSION"
DEFAULT_MODEL_VERSION = "latest"

_TRUTHY_VALUES = {"true", "1"}


def _truthy(value: str | None) -> bool:
    """Return True for case-insensitive ``"true"``/``"1"`` values.

    Why: several env-flag reads need identical truthiness rules; centralising
    them avoids subtly inconsistent parsing.
    What: normalises ``value`` and tests membership in the truthy set.
    Test: assert True for "true", "TRUE", "1"; False for None, "", "false", "0".
    """
    return (value or "").strip().lower() in _TRUTHY_VALUES


def sync_enabled() -> bool:
    """Return True only when S3 model sync is explicitly opted into.

    Why: the default local-dev startup must be completely unchanged, so sync
    runs only when the operator sets the flag.
    What: reads ``SYNC_MODEL_FROM_S3`` and applies :func:`_truthy`.
    Test: set the env var to "true"/"1" -> True; unset or "false" -> False.
    """
    return _truthy(os.getenv(ENV_SYNC_ENABLED))


def sync_model_from_s3(model_dir: str) -> bool:
    """Download the shared trained model from S3 into ``model_dir``.

    Why: lets the backend pull the common trained model at startup instead of
    requiring it to already exist locally, while never being able to crash or
    block startup if S3/credentials are unavailable.
    What: no-op returning False unless :func:`sync_enabled`; otherwise downloads
    each of :data:`MODEL_ARTIFACTS` from
    ``s3://{S3_BUCKET}/{S3_MODEL_PREFIX}/{MODEL_VERSION}/`` into ``model_dir``
    (created if missing). On ANY error (boto3 missing, no credentials, missing
    bucket/prefix/object, or any other boto3 error) it logs a warning and
    returns False so the caller falls back to whatever is already in
    ``model_dir``.
    Test: with a moto-mocked bucket containing the artefacts -> files written,
    returns True; with no bucket/credentials -> warning logged, returns False,
    and no exception propagates.

    Returns True only when all artefacts were downloaded successfully.
    """
    if not sync_enabled():
        return False

    version = os.getenv(ENV_MODEL_VERSION, DEFAULT_MODEL_VERSION)
    prefix = f"{S3_MODEL_PREFIX}/{version}"

    try:
        # Imported lazily: boto3 is only required when sync is enabled.
        import boto3

        client = boto3.client("s3")
        destination = Path(model_dir)
        destination.mkdir(parents=True, exist_ok=True)

        for artifact in MODEL_ARTIFACTS:
            key = f"{prefix}/{artifact}"
            local_path = destination / artifact
            logger.info(
                "Syncing model artefact s3://%s/%s -> %s",
                S3_BUCKET,
                key,
                local_path,
            )
            client.download_file(S3_BUCKET, key, str(local_path))
    except Exception as exc:
        # Never fail startup because of a sync problem; fall back to local files.
        logger.warning(
            "Skipping S3 model sync (falling back to local MODEL_DIR=%s): %s",
            model_dir,
            exc,
        )
        return False

    logger.info("S3 model sync complete (version=%s).", version)
    return True
