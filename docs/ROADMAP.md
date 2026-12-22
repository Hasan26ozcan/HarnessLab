# Roadmap

Ten weeks. Every week ends with something that runs. New ideas go to the v2 list, not into the current plan.

## Direction

HarnessLab is an agent harness plus the evaluation system around it, built to be shared: it runs real models (including a local GPU model), isolates everything a model does, measures and diagnoses what happens, and can serve several tenants from one deployment.

## Hardware

Development has access to a local NVIDIA GPU with CUDA. That changes the plan in three ways:

1. **Real models run early.** A local open-weight coding model, served through an OpenAI-compatible endpoint (vLLM, llama.cpp or Ollama), is used from Week 3 instead of Week 9. Real runs produce real failures, which everything in Weeks 4-8 depends on.
2. **The GPU becomes part of the system under study.** Traces carry GPU telemetry and inference metrics, and orchestration is evaluated against the serving stack's capacity.
3. **The post-training loop is closed locally.** Trajectories collected by the harness are used to fine-tune a small model on the same GPU, then re-evaluated on held-out tasks.

Model sizes and training methods are chosen after measuring the available VRAM (`harnesslab doctor`, Week 2). Scope scales with VRAM; the plan does not assume more than a single consumer GPU.

## Service mode

A light multi-tenant layer (tenant isolation, an HTTP API, per-tenant cost accounting and quotas, an audit log, a GitHub Action) is woven into Weeks 2-6 and 10. It is a stated engineering layer, not a product: see [B2B.md](B2B.md) for scope, threat model and what is deliberately left out. It has a decision gate at the end of Week 5.

## Plan

| Week | Focus | Deliverable |
|---|---|---|
| 1 | Foundation and vertical slice | Agent loop, tools, JSONL trace, four tasks with hidden tests, hardened verifier, `harnesslab run / tasks / validate` (scripted model) |
| 2 | Sandbox, model adapters, tenancy | Docker isolation and escape tests (including cross-tenant reads); OpenAI-compatible adapter; tenant ids and per-tenant paths; local GPU model serving; first real model run |
| 3 | Benchmark v1 | 40 tasks, hidden tests, development / held-out split, `harnesslab bench`, baseline solve-rate for a local and an API model |
| 4 | Observability | OpenTelemetry traces, typed trace schema including tenants ([ontology](ONTOLOGY.md)), token/latency/cost metrics, per-tenant cost accounting, audit log, GPU telemetry via NVML, time-to-first-token and tokens/s per model call, first dashboard |
| 5 | Orchestration and service API | Parallel workers, retries, checkpoint/resume; HTTP API, job queue, API keys, per-tenant quotas and concurrency limits; concurrency vs. throughput and latency curve against the local server. **Service decision gate** |
| 6 | Rust executor | Sandbox executor and trace collector in Rust, measured against Python; cross-tenant isolation tests repeated against it |
| 7 | Ablations | Prompt, context construction, tool set, retry strategy; plus model-side axes: model size and quantization (e.g. FP16 vs 4-bit); repeated runs, confidence intervals, solve-rate vs. cost vs. latency |
| 8 | Failure attribution | `harnesslab diagnose` on a failure ontology; runtime and inference faults included (out-of-memory, context overflow, timeouts); fault-injection accuracy check (flat rules vs. ontology rules) |
| 9 | Post-training loop and inference profiling | JSONL trajectory export with test-based rewards; rejection-sampling fine-tune (LoRA/QLoRA) of a small model on the local GPU; re-evaluation on held-out tasks; inference profiling of the serving stack |
| 10 | Polish and release | One-command demo, GitHub Action example, self-hosting guide, README, video, write-up; optional JSON-LD export |

## Success criteria

- One-command end-to-end demo
- 40+ tasks and 4+ configurations with honestly reported results
- A real local model and an API model compared on the same harness, with the hardware documented
- Throughput and latency measured against concurrency on the local GPU
- GPU telemetry and inference metrics recorded in traces
- At least 3 evidence-backed failure attributions, plus a measured accuracy for the diagnosis engine
- Ontology-based diagnosis compared against flat rules, with both accuracies reported
- All sandbox security tests pass, including real-Docker tests and cross-tenant tests
- Rust executor with a measured performance difference
- A fine-tuned model evaluated on held-out tasks, reported whether or not it improves (a null result is a valid result)
- Service mode: an API with per-tenant isolation (tested across files, sandbox, traces and API), per-tenant cost accounting, and an example GitHub Action
- Claims about the project stay within what was tested: it is described as a multi-tenant, self-hostable evaluation harness, never as enterprise-ready

## Risk notes

- Weeks 6 (Rust) and 9 (fine-tuning) are the riskiest; the second half of Week 10 is buffer.
- VRAM is the hard limit for model size, quantization choices, batching and fine-tuning. Week 2 measures it and fixes the model list.
- Fine-tuning gains on a small benchmark may be within noise. Held-out tasks and repeated runs are required before any claim.
- Held-out tasks must be separated from tasks used to generate training trajectories from the start (Week 3), or the Week 9 result is meaningless.
- The Docker sandbox flags are covered by unit tests, but real container behavior has to be confirmed on a machine with Docker (CI runs those tests in a separate job). Treat sandbox isolation as unproven until that job is green.
- Docker shares the host kernel. Stronger isolation (gVisor, microVM) is an open question, not a promise.
- The ontology layer and the service layer are tools, not goals. Each has a decision gate (Weeks 4 and 8 for the ontology, Week 5 for the service layer) and is reduced if it does not help.
- The plan is full. If a week slips, cut from the service layer or the ontology first, never from measurement quality.
- No week ends with half-built parts. Cut scope inside the week instead.

