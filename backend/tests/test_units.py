from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import cli, config, db, main, providers, tasks, tools
from app.guardrails import (
    calculate_cost_usd,
    enforce_token_budget,
    estimate_tokens,
    is_timeout_error,
    is_transient_error,
    redact_secrets,
    validate_model_text,
)


class APITimeoutError(Exception):
    pass


class RateLimitError(Exception):
    pass


class InternalServerError(Exception):
    pass


class APIConnectionError(Exception):
    pass


class AuthenticationError(Exception):
    pass


def _msg_response(content, stop_reason: str = "end_turn", in_tok: int = 10, out_tok: int = 5):
    return SimpleNamespace(
        content=content,
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=in_tok, output_tokens=out_tok),
    )


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "unit_topic14.db"
    cfg = replace(config.settings, database_url=f"sqlite:///{db_file.as_posix()}", artifact_dir=str(tmp_path / "art"))
    monkeypatch.setattr(config, "settings", cfg)
    monkeypatch.setattr(db, "settings", cfg)
    monkeypatch.setattr(providers, "settings", cfg)
    monkeypatch.setattr(tasks, "settings", cfg)
    monkeypatch.setattr(tools, "settings", cfg)
    monkeypatch.setattr(main, "settings", cfg)
    monkeypatch.setattr(main, "ROOT", tmp_path)
    db.init_db()
    return tmp_path


# ---------------------------------------------------------------------------
# Guardrails unit tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [("", 0), ("a", 1), ("abcd", 1), ("abcde", 2), ("a" * 400_000, 100_000)],
    ids=["empty", "single", "exact-four", "five-chars", "100k-doc"],
)
def test_estimate_tokens(text: str, expected: int):
    assert estimate_tokens(text) == expected


def test_enforce_token_budget_pass_and_reject():
    traces: list = []
    assert enforce_token_budget("r1", "sdk", "abcd" * 5, 10, traces) == 5
    assert traces == []

    with pytest.raises(ValueError, match="budget"):
        enforce_token_budget("r1", "sdk", "a" * 45, 10, traces)
    assert len(traces) == 1
    assert traces[0]["event"] == "budget_rejected"
    assert traces[0]["estimated_tokens"] == 12
    assert traces[0]["budget"] == 10


@pytest.mark.parametrize("bad_value", [None, 123, "", "   \n\t  ", {}])
def test_validate_model_text_rejects_invalid(bad_value):
    with pytest.raises(ValueError):
        validate_model_text(bad_value)


def test_validate_model_text_accepts_non_empty():
    assert validate_model_text("ready") == "ready"


def test_error_classification_and_redaction_truncation():
    for cls in (APITimeoutError, RateLimitError, InternalServerError, APIConnectionError):
        assert is_transient_error(cls("err")) is True
    assert is_transient_error(AuthenticationError("bad")) is False
    assert is_transient_error(ValueError("bad")) is False

    assert is_timeout_error(APITimeoutError("timeout")) is True
    assert is_timeout_error(TimeoutError("timeout")) is True
    assert is_timeout_error(RateLimitError("429")) is False

    long_err = "sk-ant-secret1234567890 " + ("x" * 600)
    redacted = redact_secrets(long_err)
    assert "sk-ant-secret" not in redacted
    assert redacted.startswith("[REDACTED]")
    assert len(redacted) == 500


def test_calculate_cost_usd_edge_cases():
    assert calculate_cost_usd(None, 100, 3.0, 15.0) is None
    assert calculate_cost_usd(100, None, 3.0, 15.0) is None
    assert calculate_cost_usd(0, 0, 3.0, 15.0) == 0.0
    assert calculate_cost_usd(1_000_000, 1_000_000, 3.0, 15.0) == 18.0
    assert calculate_cost_usd(100_000, 1_000, 3.0, 15.0) == 0.315


# ---------------------------------------------------------------------------
# Provider adapter unit tests
# ---------------------------------------------------------------------------


