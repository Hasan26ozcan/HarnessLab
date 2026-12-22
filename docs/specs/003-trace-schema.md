# Spec 003: Typed trace schema

Status: implemented (Week 4, Day 9). Implementation: `observe/trace.py`, `observe/schema.py`, `observe/reconstruct.py`.

## Purpose

A trace is the only record of what a run did. Failure attribution (Week 8), the run store, cost accounting and the dashboard all read it, so it has a fixed, validated shape. The rule from [ARCHITECTURE](../ARCHITECTURE.md): **a run must be reconstructable from its trace alone**.

## Envelope

Every line of a trace file is one JSON object with:

| Field | Meaning |
|---|---|
| `schema_version` | `1`. Any other value is rejected |
| `seq` | 1, 2, 3, ... within the run, strictly increasing |
| `ts` | Unix seconds when the event was written |
| `type` | one of the event types below |
| `run_id` | 32 hex characters, the same on every event of a run |

The writer is thread safe (one lock covers `seq` and the file write), because GPU samples will be written from a background thread.

## Event types

| Type | Fields (beyond the envelope) |
|---|---|
| `run_start` | `tenant_id`, `prompt`, `system_prompt`, `max_steps`, `tools`, `attrs` (task id, category, split, model, sandbox, repeat) |
| `model_call` | `step`, `content`, `tool_calls` (`id`, `name`, `arguments`), `input_tokens`, `output_tokens`, `duration_s`, `ttft_s` (null unless streamed) |
| `tool_call` | `step`, `id`, `name`, `arguments` |
| `sandbox_exec` | `step`, `call_id`, `command`, `returncode`, `timed_out`, `output_truncated`, `quota_exceeded`, `isolated`, `duration_s` |
| `tool_result` | `step`, `call_id`, `is_error`, `output`, `duration_s` |
| `gpu_sample` | `gpu` (index), `mem_used_mb`, `mem_total_mb`, `util_pct`, `power_w`, `temp_c` |
| `run_end` | `stop_reason`, `steps`, `duration_s`, `error`, `gpu` (summary, null if none) |

`ttft_s` is produced since Day 10: it is set when the reply was streamed (`--stream`) and `null` otherwise. `gpu_sample` and the `gpu` summary are part of the schema now but are first **produced** on Day 11 (GPU telemetry); until then they are absent or null. `sandbox_exec` is produced by the `run_command` tool through the tool registry's event side channel (`ToolRegistry.record` / `take_events`), so the tool code does not need to know about traces.

## Validation

`parse_event` accepts an event only if its type is known, every required field is present with the right type (a `bool` is not an `int`), and no unknown field is attached. `validate_trace` then checks the relations: the first event is `run_start`, the last is `run_end` (so a truncated file is detected), one run id throughout, `seq` strictly increasing, each tool call has exactly one result, each result and sandbox event answers a known call. Errors are `TraceError` with a message that names the problem.

`harnesslab trace FILE` runs both and prints a short summary, exit code 1 on an invalid trace.

## Reconstruction (ontology decision gate 1)

`reconstruct(events)` rebuilds the message list (system, user, each assistant message with its tool calls, each tool result), the stop reason, the error, token totals and sandbox commands from the events alone. The test-suite runs every benchmark task through the real loop and requires the rebuilt messages to equal the live ones, plus runs that end in a model error, with tool errors, and with several steps. **Result: 16 of 16 tasks rebuild identically**, so the schema is sufficient for what the loop does today and the gate passes.

What the gate does not cover: things the loop does not yet record (for example which files a tool changed, only that a write call happened), and the real model's raw HTTP replies. If a later analysis needs them, the schema version is bumped.

## Latency metrics

Two numbers are derived from `model_call` events (`observe/metrics.py`), and both are `None` when they cannot be computed instead of a misleading 0:

- **Time to first token** (`ttft_s`): what a user waits before anything appears. It is dominated by prompt processing, but it also includes network time and queueing.
- **Decode rate**: generated tokens divided by the time spent after the first token. A run's rate divides total tokens by total decode time over its streamed calls, so a one-token call does not weigh as much as a long one. It needs the server to report token usage.

`harnesslab trace` prints both, and `harnesslab bench` records the mean TTFT per run (`ttft_s`) and prints the mean over runs.

## Not in this spec

SQLite storage and cost accounting (Day 12), the audit log (Day 12), OpenTelemetry export and the dashboard (Day 13).
