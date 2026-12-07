import harnesslab
from harnesslab.cli import build_parser, main, run_doctor


def test_version_string():
    assert harnesslab.__version__ == "0.0.1"


def test_version_command(capsys):
    assert main(["version"]) == 0
    assert capsys.readouterr().out.strip() == f"harnesslab {harnesslab.__version__}"


def test_no_command_prints_help(capsys):
    assert main([]) == 0
    assert "usage: harnesslab" in capsys.readouterr().out


def test_doctor_reports_python_ok():
    checks = {name: ok for name, ok, _ in run_doctor()}
    assert checks["python"] is True


def test_doctor_command_runs(capsys):
    assert main(["doctor"]) in (0, 1)
    assert "python" in capsys.readouterr().out


def test_parser_lists_commands():
    help_text = build_parser().format_help()
    assert "version" in help_text and "doctor" in help_text
