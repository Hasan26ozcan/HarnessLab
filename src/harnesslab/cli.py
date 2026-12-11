"""Command-line interface for HarnessLab."""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from harnesslab import __version__
from harnesslab.bench.task import SandboxFactory, list_task_ids, load_task, materialize, verify
from harnesslab.bench.validate import validate_task
from harnesslab.core.loop import run_agent
from harnesslab.core.models import ModelAdapter, ScriptedModel
from harnesslab.core.openai_compat import OpenAICompatModel
from harnesslab.core.tenancy import DEFAULT_TENANT, validate_tenant_id
from harnesslab.core.tools import Workspace, default_tools
from harnesslab.hardware import query_cuda_version, query_gpus, sizing_summary
from harnesslab.observe.trace import TraceWriter
from harnesslab.sandbox.base import SandboxError
from harnesslab.sandbox.docker import DEFAULT_IMAGE, DockerSandbox, docker_daemon_available
from harnesslab.sandbox.local import LocalSandbox

MIN_PYTHON = (3, 10)


def run_doctor() -> list[tuple[str, bool, str]]:
    """Check the local environment. Returns (check name, ok, detail) tuples."""
    py = sys.version_info
    checks = [
        (
            "python",
            py >= MIN_PYTHON,
            f"{py.major}.{py.minor}.{py.micro} (need >= {MIN_PYTHON[0]}.{MIN_PYTHON[1]})",
        ),
        ("platform", True, platform.platform()),
    ]
    docker = shutil.which("docker")
    checks.append(("docker", docker is not None, docker or "not found (needed for isolated runs)"))
    if docker:
        reachable = docker_daemon_available()
        detail = "daemon reachable" if reachable else "daemon not reachable (start Docker)"
        checks.append(("docker-daemon", reachable, detail))
    git = shutil.which("git")
    checks.append(("git", git is not None, git or "not found"))
    if shutil.which("nvidia-smi") is None:
        checks.append(("gpu", False, "nvidia-smi not found (needed for local GPU models)"))
        return checks
    gpus = query_gpus()
    if not gpus:
        checks.append(("gpu", False, "nvidia-smi found but no GPU could be queried"))
        return checks
    cuda = query_cuda_version()
    for index, gpu in enumerate(gpus):
        detail = f"#{index} {gpu.name}, {gpu.memory_mb / 1024:.1f} GiB VRAM, driver {gpu.driver}"
        checks.append(("gpu", True, detail + (f", CUDA {cuda}" if cuda else "")))
    checks.append(("gpu-sizing", True, sizing_summary(max(g.memory_mb for g in gpus))))
    return checks


def _cmd_version(_: argparse.Namespace) -> int:
    print(f"harnesslab {__version__}")
    return 0


def _cmd_doctor(_: argparse.Namespace) -> int:
    required = {"python", "git"}  # docker and the GPU are optional for now
    ok_required = True
    for name, ok, detail in run_doctor():
        mark = "ok  " if ok else ("FAIL" if name in required else "warn")
        print(f"[{mark}] {name}: {detail}")
        if name in required and not ok:
            ok_required = False
    return 0 if ok_required else 1


def _cmd_tasks(_: argparse.Namespace) -> int:
    for task_id in list_task_ids():
        task = load_task(task_id)
        print(f"{task.id}: {task.title}")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    task_ids = [args.task] if args.task else list_task_ids()
    failed = 0
    for task_id in task_ids:
        try:
            problems = validate_task(load_task(task_id))
        except (ValueError, FileNotFoundError) as exc:
            problems = [str(exc)]
        if problems:
            failed += 1
            print(f"[FAIL] {task_id}")
            for problem in problems:
                print(f"       - {problem}")
        else:
            print(f"[ok  ] {task_id}")
    print(f"{len(task_ids) - failed}/{len(task_ids)} tasks valid")
    return 1 if failed else 0


def _sandbox_factory(args: argparse.Namespace) -> SandboxFactory:
    if args.sandbox == "docker":
        return lambda root: DockerSandbox(root, image=args.docker_image, tenant_id=args.tenant)
    return LocalSandbox


def _build_model(args: argparse.Namespace, reference: Path) -> tuple[ModelAdapter, str]:
    if args.model == "scripted":
        return (
            ScriptedModel.from_file(reference),
            "scripted (replays the reference trajectory; not a real model)",
        )
    api_key = os.environ.get(args.api_key_env) if args.api_key_env else None
    model = OpenAICompatModel(
        args.base_url, args.model_name, api_key=api_key, timeout_s=args.model_timeout
    )
    return model, f"{args.model_name} @ {args.base_url}"


