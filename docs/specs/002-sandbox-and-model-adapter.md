# Spec 002: Sandbox, model adapter and tenancy

Status: first version implemented in Week 2, Day 4. Real Docker execution is covered by opt-in tests that have to be run on a machine with a Docker daemon.

## Goal

Make it safe and possible to point a real model at the harness: commands from a model run in an isolated sandbox, any OpenAI-compatible server can be the model, and every run belongs to a tenant.

## Sandbox

```python
class Sandbox(Protocol):
    isolated: bool
    def exec(self, command: str, timeout_s: float) -> ExecResult: ...

ExecResult(returncode: int, output: str, timed_out: bool, output_truncated: bool, quota_exceeded: bool)
SandboxLimits(memory_mb=512, cpus=1.0, pids=256, network=False, tmpfs_mb=64, workspace_mb=512)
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

On timeout or output overflow the container is killed by name (`docker kill`), so a command cannot outlive its limits.

### Process handling (`sandbox/process.py`)

Both sandboxes run commands through one helper, `run_capped`. Each rule exists because a probe against the earlier code showed the problem:

- **Output is capped while it is read** (default 1,000,000 bytes), not after. The earlier code buffered everything first: a command printing 300 MB grew the harness by about 860 MB; with the cap, by about 4 MB. On overflow the process group is killed and `[output capped at N bytes; command killed]` is appended; the result has `output_truncated=True`.
- **stdin is closed** (`/dev/null`). A command that read stdin used to hang until the timeout.
- **The whole process group is killed** on timeout or overflow (POSIX: `start_new_session`, then `SIGKILL` to the group), so children do not outlive the command.

### Workspace disk quota

A command can fill the host disk through the bind-mounted workspace, so `run_capped` polls the workspace's disk use (`sandbox/diskusage.py`: allocated blocks, so sparse files do not count and many tiny files do; symlinks are never followed) while the command runs and kills it when the workspace is **over the quota and has grown since the command started**. The "has grown" condition keeps cleanup possible: `rm` works in a workspace that is already over quota, while anything that grows it is stopped. A command that finishes between two polls is still reported (`quota_exceeded`, no "command killed" note).

This is a monitor, not a hard limit. A command can write until the next poll before it is stopped. Measured on the development machine (a 20 MB quota, `dd` writing 3 GB as fast as the disk allows): about 250 MB were written at a 50 ms poll interval, about 530 MB at 100 ms, and over 700 MB at 250 ms. The interval is 50 ms. The figures depend on disk speed and are not a guarantee; a hard limit needs a size-limited filesystem (see open questions).

In Docker the container also gets `--ulimit fsize=<quota>`, which makes the kernel refuse any single file larger than the quota. Many smaller files are still caught only by the poller. The `fsize` flag and the Docker-side behaviour have **not** been run against a real daemon; the opt-in tests in `tests/test_sandbox.py` cover them.

## File tools and special files

The workspace is written by model-run commands, so file tools treat its contents as hostile:

- `read_file` opens with `O_NONBLOCK`, accepts regular files only, and reads at most four times the output limit in bytes. A FIFO used to hang the loop forever; a 400 MB file used to add about 381 MB to the harness; now neither does. Oversized files return a visible `[truncated: file is N bytes]` marker, invalid UTF-8 is a tool error.
- `write_file` refuses to replace a directory or other non-regular file.
- Path problems (NUL bytes, a file where a directory is needed, names that are too long) used to raise unhandled exceptions that ended the whole run. They are now tool errors the model can see and recover from.

The verifier copies the workspace before running the hidden tests, with these rules:

- Symlinks are removed from the copy. Without this, a link to a host path made inside the sandbox leaked the host file's contents into the verification run. A note about removed links is appended to the verification output.
- FIFOs and other special files are skipped when copying (copying one used to crash `verify`).

## Verification runs agent code

The agent's code is executed again when the hidden tests run. `verify` takes a `sandbox_factory` (directory to `Sandbox`) and the CLI passes the same sandbox kind that was used for the run.

## Safety gate in the CLI

A real model (`--model openai`) is refused unless commands run in an isolated sandbox (`--sandbox docker`) or the user passes `--unsafe-host` explicitly. The scripted model, whose commands come from a committed reference trajectory, may run on the host.

## Model adapter

`OpenAICompatModel(base_url, model, api_key=None, timeout_s, temperature=0.0, max_tokens=None, stream=False)` implements `ModelAdapter` against `POST {base_url}/chat/completions`. Standard library only.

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
- With `stream=True` (CLI: `--stream`) the reply is read as server-sent events and assembled: text deltas are concatenated and tool-call fragments are joined per `index`, in index order. `ModelResponse.ttft_s` is the time from sending the request to the first delta that carries text or a tool call. A role-only first chunk does not count. Plain mode leaves `ttft_s` as `None`.
- Streaming asks for `stream_options.include_usage`. A server that ignores it sends no usage, so token counts read 0 for those calls; the trace then shows 0 tokens next to a real TTFT, which is the sign to check the server.
- A stream that is empty, has an invalid chunk, carries an `error` object, or ends before a `finish_reason` or `[DONE]` raises `ModelError`, like any other broken reply. A stalled stream hits the timeout. A reply cut short in plain mode is also a `ModelError`.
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
| Docker execution paths | Output, timeout and kill, `SandboxError` cases, daemon check, with a faked subprocess | Real container: workspace writable, root read-only, no network, other directories invisible, timeout, memory limit, fork flood, runaway output, symlink and FIFO made inside, no leftover containers |
| Process helper and file tools | Output cap, stdin, timeout, process-group kill; FIFO, huge file, bad paths; symlink stripping and special files in `verify` | |
| Disk quota | Measuring (nested, sparse, symlinks, unreadable entries), kill on growth, cleanup allowed when already over, late detection, per-file limit flag, CLI flag | Real container: a fast writer is stopped and no container is left behind; a single oversized file is refused |
| Hardware reporting | `nvidia-smi` parsing, VRAM sizing arithmetic, doctor output | |
| Model adapter | Local mock server: wire conversion, usage, auth header, bad arguments, HTTP and parse errors, proxy bypass, and a full task solved through the adapter, loop, tools and verifier. Streaming: assembly, TTFT, broken streams, and a full task solved over a streamed connection | |
| Tenancy | Id validation, path derivation, traversal, trace field | |

The Docker column was written but could not be run in the environment where this spec was developed (no Docker daemon). CI runs it in a separate job; a green CI run is the first real evidence that the flags work.

## Open questions

- gVisor (`--runtime=runsc`) or a microVM instead of plain Docker for stronger isolation.
- Pin the image by digest, and build a project image with the toolchain pre-installed, so runs do not depend on a registry.
- A network allowlist, for tasks that legitimately need a package index.
- Per-command container start-up (about half a second) versus a long-lived container per run; the Rust executor (Week 6) decides this.
- Docker Desktop on Windows: bind-mount path translation is untested.
- A hard disk limit: a size-limited filesystem (tmpfs, an XFS project quota or a loopback image) for the workspace instead of polling. Needs privileges the harness does not assume.
- The memory, fork and output tests against real Docker are written but have not been run; until they pass, those limits are intended behaviour, not demonstrated behaviour.
