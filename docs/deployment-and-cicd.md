# Deployment & CI/CD

## 1. Docker Image Architecture (`Dockerfile`)

The container image uses a **two-stage `python:3.12-slim` build**:

1. **`builder` stage:** Creates `/opt/venv`, upgrades `pip`, and installs exact pinned dependencies from `backend/requirements.txt` with `PIP_NO_CACHE_DIR=1`.
2. **`runtime` stage:**
   - Creates dedicated non-root user `appuser` (UID `10001`, GID `10001`, `/sbin/nologin`).
   - Copies only `/opt/venv`, `backend/`, and `frontend/` (no build caches or `.venv`).
   - Creates writable `/app/backend/data` (SQLite DB) and `/app/artifacts` (JSON artifacts) owned by `appuser`.
   - Sets `WORKDIR /app/backend` so `main.py` resolves `ROOT=/app`, serves `/app/frontend`, writes `/app/artifacts`, and stores SQLite at `./data/topic14.db`.
   - Exposes port `8000`, configures a stdlib Python `HEALTHCHECK` against `/api/health`, and launches `uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers`.

### `.dockerignore` Hygiene
Excludes `.env*` (retaining `.env.example`), nested `**/.venv/` / `**/__pycache__/` / `**/.pytest_cache/`, runtime SQLite databases, generated artifacts (retaining `backend/traces/*.json`), `.git/`, `.github/`, `.vscode/`, and docs. Keeping `**/.venv/` excluded keeps incremental build context under `70 KB`.

## 2. Single CI/CD Pipeline (`.github/workflows/ci-cd.yml`)

```mermaid
flowchart LR
    B["backend-ci\n(Python 3.12, compileall,\ntrace JSON, pytest -v)"] --> D["docker-ci\n(Buildx build, smoke tests,\nnon-root UID, Trivy scan)"]
    F["frontend-ci\n(Node 22, asset check,\nnode --check app.js)"] --> D
    D -->|"push to main or v* tag"| P["publish\n(multi-arch amd64/arm64\npush to GHCR)"]
```

### Triggers & Controls
- Runs on `push` to `main` and `v*` tags, `pull_request` to `main`, and manual `workflow_dispatch`.
- Cancels stale pull-request runs via `concurrency`.
- Least-privilege permissions: `contents: read` at workflow level; `packages: write` scoped strictly to the `publish` job.

### Job Breakdown

| Job | Key Steps |
|---|---|
| **`backend-ci`** | Python `3.12` with pip cache (`backend/requirements.txt`), `compileall -q app tests`, JSON validation of `backend/traces/*.json`, `pytest -v` with provider keys explicitly unset. |
| **`frontend-ci`** | Verifies `frontend/index.html`, `frontend/styles.css`, and `frontend/app.js` exist; validates JS syntax with `node --check frontend/app.js` (no bundler or `package.json`). |
| **`docker-ci`** | Builds image via Buildx with GHA layer cache; starts container detached; verifies `/`, `/api/health`, `/api/tasks`, `POST /api/runs` (`tools` demo + `tool_use_id` linkage), and `/api/runs/{id}/artifact`; checks non-root UID (`!= 0`); runs Trivy `CRITICAL,HIGH` scan (`ignore-unfixed: true`, report-only `exit-code: "0"`). |
| **`publish`** | Runs only on `push` to `main` or `v*` tags; logs in to `ghcr.io` using `GITHUB_TOKEN`; generates OCI tags (`branch`, `semver`, `sha-`) via `docker/metadata-action`; pushes multi-arch `linux/amd64,linux/arm64` image. |

## 3. Repository Layout Note for GitHub Actions

Ensure the contents of `topic14-assessment-lab/` sit at the GitHub repository root so `.github/workflows/ci-cd.yml` and `Dockerfile` are discovered automatically by GitHub Actions.
