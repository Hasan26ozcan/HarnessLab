"""Command-line interface for HarnessLab."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

from harnesslab import __version__
from harnesslab.bench.runner import result_to_dict, run_task, summarize
from harnesslab.bench.task import (
    CATEGORIES,
    SPLITS,
    SandboxFactory,
    list_task_ids,
    load_task,
    select_tasks,
)
from harnesslab.bench.validate import validate_task
from harnesslab.core.models import ModelAdapter, ScriptedModel
from harnesslab.core.openai_compat import OpenAICompatModel
from harnesslab.core.tenancy import DEFAULT_TENANT, validate_tenant_id
from harnesslab.hardware import query_cuda_version, query_gpus, sizing_summary
from harnesslab.observe.metrics import mean_ttft_s, run_decode_tokens_per_s
from harnesslab.observe.reconstruct import reconstruct
from harnesslab.observe.schema import TraceError, load_trace
from harnesslab.sandbox.base import SandboxError, SandboxLimits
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


def _cmd_tasks(args: argparse.Namespace) -> int:
    try:
        tasks = select_tasks(split=args.split, category=args.category)
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for task in tasks:
        print(f"{task.id:<14} {task.category:<10} d{task.difficulty} {task.split:<8} {task.title}")
    counts = {name: sum(t.split == name for t in tasks) for name in SPLITS}
    print(f"{len(tasks)} tasks (" + ", ".join(f"{n} {k}" for k, n in counts.items()) + ")")
    return 0


def _cmd_trace(args: argparse.Namespace) -> int:
    """Check a trace file against the schema and summarize the run it records."""
    try:
        run = reconstruct(load_trace(Path(args.path)))
    except (OSError, TraceError) as exc:
        print(f"invalid trace: {exc}", file=sys.stderr)
        return 1
    print(f"run {run.run_id}  tenant {run.tenant_id}  stop={run.stop_reason}")
    if run.attrs:
        print("attributes: " + ", ".join(f"{k}={v}" for k, v in run.attrs.items()))
    print(
        f"{run.steps} model call(s), {run.input_tokens}+{run.output_tokens} tokens, "
        f"{len(run.sandbox_execs)} sandbox command(s), {len(run.messages)} messages, "
        f"{run.duration_s:.2f}s"
    )
    ttft = mean_ttft_s(run.model_calls)
    if ttft is None:
        print("latency: not measured (the run was not streamed; use --stream)")
    else:
        rate = run_decode_tokens_per_s(run.model_calls)
        decode = f", decode {rate:.1f} tokens/s" if rate is not None else ""
        print(f"latency: mean time to first token {ttft:.3f}s{decode}")
    if run.error:
        print(f"error: {run.error}")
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
    quota_mb = args.workspace_quota_mb
    if args.sandbox == "docker":
        limits = SandboxLimits(workspace_mb=quota_mb)
        return lambda root: DockerSandbox(
            root, image=args.docker_image, tenant_id=args.tenant, limits=limits
        )
    return lambda root: LocalSandbox(root, workspace_mb=quota_mb)


def _build_model(args: argparse.Namespace, reference: Path) -> tuple[ModelAdapter, str]:
    if args.model == "scripted":
        return (
            ScriptedModel.from_file(reference),
            "scripted (replays the reference trajectory; not a real model)",
        )
    api_key = os.environ.get(args.api_key_env) if args.api_key_env else None
    model = OpenAICompatModel(
        args.base_url,
        args.model_name,
        api_key=api_key,
        timeout_s=args.model_timeout,
        stream=args.stream,
    )
    return model, f"{args.model_name} @ {args.base_url}"


def _check_model_options(args: argparse.Namespace) -> str | None:
    """Return an error message if the model/sandbox options are unsafe or incomplete."""
    if args.workspace_quota_mb < 1:
        return "--workspace-quota-mb must be at least 1"
    if args.model == "scripted":
        if args.stream:
            return "--stream needs --model openai (the scripted model has no server to stream from)"
        return None
    if not args.model_name:
        return "--model-name is required with --model openai"
    if args.sandbox != "docker" and not args.unsafe_host:
        return (
            "refusing to run model-generated commands on the host.\n"
            "       Use --sandbox docker, or pass --unsafe-host if you accept the risk."
        )
    return None


def _sandbox_label(args: argparse.Namespace) -> str:
    return "docker" if args.sandbox == "docker" else "host (NOT isolated)"


def _cmd_run(args: argparse.Namespace) -> int:
    try:
        task = load_task(args.task)
        args.tenant = validate_tenant_id(args.tenant)
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    problem = _check_model_options(args)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2

    trace_path = Path(args.trace) if args.trace else None
    model_label = _build_model(args, task.reference_trajectory)[1]
    try:
        outcome = run_task(
            task,
            lambda t: _build_model(args, t.reference_trajectory)[0],
            model_label=model_label,
            sandbox_factory=_sandbox_factory(args),
            sandbox_label=args.sandbox,
            tenant_id=args.tenant,
            trace_path=trace_path,
        )
    except SandboxError as exc:
        print(f"error: sandbox failed: {exc}", file=sys.stderr)
        return 3

    run, verdict = outcome.run, outcome.verdict
    print(f"task:    {task.id} ({task.title})")
    print(f"tenant:  {args.tenant}")
    print(f"model:   {model_label}")
    print(f"sandbox: {_sandbox_label(args)}")
    for step in run.steps:
        calls = ", ".join(call.name for call in step.response.tool_calls) or "(final answer)"
        print(f"step {step.index}: {calls}")
    print(f"stop:   {run.stop_reason}" + (f" ({run.error})" if run.error else ""))
    checked = "hidden mutants" if task.kind == "write_tests" else "hidden tests"
    print(f"result: {'PASS' if verdict.passed else 'FAIL'} ({checked})")
    if verdict.mutants_total is not None:
        print(f"mutants killed: {verdict.mutants_killed}/{verdict.mutants_total}")
    if not verdict.passed:
        print(verdict.output)
    if trace_path is not None:
        print(f"trace:  {trace_path}")
    return 0 if verdict.passed else 1


def _cmd_bench(args: argparse.Namespace) -> int:
    try:
        args.tenant = validate_tenant_id(args.tenant)
        tasks = select_tasks(args.task, split=args.split, category=args.category)
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not tasks:
        print("error: no tasks match the given filters", file=sys.stderr)
        return 2
    if args.repeats < 1:
        print("error: --repeats must be at least 1", file=sys.stderr)
        return 2
    problem = _check_model_options(args)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2

    out_path = Path(args.out) if args.out else None
    trace_dir = Path(args.trace_dir) if args.trace_dir else None
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text("", encoding="utf-8")  # fresh file; rows are appended per run
    if trace_dir is not None:
        trace_dir.mkdir(parents=True, exist_ok=True)

    model_label = _build_model(args, tasks[0].reference_trajectory)[1]
    print(f"model:   {model_label}")
    print(f"sandbox: {_sandbox_label(args)}")
    print(f"tenant:  {args.tenant}")
    results = []
    try:
        for task in tasks:
            for repeat in range(1, args.repeats + 1):
                trace_path = trace_dir / f"{task.id}-r{repeat}.jsonl" if trace_dir else None
                outcome = run_task(
                    task,
                    lambda t: _build_model(args, t.reference_trajectory)[0],
                    model_label=model_label,
                    sandbox_factory=_sandbox_factory(args),
                    sandbox_label=args.sandbox,
                    tenant_id=args.tenant,
                    repeat=repeat,
                    trace_path=trace_path,
                )
                result = outcome.result
                results.append(result)
                if out_path is not None:  # written per run, so a crash keeps earlier rows
                    with out_path.open("a", encoding="utf-8") as handle:
                        handle.write(json.dumps(result_to_dict(result)) + "\n")
                mark = "PASS" if result.passed else "FAIL"
                note = f" ({result.error})" if result.error else ""
                if result.mutants_total is not None and result.mutants_killed is not None:
                    note += f" [mutants killed {result.mutants_killed}/{result.mutants_total}]"
                print(
                    f"[{mark}] {task.id} r{repeat}: {result.steps} steps, "
                    f"{result.input_tokens}+{result.output_tokens} tokens, "
                    f"{result.agent_s:.1f}s, stop={result.stop_reason}{note}"
                )
    except SandboxError as exc:
        print(f"error: sandbox failed after {len(results)} finished run(s): {exc}", file=sys.stderr)
        return 3

    summary = summarize(results)
    print(f"\npassed: {summary['passed']}/{summary['runs']} ({summary['pass_rate']:.0%})")
    print("per task: " + ", ".join(f"{t} {v}" for t, v in summary["per_task"].items()))
    for label, key in (
        ("category", "per_category"),
        ("difficulty", "per_difficulty"),
        ("split", "per_split"),
    ):
        print(f"per {label}: " + ", ".join(f"{k} {v}" for k, v in summary[key].items()))
    print(
        f"mean steps: {summary['mean_steps']:.1f}, tokens: {summary['input_tokens']} in / "
        f"{summary['output_tokens']} out, tool errors: {summary['tool_errors']}"
    )
    if summary["mean_ttft_s"] is not None:
        print(f"mean time to first token: {summary['mean_ttft_s']:.3f}s")
    if summary["mutants_total"]:
        print(f"mutants killed: {summary['mutants_killed']}/{summary['mutants_total']}")
    if summary["model_error_runs"]:
        print(
            f"warning: {summary['model_error_runs']} run(s) stopped with a model error. They say "
            "nothing about coding ability; check the model server before trusting the pass rate."
        )
    if out_path is not None:
        print(f"results: {out_path}")
    return 0 if summary["passed"] == summary["runs"] else 1


def _add_task_filters(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--split", choices=SPLITS, help="only tasks in this split")
    parser.add_argument("--category", choices=CATEGORIES, help="only tasks in this category")


def _add_model_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--model",
        choices=["scripted", "openai"],
        default="scripted",
        help="scripted replays the reference solution; openai uses an OpenAI-compatible server",
    )
    parser.add_argument("--model-name", help="model id sent to the server (with --model openai)")
    parser.add_argument(
        "--base-url",
        default="http://localhost:8000/v1",
        help="OpenAI-compatible endpoint (default: a local vLLM server)",
    )
    parser.add_argument(
        "--api-key-env",
        default="OPENAI_API_KEY",
        help="environment variable holding the API key (unset is fine for local servers)",
    )
    parser.add_argument("--model-timeout", type=float, default=300, help="seconds per model call")
    parser.add_argument(
        "--stream",
        action="store_true",
        help="stream replies to measure time to first token (server must support "
        "stream_options.include_usage, or token counts read 0)",
    )
    parser.add_argument(
        "--sandbox",
        choices=["host", "docker"],
        default="host",
        help="where commands run; docker isolates them, host does not",
    )
    parser.add_argument("--docker-image", default=DEFAULT_IMAGE, help="image for --sandbox docker")
    parser.add_argument(
        "--unsafe-host",
        action="store_true",
        help="allow a real model to run commands directly on this machine (dangerous)",
    )
    parser.add_argument(
        "--workspace-quota-mb",
        type=int,
        default=SandboxLimits().workspace_mb,
        help="disk a task workspace may use; a command that grows it past this is killed",
    )
    parser.add_argument("--tenant", default=DEFAULT_TENANT, help="tenant id that owns the run")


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
    _add_task_filters(p_tasks)
    p_tasks.set_defaults(func=_cmd_tasks)

    p_validate = sub.add_parser("validate", help="check that benchmark tasks are well formed")
    p_validate.add_argument("--task", help="validate only this task id")
    p_validate.set_defaults(func=_cmd_validate)

    p_trace = sub.add_parser("trace", help="check a trace file and summarize its run")
    p_trace.add_argument("path", help="a JSONL trace written with --trace or --trace-dir")
    p_trace.set_defaults(func=_cmd_trace)

    p_run = sub.add_parser("run", help="run one task and verify it with the hidden tests")
    p_run.add_argument("--task", required=True, help="task id, e.g. bugfix-001")
    p_run.add_argument("--trace", help="write a JSONL trace of the run to this path")
    _add_model_options(p_run)
    p_run.set_defaults(func=_cmd_run)

    p_bench = sub.add_parser("bench", help="run several tasks and summarize the results")
    p_bench.add_argument(
        "--task", action="append", help="task id; repeat the flag to select several (default: all)"
    )
    _add_task_filters(p_bench)
    p_bench.add_argument("--repeats", type=int, default=1, help="runs per task (default: 1)")
    p_bench.add_argument("--out", help="write one JSON line per run to this file")
    p_bench.add_argument("--trace-dir", help="write one JSONL trace per run into this directory")
    _add_model_options(p_bench)
    p_bench.set_defaults(func=_cmd_bench)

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
