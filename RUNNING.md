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

## Known issues / follow-ups (as of 2026-07-17, not yet actioned)
- **Python version mismatch**: the `api/.venv` runs Python 3.9.6, but `api/pyproject.toml` requires `>=3.12`. Backend still runs, but this is a latent risk on a clean rebuild.
- **Outdated dependencies**: 8 npm packages have updates (including major bumps: vite 6→8, typescript 5→7, @sveltejs/vite-plugin-svelte 5→7) and ~30 Python packages. Upgrades were deferred; a full upgrade + Python 3.12 alignment should be done on a branch with a QA pass.
