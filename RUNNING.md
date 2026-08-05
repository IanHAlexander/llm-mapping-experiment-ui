# Running llm-mapping-experiment-ui

## Stack
- Frontend: SvelteKit 5 + Vite 6 + Tailwind 4 (project root)
- Backend: FastAPI in `api/`, managed with `uv`

## Backend (port 8000)
```
cd api && uv run uvicorn main:app --port 8000 --reload
```
- Health check: `GET http://localhost:8000/api/health` → `{"status":"ok"}`
- Data endpoint: `GET http://localhost:8000/api/queue`
- Loads ML model weights (torch/transformers) on startup, so first start is slow.

## Frontend (port 5173)
```
npm run dev
```
- Serves on http://localhost:5173/ (falls back to 5174 if 5173 is in use).
- `vite.config.ts` proxies `/api` → `http://localhost:8000`.
- Frontend API calls live in `src/lib/api.ts`: `/api/map`, `/api/map/upload`, `/api/queue` (GET & DELETE), `/api/queue/resolve`.

## Verifying the proxy wiring
`GET http://localhost:5173/api/queue` should return backend JSON (proves `/api` → localhost:8000).

## Stopping
```
pkill -f "vite dev"          # UI
pkill -f "uvicorn main:app"  # backend
pkill -f "uv run"            # backend uv wrapper
```

## Known issues / follow-ups (as of 2026-08-05)

- **RESOLVED: Duplicate items crash /queue (GitHub issue #4)** — Fixed via unique composite each-key (`nominal::index`) in `src/routes/queue/+page.svelte` + server-side dedup (`_dedupe_pending_items()`) in `api/main.py`'s `GET /api/queue` handler. **PR #6, merge commit `06372d4`**. QA-verified: `/api/queue` deduped 4→2 rows, `/queue` rendered with zero console errors.

- **RESOLVED: First file drop produces no downloaded result file (GitHub issue #5)** — Fixed DOM/timing race in `src/routes/batch/+page.svelte`: appended anchor before click, removed after, deferred `URL.revokeObjectURL()` via `setTimeout(...,1000)`. **PR #7, merge commit `b5fd1f2`**. QA-verified: first cold-start upload produced 776-byte `results.csv` download.

- **Outdated dependencies**: `uv` runs backend tests on Python 3.14.6 (satisfies `>=3.12` in `api/pyproject.toml`). Deps generally outdated: npm majors vite 6→8, TS 5→7; ~30 Python packages. Upgrades remain deferred pending full branch + QA pass.

## S3 model sync (backend)

Feature merged via PR #2/#3. Allows trained classifier to sync from AWS S3 on startup (gated by env var, safe defaults).

**Public API** (`api/model_sync.py`):
- `sync_enabled()` — check if sync is enabled
- `model_version()` — get env `MODEL_VERSION` (default `latest`)
- `s3_bucket()` — get env `MODEL_S3_BUCKET` (default `hotstats-llm-mapping`)
- `sync_model_from_s3(model_dir, ...)` — downloads `classifier.joblib`, `label_encoder.joblib`, `code_to_name.joblib` from `s3://<bucket>/models/<version>/`
- `maybe_sync_model(model_dir)` — gated entrypoint

**Enablement**:
- Set env `SYNC_MODEL_FROM_S3` to a truthy value (`true/1/yes/on`); off (default local dev) = no-op, no S3 calls
- `api/main.py` calls `maybe_sync_model(model_dir)` in FastAPI lifespan before constructing `MappingPipeline` (when `USE_TRAINED` is set)
- Graceful fallback if boto3/credentials/objects missing (never crashes)

**Testing**:
- Backend tests: `cd api && uv run pytest` (22 tests pass)

## Session log

### 2026-07-20
- Completed: resolved merge conflict on PR #2 (S3 model sync) — 22/22 backend tests pass, PR merged. Created issue #4 (duplicate /queue crash).
- Key findings: /queue hang = Svelte each_key_duplicate crash (issue #4); first-drop no-download = unsafe blob-download in batch/+page.svelte (not ticketed).
- Next: fix issue #4; ticket + fix batch download bug; consider deleting merged branch feat/1-s3-model-sync.

### 2026-07-29
- Completed: Verified backend (FastAPI/uvicorn, port 8000) and frontend (Vite/SvelteKit, port 5173) dev servers were already running and healthy (health check, HTTP 200, and Vite /api proxy to backend all verified with curl). Later in session, cleanly stopped both servers via `pkill -f "uvicorn main:app"` and `pkill -f "vite dev"`, confirmed via lsof that ports 8000/5173/5174 were freed and curl calls to both failed as expected.
- Key finding: No new bugs surfaced this session; the two known open issues remain outstanding — duplicate-nominal crash on /queue (GitHub issue #4) and the unticketed first-file-drop no-download bug in src/routes/batch/+page.svelte (still not ticketed, still not fixed).
- Next: Fix issue #4 (unique each-key + server-side dedupe in api/main.py /api/queue handler); file a ticket for the batch download race and apply the fix described earlier in this doc (appendChild before click, remove after, delayed revokeObjectURL, read blob.text() first); servers are currently stopped — restart per the "Backend"/"Frontend" sections above when resuming work.

### 2026-08-05
- Completed: Fixed and merged two bugs — **issue #4** (duplicate /queue crash, PR #6, `06372d4`) and **issue #5** (first-file-drop no-download, PR #7, `b5fd1f2`). Both merged to `main`, verified against live running app before merge.
  - Issue #4: Unique composite each-key (`nominal::index`) in `src/routes/queue/+page.svelte` + server-side dedup in `api/main.py` `/api/queue` handler. QA: `/api/queue` deduped 4→2 rows, page renders with zero console errors.
  - Issue #5: DOM/timing race fixed by appending anchor before click, removing after, deferring `URL.revokeObjectURL()` via `setTimeout(...,1000)`. QA: first cold-start upload produced valid 776-byte `results.csv` download.
  - Cleanup: worktrees removed (`git worktree remove` + prune). Local `main` confirmed in sync with `origin/main`.
- Key finding: Most of session's later work moved to sibling `llm-mapping-experiment` repo for model-accuracy experiments (see that repo's session-2026-08-05.md) — no further bugs from this session besides pre-existing outdated-dependencies item.
- Next: Outdated dependencies remain open; fixes deferred pending full branch + QA pass.
