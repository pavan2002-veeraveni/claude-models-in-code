# Topic 14 Assessment Lab — Documentation

Complete engineering, testing, and operational documentation for the **Topic 14 Assessment Lab** (`Claude Models in Code`): a local-first full-stack workbench built with **FastAPI**, **SQLite**, and a **vanilla HTML/CSS/JS** frontend, packaged with **Docker** and **GitHub Actions CI/CD**.

## Documentation Index

| Document | Contents |
|---|---|
| [Complete Project Document](../PROJECT_DOCUMENT.md) | Single assessor-ready end-to-end document covering planning, architecture, data model, API, function calling, guardrails, testing, verified results, reflection, and submission checklist. |
| [System Design](./system-design.md) | High-level architecture, component and sequence diagrams (Mermaid), SQLite schema (ER diagram), REST API contract, data flow, and security boundaries. |
| [Codebase Reference](./codebase.md) | Repository directory layout, file-by-file module responsibilities, pinned dependencies (`requirements.txt`), and environment configuration matrix. |
| [Implementation Guide](./implementation.md) | Task-by-task implementation of all five Topic 14 tasks (SDK setup, Tool use, Stop reasons, Long context, Cross-vendor diff), centralized guardrails, trace events, and frontend behavior. |
| [Execution Guide](./execution.md) | Local Python setup, PowerShell/Bash environment variable setup, running locally or in Docker, runnable API commands for every task, and troubleshooting. |
| [Testing & Results](./testing-and-results.md) | Test strategy, full catalog of all 58 automated tests (unit + integration), actual `pytest` output, secret-scan result, Docker smoke-test result, and Topic 14 rubric evaluation matrix. |
| [Deployment & CI/CD](./deployment-and-cicd.md) | Multi-stage `Dockerfile` design, `.dockerignore` hygiene, and the single GitHub Actions pipeline (`.github/workflows/ci-cd.yml`). |

## Project Quick Facts

- **Backend:** Python 3.12+ (tested locally on 3.13.15; Docker image uses 3.12-slim), FastAPI `0.115.12`, Uvicorn `0.34.0`, Pydantic `2.10.6`
- **Model SDKs:** Anthropic `0.49.0`, OpenAI `1.68.2`
- **Frontend:** Vanilla HTML5, CSS3, ES JavaScript (no build step, no `node_modules`)
- **Database & Artifacts:** SQLite (`./data/topic14.db` relative to `backend/`) + JSON artifacts (`./artifacts/<run_id>.json` relative to repo root)
- **Automated Tests:** `58 passed, 1 warning` (`pytest -v` across `test_app.py` and `test_units.py`)
- **Container:** Non-root user (`appuser`, UID `10001`), port `8000`, stdlib `HEALTHCHECK` on `/api/health`
