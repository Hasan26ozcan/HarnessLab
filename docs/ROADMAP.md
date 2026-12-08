# Roadmap

Ten weeks. Every week ends with something that runs. New ideas go to the v2 list, not into the current plan.

| Week | Focus | Deliverable |
|---|---|---|
| 1 | Foundation and vertical slice | Minimal agent loop solving one bug-fix task end to end |
| 2 | Sandbox | Docker isolation: no network, CPU/RAM/time limits; escape tests pass |
| 3 | Benchmark v1 | 40 tasks, hidden tests, `harnesslab bench`, baseline solve-rate |
| 4 | Observability | OpenTelemetry traces, token/latency/cost metrics, first dashboard; typed trace schema ([ontology](ONTOLOGY.md)) |
| 5 | Orchestration | Parallel workers, retries, checkpoint/resume |
| 6 | Rust executor | Sandbox executor and trace collector in Rust, measured against Python |
| 7 | Ablations | 4+ configurations, repeated runs, confidence intervals |
| 8 | Failure attribution | `harnesslab diagnose` on a failure ontology; fault-injection accuracy check (flat rules vs ontology rules) |
| 9 | Models and post-training | vLLM vs API comparison, JSONL trajectory export |
| 10 | Polish and release | One-command demo, README, video, write-up; optional JSON-LD export |

## Success criteria

- One-command end-to-end demo
- 40+ tasks and 4+ configurations with honestly reported results
- At least 3 evidence-backed failure attributions, plus a measured accuracy for the diagnosis engine
- All sandbox security tests pass
- Rust executor with a measured performance difference
- Local and API models compared on the same harness
- Ontology-based diagnosis compared against flat rules, with both accuracies reported

## Risk notes

- The ontology layer is a tool, not a goal. It has decision gates in Weeks 4 and 8 (see [ONTOLOGY.md](ONTOLOGY.md)) and is reduced if it does not help.
- Weeks 6 (Rust) and 9 (vLLM) are the riskiest; the second half of Week 10 is buffer.
- No week ends with half-built parts. Cut scope inside the week instead.

## Day 1 checklist

- [x] Repo scaffold, package layout, CLI (`version`, `doctor`)
- [x] CI workflow (ruff + pytest)
- [x] Architecture and roadmap docs
- [ ] Push to GitHub, confirm CI is green
- [ ] Day 2: spec for the agent loop and the first benchmark task
