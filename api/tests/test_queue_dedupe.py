"""Tests for /api/queue duplicate-nominal deduplication (issue #4).

The /queue page crashed with Svelte 5's fatal ``each_key_duplicate`` because the
review-queue JSONL can hold many pending records for the same nominal (append-on-
every-low-confidence-classification), and the frontend keyed its table on
``nominal``. The backend now collapses duplicate nominals before returning them.

These tests are hermetic and fast: they never load the heavy ``MappingPipeline``.
One test exercises the pure dedup helper; the other drives the real endpoint end
to end against a real ``ReviewQueue``-backed JSONL that contains duplicate
nominals, asserting the response carries one row per nominal.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import main


def _load_review_queue_class() -> type:
    """Why: exercise the real queue reader without importing mapper.pipeline
    (which pulls in torch/chromadb and is slow to import).
    What: loads the standalone ReviewQueue class from the sibling project by
    file path — the same file main uses at runtime.
    Test: implicit — the fixture below fails loudly if the class can't load.
    """
    path = Path(main._MAPPER_SRC).parent / "queue" / "review_queue.py"
    spec = importlib.util.spec_from_file_location("_rq_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ReviewQueue


def _fake_request() -> Any:
    """Why: list_queue only touches request.app.state.usali_lookup.
    What: builds a minimal stand-in Request so the endpoint runs without a
    full FastAPI app / TestClient (and without httpx).
    Test: implicit — the endpoint tests below rely on it resolving to {}.
    """
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))


def test_should_keep_first_occurrence_when_nominals_duplicate() -> None:
    """Why: duplicate nominals are the exact data shape that crashed the table.
    What: the pure helper drops later duplicates, preserving order and the first
    record's fields.
    Test: two records share 'GL-100'; assert one survivor with code 'A'.
    """
    items = [
        {"nominal": "GL-100", "code": "A"},
        {"nominal": "GL-200", "code": "B"},
        {"nominal": "GL-100", "code": "C"},  # duplicate nominal, later
    ]

    result = main._dedupe_pending_items(items)

    nominals = [i["nominal"] for i in result]
    assert nominals == ["GL-100", "GL-200"]
    assert result[0]["code"] == "A"  # first occurrence wins


def test_queue_endpoint_dedupes_duplicate_nominals(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """Why: reproduces the production bug (duplicate nominals in the JSONL) all
    the way through the real endpoint and asserts the response is safe to key on.
    What: writes several pending records — including duplicate nominals — via a
    real ReviewQueue file, points the endpoint at it, and asserts the returned
    items have unique nominals.
    Test: 4 records / 2 unique nominals in -> 2 items out, each nominal once.
    """
    review_queue_cls = _load_review_queue_class()
    queue_file = tmp_path / "review.jsonl"
    queue = review_queue_cls(str(queue_file))

    # Simulate the append-per-classification behaviour that produces duplicates.
    records = [
        {"nominal": "4854", "code": "6110.10", "resolved": False},
        {"nominal": "4854", "code": "6110.20", "resolved": False},  # duplicate
        {"nominal": "2656", "code": "5100.00", "resolved": False},
        {"nominal": "2656", "code": "5100.00", "resolved": False},  # duplicate
    ]
    import json

    with queue_file.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec) + "\n")

    # Sanity: the raw queue really does contain duplicate nominals going in.
    raw = queue.list_pending()
    assert len(raw) == 4
    assert len({r["nominal"] for r in raw}) == 2

    # Route the endpoint at our temp, dedup-exercising queue.
    monkeypatch.setattr(main, "_build_review_queue", lambda: queue)

    response = main.list_queue(_fake_request())
    items = response["items"]

    nominals = [i["nominal"] for i in items]
    assert len(items) == 2
    assert sorted(nominals) == ["2656", "4854"]
    assert len(nominals) == len(set(nominals))  # no duplicate keys for the table
