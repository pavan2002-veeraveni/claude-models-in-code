from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import config, db, main, providers, tasks, tools
from app.guardrails import calculate_cost_usd, redact_secrets
from app.main import app
from app.tasks import PROMPTS, TASKS, _call, _demo_task
from app.tools import run_tool_agent, word_count


class APITimeoutError(Exception):
    """Simulated Anthropic/OpenAI timeout exception matching provider error class name."""


class RateLimitError(Exception):
    """Simulated transient rate-limit exception."""


class AuthenticationError(Exception):
    """Simulated non-transient auth exception."""


def _msg_response(content, stop_reason: str = "end_turn", in_tok: int = 12, out_tok: int = 6):
    return SimpleNamespace(
        content=content,
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=in_tok, output_tokens=out_tok),
    )


def _text_block(text: str):
    return SimpleNamespace(type="text", text=text)


def _tool_use_block(block_id: str, name: str, tool_input):
    return SimpleNamespace(type="tool_use", id=block_id, name=name, input=tool_input)


def _run_live(client: TestClient, payload: dict) -> dict:
    """Submit a live run and fetch its persisted record after BackgroundTasks completes."""
    response = client.post("/api/runs", json=payload)
    assert response.status_code == 200, response.text
    run_id = response.json()["run"]["id"]
    detail = client.get(f"/api/runs/{run_id}")
    assert detail.status_code == 200, detail.text
    return detail.json()


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Run each API test against an isolated SQLite DB and artifact directory."""
    test_db = tmp_path / "test_topic14.db"
    artifact_dir = tmp_path / "artifacts"
    artifact_dir.mkdir()
    isolated_settings = replace(
        config.settings,
        database_url=f"sqlite:///{test_db.as_posix()}",
        artifact_dir=str(artifact_dir),
    )
    monkeypatch.setattr(config, "settings", isolated_settings)
    monkeypatch.setattr(db, "settings", isolated_settings)
    monkeypatch.setattr(main, "settings", isolated_settings)
    monkeypatch.setattr(providers, "settings", isolated_settings)
    monkeypatch.setattr(tasks, "settings", isolated_settings)
    monkeypatch.setattr(tools, "settings", isolated_settings)
    monkeypatch.setattr(main, "ROOT", tmp_path)
    with TestClient(app) as client:
        yield client, tmp_path


# ---------------------------------------------------------------------------
# API contract, static serving & artifact persistence
# ---------------------------------------------------------------------------


def test_health_and_tasks(isolated_client):
    client, _ = isolated_client
    health = client.get("/api/health").json()
    assert health == {"status": "ok", "service": "topic14-assessment-lab"}
    task_ids = [x["id"] for x in client.get("/api/tasks").json()["tasks"]]
    assert task_ids == ["sdk", "tools", "stop", "long_context", "comparison"]


def test_frontend_served_at_root(isolated_client):
    client, _ = isolated_client
    response = client.get("/")
    assert response.status_code == 200
    assert "Topic 14" in response.text


def test_unknown_task_rejected(isolated_client):
    client, _ = isolated_client
    response = client.post("/api/runs", json={"task": "not-a-task", "mode": "demo"})
    assert response.status_code == 422


def test_invalid_mode_rejected(isolated_client):
    client, _ = isolated_client
    response = client.post("/api/runs", json={"task": "sdk", "mode": "invalid"})
    assert response.status_code == 422


def test_artifact_download_and_path_traversal_blocked(isolated_client):
    client, _ = isolated_client
    created = client.post("/api/runs", json={"task": "sdk", "mode": "demo"}).json()["run"]
    assert created["status"] == "completed"
    downloaded = client.get(f"/api/runs/{created['id']}/artifact")
    assert downloaded.status_code == 200
    assert downloaded.json()["run_id"] == created["id"]

    assert client.get("/api/runs/does-not-exist/artifact").status_code == 404
    assert client.get("/api/runs/..%2F..%2F.env/artifact").status_code == 404


def test_missing_optional_prompt_and_document_do_not_crash(isolated_client, monkeypatch):
    client, _ = isolated_client
    fake_client = SimpleNamespace(
        messages=SimpleNamespace(
            create=lambda **kwargs: _msg_response([_text_block("ready")], "end_turn")
        )
    )
    monkeypatch.setattr(providers, "anthropic_client", lambda: fake_client)

    run_sdk = _run_live(client, {"task": "sdk", "mode": "live"})
    assert run_sdk["status"] == "completed"
    assert run_sdk["result"]["response"] == "ready"

    run_lc = _run_live(client, {"task": "long_context", "mode": "live"})
    assert run_lc["status"] == "failed"
    assert "100,000" in run_lc["error"]


# ---------------------------------------------------------------------------
# Task 1 — SDK setup (success + failure)
# ---------------------------------------------------------------------------


def test_sdk_live_uses_top_level_system_parameter(isolated_client, monkeypatch):
    client, _ = isolated_client
    captured: dict = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        return _msg_response([_text_block("ready")], "end_turn", in_tok=15, out_tok=2)

    fake_client = SimpleNamespace(messages=SimpleNamespace(create=fake_create))
    monkeypatch.setattr(providers, "anthropic_client", lambda: fake_client)

    run = _run_live(client, {"task": "sdk", "mode": "live", "prompt": "Reply ready"})
    assert run["status"] == "completed"
    assert run["result"]["status"] == "live"
    assert run["result"]["response"] == "ready"
    assert run["result"]["validation"] == "passed"
    assert run["result"]["input_tokens"] == 15
    assert run["result"]["output_tokens"] == 2
    assert isinstance(captured["system"], str) and captured["system"]
    assert all(m["role"] != "system" for m in captured["messages"])
    assert len(run["provider_calls"]) == 1
    assert run["provider_calls"][0]["outcome"] == "success"


def test_sdk_live_quarantines_empty_output(isolated_client, monkeypatch):
    client, _ = isolated_client
    fake_client = SimpleNamespace(
        messages=SimpleNamespace(
            create=lambda **kwargs: _msg_response([_text_block("   ")], "end_turn")
        )
    )
    monkeypatch.setattr(providers, "anthropic_client", lambda: fake_client)

    run = _run_live(client, {"task": "sdk", "mode": "live", "prompt": "Reply ready"})
    assert run["status"] == "failed"
    assert run["result"]["status"] == "quarantined"
    assert run["result"]["validation"] == "quarantined"
    assert run["result"]["response"] is None
    assert any(t["event"] == "validation_failed" for t in run["result"]["traces"])


def test_live_mode_without_key_fails_clearly(isolated_client, monkeypatch):
    client, _ = isolated_client

    def no_key():
        raise RuntimeError("ANTHROPIC_API_KEY is not configured; live Claude calls are unavailable.")

    monkeypatch.setattr(providers, "anthropic_client", no_key)
    run = _run_live(client, {"task": "sdk", "mode": "live", "prompt": "ready"})
    assert run["status"] == "failed"
    assert run["error"] is not None and "ANTHROPIC_API_KEY" in run["error"]
    assert run["provider_calls"][0]["outcome"] == "failed"


def test_sdk_rejects_over_budget_prompt(isolated_client, monkeypatch):
    client, _ = isolated_client
    # API schema boundary: > 20,000 chars rejected with HTTP 422
    resp = client.post("/api/runs", json={"task": "sdk", "mode": "live", "prompt": "a" * 20001})
    assert resp.status_code == 422

    # Orchestrator token-budget guardrail logs budget_rejected trace
    tight = replace(tasks.settings, max_input_tokens=10)
    monkeypatch.setattr(tasks, "settings", tight)
    run = _run_live(client, {"task": "sdk", "mode": "live", "prompt": "a" * 100})
    assert run["status"] == "failed"
    assert "budget" in run["error"].lower()


# ---------------------------------------------------------------------------
# Task 2 — Tool use (success + failures)
# ---------------------------------------------------------------------------


def test_demo_tool_links_result_to_use_id():
    traces = []
    result = _demo_task("test", "tools", {}, traces)
    assert result["tool_result"]["tool_use_id"] == result["tool_use"]["id"]
    assert result["status"] == "simulated"


def test_word_count_rejects_invalid_input():
    with pytest.raises(ValueError):
        word_count(12)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        word_count("x" * 20001)


def test_tool_agent_full_cycle_links_tool_result_id(isolated_client, monkeypatch):
    client, _ = isolated_client
    turn_messages: list = []
    calls = 0

    def fake_create(**kwargs):
        nonlocal calls
        calls += 1
        turn_messages.append(list(kwargs["messages"]))
        if calls == 1:
            return _msg_response(
                [_tool_use_block("toolu_abc123", "word_count", {"text": "one two three four"})],
                stop_reason="tool_use",
            )
        return _msg_response([_text_block("There are 4 words.")], stop_reason="end_turn")

    fake_client = SimpleNamespace(messages=SimpleNamespace(create=fake_create))
    monkeypatch.setattr(tools, "anthropic_client", lambda: fake_client)

    run = _run_live(client, {"task": "tools", "mode": "live", "prompt": "Count one two three four"})
    assert run["status"] == "completed"
    res = run["result"]
    assert res["status"] == "live"
    assert res["validation"] == "passed"
    assert res["hop_count"] == 2
    assert res["response"] == "There are 4 words."
    assert res["tool_results"][0] == {
        "type": "tool_result",
        "tool_use_id": "toolu_abc123",
        "content": "4",
    }
    # Second turn must carry the matching tool_result block back to Claude.
    assert turn_messages[1][-1]["role"] == "user"
    assert turn_messages[1][-1]["content"][0]["tool_use_id"] == "toolu_abc123"
    assert len(run["provider_calls"]) == 2
    assert any(t["event"] == "tool_execution" for t in res["traces"])


def test_tool_agent_rejects_unknown_tool_and_malformed_input(isolated_client, monkeypatch):
    client, _ = isolated_client

    unknown_client = SimpleNamespace(
        messages=SimpleNamespace(
            create=lambda **kwargs: _msg_response(
                [_tool_use_block("toolu_bad", "shell_exec", {"cmd": "ls"})],
                stop_reason="tool_use",
            )
        )
    )
    monkeypatch.setattr(tools, "anthropic_client", lambda: unknown_client)
    run = _run_live(client, {"task": "tools", "mode": "live", "prompt": "hi"})
    assert run["status"] == "failed"
    assert "allow-list" in run["error"]

    extra_key_client = SimpleNamespace(
        messages=SimpleNamespace(
            create=lambda **kwargs: _msg_response(
                [_tool_use_block("toolu_bad2", "word_count", {"text": "hi", "extra": 1})],
                stop_reason="tool_use",
            )
        )
    )
    monkeypatch.setattr(tools, "anthropic_client", lambda: extra_key_client)
    run2 = _run_live(client, {"task": "tools", "mode": "live", "prompt": "hi"})
    assert run2["status"] == "failed"
    assert "allow-list" in run2["error"]

    empty_blocks_client = SimpleNamespace(
        messages=SimpleNamespace(
            create=lambda **kwargs: _msg_response([_text_block("no tool")], stop_reason="tool_use")
        )
    )
    monkeypatch.setattr(tools, "anthropic_client", lambda: empty_blocks_client)
    run3 = _run_live(client, {"task": "tools", "mode": "live", "prompt": "hi"})
    assert run3["status"] == "failed"
    assert "no tool_use blocks" in run3["error"]


def test_tool_agent_enforces_hop_limit_and_logs(isolated_client, monkeypatch):
    client, _ = isolated_client
    monkeypatch.setattr(tools, "settings", replace(tools.settings, max_hops=2))
    looping_client = SimpleNamespace(
        messages=SimpleNamespace(
            create=lambda **kwargs: _msg_response(
                [_tool_use_block("toolu_loop", "word_count", {"text": "loop"})],
                stop_reason="tool_use",
            )
        )
    )
    monkeypatch.setattr(tools, "anthropic_client", lambda: looping_client)
    run = _run_live(client, {"task": "tools", "mode": "live", "prompt": "loop"})
    assert run["status"] == "incomplete"
    assert run["result"]["stop_reason"] == "hop_limit"
    assert run["result"]["hop_count"] == 2
    assert any(t["event"] == "hop_limit" for t in run["result"]["traces"])


def test_tool_agent_non_transient_error_does_not_retry_and_records_failure(isolated_client, monkeypatch):
    client, _ = isolated_client
    attempts = 0

    def fail_auth(**kwargs):
        nonlocal attempts
        attempts += 1
        raise AuthenticationError("invalid key sk-ant-secret1234567890")

    monkeypatch.setattr(
        tools, "anthropic_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=fail_auth))
    )
    run = _run_live(client, {"task": "tools", "mode": "live", "prompt": "hi"})
    assert attempts == 1
    assert run["status"] == "failed"
    assert "1 attempt(s)" in run["error"]
    assert "sk-ant-secret" not in run["error"]
    assert "[REDACTED]" in run["error"]
    assert run["provider_calls"][0]["outcome"] == "failed"


def test_tool_agent_retries_transient_timeout_then_succeeds(isolated_client, monkeypatch):
    attempts = 0

    def flaky_create(**kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise APITimeoutError("Request timed out")
        return _msg_response([_text_block("Recovered")], "end_turn")

    monkeypatch.setattr(tools.time, "sleep", lambda _: None)
    monkeypatch.setattr(
        tools, "anthropic_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=flaky_create))
    )
    traces: list = []
    run_id = "tool-timeout-test"
    db.create_run(run_id, "tools", "live", {"prompt": "hi"})
    result = run_tool_agent(run_id, "hi", traces)
    assert attempts == 2
    assert result["status"] == "live"
    assert result["response"] == "Recovered"
    assert any(t["event"] == "timeout" for t in traces)
    assert any(t["event"] == "retry" for t in traces)


# ---------------------------------------------------------------------------
# Task 3 — Stop reasons (all branches + failure)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stop_reason", "text", "expected_db_status", "expected_branch", "expected_validation"),
    [
        ("end_turn", "complete answer", "completed", "complete", "passed"),
        ("max_tokens", "partial ans", "incomplete", "incomplete", "truncated"),
        ("tool_use", "", "completed", "continue_tool_cycle", "action_required"),
        ("refusal", "", "failed", "unknown", "quarantined"),
        ("end_turn", "   ", "failed", "complete", "quarantined"),
    ],
)
def test_stop_reason_branches(
    isolated_client,
    monkeypatch,
    stop_reason,
    text,
    expected_db_status,
    expected_branch,
    expected_validation,
):
    client, _ = isolated_client
    fake_client = SimpleNamespace(
        messages=SimpleNamespace(
            create=lambda **kwargs: _msg_response([_text_block(text)], stop_reason=stop_reason)
        )
    )
    monkeypatch.setattr(providers, "anthropic_client", lambda: fake_client)

    run = _run_live(client, {"task": "stop", "mode": "live", "prompt": "Test stop reason"})
    assert run["status"] == expected_db_status
    assert run["result"]["branch"] == expected_branch
    assert run["result"]["validation"] == expected_validation
    assert any(t["event"] == "stop_reason_branch" for t in run["result"]["traces"])


# ---------------------------------------------------------------------------
# Task 4 — Long context (success + failure)
# ---------------------------------------------------------------------------


def test_long_context_requires_real_100k_estimate_in_live_mode(isolated_client):
    client, _ = isolated_client
    run = _run_live(client, {"task": "long_context", "mode": "live", "document": "short"})
    assert run["status"] == "failed"
    assert "100,000" in run["error"]


def test_long_context_rejects_over_token_budget(isolated_client):
    client, _ = isolated_client
    # 125,000 estimated tokens (> default MAX_INPUT_TOKENS=120,000)
    run = _run_live(
        client, {"task": "long_context", "mode": "live", "document": "x" * 500_000}
    )
    assert run["status"] == "failed"
    assert "budget" in run["error"].lower()


def test_long_context_live_reports_usage_latency_and_cost(isolated_client, monkeypatch):
    client, _ = isolated_client
    fake_client = SimpleNamespace(
        messages=SimpleNamespace(
            create=lambda **kwargs: _msg_response(
                [_text_block("Executive summary of key themes.")],
                stop_reason="end_turn",
                in_tok=102_500,
                out_tok=400,
            )
        )
    )
    monkeypatch.setattr(providers, "anthropic_client", lambda: fake_client)

    run = _run_live(
        client, {"task": "long_context", "mode": "live", "document": "a" * 400_000}
    )
    assert run["status"] == "completed"
    res = run["result"]
    assert res["status"] == "live"
    assert res["validation"] == "passed"
    assert res["estimated_input_tokens"] == 100_000
    assert res["provider_input_tokens"] == 102_500
    assert res["output_tokens"] == 400
    assert isinstance(res["latency_ms"], int)
    expected_cost = calculate_cost_usd(102_500, 400, 3.0, 15.0)
    assert res["cost_usd"] == expected_cost
    assert res["summary"] == "Executive summary of key themes."


# ---------------------------------------------------------------------------
# Task 5 — Cross-vendor diff (success + partial + total failure)
# ---------------------------------------------------------------------------


def test_prompt_set_is_exactly_ten():
    assert len(PROMPTS) == 10


def test_comparison_live_tabulates_all_ten_prompts(isolated_client, monkeypatch):
    client, _ = isolated_client
    idx = {"a": 0, "o": 0}

    def fake_claude(prompt: str):
        idx["a"] += 1
        return {
            "text": "same answer" if idx["a"] <= 3 else f"claude-{idx['a']}",
            "stop_reason": "end_turn",
            "input_tokens": 10,
            "output_tokens": 5,
            "latency_ms": 100,
            "provider": "anthropic",
            "model": "claude-test",
        }

    def fake_openai(prompt: str):
        idx["o"] += 1
        return {
            "text": "same answer" if idx["o"] <= 3 else f"openai-{idx['o']}",
            "stop_reason": "completed",
            "input_tokens": 11,
            "output_tokens": 6,
            "latency_ms": 80,
            "provider": "openai",
            "model": "openai-test",
        }

    monkeypatch.setattr(tasks, "claude_text", fake_claude)
    monkeypatch.setattr(tasks, "openai_text", fake_openai)

    run = _run_live(client, {"task": "comparison", "mode": "live"})
    assert run["status"] == "completed"
    res = run["result"]
    assert res["status"] == "live"
    assert len(res["prompts"]) == 10
    assert len(run["provider_calls"]) == 20
    assert res["summary"]["same_count"] == 3
    assert res["summary"]["different_count"] == 7
    assert res["summary"]["unavailable_count"] == 0
    assert res["summary"]["avg_claude_latency_ms"] == 100.0
    assert res["summary"]["avg_openai_latency_ms"] == 80.0
    assert res["summary"]["match_rate"] == 0.3
    assert res["summary"]["difference_rate"] == 0.7
    assert res["summary"]["latency_delta_ms"] == 20.0
    assert len(res["markdown_table"].splitlines()) == 12


def test_comparison_partial_and_total_failure(isolated_client, monkeypatch):
    client, _ = isolated_client

    def fail_claude(prompt: str):
        raise RuntimeError("ANTHROPIC_API_KEY missing")

    def fail_openai(prompt: str):
        raise RuntimeError("OPENAI_API_KEY missing")

    monkeypatch.setattr(tasks, "claude_text", fail_claude)
    monkeypatch.setattr(tasks, "openai_text", fail_openai)

    failed_run = _run_live(client, {"task": "comparison", "mode": "live"})
    assert failed_run["status"] == "failed"
    assert failed_run["result"]["status"] == "failed"
    assert failed_run["result"]["summary"]["unavailable_count"] == 10

    def ok_claude(prompt: str):
        return {
            "text": "ok",
            "stop_reason": "end_turn",
            "input_tokens": 5,
            "output_tokens": 2,
            "latency_ms": 50,
            "provider": "anthropic",
            "model": "claude-test",
        }

    monkeypatch.setattr(tasks, "claude_text", ok_claude)
    partial_run = _run_live(client, {"task": "comparison", "mode": "live"})
    assert partial_run["status"] == "completed"
    assert partial_run["result"]["status"] == "partial"
    assert partial_run["result"]["summary"]["anthropic_succeeded"] == 10
    assert partial_run["result"]["summary"]["openai_succeeded"] == 0
    assert partial_run["result"]["summary"]["unavailable_count"] == 10


# ---------------------------------------------------------------------------
# Guardrails, offline previews & secret hygiene
# ---------------------------------------------------------------------------


def test_each_assessment_task_has_offline_success_preview():
    for task in TASKS:
        result = _demo_task("test", task["id"], {}, [])
        assert result["status"] == "simulated"
        assert result["validation"] == "passed"


def test_call_retries_once_on_transient_timeout_then_succeeds(isolated_client, monkeypatch):
    attempts = 0

    def flaky(prompt: str):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise APITimeoutError("timed out")
        return {
            "text": "ok",
            "stop_reason": "end_turn",
            "input_tokens": 4,
            "output_tokens": 2,
            "latency_ms": 10,
            "provider": "anthropic",
            "model": "claude-test",
        }

    monkeypatch.setattr(tasks.time, "sleep", lambda _: None)
    monkeypatch.setattr(tasks, "claude_text", flaky)
    db.create_run("retry-ok", "sdk", "live", {})
    traces: list = []
    res = _call("retry-ok", "sdk", "anthropic", "ping", traces)
    assert res["outcome"] == "success"
    assert res["attempts"] == 2
    assert any(t["event"] == "timeout" for t in traces)
    assert any(t["event"] == "retry" for t in traces)


def test_call_stops_after_two_attempts_on_persistent_rate_limit(isolated_client, monkeypatch):
    attempts = 0

    def always_limited(prompt: str):
        nonlocal attempts
        attempts += 1
        raise RateLimitError("429 too many requests")

    monkeypatch.setattr(tasks.time, "sleep", lambda _: None)
    monkeypatch.setattr(tasks, "claude_text", always_limited)
    db.create_run("retry-fail", "sdk", "live", {})
    traces: list = []
    res = _call("retry-fail", "sdk", "anthropic", "ping", traces)
    assert attempts == 2
    assert res["outcome"] == "failed"
    assert res["attempts"] == 2
    assert sum(1 for t in traces if t["event"] == "retry") == 1


def test_secret_redaction_strips_api_keys_and_bearer_tokens():
    raw = "auth failed for sk-ant-api03-secretvalue12345 and sk-proj-abcdef1234567890 and Bearer eyJhbGciOiJIUzI1NiJ9"
    cleaned = redact_secrets(raw)
    assert "sk-ant-api03" not in cleaned
    assert "sk-proj-abcdef" not in cleaned
    assert "eyJhbGciOiJIUzI1NiJ9" not in cleaned
    assert cleaned.count("[REDACTED]") == 3


def test_no_hardcoded_api_keys_in_source_or_frontend():
    repo_root = Path(__file__).resolve().parents[2]
    pattern = re.compile(r"(sk-ant-[A-Za-z0-9_-]{16,}|sk-(?:proj-)?[A-Za-z0-9_-]{20,})")
    scanned = 0
    for folder in (repo_root / "backend" / "app", repo_root / "backend" / "traces", repo_root / "frontend"):
        for path in folder.rglob("*"):
            if path.is_file() and path.suffix in {".py", ".js", ".html", ".css", ".json"}:
                scanned += 1
                text = path.read_text(encoding="utf-8")
                assert not pattern.search(text), f"Potential hardcoded API key found in {path}"
    assert scanned >= 10


def test_cli_runs_demo_task_and_writes_artifact(isolated_client, tmp_path, monkeypatch, capsys):
    from app import cli

    monkeypatch.setattr(cli, "create_run", db.create_run)
    monkeypatch.setattr(cli, "finish_run", db.finish_run)
    monkeypatch.setattr(cli, "init_db", db.init_db)
    artifact_path = tmp_path / "cli-sdk-artifact.json"
    exit_code = cli.run_cli(["--task", "sdk", "--mode", "demo", "--output", str(artifact_path)])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert '"status": "simulated"' in captured.out
    assert artifact_path.is_file()
    assert '"system_parameter": "top-level"' in artifact_path.read_text(encoding="utf-8")


def test_cli_missing_document_file_returns_error(capsys):
    from app import cli

    exit_code = cli.run_cli(["--task", "long_context", "--document-file", "does-not-exist.txt"])
    assert exit_code == 2
    assert "not found" in capsys.readouterr().err.lower()
