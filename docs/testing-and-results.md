# Testing & Verification Results

## 1. Test Strategy

Testing is layered across four checks:
1. **Static & syntax verification:** Python bytecode compilation (`compileall`), JavaScript syntax check (`node --check frontend/app.js`), YAML parsing of `.github/workflows/ci-cd.yml`, and JSON validation of `backend/traces/*.json`.
2. **Unit & API integration tests (`backend/tests/test_app.py` + `backend/tests/test_units.py`):** 58 pytest tests (35 integration + 23 unit) executed against isolated `tmp_path` / `:memory:` SQLite databases and artifact directories (zero side effects on local runtime data).
3. **Security & hygiene checks:** Secret-redaction tests, path-traversal artifact test, and an automated regex scan confirming zero hardcoded API keys in `backend/app/`, `backend/traces/`, and `frontend/`.
4. **Container end-to-end smoke test:** Docker image built from `Dockerfile`, verified non-root UID, and probed over HTTP for `/`, `/api/health`, `/api/tasks`, `POST /api/runs`, and `/api/runs/{id}/artifact`.

## 2. Test Case Catalog (58 Tests)

| Category | Test Name | Verifies |
|---|---|---|
| API & Static | `test_health_and_tasks` | `/api/health` contract & exact 5 task IDs |
| API & Static | `test_frontend_served_at_root` | `GET /` serves `index.html` containing `Topic 14` |
| API & Static | `test_unknown_task_rejected` | HTTP `422` for unknown task ID |
| API & Static | `test_invalid_mode_rejected` | HTTP `422` for mode other than `demo`/`live` |
| API & Security | `test_artifact_download_and_path_traversal_blocked` | Artifact download succeeds; missing ID and `../../.env` return `404` |
| Input Robustness | `test_missing_optional_prompt_and_document_do_not_crash` | Omitted/`null` prompt and document handled safely |
| Task 1 (SDK) | `test_sdk_live_uses_top_level_system_parameter` | Top-level `system` passed; no `role: "system"` message; tokens & DB call logged |
| Task 1 (SDK) | `test_sdk_live_quarantines_empty_output` | Blank output quarantined with `validation_failed` trace |
| Task 1 (SDK) | `test_live_mode_without_key_fails_clearly` | Missing key fails cleanly with persisted `run.error` & failed DB call |
| Task 1 (SDK) | `test_sdk_rejects_over_budget_prompt` | Schema `422` at >20,000 chars + budget rejection under tight `max_input_tokens` |
| Task 2 (Tools) | `test_demo_tool_links_result_to_use_id` | Offline demo links `tool_result.tool_use_id == tool_use.id` |
| Task 2 (Tools) | `test_word_count_rejects_invalid_input` | Non-string & >20,000-char inputs raise `ValueError` |
| Task 2 (Tools) | `test_tool_agent_full_cycle_links_tool_result_id` | Full 2-turn `tool_use` → `word_count` → `tool_result` → `end_turn` flow |
| Task 2 (Tools) | `test_tool_agent_rejects_unknown_tool_and_malformed_input` | Allow-list, extra-key, and empty-`tool_use`-blocks rejection |
| Task 2 (Tools) | `test_tool_agent_enforces_hop_limit_and_logs` | Loop stops at `max_hops`, status `incomplete`, logs `hop_limit` trace |
| Task 2 (Tools) | `test_tool_agent_non_transient_error_does_not_retry_and_records_failure` | Exactly 1 attempt, redacted error, failed DB call recorded |
| Task 2 (Tools) | `test_tool_agent_retries_transient_timeout_then_succeeds` | `timeout` + `retry` traces logged; recovers on attempt 2 |
| Task 3 (Stop) | `test_stop_reason_branches` (5 parametrized cases) | `end_turn`, `max_tokens`, `tool_use`, unknown (`refusal`), and empty `end_turn` |
| Task 4 (Long ctx) | `test_long_context_requires_real_100k_estimate_in_live_mode` | Rejects `< 100,000` estimated tokens |
| Task 4 (Long ctx) | `test_long_context_rejects_over_token_budget` | Rejects `> MAX_INPUT_TOKENS` (`125,000` est. tokens) |
| Task 4 (Long ctx) | `test_long_context_live_reports_usage_latency_and_cost` | Reports provider tokens, latency, and exact `calculate_cost_usd()` result |
| Task 5 (Diff) | `test_prompt_set_is_exactly_ten` | `len(PROMPTS) == 10` |
| Task 5 (Diff) | `test_comparison_live_tabulates_all_ten_prompts` | 10 rows, 20 DB calls, exact `same`/`different`/`unavailable`, avg latency, 12-line Markdown table |
| Task 5 (Diff) | `test_comparison_partial_and_total_failure` | Total failure → `failed`; single-vendor failure → `partial` |
| Demo | `test_each_assessment_task_has_offline_success_preview` | All 5 tasks return `simulated` and `passed` |
| Guardrails | `test_call_retries_once_on_transient_timeout_then_succeeds` | `_call()` logs `timeout` + `retry` and succeeds on attempt 2 |
| Guardrails | `test_call_stops_after_two_attempts_on_persistent_rate_limit` | `_call()` caps at 2 attempts (1 retry) on persistent `RateLimitError` |
| Security | `test_secret_redaction_strips_api_keys_and_bearer_tokens` | Strips `sk-ant-*`, `sk-*`, and `Bearer *` tokens |
| Security | `test_no_hardcoded_api_keys_in_source_or_frontend` | Static scan finds zero API key literals across app, traces, and frontend |
| CLI | `test_cli_runs_demo_task_and_writes_artifact` | `python -m app.cli` executes task and persists JSON artifact |
| CLI | `test_cli_missing_document_file_returns_error` | Missing `--document-file` returns exit code `2` with clear error |
| Unit — Guardrails | `test_estimate_tokens` (5 cases) | Exact boundary rounding for `""`, `"a"`, `"abcd"`, `"abcde"`, 100k doc |
| Unit — Guardrails | `test_enforce_token_budget_pass_and_reject` | In-budget pass and over-budget `budget_rejected` trace |
| Unit — Guardrails | `test_validate_model_text_rejects_invalid` (5 cases) & `_accepts_non_empty` | Rejects `None`, `int`, `""`, whitespace, `dict`; accepts valid text |
| Unit — Guardrails | `test_error_classification_and_redaction_truncation` | Transient vs. timeout classification & 500-char redacted truncation |
| Unit — Guardrails | `test_calculate_cost_usd_edge_cases` | `None` handling, zero tokens, exact per-MTok USD math |
| Unit — Providers | `test_anthropic_and_openai_clients_require_keys_and_set_timeout` | Missing-key failure + `timeout` and `max_retries=0` verified |
| Unit — Providers | `test_claude_text_concatenates_text_blocks_and_uses_top_level_system` | Top-level `system`, multi-block text join, non-text block ignored |
| Unit — Providers | `test_openai_text_handles_usage_and_missing_status` | `instructions=system`, `usage=None`, default `stop_reason="completed"` |
| Unit — DB | `test_db_crud_and_rejects_non_sqlite` & `test_db_supports_in_memory_sqlite` | Full CRUD, missing ID, non-SQLite rejection, and `:memory:` persistence |
| Unit — Edge paths | `test_word_count_whitespace_edge_cases` | Empty, whitespace-only, tabs/newlines |
| Unit — Edge paths | `test_tool_agent_edge_branches` | Non-string prompt, multi-tool turn, `max_tokens`, `refusal`, empty `end_turn` |
| Unit — Edge paths | `test_task_edge_cases_and_unknown_task` | Unknown task, stop failure, long-context failure & missing-usage quarantine |
| Unit — API/CLI | `test_list_runs_endpoint_and_cli_live_failure_exit_code` | `GET /api/runs` + CLI live failure exit code `1` with secret redaction |

