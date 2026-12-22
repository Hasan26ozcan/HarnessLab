# Architecture

HarnessLab has seven modules. Each one has a narrow interface so it can be tested and replaced on its own.

| Module | Responsibility | First real code |
|---|---|---|
| `core` | Agent loop, tool interface, model adapters, tenant ids | Week 1 |
| `sandbox` | Isolated execution with resource limits and network policy | Week 2 |
| `bench` | Task set, hidden-test verifier, task validation, solve-rate | Week 1 (tasks), Week 3 (bench) |
| `observe` | Traces, metrics, GPU telemetry, dashboard, trajectory export | Week 1 (JSONL), Week 4 |
| `orchestrator` | Task queue, parallel workers, checkpoint/resume, quotas | Week 5 |
| `service` | HTTP API, API keys, audit log (multi-tenant service mode, see [B2B.md](B2B.md)) | Week 5 |
| `lab` | Ablations and failure attribution | Weeks 7-8 |

## Data flow

```
client (CLI / HTTP API / GitHub Action) --- tenant resolved from API key ---+
                                                                           v
task (bench) -> orchestrator (quotas, queue) -> agent loop (core) <-> model adapter
                                                    |                (API or local GPU)
                                                    +-> tool call -> sandbox (executes, per tenant)
                                                    |
                                                    +-> every step -> observe (trace, metrics, tenant)

finished run -> verifier (bench, in a sandbox) -> result -> lab (ablate / diagnose)
```

## Design principles

1. **The sandbox is an interface first.** Docker backs it from Week 2; a Rust executor replaces it in Week 6 without touching callers.
2. **Model output never runs on the host.** A real model is refused unless commands run in an isolated sandbox. The verifier runs agent code too, so it uses the same sandbox.
3. **Infrastructure failures are not task failures.** A broken sandbox raises an error instead of producing a failed result, so benchmark numbers are never silently corrupted.
4. **Everything is traced.** A run must be reconstructable from its trace alone. Failure attribution depends on this.
5. **Tenant first.** Every run, workspace, trace and result belongs to exactly one tenant. Per-tenant paths come from one function, and no API accepts a tenant id from the caller.
6. **Models are pluggable.** API and local GPU models implement one adapter interface; any OpenAI-compatible server works.
7. **Config over code for experiments.** Ablation axes (system prompt, context strategy, tool set, retry policy, model size, quantization) are config values.
8. **Honest numbers.** Only measured results go in reports, and claims about the project stay within what was tested.

## Failure taxonomy (draft)

A failed run is attributed to one of:

- **harness**: loop, parsing, truncation, or tool bugs
- **context/prompt**: the model lacked or misread the information it needed
- **model**: it had what it needed and still reasoned or coded wrongly
- **runtime**: sandbox limits, timeouts, inference-server faults, infrastructure

The taxonomy is formalized as a failure ontology and refined in Week 8 using controlled fault injection. See [ONTOLOGY.md](ONTOLOGY.md) for where the semantic layer is used and where it is not.

## Specs

- [001: Agent loop](specs/001-agent-loop.md)
- [002: Sandbox, model adapter and tenancy](specs/002-sandbox-and-model-adapter.md)
- [003: Typed trace schema](specs/003-trace-schema.md)
