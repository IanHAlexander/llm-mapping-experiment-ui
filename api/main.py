"""FastAPI backend for the GL account -> USALI mapping tool.

The :class:`mapper.pipeline.MappingPipeline` is expensive to construct (it loads
ML models and builds/loads a ChromaDB index), so it is initialised exactly once
at application startup via the FastAPI lifespan handler and reused across all
requests. Per-request endpoints read it off ``app.state.pipeline``.
"""

from __future__ import annotations

import csv
import io
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any, AsyncGenerator

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from model_sync import maybe_sync_model

if TYPE_CHECKING:  # pragma: no cover - import only for type checking
    from mapper.pipeline import MappingPipeline

# Path to the sibling project's source tree, so ``import mapper`` resolves even
# when the editable install has not been wired up. Inserted at startup.
_MAPPER_SRC = str(
    (Path(__file__).parent / "../../llm-mapping-experiment/src").resolve()
)

# Default location of the human-review queue JSONL file. Overridable via the
# REVIEW_QUEUE_FILE environment variable.
_DEFAULT_REVIEW_QUEUE_FILE = str(
    (Path(__file__).parent / "../../llm-mapping-experiment/.queue/review.jsonl").resolve()
)


def _review_queue_file() -> str:
    """Resolve the review-queue file path from the environment."""
    return os.getenv("REVIEW_QUEUE_FILE", _DEFAULT_REVIEW_QUEUE_FILE)


def _dedupe_pending_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse pending queue items to one row per nominal, keeping the first.

    Why: The review-queue JSONL appends a new record every time a nominal is
    classified with low confidence, so the same logical nominal can appear many
    times (production: 4854 rows / 2656 unique). ``ReviewQueue.resolve`` keys
    only on the nominal and marks *every* matching unresolved record resolved at
    once, so duplicate rows are never independently actionable — surfacing them
    would only crash the keyed table client-side and confuse reviewers.
    What: Returns items in original order with later occurrences of an
    already-seen nominal dropped.
    Test: Feed a list with two records sharing a nominal and assert the result
    has one entry for that nominal, preserving the first occurrence's fields.
    """
    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for item in items:
        nominal = str(item.get("nominal", ""))
        if nominal in seen:
            continue
        seen.add(nominal)
        deduped.append(item)
    return deduped


def _build_review_queue() -> Any:
    """Construct a :class:`ReviewQueue` bound to the configured queue file.

    Imported lazily (and via the pipeline module, which loads ``ReviewQueue``
    by file path) to avoid importing the top-level ``queue`` package, which
    would shadow the stdlib ``queue`` module relied on by chromadb/anthropic.
    """
    from mapper.pipeline import ReviewQueue

    return ReviewQueue(_review_queue_file())


_DEFAULT_USALI_CSV = str(
    (Path(__file__).parent / "../../llm-mapping-experiment/data/usali12_codes.csv").resolve()
)


def _build_usali_lookup() -> dict[str, dict[str, str]]:
    """Load USALI codes CSV into a {code: {department, category, description}} dict."""
    lookup: dict[str, dict[str, str]] = {}
    path = Path(os.getenv("USALI_CSV", _DEFAULT_USALI_CSV))
    if not path.exists():
        return lookup
    with path.open(encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            code = row.get("code", "").strip()
            if code:
                lookup[code] = {
                    "department": row.get("department", ""),
                    "category": row.get("category", ""),
                    "description": row.get("description", ""),
                }
    return lookup


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Initialise the mapping pipeline once, at startup."""
    if _MAPPER_SRC not in sys.path:
        sys.path.insert(0, _MAPPER_SRC)

    # Pin the queue file path before importing the pipeline so that the
    # pipeline's internal ReviewQueue writes to the same file that
    # GET /api/queue reads from. Without this, the pipeline defaults to
    # .queue/review.jsonl relative to CWD, which differs from the absolute
    # path resolved in _DEFAULT_REVIEW_QUEUE_FILE.
    os.environ.setdefault("REVIEW_QUEUE_FILE", _DEFAULT_REVIEW_QUEUE_FILE)

    from mapper.pipeline import MappingPipeline

    use_trained = os.getenv("USE_TRAINED", "true").lower() == "true"
    if use_trained:
        model_dir = os.getenv(
            "MODEL_DIR", "../../llm-mapping-experiment/.trained_model"
        )
        # Optionally refresh the local model from S3 before it is loaded. This
        # is gated behind SYNC_MODEL_FROM_S3 and is a no-op (no S3 calls) when
        # unset, so default local-dev behaviour is unchanged. S3 failures are
        # swallowed inside maybe_sync_model, falling back to local files.
        maybe_sync_model(model_dir)
        pipeline = MappingPipeline(use_trained=True, model_dir=model_dir)
    else:
        pipeline = MappingPipeline(use_trained=False)

    app.state.pipeline = pipeline
    app.state.usali_lookup = _build_usali_lookup()
    try:
        yield
    finally:
        app.state.pipeline = None


