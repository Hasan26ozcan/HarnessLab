# Roadmap

Ten weeks. Every week ends with something that runs. New ideas go to the v2 list, not into the current plan.

## Hardware

Development has access to a local NVIDIA GPU with CUDA. That changes the plan in three ways:

1. **Real models run early.** A local open-weight coding model, served through an OpenAI-compatible endpoint (vLLM, llama.cpp or Ollama), is used from Week 3 instead of Week 9. Real runs produce real failures, which everything in Weeks 4-8 depends on.
2. **The GPU becomes part of the system under study.** Traces carry GPU telemetry and inference metrics, and orchestration is evaluated against the serving stack's capacity.
3. **The post-training loop is closed locally.** Trajectories collected by the harness are used to fine-tune a small model on the same GPU, then re-evaluated on held-out tasks.

Model sizes and training methods are chosen after measuring the available VRAM (`harnesslab doctor`, Week 2). Scope scales with VRAM; the plan does not assume more than a single consumer GPU.

## Plan

| Week | Focus | Deliverable |
|---|---|---|
| 1 | Foundation and vertical slice | Agent loop, tools, JSONL trace, first task with hidden tests, `harnesslab run` (scripted model) |
| 2 | Sandbox and model adapters | Docker isolation (no network, CPU/RAM/time limits, escape tests); OpenAI-compatible adapter; local GPU model serving; first real model run |
| 3 | Benchmark v1 | 40 tasks, hidden tests, `harnesslab bench`, baseline solve-rate for a local and an API model |
| 4 | Observability | OpenTelemetry traces, typed trace schema ([ontology](ONTOLOGY.md)), token/latency/cost metrics, GPU telemetry via NVML (utilization, memory, power), time-to-first-token and tokens/s per model call, first dashboard |
| 5 | Orchestration | Parallel workers, retries, checkpoint/resume; concurrency vs. throughput and latency curve against the local server (continuous batching, queueing) |
| 6 | Rust executor | Sandbox executor and trace collector in Rust, measured against Python |
| 7 | Ablations | Prompt, context construction, tool set, retry strategy; plus model-side axes: model size and quantization (e.g. FP16 vs 4-bit); repeated runs, confidence intervals, solve-rate vs. cost vs. latency |
| 8 | Failure attribution | `harnesslab diagnose` on a failure ontology; runtime and inference faults included (out-of-memory, context overflow, timeouts); fault-injection accuracy check (flat rules vs. ontology rules) |
| 9 | Post-training loop and inference profiling | JSONL trajectory export with test-based rewards; rejection-sampling fine-tune (LoRA/QLoRA) of a small model on the local GPU; re-evaluation on held-out tasks; inference profiling of the serving stack |
| 10 | Polish and release | One-command demo, README, video, write-up; optional JSON-LD export |

## Success criteria

- One-command end-to-end demo
- 40+ tasks and 4+ configurations with honestly reported results
- A real local model and an API model compared on the same harness, with the hardware documented
- Throughput and latency measured against concurrency on the local GPU
- GPU telemetry and inference metrics recorded in traces
- At least 3 evidence-backed failure attributions, plus a measured accuracy for the diagnosis engine
- Ontology-based diagnosis compared against flat rules, with both accuracies reported
- All sandbox security tests pass
- Rust executor with a measured performance difference
- A fine-tuned model evaluated on held-out tasks, reported whether or not it improves (a null result is a valid result)

## Risk notes

- Weeks 6 (Rust) and 9 (fine-tuning) are the riskiest; the second half of Week 10 is buffer.
- VRAM is the hard limit for model size, quantization choices, batching and fine-tuning. Week 2 measures it and fixes the model list.
- Fine-tuning gains on a small benchmark may be within noise. Held-out tasks and repeated runs are required before any claim.
- Held-out tasks must be separated from tasks used to generate training trajectories from the start (Week 3), or the Week 9 result is meaningless.
- The ontology layer is a tool, not a goal. It has decision gates in Weeks 4 and 8 (see [ONTOLOGY.md](ONTOLOGY.md)) and is reduced if it does not help.
- No week ends with half-built parts. Cut scope inside the week instead.

## Progress

### Week 1

- [x] Day 1: repo scaffold, package layout, CLI (`version`, `doctor`), CI, architecture and roadmap docs
- [x] Day 2: agent loop spec ([001](specs/001-agent-loop.md)), core types, tools, scripted model, JSONL trace, task loader and verifier, `bugfix-001`, `harnesslab run`
- [x] Day 3: three more tasks (`bugfix-002`, `bugfix-003`, `feature-001`), verifier hardening (verify in a copy, original visible tests restored, exact `min_tests`), `harnesslab validate`, [task authoring guide](TASK_AUTHORING.md)
- [ ] Push to GitHub and confirm CI is green (CI has never run yet)
- [ ] Day 4: spec 002 for the sandbox interface and the model adapter; Docker sandbox skeleton