def test_anthropic_and_openai_clients_require_keys_and_set_timeout(monkeypatch):
    no_keys = replace(config.settings, anthropic_api_key=None, openai_api_key=None, call_timeout_seconds=12.5)
    monkeypatch.setattr(providers, "settings", no_keys)
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        providers.anthropic_client()
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        providers.openai_client()

    captured: dict = {}

    class FakeAnthropic:
        def __init__(self, **kwargs):
            captured["anthropic"] = kwargs

    class FakeOpenAI:
        def __init__(self, **kwargs):
            captured["openai"] = kwargs

    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=FakeAnthropic))
    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=FakeOpenAI))
    with_keys = replace(
        config.settings,
        anthropic_api_key="test-key-placeholder",
        openai_api_key="test-key-placeholder",
        call_timeout_seconds=12.5,
    )
    monkeypatch.setattr(providers, "settings", with_keys)
    providers.anthropic_client()
    providers.openai_client()
    assert captured["anthropic"]["timeout"] == 12.5
    assert captured["anthropic"]["max_retries"] == 0
    assert captured["openai"]["timeout"] == 12.5
    assert captured["openai"]["max_retries"] == 0


def test_claude_text_concatenates_text_blocks_and_uses_top_level_system(monkeypatch):
    call_kwargs: dict = {}

    def fake_create(**kwargs):
        call_kwargs.update(kwargs)
        return _msg_response(
            [
                SimpleNamespace(type="text", text="Hello "),
                SimpleNamespace(type="tool_use", id="t1", name="word_count", input={"text": "hi"}),
                SimpleNamespace(type="text", text="world"),
            ],
            stop_reason="end_turn",
            in_tok=22,
            out_tok=7,
        )

    monkeypatch.setattr(
        providers, "anthropic_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=fake_create))
    )
    out = providers.claude_text("Say hi", system="Be concise.", max_tokens=256)
    assert call_kwargs["system"] == "Be concise."
    assert call_kwargs["max_tokens"] == 256
    assert call_kwargs["messages"] == [{"role": "user", "content": "Say hi"}]
    assert out["text"] == "Hello world"
    assert out["stop_reason"] == "end_turn"
    assert out["input_tokens"] == 22
    assert out["output_tokens"] == 7
    assert out["provider"] == "anthropic"


def test_openai_text_handles_usage_and_missing_status(monkeypatch):
    call_kwargs: dict = {}

    def fake_responses_create(**kwargs):
        call_kwargs.update(kwargs)
        return SimpleNamespace(output_text="openai ok", usage=None)

    monkeypatch.setattr(
        providers, "openai_client", lambda: SimpleNamespace(responses=SimpleNamespace(create=fake_responses_create))
    )
    out = providers.openai_text("Ping", system="System instruction", max_tokens=128)
    assert call_kwargs["instructions"] == "System instruction"
    assert call_kwargs["input"] == "Ping"
    assert call_kwargs["max_output_tokens"] == 128
    assert out["text"] == "openai ok"
    assert out["stop_reason"] == "completed"
    assert out["input_tokens"] is None
    assert out["output_tokens"] is None
    assert out["provider"] == "openai"


# ---------------------------------------------------------------------------
# Database unit tests (including :memory: SQLite support)
# ---------------------------------------------------------------------------


def test_db_crud_and_rejects_non_sqlite(temp_db, monkeypatch):
    assert db.get_run("missing-id") is None
    db.create_run("r1", "sdk", "demo", {"prompt": "hello"})
    db.record_call(
        "r1",
        {
            "provider": "anthropic",
            "model": "claude-test",
            "latency_ms": 42,
            "input_tokens": 10,
            "output_tokens": 5,
            "stop_reason": "end_turn",
            "outcome": "success",
        },
    )
    db.finish_run("r1", {"status": "simulated"}, "completed")
    fetched = db.get_run("r1")
    assert fetched is not None
    assert fetched["status"] == "completed"
    assert fetched["input"] == {"prompt": "hello"}
    assert len(fetched["provider_calls"]) == 1
    assert db.list_runs(limit=10)[0]["id"] == "r1"

    monkeypatch.setattr(db, "settings", replace(db.settings, database_url="postgresql://localhost/db"))
    with pytest.raises(RuntimeError, match="SQLite"):
        db.init_db()


