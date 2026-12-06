# model-bench-tools

Small command-line tools for testing whether language models can write tightly constrained code.
The first is `exam`: it works on one coding test at a time (a task, tests kept back from the model,
stand-ins for any outside program, faults to plant) and takes each model's attempt through the same
fixed steps. It proves the kept-back tests, receives attempts checked against their SHA-256 sums,
and runs the kept-back tests and each attempt's own tests twice, with the network denied, inside
macOS's sandbox. It is for whoever runs a model benchmark from Terminal on a Mac. Reading every line
of an attempt before it runs, fitting faults to each attempt, and judging code quality stay with a
person; `exam` does the routine steps the same way every time.

Stage 1 is built: `exam prove`, `exam receive` and `exam run`. Stage 2 (`exam faults`, `exam measure`,
`exam table`) is planned.

## Requirements

- macOS with `/usr/bin/sandbox-exec` (it ships with macOS) and `/usr/bin/python3` (Python 3.9, from
  the Xcode command-line tools). `exam prove` and `exam run` refuse to run without the sandbox;
  `exam receive` runs anywhere with Python 3.9 or later.
- Nothing else: `exam` uses only Python's standard library. No Homebrew packages.

## Installation

```bash
git clone https://github.com/douglassquirrel/model-bench-tools.git
cd model-bench-tools
./exam --help
```

Run it from where it is (`/path/to/model-bench-tools/exam`), or put that folder on your PATH. Do not
copy the file elsewhere: it finds its code beside it.

## Quick start

`examples/greet-test/` is an invented test (a program that says hello) with two invented attempts, A
and B. Copy it somewhere of your own, since `exam` writes in a test folder:

```bash
cp -R examples/greet-test ~/greet-test
./exam prove ~/greet-test
```

```
empty program: all 2 kept-back tests fail
throwaway program: all 2 kept-back tests pass, twice
fault 1: caught by test_greet.Greet.test_greets_by_name, test_greet.Greet.test_greets_the_world_by_default
fault 2: caught by test_greet.Greet.test_greets_the_world_by_default
PROVEN: the kept-back tests fail on the empty program, pass on the throwaway program, and catch every fault.
```

```bash
./exam receive ~/greet-test A B --from ~/greet-test/arrived --sums ~/greet-test/arrived-sums.txt --dry-run
./exam receive ~/greet-test A B --from ~/greet-test/arrived --sums ~/greet-test/arrived-sums.txt
./exam run ~/greet-test A B
```

```
A: would receive 2 files (dry run: nothing copied)
B: would receive 2 files (dry run: nothing copied)
A: received 2 files
B: received 2 files
A kept-back tests: 2 passed, 0 failed, 0 errors, 0 skipped, 0 unsteady
A own tests: 1 passed, 0 failed, 1 errors, 0 skipped, 0 unsteady
  error: test_own.Own.test_can_fetch_a_web_page
A: results in /Users/you/greet-test/results/A/20261206T174633Z
B kept-back tests: 0 passed, 2 failed, 0 errors, 0 skipped, 0 unsteady
  failed: test_greet.Greet.test_greets_by_name, test_greet.Greet.test_greets_the_world_by_default
B own tests: 1 passed, 0 failed, 0 errors, 0 skipped, 0 unsteady
B: results in /Users/you/greet-test/results/B/20261206T174634Z
```

A's own test that calls `curl` errors: `curl` is not on the PATH a run is given, and the sandbox
would refuse the network anyway. B prints "Hello" where the kept-back tests want "hello".

## Usage

```
exam prove   TEST-FOLDER
exam receive TEST-FOLDER LETTER... --from FOLDER --sums FILE [--dry-run]
exam run     TEST-FOLDER LETTER...
exam --help | exam VERB --help
```

A LETTER names one attempt: one or two capital letters (A, B, …, AA).

### The test folder

