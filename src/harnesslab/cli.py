"""Command-line interface for HarnessLab."""

from __future__ import annotations

import argparse
import platform
import shutil
import sys
from collections.abc import Sequence

from harnesslab import __version__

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
    checks.append(("docker", docker is not None, docker or "not found (needed from Week 2)"))
    git = shutil.which("git")
    checks.append(("git", git is not None, git or "not found"))
    return checks


def _cmd_version(_: argparse.Namespace) -> int:
    print(f"harnesslab {__version__}")
    return 0


def _cmd_doctor(_: argparse.Namespace) -> int:
    ok_required = True
    for name, ok, detail in run_doctor():
        mark = "ok  " if ok else "FAIL"
        print(f"[{mark}] {name}: {detail}")
        # Docker is only required from Week 2, so it never fails the command.
        if name in {"python", "git"} and not ok:
            ok_required = False
    return 0 if ok_required else 1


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