def test_db_supports_in_memory_sqlite(monkeypatch):
    monkeypatch.setattr(db, "_memory_conn", None)
    monkeypatch.setattr(db, "settings", replace(db.settings, database_url="sqlite:///:memory:"))
    db.init_db()
    db.create_run("mem-1", "sdk", "demo", {"prompt": "hi"})
    assert db.get_run("mem-1") is not None
    db.finish_run("mem-1", {"status": "simulated"}, "completed")
    assert db.get_run("mem-1")["status"] == "completed"
    monkeypatch.setattr(db, "_memory_conn", None)


def test_config_env_parsers_handle_empty_and_invalid(monkeypatch):
    monkeypatch.delenv("TEST_INT_VAR", raising=False)
    assert config._env_int("TEST_INT_VAR", 5, minimum=1) == 5
    monkeypatch.setenv("TEST_INT_VAR", "   ")
    assert config._env_int("TEST_INT_VAR", 5, minimum=1) == 5
    monkeypatch.setenv("TEST_INT_VAR", "0")
    with pytest.raises(ValueError, match=">="):
        config._env_int("TEST_INT_VAR", 5, minimum=1)

    monkeypatch.setenv("TEST_FLOAT_VAR", "")
    assert config._env_float("TEST_FLOAT_VAR", 20.0, minimum=0.1) == 20.0
    monkeypatch.setenv("TEST_FLOAT_VAR", "-1")
    with pytest.raises(ValueError, match=">="):
        config._env_float("TEST_FLOAT_VAR", 20.0, minimum=0.1)


# ---------------------------------------------------------------------------
# Tool agent & task edge-case unit tests
# ---------------------------------------------------------------------------


def test_word_count_whitespace_edge_cases():
    assert tools.word_count("") == "0"
    assert tools.word_count("   \n\t  ") == "0"
    assert tools.word_count("one   two\nthree\tfour") == "4"


def test_tool_agent_edge_branches(temp_db, monkeypatch):
    # Non-string prompt rejected before provider call
    with pytest.raises(ValueError, match="expected string"):
        tools.run_tool_agent("t-bad", 123, [])  # type: ignore[arg-type]

    # Multiple tool_use blocks in one turn both execute and link IDs
    turns = 0

    def multi_tool_create(**kwargs):
        nonlocal turns
        turns += 1
        if turns == 1:
            return _msg_response(
                [
                    SimpleNamespace(type="tool_use", id="tu_1", name="word_count", input={"text": "a b"}),
                    SimpleNamespace(type="tool_use", id="tu_2", name="word_count", input={"text": "c d e"}),
                ],
                stop_reason="tool_use",
            )
        return _msg_response([SimpleNamespace(type="text", text="2 and 3")], stop_reason="end_turn")

    db.create_run("t-multi", "tools", "live", {})
    monkeypatch.setattr(
        tools, "anthropic_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=multi_tool_create))
    )
    res_multi = tools.run_tool_agent("t-multi", "count both", [])
    assert res_multi["status"] == "live"
    assert [r["tool_use_id"] for r in res_multi["tool_results"]] == ["tu_1", "tu_2"]
    assert [r["content"] for r in res_multi["tool_results"]] == ["2", "3"]

    # max_tokens branch
    db.create_run("t-max", "tools", "live", {})
    monkeypatch.setattr(
        tools,
        "anthropic_client",
        lambda: SimpleNamespace(
            messages=SimpleNamespace(create=lambda **kw: _msg_response([], stop_reason="max_tokens"))
        ),
    )
    res_max = tools.run_tool_agent("t-max", "hi", [])
    assert res_max["status"] == "incomplete"
    assert res_max["validation"] == "truncated"

    # Unexpected stop_reason branch
    db.create_run("t-refusal", "tools", "live", {})
    monkeypatch.setattr(
        tools,
        "anthropic_client",
        lambda: SimpleNamespace(
            messages=SimpleNamespace(create=lambda **kw: _msg_response([], stop_reason="refusal"))
        ),
    )
    res_ref = tools.run_tool_agent("t-refusal", "hi", [])
    assert res_ref["status"] == "failed"
    assert res_ref["stop_reason"] == "refusal"

    # Empty end_turn text quarantined
    db.create_run("t-empty", "tools", "live", {})
    monkeypatch.setattr(
        tools,
        "anthropic_client",
        lambda: SimpleNamespace(
            messages=SimpleNamespace(
                create=lambda **kw: _msg_response([SimpleNamespace(type="text", text="  ")], stop_reason="end_turn")
            )
        ),
    )
    traces_empty: list = []
    res_empty = tools.run_tool_agent("t-empty", "hi", traces_empty)
    assert res_empty["status"] == "quarantined"
    assert any(t["event"] == "validation_failed" for t in traces_empty)


