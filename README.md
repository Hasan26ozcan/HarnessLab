# HarnessLab

**An open-source harness and evaluation stack that makes coding agents measurable, safe, and debuggable.**

> **Status:** Week 2 of 10. The agent loop, tools, tracing, sixteen benchmark tasks (including test-writing tasks graded against hidden faulty implementations) with decoy validation, a hardened verifier, a Docker sandbox, an OpenAI-compatible model adapter, a benchmark runner (`bench`) and tenant ids are implemented and tested. Real model runs and the Docker tests on a real daemon are the next milestone; see the [roadmap](docs/ROADMAP.md).

## What is HarnessLab?

HarnessLab builds the whole system around a coding agent, end to end:

- **Agent loop** that interprets model output, calls tools, and executes code.
- **Sandbox** that runs model-generated commands in isolation (no network, resource limits, read-only root, only the workspace mounted).
- **Model adapters**: any OpenAI-compatible server, so hosted APIs and local GPU models (vLLM, llama.cpp, Ollama) share one interface.
- **Benchmark** of small, verifiable coding tasks with hidden tests and a verifier that agents cannot tamper with.
- **Orchestrator** that runs tasks in parallel with checkpoint/resume (planned).
- **Lab**: an ablation framework and a failure-attribution engine that decides whether a failed run was caused by the harness, the prompt/context, the model, or the tool/runtime (planned).
- **Observability**: OpenTelemetry traces, token / latency / cost metrics, GPU telemetry, and a dashboard; trajectories exportable as JSONL for post-training (planned).
- **Service mode**: a light multi-tenant layer so several teams can share one deployment, with per-tenant isolation, an HTTP API, cost accounting, quotas, an audit log and a GitHub Action (planned; see [docs/B2B.md](docs/B2B.md)).

## Design stance

- **Model output never runs on the host.** A real model is refused unless commands run in an isolated sandbox.
- **Infrastructure failures are not task failures.** A broken sandbox stops the run with an error instead of producing a fake "failed" result.
- **Tenant first.** Every run, workspace, trace and result belongs to one tenant.
- **Honest numbers.** Only measured results are reported, and the project is described only as far as it has been tested.

## Target demo

```bash
harnesslab run --task bugfix-001 --model openai --model-name <model> --sandbox docker
harnesslab bench                      # 40+ tasks in parallel, solve-rate report
harnesslab ablate --vary system_prompt,context
harnesslab diagnose <run-id>          # evidence-backed failure attribution
harnesslab serve                      # multi-tenant HTTP API
```

## Available today

| Command | What it does |
|---|---|
| `harnesslab version`, `doctor` | Version; check Python, Docker (and its daemon), git, and the GPU with a rough model-size ceiling ([local models guide](docs/LOCAL_MODELS.md)) |
| `harnesslab tasks [--split dev\|heldout] [--category <c>]` | List benchmark tasks with category, difficulty and split |
| `harnesslab validate [--task <id>]` | Check that tasks are well formed: non-vacuous, reference solution passes, and every decoy (plausible wrong fix, or for test-writing tasks a weak test suite) is rejected |
| `harnesslab run --task <id>` | Run a task and verify it with the hidden tests |
| `harnesslab bench` | Run several tasks (`--task` repeatable, `--split`, `--category`, `--repeats N`), write one JSON line per run (`--out`), one trace per run (`--trace-dir`), and print a summary (sequential for now; parallel in Week 5) |
| `harnesslab trace FILE` | Validate a trace file against the typed schema ([spec 003](docs/specs/003-trace-schema.md)) and print a short summary: run id, tenant, stop reason, attributes, event counts, latency (time to first token and decode speed when the run was streamed), recorded error. Exit code 1 if the trace is invalid or truncated |

`run` and `bench` options: `--model scripted|openai`, `--model-name`, `--base-url`, `--api-key-env`, `--sandbox host|docker`, `--docker-image`, `--workspace-quota-mb`, `--tenant`, `--trace <file>`, `--unsafe-host`.

`ablate`, `diagnose` and `serve` are planned.

Four tasks ship today (`bugfix-001`, `bugfix-002`, `bugfix-003`, `feature-001`). To add more, see [docs/TASK_AUTHORING.md](docs/TASK_AUTHORING.md).

## Quick start

```bash
git clone <your-repo-url> harnesslab && cd harnesslab
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
harnesslab doctor
harnesslab validate
harnesslab run --task bugfix-001 --trace runs/demo.jsonl     # scripted model, no setup
pytest
```

Run the real-Docker sandbox tests (needs a running Docker daemon):

```bash
HARNESSLAB_DOCKER_TESTS=1 pytest tests/test_sandbox.py
```

Run a real model against a local OpenAI-compatible server, with commands isolated in Docker:

```bash
harnesslab run --task bugfix-001 --model openai --model-name <model-id> \
  --base-url http://localhost:8000/v1 --sandbox docker
```

Add `--stream` to also measure time to first token and decode speed (see [local models](docs/LOCAL_MODELS.md)); `harnesslab trace <file>` shows them for a recorded run.

## Repository layout

```
src/harnesslab/
  core/          agent loop, tools, model adapters, tenant ids
  sandbox/       sandbox interface; local (trusted code only) and Docker implementations
  bench/         tasks, hidden-test verifier, task validation
  observe/       traces (JSONL today; OpenTelemetry, metrics and dashboard planned)
  orchestrator/  task queue, parallel workers, checkpoint/resume, quotas (planned)
  service/       HTTP API, API keys, audit log (planned)
  lab/           ablations, failure attribution, reports (planned)
docs/            architecture, roadmap, specs, service mode, ontology, task authoring
tests/
```

## Documentation

- [Roadmap](docs/ROADMAP.md): the 10-week plan, success criteria, risks and progress
- [Architecture](docs/ARCHITECTURE.md)
- [Spec 001: agent loop](docs/specs/001-agent-loop.md) and [spec 002: sandbox, model adapter, tenancy](docs/specs/002-sandbox-and-model-adapter.md)
- [Service mode (B2B layer)](docs/B2B.md)
- [Ontology and semantic layer](docs/ONTOLOGY.md)
- [Writing benchmark tasks](docs/TASK_AUTHORING.md)

## License

MIT
