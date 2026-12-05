# DataDash 6.0.29 — final verification

Verification performed against the source archive prepared for GitHub upload.

## Passed

| Check | Result |
|---|---:|
| Python bytecode compilation (`compileall app tests`) | Passed |
| Backend pytest suite | 248 passed |
| Frontend Node test suite (`node --test`) | 48 passed |
| README local documentation links | Checked; referenced paths exist |
| Secret/local artifact scan | No `.env`, private key, or local database files found |
| Python ASGI entry point | Confirmed app factory; use `uvicorn app.main:get_app --factory` |

## Fixes applied during this review

- Corrected the README's local backend command to use the actual `get_app` application factory.
- Changed frontend CI installation from `npm install` to deterministic `npm ci` (the lockfile is committed).
- Suppressed expected NumPy divide/invalid/overflow runtime warnings inside the restricted formula evaluator; invalid results continue to be converted to missing values.

## Additional Docker runtime check (Windows host, 2026-12-05)

The project was also built and started by the user with Docker Desktop on Windows:

- Backend and frontend Docker images built successfully; the frontend production build completed inside its image build.
- PostgreSQL, backend, and frontend containers reached healthy/running status.
- The backend health endpoint returned HTTP 200 in container logs.
- The frontend loaded in the browser at `http://localhost:8082`. Port `8081` was already occupied by another running DataDash container, so the host mapping was changed without stopping existing projects.

This confirms a successful local Compose startup. It does not constitute a full end-to-end test of every upload, cleaning, analysis, dashboard, sharing, and export workflow.

## Not verified

- Live Render deployment and external database connectivity.
- Full browser-level end-to-end coverage of every application workflow.
- Production operations such as backup restoration, monitoring, secret rotation, and multi-instance rate limiting.

Run the following on a machine with registry access and Docker before deployment:

```bash
cd frontend
npm ci
npm test
npm run build

cd ../backend
python -m pip install -r requirements-dev.txt
python -m compileall -q app tests
ruff check app tests
pytest -q

cd ..
docker compose config
docker compose build
```

A passing local test suite does not replace a post-deployment health check and a manual upload → prepare → analyze → dashboard → export smoke test.