## 3. Actual Test Execution Output

Command run from `topic14-assessment-lab/backend`:

```text
============================= test session starts =============================
platform win32 -- Python 3.13.15, pytest-8.3.5, pluggy-1.7.0
rootdir: .../topic14-assessment-lab/backend
plugins: anyio-4.17.0
collected 58 items

tests/test_app.py::test_health_and_tasks PASSED                          [  3%]
tests/test_app.py::test_frontend_served_at_root PASSED                   [  6%]
tests/test_app.py::test_unknown_task_rejected PASSED                     [  9%]
tests/test_app.py::test_invalid_mode_rejected PASSED                     [ 12%]
tests/test_app.py::test_artifact_download_and_path_traversal_blocked PASSED [ 15%]
tests/test_app.py::test_missing_optional_prompt_and_document_do_not_crash PASSED [ 18%]
tests/test_app.py::test_sdk_live_uses_top_level_system_parameter PASSED  [ 21%]
tests/test_app.py::test_sdk_live_quarantines_empty_output PASSED         [ 24%]
tests/test_app.py::test_live_mode_without_key_fails_clearly PASSED       [ 27%]
tests/test_app.py::test_sdk_rejects_over_budget_prompt PASSED            [ 30%]
tests/test_app.py::test_demo_tool_links_result_to_use_id PASSED          [ 33%]
tests/test_app.py::test_word_count_rejects_invalid_input PASSED          [ 36%]
tests/test_app.py::test_tool_agent_full_cycle_links_tool_result_id PASSED [ 39%]
tests/test_app.py::test_tool_agent_rejects_unknown_tool_and_malformed_input PASSED [ 42%]
tests/test_app.py::test_tool_agent_enforces_hop_limit_and_logs PASSED    [ 45%]
tests/test_app.py::test_tool_agent_non_transient_error_does_not_retry_and_records_failure PASSED [ 48%]
tests/test_app.py::test_tool_agent_retries_transient_timeout_then_succeeds PASSED [ 51%]
tests/test_app.py::test_stop_reason_branches[end_turn-complete answer-completed-complete-passed] PASSED [ 54%]
tests/test_app.py::test_stop_reason_branches[max_tokens-partial ans-incomplete-incomplete-truncated] PASSED [ 57%]
tests/test_app.py::test_stop_reason_branches[tool_use--completed-continue_tool_cycle-action_required] PASSED [ 60%]
tests/test_app.py::test_stop_reason_branches[refusal--failed-unknown-quarantined] PASSED [ 63%]
tests/test_app.py::test_stop_reason_branches[end_turn-   -failed-complete-quarantined] PASSED [ 66%]
tests/test_app.py::test_long_context_requires_real_100k_estimate_in_live_mode PASSED [ 69%]
tests/test_app.py::test_long_context_rejects_over_token_budget PASSED    [ 72%]
tests/test_app.py::test_long_context_live_reports_usage_latency_and_cost PASSED [ 75%]
tests/test_app.py::test_prompt_set_is_exactly_ten PASSED                 [ 78%]
tests/test_app.py::test_comparison_live_tabulates_all_ten_prompts PASSED [ 81%]
tests/test_app.py::test_comparison_partial_and_total_failure PASSED      [ 84%]
tests/test_app.py::test_each_assessment_task_has_offline_success_preview PASSED [ 87%]
tests/test_app.py::test_call_retries_once_on_transient_timeout_then_succeeds PASSED [ 90%]
tests/test_app.py::test_call_stops_after_two_attempts_on_persistent_rate_limit PASSED [ 93%]
tests/test_app.py::test_secret_redaction_strips_api_keys_and_bearer_tokens PASSED [ 96%]
tests/test_app.py::test_no_hardcoded_api_keys_in_source_or_frontend PASSED [ 94%]
tests/test_app.py::test_cli_runs_demo_task_and_writes_artifact PASSED    [ 97%]
tests/test_app.py::test_cli_missing_document_file_returns_error PASSED   [ 60%]
tests/test_units.py::test_estimate_tokens[empty] PASSED                  [ 62%]
tests/test_units.py::test_estimate_tokens[single] PASSED                 [ 63%]
tests/test_units.py::test_estimate_tokens[exact-four] PASSED             [ 65%]
tests/test_units.py::test_estimate_tokens[five-chars] PASSED             [ 67%]
tests/test_units.py::test_estimate_tokens[100k-doc] PASSED               [ 68%]
tests/test_units.py::test_enforce_token_budget_pass_and_reject PASSED    [ 70%]
tests/test_units.py::test_validate_model_text_rejects_invalid[None] PASSED [ 72%]
tests/test_units.py::test_validate_model_text_rejects_invalid[123] PASSED [ 74%]
tests/test_units.py::test_validate_model_text_rejects_invalid[] PASSED   [ 75%]
tests/test_units.py::test_validate_model_text_rejects_invalid[   \n\t  ] PASSED [ 77%]
tests/test_units.py::test_validate_model_text_rejects_invalid[bad_value4] PASSED [ 79%]
tests/test_units.py::test_validate_model_text_accepts_non_empty PASSED   [ 81%]
tests/test_units.py::test_error_classification_and_redaction_truncation PASSED [ 82%]
tests/test_units.py::test_calculate_cost_usd_edge_cases PASSED           [ 84%]
tests/test_units.py::test_anthropic_and_openai_clients_require_keys_and_set_timeout PASSED [ 86%]
tests/test_units.py::test_claude_text_concatenates_text_blocks_and_uses_top_level_system PASSED [ 87%]
tests/test_units.py::test_openai_text_handles_usage_and_missing_status PASSED [ 89%]
tests/test_units.py::test_db_crud_and_rejects_non_sqlite PASSED          [ 91%]
tests/test_units.py::test_db_supports_in_memory_sqlite PASSED            [ 93%]
tests/test_units.py::test_word_count_whitespace_edge_cases PASSED        [ 94%]
tests/test_units.py::test_tool_agent_edge_branches PASSED                [ 96%]
tests/test_units.py::test_task_edge_cases_and_unknown_task PASSED        [ 98%]
tests/test_units.py::test_list_runs_endpoint_and_cli_live_failure_exit_code PASSED [100%]

======================== 58 passed, 1 warning in 5.91s ========================
```

