# Service mode (B2B layer)

## Positioning

HarnessLab can run as a **multi-tenant, API-driven, self-hostable evaluation service**: several teams or companies submit agent evaluations to one deployment, and each sees only its own runs, traces, costs and results.

This is an engineering layer, not a product. There are no customers, no hosted offering, and no claim of enterprise readiness. The goal is to show that the harness holds up when it is shared by many users under security and reliability constraints.

## Scope

| In scope | Out of scope |
|---|---|
| Tenant identity on every run, workspace, trace and result | SSO, SAML, user management |
| Per-tenant filesystem layout and sandbox isolation | Billing, invoices, payments |
| HTTP API and job queue (submit run, status, results) | Admin web UI |
| API keys per tenant, stored hashed | Hosted SaaS, uptime guarantees |
| Per-tenant cost, token and GPU-time accounting | Compliance certifications |
| Per-tenant quotas and concurrency limits | Multi-region deployment |
| Audit log of who ran what and when | Fine-grained roles beyond tenant and admin |
| Bring-your-own model endpoint per tenant | |
| GitHub Action: run the benchmark on every pull request | |
| Self-hosting guide (single machine, Docker) | |

## Tenant model

A **tenant** owns runs, workspaces, traces, results, configs and quotas. Tenant ids are validated (`^[a-z0-9][a-z0-9_-]{0,62}$`) and every per-tenant path is derived from the id by one function (`tenant_dir`), which refuses anything that could escape the base directory.

Layers of isolation, from the inside out:

1. **Command execution.** Each command runs in a fresh container that mounts only the tenant's workspace, with no network, dropped capabilities, a read-only root filesystem, and memory, CPU and process limits. Containers are labeled with the tenant.
2. **Filesystem.** Workspaces, traces and results live under `tenants/<tenant_id>/`. File tools reject paths that resolve outside the workspace.
3. **Data access.** Every API read and write is scoped by the tenant resolved from the API key. There is no endpoint that accepts a tenant id from the caller.
4. **Resources.** Quotas (runs per day, concurrent runs, token and GPU-time budgets) stop one tenant from starving the others.

## Threat model

Defended against:

- Agent-generated code trying to read or write outside its workspace, reach the network, or exhaust the machine.
- One tenant reading another tenant's workspace, traces or results, through files, containers or the API.
- One tenant monopolizing the model server or the machine (noisy neighbor).

Not defended against (stated plainly):

- Container escapes through kernel vulnerabilities. Docker shares the host kernel. gVisor or a microVM is the next step and is listed as an open question.
- Side channels between tenants on shared hardware.
- Secrets that a tenant puts into prompts or tasks. Traces store prompts verbatim.
- A malicious operator. The operator of a deployment can read everything.

## Accounting and audit

- Every `model_call` event already records tokens and latency; the tenant id is recorded on `run_start`. Week 4 adds cost per model and GPU-time per run, and rolls both up per tenant.
- The audit log records tenant, API key id (never the key), action, run id and time for every API call that creates, reads or deletes a run.

## Bring-your-own model

A tenant registers an OpenAI-compatible endpoint (a hosted API or its own vLLM server) and, optionally, the name of an environment variable that holds its key on the service. The adapter already works with any such endpoint. Keys are never written to traces.

## GitHub Action

`harnesslab/eval-action` (an example workflow in this repository): on every pull request, run the benchmark against the agent configuration in the branch, compare the solve rate with the base branch, and fail or comment if it drops beyond a threshold. This is the most realistic way a company would use the project.

## Plan

| Week | B2B work |
|---|---|
| 2 | Tenant id validation and per-tenant paths; sandbox isolation tests including cross-tenant reads |
| 4 | Tenant in the typed trace schema; per-tenant cost accounting; audit log |
| 5 | HTTP API, job queue, API keys, quotas, concurrency limits; cross-tenant API tests |
| 6 | Cross-tenant isolation tests repeated against the Rust executor |
| 10 | GitHub Action example, self-hosting guide |

## Decision gate

At the end of Week 5, if the API and cross-tenant isolation tests do not all pass, the service layer is cut back to this document plus the tenant-aware traces and sandbox, and Weeks 6-10 proceed unchanged. The rest of the roadmap does not depend on it.

## How to describe it

Accurate: "a multi-tenant, API-driven, self-hostable evaluation harness with per-tenant isolation and cost accounting."

Not accurate: "enterprise-ready", "production SaaS", "SOC 2".