def test_task_edge_cases_and_unknown_task(temp_db, monkeypatch):
    with pytest.raises(ValueError, match="Unknown task"):
        tasks.execute("u1", "invalid", {}, "demo")
    with pytest.raises(ValueError, match="Unknown task"):
        tasks.execute("u2", "invalid", {}, "live")

    # Stop reason when provider call fails
    db.create_run("stop-fail", "stop", "live", {})
    monkeypatch.setattr(
        tasks, "claude_text", lambda prompt: (_ for _ in ()).throw(RuntimeError("boom"))
    )
    res_stop = tasks.execute("stop-fail", "stop", {"prompt": "hi"}, "live")
    assert res_stop["status"] == "failed"
    assert res_stop["branch"] == "error"

    # Long context: provider failure, missing usage, and empty summary quarantine
    big_doc = "a" * 400_000
    db.create_run("lc-fail", "long_context", "live", {})
    res_lc_fail = tasks.execute("lc-fail", "long_context", {"document": big_doc}, "live")
    assert res_lc_fail["status"] == "failed"
    assert res_lc_fail["cost_usd"] is None

    db.create_run("lc-nousage", "long_context", "live", {})
    monkeypatch.setattr(
        tasks,
        "claude_text",
        lambda prompt: {
            "text": "   ",
            "stop_reason": "end_turn",
            "input_tokens": None,
            "output_tokens": None,
            "latency_ms": 100,
            "provider": "anthropic",
            "model": "claude-test",
        },
    )
    res_lc_empty = tasks.execute("lc-nousage", "long_context", {"document": big_doc}, "live")
    assert res_lc_empty["status"] == "quarantined"
    assert res_lc_empty["cost_usd"] is None
    assert "did not return token counts" in res_lc_empty["cost_note"]


def test_list_runs_endpoint_and_cli_live_failure_exit_code(temp_db, monkeypatch, capsys):
    with TestClient(main.app) as client:
        client.post("/api/runs", json={"task": "sdk", "mode": "demo"})
        runs = client.get("/api/runs").json()["runs"]
        assert len(runs) == 1
        assert runs[0]["task"] == "sdk"

    monkeypatch.setattr(
        providers,
        "anthropic_client",
        lambda: (_ for _ in ()).throw(RuntimeError("ANTHROPIC_API_KEY missing sk-ant-secretvalue12345")),
    )
    code = cli.run_cli(["--task", "sdk", "--mode", "live"])
    out = capsys.readouterr().out
    assert code == 1
    assert "sk-ant-secretvalue" not in out
    assert "[REDACTED]" in out
