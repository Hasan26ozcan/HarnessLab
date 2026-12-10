import json

import pytest

from harnesslab.core.loop import run_agent
from harnesslab.core.models import ScriptedModel
from harnesslab.core.tenancy import DEFAULT_TENANT, tenant_dir, validate_tenant_id
from harnesslab.core.tools import Workspace, default_tools
from harnesslab.core.types import ModelResponse, ToolCall
from harnesslab.observe.trace import TraceWriter, read_trace


@pytest.mark.parametrize("good", ["acme", "a", "team-1", "team_2", "0abc", "a" * 63])
def test_valid_tenant_ids(good):
    assert validate_tenant_id(good) == good


@pytest.mark.parametrize(
    "bad", ["", "A", "-a", "_a", "a b", "a/b", "..", "../x", "a\\b", "a.b", "é", "a" * 64]
)
def test_invalid_tenant_ids(bad):
    with pytest.raises(ValueError):
        validate_tenant_id(bad)


def test_tenant_dirs_are_disjoint_and_inside_base(tmp_path):
    a, b = tenant_dir(tmp_path, "acme"), tenant_dir(tmp_path, "globex")
    assert a != b
    assert not a.is_relative_to(b) and not b.is_relative_to(a)
    assert a.is_relative_to(tmp_path.resolve()) and b.is_relative_to(tmp_path.resolve())


def test_tenant_dir_rejects_traversal(tmp_path):
    for bad in ["../x", "acme/../globex", "/etc"]:
        with pytest.raises(ValueError):
            tenant_dir(tmp_path, bad)


def test_one_tenants_workspace_cannot_reach_another(tmp_path):
    acme, globex = tenant_dir(tmp_path, "acme"), tenant_dir(tmp_path, "globex")
    acme.mkdir(parents=True)
    globex.mkdir(parents=True)
    (globex / "secret.txt").write_text("globex data", encoding="utf-8")

    tools = default_tools(Workspace(acme))
    result = tools.execute(ToolCall("1", "read_file", {"path": "../globex/secret.txt"}))
    assert result.is_error and "escapes workspace" in result.output


def test_tenant_id_is_recorded_in_the_trace(tmp_path):
    trace_path = tmp_path / "t.jsonl"
    run_agent(
        ScriptedModel([ModelResponse("done")]),
        default_tools(Workspace(tmp_path)),
        "task",
        trace=TraceWriter(trace_path),
        tenant_id="acme",
    )
    start = read_trace(trace_path)[0]
    assert start["type"] == "run_start" and start["tenant_id"] == "acme"


def test_default_tenant_is_recorded_when_none_is_given(tmp_path):
    trace_path = tmp_path / "t.jsonl"
    run_agent(
        ScriptedModel([ModelResponse("done")]),
        default_tools(Workspace(tmp_path)),
        "task",
        trace=TraceWriter(trace_path),
    )
    assert json.loads(trace_path.read_text().splitlines()[0])["tenant_id"] == DEFAULT_TENANT


def test_run_agent_rejects_an_invalid_tenant(tmp_path):
    with pytest.raises(ValueError):
        run_agent(
            ScriptedModel([ModelResponse("done")]),
            default_tools(Workspace(tmp_path)),
            "task",
            tenant_id="../x",
        )