def _cmd_run(args: argparse.Namespace) -> int:
    try:
        task = load_task(args.task)
        args.tenant = validate_tenant_id(args.tenant)
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.model != "scripted":
        if not args.model_name:
            print("error: --model-name is required with --model openai", file=sys.stderr)
            return 2
        if args.sandbox != "docker" and not args.unsafe_host:
            print(
                "error: refusing to run model-generated commands on the host.\n"
                "       Use --sandbox docker, or pass --unsafe-host if you accept the risk.",
                file=sys.stderr,
            )
            return 2

    trace_path = Path(args.trace) if args.trace else None
    if trace_path is not None and trace_path.exists():
        trace_path.unlink()  # one trace file per run

    factory = _sandbox_factory(args)
    try:
        with tempfile.TemporaryDirectory(prefix="harnesslab-") as tmp:
            workspace = Workspace(Path(tmp))
            materialize(task, workspace.root)
            model, model_label = _build_model(args, task.reference_trajectory)
            result = run_agent(
                model,
                default_tools(workspace, sandbox=factory(workspace.root)),
                task.prompt,
                max_steps=task.max_steps,
                trace=TraceWriter(trace_path),
                tenant_id=args.tenant,
            )
            verdict = verify(task, workspace.root, sandbox_factory=factory)
    except SandboxError as exc:
        print(f"error: sandbox failed: {exc}", file=sys.stderr)
        return 3

    print(f"task:    {task.id} ({task.title})")
    print(f"tenant:  {args.tenant}")
    print(f"model:   {model_label}")
    print(f"sandbox: {args.sandbox}" + ("" if args.sandbox == "docker" else " (NOT isolated)"))
    for step in result.steps:
        calls = ", ".join(call.name for call in step.response.tool_calls) or "(final answer)"
        print(f"step {step.index}: {calls}")
    print(f"stop:   {result.stop_reason}" + (f" ({result.error})" if result.error else ""))
    print(f"result: {'PASS' if verdict.passed else 'FAIL'} (hidden tests)")
    if not verdict.passed:
        print(verdict.output)
    if trace_path is not None:
        print(f"trace:  {trace_path}")
    return 0 if verdict.passed else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="harnesslab",
        description="Harness and evaluation stack for coding agents.",
    )
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    p_version = sub.add_parser("version", help="print the version")
    p_version.set_defaults(func=_cmd_version)

    p_doctor = sub.add_parser("doctor", help="check the local environment")
    p_doctor.set_defaults(func=_cmd_doctor)

    p_tasks = sub.add_parser("tasks", help="list benchmark tasks")
    p_tasks.set_defaults(func=_cmd_tasks)

    p_validate = sub.add_parser("validate", help="check that benchmark tasks are well formed")
    p_validate.add_argument("--task", help="validate only this task id")
    p_validate.set_defaults(func=_cmd_validate)

    p_run = sub.add_parser("run", help="run one task and verify it with the hidden tests")
    p_run.add_argument("--task", required=True, help="task id, e.g. bugfix-001")
    p_run.add_argument("--trace", help="write a JSONL trace of the run to this path")
    p_run.add_argument(
        "--model",
        choices=["scripted", "openai"],
        default="scripted",
        help="scripted replays the reference solution; openai uses an OpenAI-compatible server",
    )
    p_run.add_argument("--model-name", help="model id sent to the server (with --model openai)")
    p_run.add_argument(
        "--base-url",
        default="http://localhost:8000/v1",
        help="OpenAI-compatible endpoint (default: a local vLLM server)",
    )
    p_run.add_argument(
        "--api-key-env",
        default="OPENAI_API_KEY",
        help="environment variable holding the API key (unset is fine for local servers)",
    )
    p_run.add_argument("--model-timeout", type=float, default=300, help="seconds per model call")
    p_run.add_argument(
        "--sandbox",
        choices=["host", "docker"],
        default="host",
        help="where commands run; docker isolates them, host does not",
    )
    p_run.add_argument("--docker-image", default=DEFAULT_IMAGE, help="image for --sandbox docker")
    p_run.add_argument(
        "--unsafe-host",
        action="store_true",
        help="allow a real model to run commands directly on this machine (dangerous)",
    )
    p_run.add_argument("--tenant", default=DEFAULT_TENANT, help="tenant id that owns this run")
    p_run.set_defaults(func=_cmd_run)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        parser.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