## Progress

### Week 1 (done)

- [x] Day 1: repo scaffold, package layout, CLI (`version`, `doctor`), CI, architecture and roadmap docs
- [x] Day 2: agent loop spec ([001](specs/001-agent-loop.md)), core types, tools, scripted model, JSONL trace, task loader and verifier, `bugfix-001`, `harnesslab run`
- [x] Day 3: three more tasks (`bugfix-002`, `bugfix-003`, `feature-001`), verifier hardening (verify in a copy, original visible tests restored, exact `min_tests`), `harnesslab validate`, [task authoring guide](TASK_AUTHORING.md)

### Week 2 (in progress)

- [x] Day 4: [spec 002](specs/002-sandbox-and-model-adapter.md); `Sandbox` interface with local and Docker implementations; verifier and tools routed through a sandbox; OpenAI-compatible model adapter tested against a mock server; tenant ids, per-tenant paths and `tenant_id` in traces; CLI flags (`--model`, `--sandbox`, `--tenant`) with a refusal to run model output on the host; [B2B.md](B2B.md)
- [ ] Push to GitHub and get a green CI run, including the separate Docker job (CI has never run yet)
- [ ] Run the Docker tests on a machine with a Docker daemon (`HARNESSLAB_DOCKER_TESTS=1 pytest tests/test_sandbox.py`)
- [ ] Measure VRAM, choose the local model list, serve one model (vLLM or llama.cpp) and run the first task with a real model
- [x] Hardening found by probing the code: output capped while read, stdin closed, process groups killed, symlink stripping in the verifier, FIFO and huge-file safe file tools, model-triggered crashes turned into tool errors ([spec 002](specs/002-sandbox-and-model-adapter.md))
- [x] `harnesslab doctor` reports GPU, VRAM, driver, CUDA and a rough model-size ceiling; [local models guide](LOCAL_MODELS.md)
- [ ] Real-Docker escape tests (memory exhaustion, fork flood, runaway output, symlink and FIFO, leftover containers) are written but not yet run against a daemon
- [x] Benchmark runner and `harnesslab bench`: per-run result rows (pass, stop reason, steps, tool errors, tokens, timings), per-run traces, repeats, and a summary that reports model-error runs separately from failures
- [x] Benchmark v1, first part: 12 tasks (bugfix, multi-file, feature, refactor; difficulty 1-3; 9 dev, 3 held-out), task metadata, `--split` and `--category` filters, per-category/difficulty/split summaries
- [x] Decoy validation: every task has plausible wrong fixes that must pass the visible tests and fail the hidden ones. This found no weak hidden tests in the existing 4 tasks, and caught two mistakes of mine while writing the new ones (a decoy that did not look finished, and a hidden test module whose import hid tests from the count)
- [x] Independent-solver check on the 4 riskiest new tasks: a solver that had not seen the hidden tests solved all 4 from the prompt alone. This supports, but does not prove, that the prompts are sufficient and the tests fair; the other 4 new tasks have decoy validation only
- [x] Test-writing tasks (`kind: write_tests`): the agent writes tests for working code; they are run against the real code, correct alternative implementations (must pass) and hidden mutants (must fail), and the run reports `mutants killed k/n`. 4 tasks (`testing-001` to `testing-004`, 3 dev, 1 held-out), each with 6-9 mutants, 2 equivalents checked by differential fuzzing, and 2 weak test suites that must be rejected. One independent solver wrote tests for the hardest one (`testing-003`) from the prompt alone and killed 9/9 mutants while passing both equivalents
- [x] Week 4, Day 9 (observability, part 1): typed trace schema v1 with validation and a `run_id` on every event ([spec 003](specs/003-trace-schema.md)), `sandbox_exec` events, run attributes (task, model, sandbox, repeat), `reconstruct()`, `harnesslab trace FILE`. **Ontology gate 1 passed**: 16/16 runs rebuild identically from the trace
- [x] Week 4, Day 10: streaming replies (`--stream`), time to first token per model call, decode tokens/s per run, mean TTFT in `bench` results and summary, `harnesslab trace` latency line. Streaming against a real server is still untested (only local mock servers)
- [ ] Week 4, Day 11: GPU telemetry (NVML with an `nvidia-smi` fallback) in traces
- [ ] Week 4, Day 12: SQLite run store, per-tenant cost accounting from a user-supplied price file, tamper-evident audit log
- [ ] Week 4, Day 13: OpenTelemetry export, first dashboard
- [ ] Reach 40 tasks (24 to go; 16 exist) and recalibrate difficulty from real model solve rates
- [x] Workspace disk quota: polled monitor in both sandboxes, `--workspace-quota-mb`, per-file `--ulimit fsize` in Docker. A monitor, not a hard limit (overshoot measured in [spec 002](specs/002-sandbox-and-model-adapter.md)); a hard limit is an open question
- [x] Test coverage measured with `coverage.py` (line and branch): 100% of the package locally, CI fails below 95%. Coverage shows which code ran, not that it is right; the real-Docker paths still have not run