| Path | What it is | Written by |
|---|---|---|
| `exam.conf` | the settings (below) | you |
| `kept-back/` | the kept-back test modules (unittest) | you |
| the stand-ins folder | stand-in programs for anything outside the task | you |
| `throwaway/PROGRAM` | a throwaway program written only to prove the tests | you |
| `faults/throwaway.json` | the faults to plant in the throwaway program | you |
| `attempts/LETTER/`, `attempts/LETTER.received.txt` | each received attempt, read-only, and its record | `exam receive` |
| `results/LETTER/<time>/`, `results/prove/<time>/` | raw output and a `summary.json` | `exam run`, `exam prove` |

### Settings: `exam.conf`

`KEY=value` lines, `#` comments, optional quotes, a leading `~` for your home folder. The file is
read, never run. Every key must be there, and an unknown key is refused, before anything runs.
Lists are separated by spaces.

| Key | Meaning | Example |
|---|---|---|
| `PROGRAM` | the program's file name | `greet` |
| `PROGRAM_VARIABLE` | the environment variable the kept-back tests find the program by | `GREET` |
| `KEPT_BACK_TESTS` | the modules in `kept-back/` to run | `test_greet` |
| `STAND_INS_FOLDER` | the folder of stand-ins, inside the test folder | `stand-ins` |
| `STAND_INS` | the stand-ins' names | `mailer` |
| `ALLOWED_TOOLS` | further programs allowed on PATH, found in `/usr/bin:/bin:/usr/sbin:/sbin` | `sh cat` |
| `PYTHON` | the Python that runs the tests (the oldest the work must run on) | `/usr/bin/python3` |
| `TOOLS_FOLDER` | where linters and coverage are found (used from stage 2) | `~/tools/bin` |
| `TIME_LIMIT` | seconds allowed for one run of a test suite | `30` |
| `GIVEN_SUITE` | empty, or a folder in the test folder holding the suite the model was given, run in place of its own tests | |

### How a suite is run (`prove` and `run`)

- In a scratch copy, removed afterwards: never in the received files or the test folder.
- Inside `/usr/bin/sandbox-exec`, with all network denied and all writing outside the scratch
  folder denied.
