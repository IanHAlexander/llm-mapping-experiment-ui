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

## Known issues / follow-ups (as of 2026-07-20)

- **Duplicate items crash /queue (GitHub issue #4)** — `/queue` crashes with a fatal Svelte 5 `each_key_duplicate` error at `src/routes/queue/+page.svelte:138` (keyed each on `item.nominal`, but backend `/api/queue` returns duplicate nominals — observed 4854 rows / 2656 unique). Spinner hangs forever; table never mounts. Home `/` unaffected; backend responds fine (~27ms). Fix: unique each-key (row id or `item.nominal + '::' + index`) AND dedupe/reject duplicates server-side in the `api/main.py` `/api/queue` handler. Status: OPEN.

- **First file drop produces no downloaded result file, second works (NOT ticketed yet)** — Frontend download bug in `src/routes/batch/+page.svelte:27-32`: `URL.revokeObjectURL(url)` called synchronously in the same tick as `a.click()`, and the anchor is never appended to the DOM. Timing/browser-sensitive. Backend `/api/map/upload` returns a full valid CSV on both first and second upload (verified) — purely frontend. Amplifier: trained classifier encoder is lazy-loaded on first `predict()` (`trained_classifier.py:495`), making the first upload slow and widening the race. Fix: `document.body.appendChild(a)` before click, `a.remove()` after, `setTimeout(() => URL.revokeObjectURL(url), 1000)`, and read `blob.text()` before creating the object URL. Optional: warm the classifier in the FastAPI lifespan. Status: root-caused, NOT ticketed, NOT fixed.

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
