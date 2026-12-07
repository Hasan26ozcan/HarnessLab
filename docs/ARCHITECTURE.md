# Architecture

HarnessLab has six modules. Each one has a narrow interface so it can be tested and replaced on its own.

| Module | Responsibility | First real code |
|---|---|---|
| `core` | Agent loop, tool interface, model adapters, context builder | Week 1 |
| `sandbox` | Isolated execution with resource limits and network policy | Week 2 |
| `bench` | Task set, hidden-test verifiers, solve-rate | Week 3 |
| `observe` | Traces, metrics, dashboard, trajectory export | Week 4 |
| `orchestrator` | Task queue, parallel workers, checkpoint/resume | Week 5 |
| `lab` | Ablations and failure attribution | Weeks 7-8 |

## Data flow

```
task (bench) -> orchestrator -> agent loop (core) <-> model adapter
                                     |
                                     +-> tool call -> sandbox (executes)
                                     |
                                     +-> every step -> observe (trace, metrics)

finished run -> verifier (bench) -> result -> lab (ablate / diagnose)
```

## Design principles

1. **The sandbox is an interface first.** Docker backs it in Week 2; a Rust executor replaces it in Week 6 without touching callers.
2. **Everything is traced.** A run must be reconstructable from its trace alone. Failure attribution depends on this.
3. **Models are pluggable.** API and local models implement one adapter interface.
4. **Config over code for experiments.** Ablation axes (system prompt, context strategy, tool set, retry policy) are config values.
5. **Honest numbers.** Only measured results go in reports.

## Failure taxonomy (draft)

A failed run is attributed to one of:

- **harness**: loop, parsing, truncation, or tool bugs
- **context/prompt**: the model lacked or misread the information it needed
- **model**: it had what it needed and still reasoned or coded wrongly
- **runtime**: sandbox limits, timeouts, infrastructure faults

The taxonomy is formalized as a failure ontology and refined in Week 8 using controlled fault injection. See [ONTOLOGY.md](ONTOLOGY.md) for where the semantic layer is used and where it is not.
