from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import settings
from .db import create_run, finish_run, get_run, init_db, list_runs
from .guardrails import redact_secrets
from .tasks import TASKS, execute

@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    (ROOT / settings.artifact_dir).mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title="Topic 14 Assessment Lab", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "frontend"


class RunRequest(BaseModel):
    task: str
    mode: str = "demo"
    prompt: str | None = Field(default=None, max_length=20000)
    document: str | None = Field(default=None, max_length=1_000_000)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "topic14-assessment-lab"}


@app.get("/api/tasks")
def tasks() -> dict[str, Any]:
    return {"tasks": TASKS, "providers": {"anthropic_configured": bool(settings.anthropic_api_key), "openai_configured": bool(settings.openai_api_key)}}


@app.get("/api/runs")
def runs() -> dict[str, Any]:
    return {"runs": list_runs()}


@app.get("/api/runs/{run_id}")
def run_detail(run_id: str) -> dict[str, Any]:
    item = get_run(run_id)
    if item is None:
        raise HTTPException(404, "Run not found")
    return item


@app.post("/api/runs")
def start_run(req: RunRequest, background_tasks: BackgroundTasks) -> dict[str, Any]:
    if req.task not in {t["id"] for t in TASKS}:
        raise HTTPException(422, "Unknown task")
    if req.mode not in {"demo", "live"}:
        raise HTTPException(422, "mode must be demo or live")
    data = req.model_dump(exclude={"task", "mode"})
    run_id = str(uuid.uuid4())
    create_run(run_id, req.task, req.mode, data)
    if req.mode == "live":
        background_tasks.add_task(perform_run, run_id, req.task, req.mode, data)
        return {"run": get_run(run_id)}
    try:
        perform_run(run_id, req.task, req.mode, data)
    except Exception as exc:
        safe_message = redact_secrets(str(exc))
        finish_run(run_id, {"status": "failed", "error": safe_message, "traces": []}, "failed", safe_message)
        raise HTTPException(400, safe_message) from exc
    return {"run": get_run(run_id)}


def perform_run(run_id: str, task: str, mode: str, data: dict[str, Any]) -> None:
    artifact_dir = ROOT / settings.artifact_dir
    artifact_dir.mkdir(parents=True, exist_ok=True)
    artifact = artifact_dir / f"{run_id}.json"
    try:
        result = execute(run_id, task, data, mode)
        result_status = result.get("status")
        if result_status in {"failed", "quarantined"}:
            run_status = "failed"
            error_msg = result.get("error")
        elif result_status == "incomplete":
            run_status = "incomplete"
            error_msg = result.get("error")
        else:
            run_status = "completed"
            error_msg = None
        finish_run(run_id, result, run_status, error_msg)
        artifact.write_text(json.dumps({"run_id": run_id, "task": task, "mode": mode, "result": result}, indent=2), encoding="utf-8")
    except Exception as exc:
        safe_message = redact_secrets(str(exc))
        failure = {"status": "failed", "error": safe_message, "traces": []}
        finish_run(run_id, failure, "failed", safe_message)
        artifact.write_text(json.dumps({"run_id": run_id, "task": task, "mode": mode, "result": failure}, indent=2), encoding="utf-8")


@app.get("/api/runs/{run_id}/artifact")
def artifact(run_id: str) -> FileResponse:
    item = get_run(run_id)
    artifact_root = (ROOT / settings.artifact_dir).resolve()
    path = (artifact_root / f"{run_id}.json").resolve()
    if item is None or not path.is_relative_to(artifact_root) or not path.exists():
        raise HTTPException(404, "Artifact not found")
    return FileResponse(path, media_type="application/json", filename=f"topic14-{run_id}.json")


if WEB.exists():
    app.mount("/", StaticFiles(directory=WEB, html=True), name="frontend")
