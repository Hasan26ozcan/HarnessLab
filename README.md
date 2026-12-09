# HarnessLab

**An open-source harness and evaluation stack that makes coding agents measurable, safe, and debuggable.**

> **Status:** Week 1 of 10. The agent loop, tools, tracing and the first benchmark task work end to end with a scripted model that replays a reference solution. Real models (API and local GPU) arrive in Week 2; see the [roadmap](docs/ROADMAP.md).

## What is HarnessLab?

HarnessLab builds the whole system around a coding agent, end to end:

- **Agent loop** that interprets model output, calls tools, and executes code.
- **Sandbox** that runs untrusted code in isolation (resource limits, no network, throwaway filesystem).
- **Orchestrator** that runs tasks in parallel with checkpoint/resume.
- **Benchmark** of small, verifiable coding tasks with hidden tests.
- **Lab**: an ablation framework and a failure-attribution engine that decides whether a failed run was caused by the harness, the prompt/context, the model, or the tool/runtime.
- **Observability**: OpenTelemetry traces, token / latency / cost metrics, and a dashboard. Trajectories can be exported as JSONL for post-training.

API models and local (vLLM) models share one interface.

## Target demo

```bash
harnesslab run --task bugfix-017      # agent solves a task inside the sandbox
harnesslab bench                      # 40+ tasks in parallel, solve-rate report
harnesslab ablate --vary system_prompt,context
harnesslab diagnose <run-id>          # evidence-backed failure attribution
```

Available today: `version`, `doctor`, `tasks`, `validate [--task <id>]`, and `run --task <id> [--trace <file>]` (scripted model only). `bench`, `ablate` and `diagnose` are planned.

Four tasks ship today (`bugfix-001`, `bugfix-002`, `bugfix-003`, `feature-001`). To add more, see [docs/TASK_AUTHORING.md](docs/TASK_AUTHORING.md).

## Quick start

```bash
git clone <your-repo-url> harnesslab && cd harnesslab
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
harnesslab --help
harnesslab doctor
harnesslab validate
harnesslab run --task bugfix-001 --trace runs/demo.jsonl
pytest
```

## Repository layout

```
src/harnesslab/
  core/          agent loop, tools, model adapters, context builder
  sandbox/       isolated execution (Docker/gVisor, later a Rust executor)
  orchestrator/  task queue, parallel workers, checkpoint/resume
  bench/         task set, verifiers, solve-rate
  lab/           ablations, failure attribution, reports
  observe/       traces, metrics, dashboard, trajectory export
docs/            architecture and roadmap
tests/
```

## Roadmap

10 weeks, one working demo at the end of every week. Details in [docs/ROADMAP.md](docs/ROADMAP.md).

## License

MIT
