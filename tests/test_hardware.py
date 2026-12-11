import subprocess
from shutil import which as real_which

import pytest

from harnesslab import hardware
from harnesslab.cli import main, run_doctor
from harnesslab.hardware import (
    GpuInfo,
    max_params_billion,
    parse_cuda_version,
    parse_gpu_csv,
    sizing_summary,
)

SMI_HEADER = """\
+-----------------------------------------------------------------------------------------+
| NVIDIA-SMI 560.35.03              Driver Version: 560.35.03      CUDA Version: 12.6     |
+-----------------------------------------+------------------------+----------------------+
"""


def test_parse_a_single_gpu():
    gpus = parse_gpu_csv("NVIDIA GeForce RTX 4070, 12282, 560.35.03\n")
    assert gpus == [GpuInfo("NVIDIA GeForce RTX 4070", 12282, "560.35.03")]


def test_parse_several_gpus_and_ignore_blank_or_broken_lines():
    text = "GPU A, 8192, 550.1\n\nbroken line\nGPU B, notanumber, 550.1\nGPU C, 24576, 550.1\n"
    assert [g.name for g in parse_gpu_csv(text)] == ["GPU A", "GPU C"]


def test_a_comma_in_the_gpu_name_is_kept():
    assert parse_gpu_csv("Weird, Name, 4096, 1.0")[0].name == "Weird, Name"


def test_parse_cuda_version():
    assert parse_cuda_version(SMI_HEADER) == "12.6"
    assert parse_cuda_version("no version here") is None


def test_sizing_arithmetic():
    # 12288 MB = 12 GiB; 75% usable = 9 GiB.
    assert max_params_billion(12288, "fp16") == pytest.approx(4.5)
    assert max_params_billion(12288, "8-bit") == pytest.approx(9.0)
    assert max_params_billion(12288, "4-bit") == pytest.approx(9.0 / 0.55)
    assert max_params_billion(12288, "fp16", headroom=0.5) == pytest.approx(3.0)


def test_sizing_summary_is_readable():
    summary = sizing_summary(12288)
    assert "fp16 ~4B" in summary or "fp16 ~5B" in summary
    assert "8-bit ~9B" in summary and "4-bit ~16B" in summary and "headroom" in summary


def _fake_smi(monkeypatch, csv_out, header_out=SMI_HEADER, returncode=0):
    monkeypatch.setattr(hardware.shutil, "which", lambda name: "/usr/bin/nvidia-smi")
    monkeypatch.setattr("harnesslab.cli.shutil.which", lambda name: "/usr/bin/" + name)

    def run(args, **kwargs):
        out = csv_out if any(a.startswith("--query-gpu") for a in args) else header_out
        return subprocess.CompletedProcess(args, returncode, out, "")

    monkeypatch.setattr(hardware.subprocess, "run", run)


def test_query_gpus_with_a_fake_driver(monkeypatch):
    _fake_smi(monkeypatch, "NVIDIA GeForce RTX 4070, 12282, 560.35.03\n")
    assert hardware.query_gpus()[0].memory_mb == 12282
    assert hardware.query_cuda_version() == "12.6"


def test_no_nvidia_smi_means_no_gpus(monkeypatch):
    monkeypatch.setattr(hardware.shutil, "which", lambda name: None)
    assert hardware.query_gpus() == [] and hardware.query_cuda_version() is None


def test_a_failing_nvidia_smi_means_no_gpus(monkeypatch):
    _fake_smi(monkeypatch, "", returncode=9)
    assert hardware.query_gpus() == []


def test_doctor_reports_gpu_details_and_sizing(monkeypatch):
    _fake_smi(monkeypatch, "NVIDIA GeForce RTX 4070, 12282, 560.35.03\n")
    checks = {name: (ok, detail) for name, ok, detail in run_doctor()}
    ok, detail = checks["gpu"]
    assert ok and "RTX 4070" in detail and "12.0 GiB" in detail and "CUDA 12.6" in detail
    assert "rough max model size" in checks["gpu-sizing"][1]


def _only_nvidia_smi_is_missing(monkeypatch):
    monkeypatch.setattr(
        "harnesslab.cli.shutil.which",
        lambda name: None if name == "nvidia-smi" else real_which(name),
    )


def test_doctor_without_a_gpu_prints_a_warning(monkeypatch, capsys):
    _only_nvidia_smi_is_missing(monkeypatch)
    main(["doctor"])
    assert "[warn] gpu" in capsys.readouterr().out


def test_a_missing_gpu_alone_never_fails_doctor(monkeypatch):
    if real_which("git") is None:
        pytest.skip("git is required by doctor and is not installed here")
    _only_nvidia_smi_is_missing(monkeypatch)
    assert {name: ok for name, ok, _ in run_doctor()}["gpu"] is False
    assert main(["doctor"]) == 0
