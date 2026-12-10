# Spec 002: Sandbox, model adapter and tenancy

Status: first version implemented in Week 2, Day 4. Real Docker execution is covered by opt-in tests that have to be run on a machine with a Docker daemon.

## Goal

Make it safe and possible to point a real model at the harness: commands from a model run in an isolated sandbox, any OpenAI-compatible server can be the model, and every run belongs to a tenant.

## Sandbox

```python
class Sandbox(Protocol):
    isolated: bool
    def exec(self, command: str, timeout_s: float) -> ExecResult: ...

ExecResult(returncode: int, output: str, timed_out: bool)
SandboxLimits(memory_mb=512, cpus=1.0, pids=256, network=False, tmpfs_mb=64)
```

A sandbox is created for one workspace directory and executes shell commands in it. `isolated` states whether the host is protected from the commands.

| Implementation | `isolated` | Use |
|---|---|---|
| `LocalSandbox` | no | Trusted code only: reference trajectories, `validate`, scripted demos |
| `DockerSandbox` | yes | Anything a real model produced |

### Error semantics

- A command that fails, or times out, is a normal result (`returncode`, `timed_out`). The model sees it and can recover.
- A failure of the sandbox itself raises `SandboxError`. It is **not** shown to the model and **not** counted as a failed task; the CLI aborts with exit code 3. Mixing the two would silently corrupt benchmark results.
- The Docker CLI reports an unreachable daemon with an ordinary exit code, which cannot be told apart from a failing command afterwards. `DockerSandbox` therefore checks the daemon once, before its first command. This was found by running the CLI with no daemon, where the run reported a bogus "FAIL (hidden tests)".

### Docker flags

| Flag | Reason |
|---|---|
| `--rm`, one container per command | No state leaks between commands or runs |
| `--network none` (default) | No exfiltration, no downloads |
| `--memory N --memory-swap N` | Hard memory cap, no swap escape |
| `--cpus`, `--pids-limit` | CPU and fork-bomb limits |
| `--cap-drop ALL`, `--security-opt no-new-privileges` | No privileges to gain |
| `--read-only`, `--tmpfs /tmp` | Only the workspace and `/tmp` are writable |
| `-v <workspace>:/workspace:rw` | The only host path visible |
| `--user <uid>:<gid>` (not on Windows) | Files in the workspace stay owned by the user |
| `--label harnesslab.tenant=<id>` | Containers are attributable to a tenant |

The command is passed to `sh -c` as a single argument and is never interpolated into another string.

On timeout the container is killed by name (`docker kill`), so a command cannot outlive its timeout.

## Verification runs agent code

The agent's code is executed again when the hidden tests run. `verify` takes a `sandbox_factory` (directory to `Sandbox`) and the CLI passes the same sandbox kind that was used for the run.

## Safety gate in the CLI

A real model (`--model openai`) is refused unless commands run in an isolated sandbox (`--sandbox docker`) or the user passes `--unsafe-host` explicitly. The scripted model, whose commands come from a committed reference trajectory, may run on the host.

## Model adapter

`OpenAICompatModel(base_url, model, api_key=None, timeout_s, temperature=0.0, max_tokens=None)` implements `ModelAdapter` against `POST {base_url}/chat/completions`. Standard library only.

| Harness | Wire format |
|---|---|
| Tool spec `{name, description, parameters}` | `{"type": "function", "function": <spec>}` |
| Assistant message with tool calls | `tool_calls: [{id, type: "function", function: {name, arguments: <JSON string>}}]` |
| Tool result message | `{"role": "tool", "tool_call_id": <id>, "content": <output>}` |
| `usage.prompt_tokens` / `completion_tokens` | `Usage(input_tokens, output_tokens)` |

Behavior worth knowing:

- Tool arguments that are not a JSON object are kept as `{"_raw_arguments": <text>}`. The tool then reports "missing or invalid argument", the model can retry, and the trace shows exactly what was received.
- HTTP errors, connection failures, timeouts and malformed bodies raise `ModelError`; the loop stops with `stop_reason="error"`.
- Requests to `localhost`, `127.0.0.1` and `::1` ignore HTTP proxy settings, because local vLLM servers must be reached directly.
- A missing API key is allowed (local servers). Keys are read from an environment variable and are never written to traces.

## Tenancy

- Tenant ids match `^[a-z0-9][a-z0-9_-]{0,62}$`, validated at every entry point (`run_agent`, `DockerSandbox`, the CLI).
- `tenant_dir(base, id)` is the only way to build a per-tenant path and refuses anything outside `<base>/tenants/`.
- `run_start` carries `tenant_id`; Docker containers carry the tenant label and name.
- Cross-tenant isolation is tested for file tools, path derivation and (opt-in, real Docker) the container's view of the host filesystem. API-level isolation arrives with the API in Week 5. See [B2B.md](../B2B.md).

## Tests

| Area | Without Docker | With Docker (`HARNESSLAB_DOCKER_TESTS=1`) |
|---|---|---|
| Docker arguments | Every isolation flag, mount list, labels, no shell interpolation | |
| Docker execution paths | Output, timeout and kill, `SandboxError` cases, daemon check, with a faked subprocess | Real container: workspace writable, root read-only, no network, other directories invisible, timeout |
| Model adapter | Local mock server: wire conversion, usage, auth header, bad arguments, HTTP and parse errors, proxy bypass, and a full task solved through the adapter, loop, tools and verifier | |
| Tenancy | Id validation, path derivation, traversal, trace field | |

The Docker column was written but could not be run in the environment where this spec was developed (no Docker daemon). CI runs it in a separate job; a green CI run is the first real evidence that the flags work.

## Open questions

- gVisor (`--runtime=runsc`) or a microVM instead of plain Docker for stronger isolation.
- Pin the image by digest, and build a project image with the toolchain pre-installed, so runs do not depend on a registry.
- A network allowlist, for tasks that legitimately need a package index.
- Per-command container start-up (about half a second) versus a long-lived container per run; the Rust executor (Week 6) decides this.
- Docker Desktop on Windows: bind-mount path translation is untested.