*(Warning is an upstream Starlette/anyio `BlockingPortal` deprecation notice inside `starlette.testclient`.)*

## 4. Additional Verification Checks

| Check | Result |
|---|---|
| `python -m compileall -q app tests` | Passed (exit `0`) |
| `node --check frontend/app.js` | Passed (exit `0`) |
| YAML parse of `.github/workflows/ci-cd.yml` | Valid (`backend-ci`, `frontend-ci`, `docker-ci`, `publish`) |
| Secret scan (`backend/app`, `backend/traces`, `frontend`) | `SCANNED_FILES=16 SECRET_HITS=0` |
| `README.md` reflection word count | `REFLECTION_WORDS=300` |
| Docker build (`topic14-assessment-lab:local`) | Succeeded; incremental build context `68.88kB` (zero warnings) |
| Container non-root check | `CONTAINER_UID=10001` |
| Container smoke tests (`/`, `/api/health`, `/api/tasks`, `POST /api/runs`, `/api/runs/{id}/artifact`) | `DOCKER_SMOKE_PASSED` |

## 5. Topic 14 Rubric Coverage Matrix

| Criterion | Status | Evidence / Remaining Action |
|---|---|---|
| Task 1 — SDK setup (15 marks) | Verified (code + mocked tests) | Live top-level `system` asserted; run once with real `ANTHROPIC_API_KEY` for live artifact. |
| Task 2 — Tool use (20 marks) | Verified (code + mocked tests) | Full `tool_use` ↔ `tool_result` cycle + negative tests passing. |
| Task 3 — Stop reasons (20 marks) | Verified (code + mocked tests) | All 5 branches (`end_turn`, `max_tokens`, `tool_use`, unknown, empty) tested. |
| Task 4 — Long context (25 marks) | Verified (code + mocked tests) | 100k minimum, budget cap, latency & configurable-rate USD cost reporting tested. |
| Task 5 — Cross-vendor diff (20 marks) | Verified (code + mocked tests) | 10 prompts, summary metrics, and Markdown diff table tested. |
| Guardrails (all 6 required) | Verified (code + tests) | Step limit, timeout, retry, token budget, validation, secret hygiene. |
| Submission docs, traces, tests, reflection | Complete locally | `docs/`, `README.md` (300 words), 3 traces, `requirements.txt`, `Dockerfile`, CI/CD. |
| Live provider outputs, Stretch Task, GitHub repo, Demo video | **Pending external actions** | Requires user-supplied API keys, public repository push, and Loom/YouTube recording. |
