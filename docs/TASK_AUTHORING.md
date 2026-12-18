# Writing benchmark tasks

A task is only useful if its result means something. These rules exist so that a failed run points at the agent or the harness, never at a broken task.

## Layout

```
src/harnesslab/bench/tasks/<id>/
  task.json                  id, title, prompt, test_command, max_steps, min_tests,
                             category, difficulty, split
  workspace/                 starting files, including the visible tests
  hidden/                    hidden tests, added only at verification time
  decoys/<name>/             plausible WRONG fixes (files overlaid on the workspace)
  reference_trajectory.json  a scripted solution
```

`<id>` is lowercase letters, digits, `-` and `_`, and matches `id` in `task.json`. Use a category prefix and a number: `bugfix-004`, `feature-002`.

`task.json` fields:

| Field | Meaning |
|---|---|
| `prompt` | What the agent is told. Plain text, no hints about hidden tests |
| `test_command` | Command run in the workspace, e.g. `python -m unittest discover -s tests` |
| `max_steps` | Step budget; roughly 3x the reference trajectory length |
| `min_tests` | Exact number of tests that must run (visible + hidden). Catches deleted tests |
| `category` | `bugfix`, `multi-file`, `feature` or `refactor` |
| `difficulty` | 1, 2 or 3. An a-priori estimate by the author; recalibrate it from real solve rates once models have run |
| `split` | `dev` or `heldout` (see below) |
| `test_dirs` | Optional, default `["tests"]`. Directories reset to the original visible tests before verification |

## Rules

1. **Specified behavior only.** Every hidden test must follow from the prompt or the docstrings in the workspace. If a careful engineer could reasonably disagree with an expected value, the test is unfair. Put the rule in a docstring.
2. **Hidden tests add coverage, not surprises.** Visible tests show the happy path. Hidden tests cover edge cases that the specification already implies (empty input, boundaries, error cases).
3. **Standard library only.** No installs, no network, no randomness, no clock, no files outside the workspace. A task must give the same result on every run.
4. **Small and quick.** A few files, a few dozen lines, tests that run in well under a second. The cost of a task is paid thousands of times in ablations.
5. **One clear way to succeed.** The task may have several valid fixes, but the hidden tests must accept all of them.
6. **Vary the skill, not just the bug.** Mix single-file fixes, multi-file investigations, features from a docstring, and (later) test-writing and refactoring.
7. **Never name hidden tests.** The prompt can say "run the tests". It must not describe what the hidden tests check.
8. **Every task needs decoys.** A decoy is a wrong fix an agent could plausibly believe is right: it passes the visible tests and still fails the hidden ones. Typical decoys fix only one of two bugs, patch the symptom, special-case the visible examples, or implement most of a specification. A decoy that passes the hidden tests proves the hidden tests are too weak; fix the tests, not the decoy.
9. **Import lazily in hidden tests when the solution adds names.** If a hidden test module imports a name the solution has to create, the whole module fails to import on the unsolved workspace and its tests are not counted. Import such names inside the test method so the count stays the same before and after.

## Procedure

1. Write the correct implementation first.
2. Write the visible and hidden tests against it. Run them; all must pass.
3. Introduce the bug (or replace the implementation with a stub). The hidden tests must now fail, the visible tests should mostly pass.
4. Write at least one decoy per task (rule 8).
5. Write the reference trajectory: read, fix, run the tests, final message with no tool call.
6. Set `min_tests` to the total number of tests.
7. Choose category, difficulty and split.
8. Run `harnesslab validate --task <id>`.
9. For anything not trivial, let a solver that has not seen the hidden tests attempt the task from the prompt alone, then verify its result with the hidden tests. If a capable solver fails, the prompt or the tests are probably unfair.

## What `validate` checks

- The workspace, hidden tests and reference trajectory exist.
- No hidden file shadows a workspace file.
- The untouched workspace **fails** the hidden tests (the task is not vacuous).
- The reference trajectory ends normally, has no tool errors, and **passes** the hidden tests through the real agent loop.
- `min_tests` equals the number of tests that actually run, and that count is the same for the unsolved and the solved workspace.
- `category`, `difficulty` and `split` are valid.
- Every task has decoys; each decoy changes no visible test, **passes the visible tests** and **fails the hidden tests**.

## How verification works

Verification executes the agent's code, so `harnesslab run` runs it in the same sandbox as the run itself. `harnesslab validate` runs only trusted reference solutions and does so on the host.

Verification runs in a copy of the agent's final workspace. Directories listed in `test_dirs` are replaced with the original visible tests, the hidden tests are added, and `test_command` runs. An agent therefore cannot pass by editing or deleting tests, and its own claim of success is ignored.

## Held-out tasks

Tasks are split into a development set and a held-out set (`harnesslab tasks --split heldout`, `harnesslab bench --split heldout`). Held-out tasks are never used to generate training trajectories (Week 9) or to tune prompts (Week 7). Decide the split when you write the task, not afterwards. Aim for roughly one task in four, spread over categories and difficulties, so a held-out score is not a score on one kind of task.