app = FastAPI(title="LLM Mapping Experiment API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:4173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _get_pipeline(request: Request) -> "MappingPipeline":
    """Return the startup-initialised pipeline or fail loudly if missing."""
    pipeline = getattr(request.app.state, "pipeline", None)
    if pipeline is None:
        raise HTTPException(
            status_code=503, detail="Mapping pipeline is not initialised."
        )
    return pipeline


class MapRequest(BaseModel):
    """Single nominal-mapping request body."""

    nominal: str
    description: str | None = None
    dept_desc: str | None = None


class BatchMapRequest(BaseModel):
    """Batch nominal-mapping request body."""

    items: list[MapRequest]


class ResolveRequest(BaseModel):
    """Resolve a queued low-confidence prediction."""

    nominal: str
    correct_code: str


@app.post("/api/map")
def map_single(body: MapRequest, request: Request) -> dict[str, Any]:
    """Map a single GL nominal to a USALI code."""
    pipeline = _get_pipeline(request)
    result = pipeline.map(
        body.nominal, description=body.description, dept_desc=body.dept_desc
    )
    return result.to_dict()


@app.post("/api/map/batch")
def map_batch(body: BatchMapRequest, request: Request) -> dict[str, Any]:
    """Map a batch of GL nominals."""
    pipeline = _get_pipeline(request)
    results = [
        pipeline.map(
            item.nominal, description=item.description, dept_desc=item.dept_desc
        )
        for item in body.items
    ]
    return {"results": [r.to_dict() for r in results]}


_UPLOAD_OUTPUT_COLUMNS = [
    "nominal",
    "description",
    "dept_desc",
    "code",
    "usali_description",
    "confidence",
    "reasoning",
    "auto_accepted",
]


@app.post("/api/map/upload")
async def map_upload(
    request: Request, file: UploadFile = File(...)
) -> StreamingResponse:
    """Accept a CSV upload, map each row, and stream back a results CSV.

    Input columns: ``nominal`` (required), ``description`` (optional),
    ``dept_desc`` (optional). Output columns are defined by
    ``_UPLOAD_OUTPUT_COLUMNS``.
    """
    pipeline = _get_pipeline(request)

    raw = await file.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=400, detail="Uploaded file must be UTF-8 encoded CSV."
        ) from exc

    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None or "nominal" not in reader.fieldnames:
        raise HTTPException(
            status_code=400, detail="CSV must include a 'nominal' column."
        )

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=_UPLOAD_OUTPUT_COLUMNS)
    writer.writeheader()

    for row in reader:
        nominal = (row.get("nominal") or "").strip()
        if not nominal:
            continue
        description = (row.get("description") or "").strip() or None
        dept_desc = (row.get("dept_desc") or "").strip() or None

        result = pipeline.map(
            nominal, description=description, dept_desc=dept_desc
        )
        writer.writerow(
            {
                "nominal": result.nominal,
                "description": description or "",
                "dept_desc": dept_desc or "",
                "code": result.code,
                "usali_description": result.description,
                "confidence": result.confidence,
                "reasoning": result.reasoning,
                "auto_accepted": result.auto_accepted,
            }
        )

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=results.csv"},
    )


@app.get("/api/queue")
def list_queue(request: Request) -> dict[str, Any]:
    """List pending (unresolved) review-queue items."""
    queue = _build_review_queue()
    usali_lookup: dict[str, dict[str, str]] = getattr(request.app.state, "usali_lookup", {})
    # Dedupe by nominal so the response carries no duplicate logical rows; the
    # frontend keys its table on nominal and resolution is nominal-scoped.
    items = _dedupe_pending_items(queue.list_pending())
    for item in items:
        code = str(item.get("code", ""))
        meta = usali_lookup.get(code, {})
        dept = meta.get("department", "")
        cat = meta.get("category", "")
        desc = meta.get("description", item.get("description", ""))
        parts = [p for p in [dept, cat, desc] if p]
        item["usali_path"] = " > ".join(parts) if parts else desc
    return {"items": items}


@app.post("/api/queue/resolve")
def resolve_queue_item(body: ResolveRequest) -> dict[str, Any]:
    """Resolve a queued prediction with the human-confirmed correct code."""
    queue = _build_review_queue()
    queue.resolve(body.nominal, body.correct_code)
    return {"success": True}


@app.delete("/api/queue")
def clear_queue() -> dict[str, Any]:
    """Delete all queue entries (resolved and unresolved) by removing the file."""
    path = Path(_review_queue_file())
    if path.exists():
        path.unlink()
    return {"success": True}


@app.get("/api/health")
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}
