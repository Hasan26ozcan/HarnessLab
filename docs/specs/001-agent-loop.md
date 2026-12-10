# Spec 001: Agent loop

Status: implemented in Week 1, Day 2. Sandboxing, real model adapters and tenancy are specified in [spec 002](002-sandbox-and-model-adapter.md).

## Goal

A minimal, deterministic, fully traceable loop that lets a model use tools to change a workspace, so one benchmark task can be solved end to end. Everything later (sandbox, orchestration, ablations, diagnosis) builds on the contracts defined here.

## Non-goals (this spec)

- Real sandboxing. This spec's tools confine file paths to the workspace and send commands through a `Sandbox`; by default that is the host (`LocalSandbox`, not isolated). Isolation is in spec 002.
- Real model providers. This spec ships a `ScriptedModel` that replays a reference trajectory. API and local GPU adapters implement the same `ModelAdapter` interface (spec 002).
- Parallelism, retries, checkpointing (Week 5).

## Data model

| Type | Fields |
|---|---|
| `ToolCall` | `id`, `name`, `arguments` |
| `ToolResult` | `call_id`, `output`, `is_error` |
| `Message` | `role` (`system`/`user`/`assistant`/`tool`), `content`, `tool_calls`, `tool_result` |
| `Usage` | `input_tokens`, `output_tokens` |
| `ModelResponse` | `content`, `tool_calls`, `usage` |
| `Step` | `index`, `response`, `tool_results`, `duration_s` |
| `RunResult` | `stop_reason`, `steps`, `messages`, `error` |

Tool calls are structured data returned by the model adapter. The loop never parses free text for actions.

## Loop semantics

1. Start with a system message and the task prompt as a user message.
2. Ask the model for a response, passing the full message list and the tool specs.
3. Append the assistant message. If it has no tool calls, stop with `done`.
4. Execute every tool call in order. Each produces a `ToolResult`, appended as a `tool` message.
5. Record a `Step` and go to 2.

Stop reasons:

- `done`: the model replied without tool calls.
- `max_steps`: the step budget ran out.
- `error`: the model adapter raised `ModelError`.

## Tool contract

- A tool has a `name`, a `description`, a JSON Schema `parameters` object, and a handler.
- Handlers return text or raise `ToolError`. A `ToolError` becomes a `ToolResult` with `is_error=True`; it never crashes the loop.
- Unknown tools and missing arguments are also error results, so the model can recover.
- Output is truncated to a limit, and truncation is **visible**: the output ends with `[truncated N chars]`. Silent truncation would make failures impossible to attribute later.

Day 2 tools:

| Tool | Behavior |
|---|---|
| `read_file(path)` | Read a UTF-8 file inside the workspace |
| `write_file(path, content)` | Create or overwrite a file inside the workspace |
| `run_command(command)` | Run a shell command in the workspace, through the run's `Sandbox`, with a timeout |

Paths that resolve outside the workspace (absolute paths, `..`) are rejected.

## Tracing

The loop emits one JSONL event per line through `TraceWriter` (a no-op when no path is given). Event types:

| Event | Key fields |
|---|---|
| `run_start` | `tenant_id`, `prompt`, `system_prompt`, `max_steps`, `tools` |
| `model_call` | `step`, `content`, `tool_calls`, `input_tokens`, `output_tokens`, `duration_s` |
| `tool_call` | `step`, `id`, `name`, `arguments` |
| `tool_result` | `step`, `call_id`, `is_error`, `output`, `duration_s` |
| `run_end` | `stop_reason`, `steps`, `error` |

Every event carries `seq` and `ts`. A run must be reconstructable from its trace alone; Week 4 replaces this writer with OpenTelemetry and a typed schema, keeping these event names.

## Verification

A task is solved only if its **hidden tests** pass against the final workspace. The agent never sees the hidden tests. Verification runs in a *copy* of the final workspace: the original visible tests replace the agent's `tests/` directory (so tests cannot be edited, deleted or added to), the hidden tests are added, then the task's `test_command` runs. If the task sets `min_tests`, running fewer tests fails the task. The agent's own claim of success is ignored.

Task layout (`bench/tasks/<id>/`): `task.json` (id, title, prompt, test_command, max_steps, min_tests, optional test_dirs), `workspace/` (starting files and visible tests), `hidden/` (hidden tests), `reference_trajectory.json`. The rules for writing tasks are in [TASK_AUTHORING.md](../TASK_AUTHORING.md).

`harnesslab validate` guards every task: the untouched workspace must **fail** the hidden tests (the verifier is not vacuous), the reference trajectory must **pass** them through the real loop with no tool errors, and `min_tests` must equal the number of tests that run.

## Reference trajectories

Each task ships a `reference_trajectory.json`: a scripted sequence of model responses that solves it. It serves two purposes:

1. It drives the Day 2 demo without a model provider.
2. It is a regression test for the harness. If the reference trajectory stops passing the verifier, the harness or the task is broken, not a model.

## Open questions

- Context construction strategy (full history vs. summarization) is fixed to full history for now; it becomes an ablation axis in Week 7.
- Parallel tool calls execute sequentially for determinism; revisit if latency matters.