- PATH holds only the stand-ins, `python3` (your `PYTHON`) and the allowed tools: never the real
  program a stand-in replaces. The environment is otherwise empty but for `HOME` and `TMPDIR` in the
  scratch folder, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONIOENCODING=utf-8`, and `PROGRAM_VARIABLE` set
  to the program's copy.
- Tests run under unittest: kept-back tests by module name; an attempt's own tests by discovery
  (`test*.py` at its top, and in a first-level folder such as `tests/` even without `__init__.py`).
- **Twice.** A test with the same outcome both times has that outcome. One whose outcomes differ,
  or that ran only once, is **unsteady** and counted neither way.
- A run over `TIME_LIMIT` is killed and reported **hung**. A run that records no outcomes did not
  finish.

### `exam prove TEST-FOLDER`

Runs the kept-back tests on an empty program (every test must fail or error), on
`throwaway/PROGRAM` (every test must pass in both runs), and on a copy of the throwaway program with
each fault from `faults/throwaway.json` planted. A fault is caught when a test that passed on the
throwaway program in both runs fails or errors on the copy. Each fault is reported as `caught by …`,
`NOT CAUGHT`, `planted wrongly`, `not plantable: <reason>` or `hung`. The last line says `PROVEN:` or
`NOT PROVEN:` with the reasons.

The fault file is JSON. Each `find` must occur exactly once in the program, unless `every` is true
(then at least once, and every occurrence is replaced). Replacements apply in order.

```json
{"faults": [
  {"number": 1, "replacements": [{"find": "\"hello, \"", "replace": "\"hi, \""}]},
  {"number": 2, "replacements": [{"find": "x", "replace": "y", "every": true}]},
  {"number": 3, "not_plantable": "this program has no retry loop"}
]}
```

### `exam receive TEST-FOLDER LETTER... --from FOLDER --sums FILE [--dry-run]`

Each attempt is `FOLDER/LETTER/`. FILE is a SHA-256 list as `shasum -a 256` writes it, with paths
relative to FOLDER (`A/greet`). Make one with `cd FOLDER && shasum -a 256 A/* B/* > ../sums.txt`.

A letter is refused whole if any of its files is unlisted, does not match, or is a link or anything
but a plain file or folder; if a listed file is missing; or if it was received already. Otherwise
its files are copied to `attempts/LETTER/` and checked again after copying. Every execute bit is
taken off, files and folders are made read-only, and `attempts/LETTER.received.txt` records the
time, where they came from and each file's sum. Other letters go ahead when one is refused. With
`--dry-run` every check is made and nothing is copied.

### `exam run TEST-FOLDER LETTER...`

For each letter, runs the kept-back tests on its program, and its own tests (or `GIVEN_SUITE`) on
its own program, twice each. A letter that was not received, or whose received files no longer
match their record, is refused. Raw output goes to `results/LETTER/<time>/` (`kept-back-1.txt`,
`kept-back-2.txt`, `own-1.txt`, `own-2.txt`), with `summary.json` beside it. Each run makes a new
folder, and earlier results are never touched.

### Never

`exam` never writes in the folder attempts arrive in, never changes a received file, never
overwrites earlier results, never runs anything not received with matching sums, and never runs an
attempt's code outside the sandbox. It reads no settings file but the test folder's `exam.conf`.

## Errors and exit codes

Every failure is one line on stderr starting `exam:`, saying what happened and what to do.

| Code | Meaning | What to do |
|---|---|---|
| 0 | done as asked (for `prove`: proven) | |
| 2 | bad arguments, settings, sums list or fault file; a missing test folder, throwaway program, stand-in or allowed tool | fix what the message names |
| 3 | a letter was refused (`receive`, `run`) | read the reason; for a mismatch, ask for the attempt again |
| 4 | not proven (`prove`) | fix the kept-back tests, the throwaway program or the faults, as the reasons say |
| 5 | could not run or finish: no sandbox (not a Mac), `PYTHON` missing, a run hung or recorded no outcomes | run on the Mac; fix `PYTHON`; look at the raw output |

## Testing

```bash
cd model-bench-tools
.venv/bin/pytest            # 115 tests, about 31 seconds; no network, no outside programs
.venv/bin/ruff check .      # lint
```

Coverage is 99% of `modelbenchtools/`. Two parts are not counted:
- the real clock in `cli.py` (tests always set the time);
- `runner_shim.py`, which `exam` copies into each scratch folder and runs in another process under
  the test's Python, where coverage cannot follow it. `tests/tier2/test_runner_shim.py` pins what it
  does.

- `tests/tier1/`: pure functions (settings, sums lists, fault files, combining runs).
- `tests/tier2/`: the command against a stand-in for `sandbox-exec` (`tests/stubs/sandbox-exec`,
  linked in by each test). It logs its arguments and runs the command without a sandbox.
  `test_real_sandbox.py` runs one attempt inside the real `/usr/bin/sandbox-exec` with
  `/usr/bin/python3` and checks that a socket and a write outside the scratch folder are both
  refused. It is skipped where they are not there. No test is marked slow.

Tier 3, by hand (6 December 2026): the quick start above, run on a scratch copy of
`examples/greet-test` from another working folder, gave exactly the output shown.

## Known limitations and non-goals

- Tests must be unittest tests. pytest-style tests are not run (they are found as no tests).
- `prove` and `run` work only on macOS, since the sandbox is `sandbox-exec`.
- With `PYTHON=/usr/bin/python3` (an Xcode launcher) each run's raw output starts with
  `python3: error: couldn't create cache file …/xcrun_db-… (errno=Operation not permitted)`: the
  launcher's cache is outside the scratch folder, where the sandbox denies writing. The tests run
  all the same.
- Not doing: reading an attempt before it runs, fitting faults to an attempt, judging code quality
  or writing, and deciding to send marks. These stay with a person.

## Notes for users

- 6 December 2026: `exam` stage 1 (`prove`, `receive`, `run`) first released.

## Contributing

Dev tools go in a `.venv/` here: `python3 -m venv .venv && .venv/bin/pip install -r
requirements-dev.txt`. Every change starts with a failing test.
