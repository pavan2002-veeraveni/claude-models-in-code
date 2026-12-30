from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Any

from .db import create_run, finish_run, init_db
from .guardrails import redact_secrets
from .tasks import TASKS, execute

VALID_TASKS = tuple(task["id"] for task in TASKS)


def run_cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="Run any Topic 14 assessment task directly from the command line.",
    )
    parser.add_argument("--task", required=True, choices=VALID_TASKS, help="Assessment task ID.")
    parser.add_argument("--mode", default="demo", choices=("demo", "live"), help="Execution mode.")
    parser.add_argument("--prompt", default=None, help="Prompt text for sdk/tools/stop tasks.")
    parser.add_argument(
        "--document-file",
        default=None,
        help="Path to a UTF-8 text file for the long_context task.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Optional output path to save the JSON artifact.",
    )
    args = parser.parse_args(argv)

    document: str | None = None
    if args.document_file:
        doc_path = Path(args.document_file)
        if not doc_path.is_file():
            print(f"Error: document file not found: {doc_path}", file=sys.stderr)
            return 2
        document = doc_path.read_text(encoding="utf-8")

    payload: dict[str, Any] = {"prompt": args.prompt, "document": document}
    init_db()
    run_id = str(uuid.uuid4())
    create_run(run_id, args.task, args.mode, payload)

    try:
        result = execute(run_id, args.task, payload, args.mode)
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
    except Exception as exc:
        safe_message = redact_secrets(str(exc))
        result = {"status": "failed", "error": safe_message, "traces": []}
        run_status = "failed"
        finish_run(run_id, result, run_status, safe_message)

    record = {"run_id": run_id, "task": args.task, "mode": args.mode, "status": run_status, "result": result}
    rendered = json.dumps(record, indent=2)
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
    print(rendered)
    return 0 if run_status != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(run_cli())
