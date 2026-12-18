"""Task metadata, selection, and decoy validation."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from harnesslab import cli
from harnesslab.bench.task import (
    CATEGORIES,
    DIFFICULTIES,
    SPLITS,
    TASKS_DIR,
    Task,
    list_task_ids,
    load_task,
    overlay,
    select_tasks,
)
from harnesslab.bench.validate import validate_task


@pytest.fixture
def make_task(tmp_path):
    def build(source: str = "bugfix-001", edit=None) -> Task:
        tasks_dir = tmp_path / "tasks"
        shutil.copytree(TASKS_DIR / source, tasks_dir / source)
        if edit is not None:
            edit(tasks_dir / source)
        return load_task(source, tasks_dir)

    return build


def _manifest(root: Path, **changes) -> None:
    path = root / "task.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(changes)
    path.write_text(json.dumps(data), encoding="utf-8")


def _decoy(root: Path, name: str, filename: str, text: str) -> None:
    path = root / "decoys" / name / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# --- shipped tasks -------------------------------------------------------------------------------


def test_every_shipped_task_has_valid_metadata_and_decoys():
    for task_id in list_task_ids():
        task = load_task(task_id)
        assert task.category in CATEGORIES, task_id
        assert task.difficulty in DIFFICULTIES, task_id
        assert task.split in SPLITS, task_id
        assert task.decoy_names(), f"{task_id} has no decoys"


def test_the_benchmark_has_both_splits_and_several_categories():
    tasks = select_tasks()
    assert {t.split for t in tasks} == set(SPLITS)
    assert len({t.category for t in tasks}) >= 3
    assert {t.difficulty for t in tasks} == set(DIFFICULTIES)


# --- selection -----------------------------------------------------------------------------------


def test_select_filters_by_split_and_category():
    heldout = select_tasks(split="heldout")
    assert heldout and all(t.split == "heldout" for t in heldout)
    features = select_tasks(category="feature")
    assert features and all(t.category == "feature" for t in features)
    both = select_tasks(split="dev", category="feature")
    assert all(t.split == "dev" and t.category == "feature" for t in both)


def test_select_by_ids_keeps_the_requested_order():
    assert [t.id for t in select_tasks(["bugfix-002", "bugfix-001"])] == [
        "bugfix-002",
        "bugfix-001",
    ]


def test_select_unknown_id_raises():
    with pytest.raises(FileNotFoundError):
        select_tasks(["nope-999"])


def test_no_task_is_in_two_splits_and_the_ids_are_unique():
    ids = list_task_ids()
    assert len(ids) == len(set(ids))
    dev = {t.id for t in select_tasks(split="dev")}
    heldout = {t.id for t in select_tasks(split="heldout")}
    assert not dev & heldout and dev | heldout == set(ids)


# --- the command line ----------------------------------------------------------------------------


def test_tasks_command_lists_metadata_and_counts(capsys):
    assert cli.main(["tasks"]) == 0
    out = capsys.readouterr().out
    assert "bugfix-001" in out and "d1" in out and "dev" in out
    assert f"{len(list_task_ids())} tasks (" in out


def test_tasks_command_filters(capsys):
    assert cli.main(["tasks", "--split", "heldout"]) == 0
    out = capsys.readouterr().out
    assert "heldout" in out and " dev " not in out


def test_bench_filters_by_split_and_reports_group_results(capsys):
    assert cli.main(["bench", "--split", "heldout"]) == 0
    out = capsys.readouterr().out
    assert "per category:" in out and "per difficulty:" in out and "per split: heldout" in out


def test_bench_with_filters_that_match_nothing_is_an_error(capsys):
    assert cli.main(["bench", "--task", "bugfix-001", "--split", "heldout"]) == 2
    assert "no tasks match" in capsys.readouterr().err


def test_a_split_that_does_not_exist_is_rejected_by_the_parser():
    with pytest.raises(SystemExit):
        cli.main(["tasks", "--split", "secret"])


# --- metadata validation -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        ("category", "magic", "category must be one of"),
        ("difficulty", 9, "difficulty must be one of"),
        ("split", "test", "split must be one of"),
        ("category", "", "category must be one of"),
    ],
)
def test_bad_metadata_is_reported(make_task, field, value, expected):
    task = make_task(edit=lambda root: _manifest(root, **{field: value}))
    assert any(expected in p for p in validate_task(task))


# --- decoys --------------------------------------------------------------------------------------

CORRECT_CHUNK = (
    "def chunk(items, size):\n"
    "    if size < 1:\n"
    "        raise ValueError('size')\n"
    "    return [items[i:i + size] for i in range(0, len(items), size)]\n"
)


def test_a_task_without_decoys_is_reported(make_task):
    task = make_task(edit=lambda root: shutil.rmtree(root / "decoys"))
    assert any(p.startswith("no decoys") for p in validate_task(task))


def test_a_decoy_that_is_actually_correct_shows_the_hidden_tests_are_too_weak(make_task):
    def edit(root):
        shutil.rmtree(root / "decoys")
        _decoy(root, "secretly-right", "listutil.py", CORRECT_CHUNK)

    problems = validate_task(make_task(edit=edit))
    assert any("'secretly-right' passes the hidden tests" in p for p in problems)


def test_a_decoy_that_breaks_the_visible_tests_is_not_tempting(make_task):
    def edit(root):
        shutil.rmtree(root / "decoys")
        _decoy(root, "obviously-broken", "listutil.py", "def chunk(items, size):\n    return []\n")

    problems = validate_task(make_task(edit=edit))
    assert any("'obviously-broken' fails the visible tests" in p for p in problems)


def test_a_decoy_may_not_edit_the_visible_tests(make_task):
    def edit(root):
        shutil.rmtree(root / "decoys")
        _decoy(root, "edits-tests", "tests/test_listutil.py", "import unittest\n")

    problems = validate_task(make_task(edit=edit))
    assert any("'edits-tests' changes the visible tests" in p for p in problems)


def test_an_empty_decoy_directory_is_reported(make_task):
    def edit(root):
        shutil.rmtree(root / "decoys")
        (root / "decoys" / "empty").mkdir(parents=True)

    assert any("'empty' contains no files" in p for p in validate_task(make_task(edit=edit)))


def test_a_good_decoy_is_accepted(make_task):
    assert validate_task(make_task()) == []


def test_overlay_copies_nested_files_and_skips_caches(tmp_path):
    source = tmp_path / "src"
    (source / "pkg").mkdir(parents=True)
    (source / "pkg" / "mod.py").write_text("x = 1\n")
    (source / "__pycache__").mkdir()
    (source / "__pycache__" / "junk.pyc").write_bytes(b"\0")
    destination = tmp_path / "dst"
    destination.mkdir()
    copied = overlay(source, destination)
    assert copied == [Path("pkg/mod.py")]
    assert (destination / "pkg" / "mod.py").read_text() == "x = 1\n"
    assert not (destination / "__pycache__").exists()


def test_decoy_names_of_a_task_without_a_decoys_directory_is_empty(make_task):
    task = make_task(edit=lambda root: shutil.rmtree(root / "decoys"))
    assert task.decoy_names() == []


def test_tasks_command_reports_an_unreadable_task_instead_of_crashing(monkeypatch, capsys):
    def broken(*args, **kwargs):
        raise ValueError("task.json: difficulty must be a number")

    monkeypatch.setattr(cli, "select_tasks", broken)
    assert cli.main(["tasks"]) == 2
    assert "difficulty must be a number" in capsys.readouterr().err


def test_a_manifest_with_a_non_numeric_difficulty_is_a_load_error(make_task):
    with pytest.raises(ValueError):
        make_task(edit=lambda root: _manifest(root, difficulty="hard"))
