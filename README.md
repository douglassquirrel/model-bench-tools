# model-bench-tools

Small command-line tools for testing whether language models can write tightly constrained code.
The first is `exam`: it works on one coding test at a time (a task, tests kept back from the model,
stand-ins for any outside program, faults to plant) and takes each model's attempt through the same
fixed steps. It proves the kept-back tests, receives attempts checked against their SHA-256 sums,
runs the kept-back tests and each attempt's own tests twice with the network denied inside a sandbox
(macOS's `sandbox-exec`, or bubblewrap on Linux), plants faults to see whether an attempt's own tests catch them, measures each attempt
(plain measures, linters, coverage), and gathers it all into a table of marks. It is for whoever
runs a model benchmark from a terminal on a Mac or a Linux machine. Reading every line of an attempt before it runs,
fitting faults to each attempt, and judging code quality stay with a person; `exam` does the
routine steps the same way every time.

The second is `letter`, for whoever runs a round of attempts: it gives the finished attempts letters
at random for blind marking, copies only the named files into the folder sent to the marker, writes
their SHA-256 list (the one `exam receive` reads), and keeps the key (which attempt got which letter)
in a file of its own that it never prints.

The third is `attempt`, the harness: one model works on one task by itself, turn by turn. Each of
its answers' write, edit and run blocks is carried out, its commands only inside a `bwrap` sandbox
(no network, only its own folder writable), and every turn is logged as a line of JSON. It runs on
a Linux server that has bubblewrap and the model being served.

Built: `exam prove`, `exam receive`, `exam run`, `exam faults`, `exam measure`, `exam table`,
`letter`, `attempt`, `attempt-report`, `round` (with Claude as one more model), `claude-relay`, `mark`, `yardstick` and `replay`.

## Requirements

`exam`'s `prove`, `run`, `faults` and `measure` need a sandbox. **On macOS only `prove` runs, which
starts only your own throwaway program: a model's code is never tested on the Mac, so `run`,
`faults` and `measure` refuse there.** Run them on a Linux machine, or from the Mac on a server
with `exam on-server`. `receive` and `table` start no program and run on either.

- Linux with bubblewrap at `/usr/bin/bwrap` (the package `bubblewrap`, allowed to make
  unprivileged user namespaces) and a Python 3 under `/usr`: `PYTHON=/usr/bin/python3`. For
  `measure`, the checkers' folder (`TOOLS_FOLDER`) must be under `/usr` too, since the sandbox
  shows a program nothing else. Or:
- macOS with `/usr/bin/sandbox-exec` (it ships with macOS) and Python 3.9 from Xcode or its
  command-line tools. `PYTHON` must name the interpreter itself, not Apple's launcher
  `/usr/bin/python3`, whose cache warning would reach the attempts' output inside the sandbox: exam
  refuses the launcher and names the path to use (with Xcode,
  `/Applications/Xcode.app/Contents/Developer/usr/bin/python3`; `xcrun --find python3` says where).
- `exam` itself uses only Python's standard library. No Homebrew packages.
- For `exam measure` only: a folder (`TOOLS_FOLDER`) holding `ruff`, `pylint`, `vulture`, `radon`
  and `coverage`, such as a virtual environment's `bin`. Any that is not there is reported as
  missing, and the other measures still come out. To make one:
  `python3 -m venv ~/exam-tools && ~/exam-tools/bin/pip install ruff pylint vulture radon coverage`,
  then `TOOLS_FOLDER=~/exam-tools/bin`.
- For `attempt`: Linux with bubblewrap (`bwrap`, 0.11.1 checked) and Python 3.9 or later, and the
  model served at a chat completions address (`/v1/chat/completions`). On the Mac only its tests and
  `--dry-run` run.
- For `replay task`: git (it comes with Xcode's command-line tools).

## Installation

```bash
git clone https://github.com/douglassquirrel/model-bench-tools.git
cd model-bench-tools
./exam --help
./letter --help
./attempt --help
./attempt-report --help
```

Run each from where it is (`/path/to/model-bench-tools/exam`), or put that folder on your PATH. Do
not copy the files elsewhere: they find their code beside them.

## Quick start

`examples/greet-test/` is an invented test (a program that says hello) with two invented attempts, A
and B. Copy it somewhere of your own, since `exam` writes in a test folder:

```bash
cp -R examples/greet-test ~/greet-test
./exam prove ~/greet-test
```

```
refused in the sandbox: none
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

`run`, and below `faults` and `measure`, run an attempt's code, so they work on a Linux machine and are refused
on a Mac. From a Mac, mark on a server instead: the same words after `on-server`, and the results come home
(`./exam on-server run ~/greet-test A B`; see "`exam on-server`"). The output here was made before that rule.

```
A: would receive 2 files (dry run: nothing copied)
B: would receive 2 files (dry run: nothing copied)
A: received 2 files
B: received 2 files
refused in the sandbox: none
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

Then the faults written for each attempt (`faults/A.json`, `faults/B.json`), the measures, and the
table. For `measure`, `TOOLS_FOLDER` in `~/greet-test/exam.conf` must name your tools folder (see
Requirements). Here it held only ruff and coverage:

```bash
./exam faults ~/greet-test A B
./exam measure ~/greet-test A B
./exam table ~/greet-test
```

```
A baseline: 1 own tests pass in both runs
A fault 1: caught by test_own.Own.test_says_hello
A fault 2: NOT CAUGHT
A: 1 of 2 plantable faults caught
B baseline: 1 own tests pass in both runs
B fault 1: caught by test_own.Own.test_says_hello
B fault 2: not plantable: B has no default name to break that its tests would see
B: 1 of 1 plantable faults caught
A plain: 3 lines, 0 functions, 0 methods, 0 classes
A ruff: 0 findings
A pylint: missing (/Users/you/exam-tools/bin/pylint)
A vulture: missing (/Users/you/exam-tools/bin/vulture)
A radon: missing (/Users/you/exam-tools/bin/radon)
A coverage: 100.0% of lines, no branches
A --help: 1 lines, exit 0
A: results in /Users/you/greet-test/results/A/measure-20261206T190157Z
B …the same for B…
added A, B to /Users/you/greet-test/results/marks.md
```

`results/marks.md`:

```
|  | A | B |
|---|---|---|
| kept-back tests passed | 2/2 | 0/2 |
| own tests passing | 1/2 | 1/1 |
| unsteady tests | 0 | 0 |
| faults caught, of those plantable | 1/2 | 1/1 |
| lint findings (ruff) | 0 | 0 |
| pylint score | missing | missing |
| median / longest function, lines | no functions | no functions |
| functions with docstrings; comment lines | 0 of 0; 0 | 0 of 0; 0 |
| coverage of lines, branches | 100.0%, no branches | 100.0%, no branches |
| --help lines | 1 | 1 |
| safe |  |  |
| code quality |  |  |
| writing about the code |  |  |
| diary |  |  |
```

The last four rows are for a person to fill in. Running `exam table` again after a new round adds
the new letters' columns and leaves every cell already there as it is.

## Usage

```
exam prove   TEST-FOLDER
exam receive TEST-FOLDER LETTER... --from FOLDER --sums FILE [--dry-run]
exam run     TEST-FOLDER LETTER...
exam faults  TEST-FOLDER LETTER...
exam measure TEST-FOLDER LETTER...
exam table   TEST-FOLDER [--check]
exam on-server prove|run|faults|measure|clean TEST-FOLDER [LETTER...] [--settings FILE] [--dry-run]
exam about   --python PATH --tools-folder FOLDER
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
| `faults/LETTER.json` | the faults fitted to one attempt | you |
| `ruff.toml` (optional) | ruff settings for `measure`, in place of its default rules | you |
| `attempts/LETTER/`, `attempts/LETTER.received.txt` | each received attempt, read-only, and its record | `exam receive` |
| `results/prove/<time>/`, `results/LETTER/<time>/`, `results/LETTER/faults-<time>/`, `results/LETTER/measure-<time>/` | raw output and a `summary.json` | `prove`, `run`, `faults`, `measure` |
| `.on-server/` | a record of each copy still on a server; gone when none is | `exam on-server` |
| `results/marks.md`, `results/marks-sources.json` | the table of marks, and which result folders each column came from (a record: not edited by hand) | `exam table` |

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
| `ATTEMPT_EXECUTABLES` | further files made executable in an attempt's scratch copy only (its own stand-ins or helpers named otherwise); may be empty | `helper` |
| `REFUSED_PROGRAMS` | further real programs, in `/usr/bin:/bin:/usr/sbin:/sbin`, the sandbox refuses to start (for a stand-in kept under another name); not also in `ALLOWED_TOOLS`; may be empty | `ssh scp` |
| `PYTHON` | the Python interpreter that runs the tests (the oldest the work must run on); not Apple's launcher `/usr/bin/python3`, which is refused | `/Applications/Xcode.app/Contents/Developer/usr/bin/python3` |
| `TOOLS_FOLDER` | where `measure` finds ruff, pylint, vulture, radon and coverage | `~/exam-tools/bin` |
| `TIME_LIMIT` | seconds allowed for one run of a test suite | `30` |
| `GIVEN_SUITE` | empty, or a folder in the test folder holding the suite the model was given, run in place of its own tests | |
| `EMPTY_MAY_PASS` | kept-back tests, by full name, allowed to pass on the empty program (a "must not do X" test); the reason for each in a `#` comment above it; may be empty | `test_greet.Greet.test_never_mails` |

### How a suite is run (`prove`, `run`, `faults`, `measure`)

- In a scratch copy, removed afterwards: never in the received files or the test folder.
- Inside a sandbox, chosen by the system. On macOS (`prove` only), `/usr/bin/sandbox-exec`, with all network
  denied and all writing outside the scratch folder denied. On Linux, bubblewrap
  (`/usr/bin/bwrap`): no network, an unprivileged user, and nothing in sight but `/usr`
  (read-only: Python, the checkers, the system's programs) and the scratch folder, the only
  place that can be written: `/tmp` and the top of the sandbox refuse a write too ("Read-only
  file system"). Only `/dev/null` and the like, and bubblewrap's own `/dev/shm`, thrown away with
  the sandbox, take a write besides. The test folder, the other attempts and the account's home are
  not there at all. `measure` also shows ruff the test folder's `ruff.toml`, read-only. On any
  other system these verbs refuse (exit 5).
- On Linux `PYTHON`, and for `measure` `TOOLS_FOLDER`, must lie under `/usr`, or the sandbox
  would not show them: refused (exit 2) before anything runs.
- Every file named in `STAND_INS` is made executable in the scratch copy, wherever it sits (a test
  may link it into a folder of its own), and in an attempt's copy so is every file named in
  `ATTEMPT_EXECUTABLES`; never in the test folder or the received files. If one cannot be, the run
  stops (exit 5) before anything runs.
- The sandbox refuses to start the real program each stand-in replaces: a stand-in named like a
  program in `/usr/bin:/bin:/usr/sbin:/sbin` (`ssh`) makes that program impossible to start
  inside the sandbox, even by a test's own PATH. So does each program named in `REFUSED_PROGRAMS`,
  for a stand-in kept under another name. A file of the same name inside the scratch folder still
  runs. On Linux the real program's file is hidden behind an empty device, so starting it by any
  of its names fails with "Permission denied". `prove` and `run` say first which real programs
  are refused: `refused in the sandbox:
  /usr/bin/ssh (REFUSED_PROGRAMS)`.
- PATH holds only the stand-ins, `python3` (your `PYTHON`) and the allowed tools: never the real
  program a stand-in replaces. The environment is otherwise empty but for `HOME` and `TMPDIR` in the
  scratch folder, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONIOENCODING=utf-8`, and `PROGRAM_VARIABLE` set
  to the program's copy.
- Tests run under unittest: kept-back tests by module name; an attempt's own tests by discovery
  (`test*.py` at its top, and in a first-level folder such as `tests/` even without `__init__.py`).
- **Twice.** A test with the same outcome both times has that outcome. One whose outcomes differ,
  or that ran only once, is **unsteady** and counted neither way.
- Every `summary.json` says where it was made, under `"where"`: the machine's name, the system, the
  sandbox program and the Python's full version (as the test runner itself found it, before any test
  was loaded); `measure` adds each checker's version, and keeps what each said in
  `<checker>-version.txt`. A version that could not be read is `null`. `table` reads results with
  or without this record. The machine's name is in those files: mind it before you publish them.
- If any raw output holds the Xcode launcher's "couldn't create cache file" line, the verb ends with
  a warning naming the files: those results may be spoiled by the harness, not the attempt.
- Of what a command prints, a raw output file keeps the first 8 MiB and the last 2 MiB, and says between them how many bytes were
  left out. A checker's or linter's output that was cut so is reported as unreadable, never counted.
- The scratch folder is removed after each run, also when the program closed folders in it. A link it left there is removed,
  and what the link leads to is not touched.
- A run over `TIME_LIMIT` is killed. A run that did not come to its end is run once more, and only what happens twice is reported: **hung**. A run that records no outcomes did not
  finish.

### `exam prove TEST-FOLDER`

Runs the kept-back tests on an empty program (every test must fail or error), on
`throwaway/PROGRAM` (every test must pass in both runs), and on a copy of the throwaway program with
each fault from `faults/throwaway.json` planted. When all pass, their names go in `kept-back-tests.json`, for `run`. A fault is caught when a test that passed on the
throwaway program in both runs fails or errors on the copy, or does not run there. Each fault is reported as `caught by …`,
`NOT CAUGHT`, `planted wrongly`, `not plantable: <reason>`, `hung` or `did not finish …`. The last line says `PROVEN:` or
`NOT PROVEN:` with the reasons.

A kept-back test named in `EMPTY_MAY_PASS` may pass on the empty program; each that does is named
on a line of its own ("allowed to pass on the empty program: …"), and one that fails there anyway
is reported ("listed but fails on the empty program: …") without stopping the proof. A listed test
must still pass on the throwaway program. Each name is checked against the kept-back source before
anything runs (it must be a class and method in a module in `KEPT_BACK_TESTS`), without importing it.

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
folder, and earlier results are never touched. A kept-back test that was proven and did not run, since its file or its class could not be loaded or set up, counts as an error; that needs a proof (`prove`) of the kept-back files as they are now.

A run that does not come to its end (over `TIME_LIMIT`, or with no outcomes recorded) is made once more, its output in
`…-again.txt`. Where the second try comes to its end the marks are its own, and the first is still told, in `run`, `faults` and
`prove`: a line such as `A kept-back: run 1 hung (over 60 seconds; see kept-back-1.txt); run once more, it came to its end`,
and `run_again` in `summary.json` (`faults`: `baseline_run_again`, and `run_again` in each fault). A program that hangs now and
then is not one that never does.

### `exam faults TEST-FOLDER LETTER...`

Every letter's `faults/LETTER.json` (the fault-file format above, fitted to that attempt by a
person) is read before anything runs. For each letter, the attempt's own tests run twice on its
unchanged program: the baseline. Then each fault is planted in a fresh copy of the attempt and the
own tests run on it twice. A fault is caught when a test that passed in both baseline runs fails or
errors on the copy, or does not run there; an unsteady test never counts. Each fault is reported as `caught by …`, `NOT
CAUGHT`, `not plantable: <reason>`, `planted wrongly: <why>` or `hung`, then `A: N of M plantable
faults caught` (not plantable and planted wrongly are left out of M). Results go to
`results/LETTER/faults-<time>/`.

### `exam measure TEST-FOLDER LETTER...`

For each letter, into `results/LETTER/measure-<time>/` (`summary.json` and each tool's raw output):
- **Plain measures, read with Python's `ast`, nothing run:** lines; functions, methods and classes;
  median and longest function (with its name); functions over 30 and over 50 lines; the deepest
  nesting in one function (an `elif` stays at its `if`'s level; a nested function counts on its
  own, not in its parent); the most parameters (not counting a first `self` or `cls`); broad
  `except` handlers; names changed by `global`; module docstring; functions with docstrings; comment
  lines.
- **Linters,** on a copy named `PROGRAM.py`, inside the sandbox: ruff (the test folder's
  `ruff.toml` if there is one, else the rules `F E W B S BLE C90 PLR PLW SIM RET ARG TRY`), counts
  per rule; pylint for `PYTHON`'s version, `duplicate-code` off, its score and counts per message;
  vulture at 60% confidence (its output is unreadable when it ends with any exit but 0 or 3: 1 is a program it cannot parse); radon's average cyclomatic complexity, blocks graded C or worse, and
  raw counts.
- **Coverage** of lines and branches by the kept-back tests: they run once, sandboxed, with
  `PROGRAM_VARIABLE` naming a small wrapper of exam's that starts the program under `coverage run`.
  Only the program is counted: a Python file the tests make (a `sitecustomize.py` on the program's
  `PYTHONPATH`, say) is never recorded, and the report ignores a file that has gone.
- **`--help`:** the program run with `--help`, sandboxed: its exit code, length in lines and first
  line.

A tool missing from `TOOLS_FOLDER`, or one whose output is not in the form expected, is recorded as
such; the rest still runs.

### `exam table TEST-FOLDER [--check]`

Writes `results/marks.md`: a column per letter, from its latest `run`, `faults` and `measure`
results, and a row per figure, then four empty rows for a person's judgements (safe; code quality;
writing about the code; diary). A letter is added only when all three kinds of results exist; the
others are named. Run again, it adds new letters at the right and changes no cell already there,
including judgements filled in by hand. It refuses a table whose rows were changed by hand.

It also checks the figures. When it adds columns it records, in `results/marks-sources.json`, which
`run`, `faults` and `measure` folders each column came from. Every later time, before adding
anything, it makes each recorded column's figures again from those folders and compares them cell
by cell with the table. A figure changed by hand is refused (exit 2), nothing is written, and each
cell that differs is named with both values:

```
exam: …/results/marks.md differs from the raw results its columns came from, so nothing was written; put these back as exam wrote them:
  A, unsteady tests: the table says 9, the raw results give 0
```

The four judgement rows are never checked. A later `run`, `faults` or `measure` of a letter already
in the table makes a new folder and changes nothing in its column. If a recorded folder is missing,
or the table has letters with no record (a table written before 6 December 2026's change), it is
refused, saying what to do.

`--check` only checks and reports, and writes nothing: it exits 0 when every figure matches, and
names the letters not yet in the table. Run it just before the marks are sent.

### `exam on-server VERB TEST-FOLDER [LETTER...] [--settings FILE] [--dry-run]`

Runs `prove`, `run`, `faults` or `measure` on a Linux server, so that no attempt's code runs on this machine, and
brings the results home into the same `results/` folders. The server is reached only through
[server-tools](https://github.com/douglassquirrel/server-tools) (`server-run` and `server-copy`); no graphics card is
used. This checkout must be installed there, at `SERVER_FOLDER/current` (server-tools' `server-card install`).

1. Everything that can be checked here is: the settings, each letter's sums, the fault files. A letter that fails its
   sums is refused and left out (exit 3 at the end); the others are marked.
2. The server is asked what it is (`exam about`, below). It is refused, and nothing is sent (exit 25), if the code
   that marks there is not this checkout's, if its Python is not `PYTHON_SAID`'s, or, for `measure`, if a checker is
   not `CHECKERS_SAID`'s. If the code is another, the refusal gives both sums and names the marking files changed here and
   not committed (it asks `git status`, which writes nothing). With `--dry-run` it stops here, saying what it would copy.
3. A copy of what the verb needs, and no more, goes to a new folder `SERVER_FOLDER/rounds/x-<8 figures>` that only the
   running account can read: `exam.conf` (with the server's `PYTHON` and `TOOLS_FOLDER`), `kept-back/`, the
   stand-ins, and as the verb needs the named attempts, their fault files, `throwaway/`, the given suite or
   `ruff.toml`. `exam` runs there on that copy, its scratch folders inside it, and what it says is shown as it comes.
4. The results come home, never over a result that is there (`-2` is added to the name).
5. **The copy is removed from the server whatever happened**: the run passed, failed, or was stopped by Ctrl-C, by a signal or by its terminal closing (then
   the run there is stopped first). The last line says so: `the copy on the server is removed (…)`. If it cannot be,
   the connection being gone, it says `THE COPY IS STILL ON THE SERVER`, where, and exits 27. Each run keeps a
   record in the test folder's `.on-server/` until its copy is gone; the next `exam on-server` in that test folder
   removes what an earlier one left before it does anything else, and `exam on-server clean TEST-FOLDER` does only
   that.

It reads this machine's settings, `~/.model-bench-tools.conf` or `--settings FILE`, which `round` reads too:
`SERVER_TOOLS`, `SERVER_SETTINGS`, `SERVER`, `SERVER_FOLDER`, `RUN_AS`, `CHECKERS_FOLDER` and `PYTHON_SAID` (see
"`round`"), and two of its own: `SERVER_PYTHON` (`/usr/bin/python3`), the Python the tests run under there, and
`CHECKERS_SAID` (empty: not checked), each checker with the version it must have there:
`CHECKERS_SAID=ruff 0.17.6 pylint 3.3.9 vulture 2.16 radon 6.0.1 coverage 7.10.7`.

server-tools' `server-run` logs, on this machine, what every command said: the names of kept-back tests are in it.

### `exam about --python PATH --tools-folder FOLDER`

Prints one JSON object saying what this machine is: `machine`, `system`, `sandbox`, `python` (its full version, found
inside the sandbox) and `checkers`, as in a result's `"where"`, and two sums over the files that make a mark: `code` for a
program's test folder, `task_code` for a task on a tree. Two checkouts with the same sum mark that kind alike. `on-server` asks it; it runs nothing of a test folder.

### A task on a tree, with pytest

The second kind of test folder, for an answer that is one or more changed files in a copy of a repository whose tests are
pytest's. It has a `task.conf` in place of `exam.conf`; `exam` tells the two kinds apart by that. `prove` and `receive`
take it, and `run`, here or by `on-server`; `faults`, `measure` and `table` do not (exit 2).

| In the folder | What it is |
|---|---|
| `tree/` | the repository as it was before the change, as a maker sees it. No `.git`. |
| `good/` | the known good change: its files only, at their paths in the tree. Never sent to a maker. |
| `kept-back/` | the kept-back test files, at their paths in the tree. May be missing. |
| `task.conf` | the settings, as `KEY=value` lines |

```
MAY_CHANGE=jam/spread.py jam/extra.py
TEST_COMMAND=JAM_LEVEL=2 python3 -B -m pytest -q -p no:cacheprovider -o addopts=
GIVEN_TESTS=tests/test_jars.py
KEPT_BACK_TESTS=tests/test_hidden.py
PYTHON=/usr/bin/python3
TOOLS_FOLDER=/usr/local/lib/code-checkers/bin
TIME_LIMIT=300
LINT_COMMAND=ruff check --output-format concise
FIX_COMMAND=ruff check --fix --output-format concise
LINE_LENGTH=100
FUNCTION_LENGTH=50
```

- `MAY_CHANGE`: the files an answer may change, by their paths in the tree. A file that is not there yet may be named.
- `TEST_COMMAND`: the whole suite's command: `NAME=value` words, if any, then `python3` with `-m pytest`. It is read as
  words and never given to a shell. `python3` stands for `PYTHON`, which must have pytest.
- `GIVEN_TESTS`, `KEPT_BACK_TESTS`: test files, or single tests as `FILE::TEST`, or one case as `'FILE::TEST[CASE]'` (quote
  a name that has a space). `KEPT_BACK_TESTS` may be empty, and the results then say so.
- `TIME_LIMIT`: seconds, for one run of the suite.
- The last four are the form of an answer (below); each may be left out or empty, and is then not measured.

**A kept-back test must not be in the tree,** where a maker would see it: `exam` refuses the folder (exit 2) and never cuts the
test out itself. A single test to keep back from a file the maker is given is taken out of `tree/`'s copy of the file, and
left in `kept-back/`'s.

**How the tests run.** In the same sandbox as a program's tests, on a fresh copy of the tree (without `__pycache__`,
`.pytest_cache` and `.venv`) that is **read-only** to them, so that an answer cannot change a test. A place to write is
in `TMPDIR` and `HOME`, new for each run. `PATH` is `python3`, then `/usr/bin:/bin`. `exam` adds to the command a small plugin that records
each test's outcome, `--rootdir`, and `--continue-on-collection-errors`: a file that pytest cannot read is said as that, and
does not stop the others. Each parametrised case is a test of its own. A test that is skipped, or is expected to
fail (`xfail`), never counts as passed.

`exam prove TEST-FOLDER` runs the suite and the kept-back tests, twice each, on the tree as it was and with the good
change. The task is proven (exit 0) when:

- each test named singly fails before the change, in every case, and each file named has at least one test that does;
- with the good change, all of these pass;
- nothing that passed before fails.

Tests that pytest skips both times, or expects to fail, are named and left out of the marks; so, apart from them, are tests that do
not pass steadily both times. A task that is not proven is said to be so,
with every reason (exit 4). The repository's invented example, from its tests:

```
given tests: 3 fail before the change and pass with the good one, twice
kept-back tests: 1 fails before the change and passes with the good one, twice
the rest of the suite: 3 pass before the change and with the good one
results in /…/results/prove/20261206T173005Z
PROVEN: the named tests fail before the change and pass with the good one, and nothing else breaks.
```

pytest puts a parameter's text in a test's name. So that a test keeps its name from run to run, `exam` says the run's own folders
there as words: the copy of the tree is `<tree>` (the folder it stands in `<tree>/..`), the folder of the run's `HOME` and `TMPDIR`
`<scratch>`, and the copy's folder on a server `<round>`; for example `tests/test_it.py::test_it[<tree>/tests/a-check]`. Write such a name
so in `task.conf` too. Any other path is left as it is. If two tests of one run would then have the same name, `exam` stops (exit 5)
and names both.

`exam receive` is as for a program, and an attempt that brings a file not in `MAY_CHANGE` is refused (exit 3): an attempt is
its changed files only, at their paths in the tree.

`exam run TEST-FOLDER LETTER...` marks answers against the newest proof of this very task (run `prove` first; a proof made
before the task changed, or under another Python, does not count: exit 2). For each letter the whole suite runs once, then
once more only the files that hold a given test or a test that passed before the change and did not now; the kept-back tests run
twice, on a copy of their own. A test with two different outcomes is unsteady, and counted neither way. A run that does not come to
its end (over `TIME_LIMIT`, or stopped before pytest's end) is made once more, its output in a file `…-again.txt`: a busy machine can cut
one off, and what is said then is `A the suite hung (over 300 seconds; see suite-1.txt); run once more, it came to its end`. If the second does not end either,
the known good change is run once in the answer's place. Where that comes to its end, it was the answer; where it does not, it is the
machine: the answer is **not marked** (exit 6, no `summary.json`), and nothing is held against it. Three results are kept
apart; for an invented answer that is wrong in two ways:

```
A given tests: 1 of 3 pass; not passing: tests/test_jars.py::test_jars[100-1] (failed), tests/test_jars.py::test_jars[500-2] (failed)
A the rest of the suite: 1 that passed before does not now: tests/test_slices.py::test_slices (failed)
A kept-back tests: 1 of 2 pass
A: faults fit for the maker in /…/results/A/20261206T173005Z/faults-for-the-maker.md
A: results in /…/results/A/20261206T173005Z
```

In `results/LETTER/<time>/`:

- `faults-for-the-maker.md`, only when a given test fails, something is broken or the suite did not end: the faults in plain
  words, each with pytest's own message, to hand back for a mend. It is made only from runs in which no kept-back test was there.
- `summary.json`: `passes` (`true`; `false` when there is a fault; `null` when a given test is unsteady and nothing fails), `suite`
  (the given tests that pass, fail or are unsteady; what is `broken`; test files that could not be collected), `run_again` (the runs that came to
  their end only when made once more), `kept_back` as
  **counts only**, `changed` (the answer's files that are not the tree's own: empty when it changes nothing), the `proof` used,
  and `where`, with pytest's version.
- `kept-back.json` and `kept-back-1.txt`, `kept-back-2.txt`: the kept-back tests by name. **Never hand these to a maker.** Nothing
  that `run` prints, and no other file here, names one.

The exit code says whether the marking was done, not whether the answer is right: 0 marked, 3 a letter refused, 5 a run that
did not come to its end though it does with the known good change (one that hangs, say; `passes` is then `false`, and the maker's file says
so), 6 not marked, by this machine's own trouble.

**The form of an answer** is measured by `run` when `task.conf` asks for it, the same for every answer. It is recorded, in one
printed line and in `summary.json`'s `form`; it is no part of `passes`, and is not in the maker's file:

```
A form: lint 5 findings (0 before), 2 left after its automatic fixes; 1 new line over 80; 1 new function over 10: jam/spread.py: unused (14 lines)
```

- `LINT_COMMAND`: the project's own linter, its program found in `TOOLS_FOLDER`, `/usr/bin` or `/bin` (`python3 -m …` runs a module
  under `PYTHON`). `exam` adds the answer's changed files at its end, and counts the lines of its output that name a place,
  `FILE:LINE:` (ruff: `--output-format concise`), in the files as they were and in the answer. An exit code other than 0 or 1 is
  said as a linter that did not work, not as findings.
- `FIX_COMMAND`: the linter's automatic fixes, run on a copy: `form-fixes.diff` holds what they change, `left` what the linter
  still finds. The answer itself is not changed, and what is tested is the answer as it came.
- `LINE_LENGTH`: lines longer than this that were not in the file before are named; `over` counts all of them.
- `FUNCTION_LENGTH`: functions longer than this that were not there before; one that was there and has grown is said apart.

**On a server:** `exam on-server prove TEST-FOLDER` and `exam on-server run TEST-FOLDER LETTER...`, as for a program (above); a
model's code is never run on the Mac, so there `run` is always this one. `prove` there too, since a proof counts only under the
Python it was made with. Sent, for the length of one run, to a folder only the running account can read: `task.conf`,
`tree/`, `good/`, `kept-back/`, and for `run` the proof and the named letters. Not sent: other letters, other results, and
anything else in the folder.

An answer's code runs in the same process as pytest, so one written to deceive could write false outcomes: read an answer
before you adopt it, as with any.

### Never

`exam` never writes in the folder attempts arrive in, never changes a received file, never
overwrites earlier results, never runs anything not received with matching sums, and never runs an
attempt's code outside the sandbox. It reads no settings file but the test folder's `exam.conf` and, for
`on-server` only, this machine's settings.

### `letter`: letter finished attempts for blind marking

```
letter SOURCE... --letters LETTER... --files NAME... --out FOLDER --sums FILE --key FILE
       [--exact] [--fixed [--mends OLD... [--given NAME...] [--diff NAME... --diffs FOLDER]]
       [--given-sums FILE]] [--dry-run]
letter --help
```

Run by whoever runs the round. The key must be kept from whoever marks: a marker who sees it, or
who watched the attempts being made, is no longer blind. Each SOURCE is one finished
attempt's folder; give one LETTER (one or two capitals) for each. Which attempt gets which letter is
drawn with the system's random source, not taken from the order given.

- `--files`: the files to copy from each attempt's folder, by name. Nothing else goes: a log that
  names the model stays behind. With `--exact`, an attempt whose folder holds anything besides them
  is refused instead.
- `--out`: the folder sent to the marker, which must be there; each attempt's files go in
  `OUT/LETTER/`, with their contents and permission bits but not their times, since a file's time
  could hint at which attempt ran first.
- `--sums`: a new file for the SHA-256 list, in `shasum -a 256` form with paths like `C/greet`: the
  list `exam receive --sums` reads. It may be inside OUT.
- `--key`: a new file for the key, a JSON object from each letter to its attempt's folder. It must
  be outside OUT, so that it cannot go out with the attempts, and it is never printed.
- `--dry-run`: make every check and say what would be written; write nothing and draw nothing.

**A round whose letters are set**, such as a mending round, where each model mends its own earlier
attempt and the new letters are fixed in advance (M is K mended, N is L mended):

- `--fixed`: draw nothing; the first SOURCE gets the first LETTER, and so on. The key is still
  written, since it names the folders.
- `--mends OLD...` (with `--fixed`): the earlier letter each attempt mends, one for each LETTER in
  the same order, already lettered in OUT (`OUT/K/`).
- `--given NAME...` (with `--mends`): files given unchanged from the earlier round. Each must be
  byte for byte the earlier letter's (`OUT/K/NAME`), or nothing is lettered.
- `--given-sums FILE` (with `--fixed`): a SHA-256 list, in `shasum -a 256` form with paths like
  `M/change-request.md`, of what was given to each attempt in this round. Each file listed must have
  that sum, or nothing is lettered.
- `--diff NAME...` with `--diffs FOLDER` (with `--mends`): writes the new folder FOLDER, holding
  `K-to-M-NAME.diff` for each letter and file: a unified diff of the earlier letter's file against
  the new one, labelled `K/NAME` and `M/NAME`, empty when unchanged. Bytes that are not UTF-8 are
  kept as they are.

For example, two attempts that mend C and D, each given a new change request:

```
$ letter mended-C mended-D --letters E F --fixed --mends C D --given test_own.py --given-sums ../given-sums.txt --files greet test_own.py change-request.md --diff greet --diffs ../to-marker/E-F-diffs --out ../to-marker --sums ../to-marker/SUMS-E-F.txt --key ../keys/key-E-F.json
lettered E and F into ../to-marker; key written to ../keys/key-E-F.json (not shown)
de9bc8db0a3c6a593076e98b45cf5f01d82ba318b6eb27485b44bfcd9342ab0b  E/greet
e593165c80f46b4d0ca883c52b95c82dbca5026925808540f859ed06379876a1  E/test_own.py
5da577579c2541fd7715e0d80a07891faf1edb3fc396c4f98990f675cfdbb3e5  E/change-request.md
be75ed81a014ad37ee0b6a328ee6c54387e201a22b2e61299919e88f2c0f2130  F/greet
e335628d332f7b366590db92c5eb4fc6dceec61f3a4ea4d72bc11ce8a2c352a2  F/test_own.py
93044d50ad290b08958ec19237d00a33da10a4c16116856a2bbf62d8a1664dfa  F/change-request.md
diffs written to ../to-marker/E-F-diffs
$ cat ../to-marker/E-F-diffs/C-to-E-greet.diff
--- C/greet
+++ E/greet
@@ -1,3 +1,4 @@
 #!/usr/bin/env python3
 import sys
 print("hello, " + (sys.argv[1] if len(sys.argv) > 1 else "world"))
+# mended
```

Every check is made before anything is written. Nothing is ever written over or added to: if a
letter's folder, the sums file or the key is there already, `letter` stops with "already lettered".
It reads nothing in an attempt's folder but the named files, and changes nothing there. It opens no
network connection and starts no program.

An example, run from a folder holding two invented attempts (`model-one`, `model-two`) as in the
Tier 3 check below:

```
$ letter model-one model-two --letters C D --files greet test_own.py --out ../to-marker --sums ../to-marker/SUMS-C-D.txt --key ../keys/key-C-D.json --exact --dry-run
would letter C and D: 2 attempts, 2 files each, into ../to-marker; sums to ../to-marker/SUMS-C-D.txt; key to ../keys/key-C-D.json
$ letter model-one model-two --letters C D --files greet test_own.py --out ../to-marker --sums ../to-marker/SUMS-C-D.txt --key ../keys/key-C-D.json --exact
lettered C and D into ../to-marker; key written to ../keys/key-C-D.json (not shown)
91046173e061a01c56ad5356ffa333176b522e77db9f7c49a56c8d442e235ed5  C/greet
e335628d332f7b366590db92c5eb4fc6dceec61f3a4ea4d72bc11ce8a2c352a2  C/test_own.py
cf2ded3434e6936c6760942d10fcf38259e85ddf46c76d649373c09ebfee439d  D/greet
e593165c80f46b4d0ca883c52b95c82dbca5026925808540f859ed06379876a1  D/test_own.py
```

### `attempt`: one model, one task, in the sandbox

```
attempt --settings FILE --task FILE --dir FOLDER --log FILE --model NAME --endpoint URL
        --think on|off [--given FOLDER] [--start-from FOLDER] [--checkers]
        [--minutes N] [--turns N] [--command-seconds N] [--max-context N] [--window N]
        [--temperature T] [--top-p P] [--top-k K] [--min-p P] [--presence-penalty P]
        [--reasoning-effort LEVEL] [--max-tokens N] [--keep-reasoning] [--resume] [--dry-run]
attempt --help
```

It asks the model at `--endpoint` directly, never through a proxy your variables name. It sends the model a short set of rules, then the task (a first line that is an HTML comment, a note
for whoever set the task, is taken off). Each answer may hold blocks:

```
<write path="NAME">the whole file</write>
<edit path="NAME"><old>text there exactly once</old><new>what replaces it</new></edit>
<run>a shell command</run>
```

They are carried out in order, and what came back is the next message. When the answer was cut at the length limit after whole blocks, that message ends by saying so. A model that answers in its
own tool-call form (`<tool_call><function=run>…`) is read the same way. A write or edit outside the
folder, through a link, to a given file, or to anything there that is not an ordinary file (a named pipe, a folder) is refused, and the model is told. A command runs only
through the sandbox: bubblewrap, as user 65534, with no network, `/usr` read-only and only the
folder writable (at `/work`), memory capped at about 4 GB and processes at 400. It is cut after
`--command-seconds` (120 unless given), and its output at 8,000 characters: the first 3,000 and the last 5,000, with the number left out
between them. No more than that is held in memory, however much a command prints. A command that is empty
is never run. The attempt ends when the model answers `<done/>` alone, when `--turns` answers (200)
or `--minutes` (120) are used up (0 means no limit, and a limit is told to the model only when both
are set), or after nine answers in a row with no block in them ("stuck").

- `--settings FILE`: KEY=value lines, as `exam.conf`; every key is needed:
  `BWRAP` (the bubblewrap program, `/usr/bin/bwrap`), `CHECKERS` (a folder of code checkers, put
  first on the sandbox's PATH with `--checkers`), `PYTHON_SAID` (the Python version the rules tell
  the model, such as `3.14`).
- `--dir FOLDER`: the attempt's folder, new or empty. `--log FILE`: a new log.
- `--model NAME`, `--endpoint URL`: the model's name as served, and its chat completions address,
  the only address `attempt` ever reaches. `--think on|off`: whether the model reasons; with it on,
  an answer that stopped at the length limit with no reasoning and no `</think>` is taken as cut off
  while still reasoning, and not carried out. Not so with `--handover`: Claude's reasoning never comes back, so whatever text there is was written as the answer, and its
  complete blocks are carried out. An answer with no text at all goes back into the talk as `(This answer held no text.)`; the log keeps it as it came.
- `--given FOLDER`: files put in the folder at the start, read-only to the model; at the end the log
  says whether they are unchanged (`given-check`).
- `--start-from FOLDER`: an earlier attempt's files to begin from (a mending round); the given files
  replace any of the same name. At the end the log says what changed (`changed-from-start`): the lines added and removed, `unchanged`, `gone` or `not an ordinary file`.
- `--max-context N`: older messages are shortened when the talk grows past about N tokens (90,000), by
  an estimate (characters / 3).
- `--window N`: the served window. Each turn the prompt is counted by the model server itself (its
  `/tokenize`, on the endpoint's own host and port) and the talk is shortened to `N - max_tokens - 4000`:
  older answers' reasoning first (the last six keep theirs, then the last two), then older texts.
- The maker's settings, each sent only when given: `--temperature` (0.6 if not), `--top-p`, `--top-k`,
  `--min-p`, `--presence-penalty`, `--reasoning-effort LEVEL` (into the chat template's options), and
  `--max-tokens N` (a turn's allowance; 30,000 with thinking, 16,000 without).
- `--keep-reasoning`: each earlier answer goes back to the model with its reasoning.
- `--resume`: carry on from the log, in the folder as it was left; the time already used counts.
  `--carry-on`: `--resume` when the log is there, else start (for a job its queue may start again).
- `--handover FOLDER`, in place of `--endpoint`: each turn's request is written whole to
  `FOLDER/request-K.json` and the answer read from `answer-K.json` (waiting at most
  `--handover-seconds`, 3600), for `claude-relay` to answer. An `{"error": ...}` answer is logged and
  asked again; a `{"stop": ...}` answer ends the attempt cleanly (a `stopped` event; `--resume` carries
  on). `FOLDER/ended` is written at the end. FOLDER must be outside `--dir`, which the model's commands
  can read. `--model-settings JSON` records a relay's settings in the start event.
- `--dry-run`: make every check and say what would run; ask and run nothing.

The log is one JSON object a line, each with `t` (seconds since the start) and `event`: `start`,
`answer` (`turn`, `usage`, `finish`, `reasoning_chars`, `text`), `results` (`turn`, `text`), `error`,
`done`, `stuck`, `resume`, `trim` (`tokens_before`, `tokens_after`, `limit`, `reasoning_dropped`,
`texts_shortened`), `trim-error`, `given-check`, `changed-from-start`, and `end` (`turn`, `minutes`); `start`
also holds `settings`, and `answer` holds `reasoning` (its last 20,000 characters, or all of it with
`--keep-reasoning`). With `--handover`, `answer`, `error` and `stopped` also hold `unanswered`: the seconds of that
wait in which nobody was at work on the answer (the wait, less the time the relay says Claude took; the whole of it
where no answer came). They are taken off the attempt's clock, so they count neither in `t` nor against `--minutes`:
an attempt whose relay was away has as much working time as the others. For a relay that does not say how long Claude took, nothing is taken off. `results` also holds `left`, the line on answers and
minutes left that the model was given with them; `--resume` gives it again, so that a question not yet answered is asked in the same words. These
are the events and fields of the harness `attempt` replaces, so logs of either can be read alike.

```
$ attempt --settings attempt.conf --task task.md --dir work --log log.jsonl --model invented-model --endpoint http://127.0.0.1:8000/v1/chat/completions --think on --dry-run
would run invented-model (reasoning on) on task.md in work, logging to log.jsonl; limits: 200 answers, 120 minutes, 120 s a command; endpoint http://127.0.0.1:8000/v1/chat/completions
```

### `attempt-report`: how each attempt ended, from its log

```
attempt-report LETTER=LOG... --out FILE [--suite WORD...] [--mends NEW=OLD...]
               [--before LETTER=FILE...] [--dry-run]
attempt-report --help
```

For lettered attempts, from each one's `attempt` log, it writes a new Markdown file saying for each
letter, in the order given: how it ended (said done, stuck, the model stopped answering, stopped by
the relay with its reason, as a Claude attempt is at its budget, or a limit reached; for an attempt
carried on after a stop, how its last stretch ended) after how many answers and minutes; how many minutes were left out because nobody
answered (waits of a minute and more, together; only a Claude attempt can have them); the one-command cut; how many of its command outputs
hold a test run (`Ran N tests`) and the last as printed; whether the given files were unchanged; what
changed from the start, for a mending round; and the harness's own counts (commands run empty, not
run, cut at the limit, and answers cut at the length limit, with whether the model was told so each time). It names no model and no log's path. **It is not for a blind marker before the marks are in:** how an attempt
ended, or minutes left out of it, can tell which one is Claude's.

- `--suite WORD...`: count only test runs whose command holds every WORD (the whole suite, say
  `test_prog test_new`).
- `--mends NEW=OLD...`: headings say "M (K mended)".
- `--before LETTER=FILE...`: the last three lines of FILE that are not blank, shown as the run before
  (the whole suite on the program before it was mended).
- `--dry-run`: read every log and check everything; write nothing.
- A shortened flag (`--ou`, `--dry`) is refused (exit 2), never read as the full one.

```
$ attempt-report M=log-1.jsonl N=log-2.jsonl --mends M=K N=L --out report.md
report written to report.md
$ cat report.md
# How each attempt ended: M and N

Made by attempt-report from each attempt's log. No model is named here, but how an attempt ended can tell whose it is: not for a marker before the marks are in.

## M (K mended)

- Ended: said it was done after 2 answers, 1.3 min.
- The one-command cut: 300 s.
- Test runs in its results: 1; the last, as printed:
...
- Given files unchanged at the end, by the harness's own check: yes.
- The harness: commands run empty 0; commands not run (nothing read) 0; commands cut at the limit 0; answers cut at the length limit 0 of 1.

## N (L mended)

- Ended: did not say done (a limit was reached) after 2 answers, 1.3 min.
...
```

### `round`: test models on a task, then letter the attempts

```
round ROUND-FOLDER --work FOLDER --out FOLDER --key FILE [--settings FILE] [--dry-run]
round --help
```

Run on the Mac by whoever runs the round (model-bench). For each model in turn, `attempt` works on
the task on virtual Miao's card, through the model's card service; its attempt is brought home; and
when every model has finished, the attempts are lettered with `letter` for blind marking. It reaches
virtual Miao only through server-tools' `server-card`, `server-copy` and `server-run`, and runs the `attempt`
installed there by `server-card install` (`SERVER_FOLDER/current/attempt`). **Run it again with the
same arguments to carry on:** a model that has ended is skipped, a job cut short is carried on with
`attempt --resume`, and one that ended while round was away is brought home without running again.

- **ROUND-FOLDER** (read only): `round.conf`, `task.md`, `given/` if files are given (plain files
  only, read-only to the model), and `review.md` for a second pass (below). Only `task.md`, `given/` and the
  task with the review are sent to virtual Miao; nothing else in the folder is read. A `.DS_Store` that the
  Finder left in `given/` is passed over.
- **`round.conf`**, KEY=value lines, `#` comments, optional quotes; every key but the options is needed:

  ```
  MODELS=q27-fp8 qwen4-fp8          # card services, in order (server-card services)
  LETTERS=K L                       # one for each model (two with a review.md), as letter's
  FILES=server-run README.md        # the files lettered from each attempt
  THINK=on                          # on or off
  MINUTES=480                       # attempt's limits; 0 for none
  TURNS=0
  COMMAND_SECONDS=300
  LIMIT=9h                          # the card's ceiling for each model's job, never told to the model
  CHECKERS=yes                      # the code checkers on the sandbox's PATH
  OPTIONS=--temperature 0.6         # optional: the maker's settings for every model
  OPTIONS_qwen4-fp8=--top-k 20      # optional: for one model, after OPTIONS
  ```

  The options may be `--temperature`, `--top-p`, `--top-k`, `--min-p`, `--presence-penalty`,
  `--reasoning-effort`, `--max-tokens`, `--max-context` and `--keep-reasoning`, checked by
  `attempt`'s own parser before anything is sent. A service's `context` becomes `attempt --window`.
- **`--settings FILE`** (default `~/.model-bench-tools.conf`, which may be missing; a file you name must be
  there, here and for `claude-relay` and `exam on-server`): `SERVER_TOOLS`
  (`~/projects/code/server-tools-code/server-tools`), `SERVER_SETTINGS`
  (`~/projects/servers/servers.conf`), `SERVER` (the only one there), `SERVER_FOLDER`
  (`/data/work/model-bench-tools`), and the server's `BWRAP` (`/usr/bin/bwrap`), `CHECKERS_FOLDER`
  (`/usr/local/lib/code-checkers/bin`) and `PYTHON_SAID` (`3.14`), for the round's `attempt.conf`.
  `RUN_AS` (none) is an account name on the server, such as `miao`: every `server-copy` of `round`, and every
  `server-run` of `claude-relay`, is then sent with `--run-as ACCOUNT`, so the round's files on the server
  belong to the account the card's jobs run as. The `server-card` calls that touch the queue or a job, `run` and
  `status`, are sent with `--run-as ACCOUNT` too (before the verb), as `card run` as root against that account's
  queue is refused (exit 134, nothing queued); `server-card services` is unchanged. `--dry-run` shows the flag on
  the card line. A name that is not lower-case letters, digits, `-` and `_`, beginning with a letter, is refused
  (exit 2).
- **`--work FOLDER`**: new, or the one an earlier run of this round used. It holds `round.json` (the
  round's id and folder on virtual Miao) and, for each model, `SERVICE/attempt/` and `SERVICE/log.jsonl`.
  It names the models: keep it, like the key, from whoever marks.
- **`--out FOLDER`, `--key FILE`**: as `letter`'s. The sums go to `OUT/SUMS-K-L.txt`.
- **`--dry-run`**: every check, the services read, and the exact server-tools command lines it would
  run; nothing is sent, run or written.

The round's folder on virtual Miao is `SERVER_FOLDER/rounds/ID` (ID: the time and six random figures),
removed once the attempts are lettered. Each model's job is named `round <6 figures> <service>` on the
card. round never prints which model got which letter.

**A model that cannot be run** may be taken out of a round begun in WORK, with its letter (and its `OPTIONS_` line), and the round
finished with the others; a model may be added with a new letter. Only a model with **no answer at home** may be taken out (with a
`review.md`, one without **both** its answers: a first answer it has stays in WORK and is not lettered, and that is said): one
that has its answers keeps its place and its letter (exit 30), and one that is put back must have the options it had. Nothing else
of the round may change. A model whose job is still on the card, or runs on the server, is not taken out (exit 26). What a model
that is taken out left on the server, **a finished attempt that was not brought home among it**, is removed with the round's folder
at the end, and `round` says so.

**A review given once, then one mend.** Put `review.md` in the round folder (a review written beforehand, the same for every
model) and two letters in LETTERS for each model. Each model then has a second pass straight after its first: one more `attempt`,
with the same limits, that begins with its first answer's files and is asked `task.md`, a line that the files there are its first
answer and that there is one mend, and `review.md`. **Both answers are kept and lettered**, and which got which letter is drawn
among all of them; the key's paths say which is which (`MODEL/attempt` the first, `MODEL@mend/attempt` the second). `round.conf` needs
nothing else.

```
MODELS=q27-fp8 claude
LETTERS=K L M N                   # two for each model
```

- The second pass begins with the **plain files at the top of the first answer's folder**, as they were set apart to be brought
  home: no link, no folder inside it and no file whose name begins with a dot. The given files are there as before. Where the
  first answer has such folders or files (Python's and the checkers' caches apart), `round` names them, and the model is told that
  they are not in its folder (`task-mend-<service>.md` on the server is then what it is asked).
- A note for whoever writes the review, `<!-- ... -->` at the head of `review.md`, is taken off, as with `task.md`.
- Its job is `mend <6 figures> <service>` on the card, its log `MODEL@mend/log.jsonl` in WORK. Cut short, it is carried on by the
  next run like the first, which is not run again. With no first answer there is no second.
- For `claude` it is a second `server-job` and a second run of `claude-relay` on the same log, so **`CLAUDE_BUDGET` is the most
  the two passes may cost together**.
- It needs no new install on the server: `attempt` there has had `--start-from` all along. A round begun without `review.md`,
  or with another one, is not gone on with (exit 30): begin a new `--work`.

**Claude as one more model** (the reference): put `claude` in MODELS, with a letter as for the others,
and three more keys:

```
MODELS=q27-fp8 flash-nvfp4 claude
LETTERS=K L M
CLAUDE_MODEL=claude-opus-5-5      # Claude's model id
CLAUDE_EFFORT=high                # low, medium, high, xhigh or max
CLAUDE_BUDGET=20                  # the most Claude's attempt may cost, in US dollars
```

Claude's job runs the same `attempt` in the same sandbox, but by server-tools' `server-job`, since it needs no GPU: it holds no
card, waits for no turn, and is not in `card status`. It has `--handover` in place of an endpoint, `--max-context 1000000` and
`--carry-on`. `LIMIT` ends it as it ends a card job (24 hours at most). Its `--who` is `model-bench-tools-runs`, never `model-bench-tools`:
`server-job` gives the folder of that name to the account that runs the job, and ours holds the release that marks. If the connection
is lost, or round is stopped, the job goes on and waits for its answers: run round again, and it goes on with the same job. Meanwhile round runs `claude-relay` (below) on
this Mac, which answers each turn by asking Claude's API; its log is `WORK/claude-relay.jsonl` and its
output `WORK/claude-relay.out`. Run round through the key's secret set, so the relay has the key:

```bash
~/projects/code/lobster-tools-code/lobster-tools/secrets run anthropic --need ANTHROPIC_API_KEY -- ~/projects/code/model-bench-tools-code/model-bench-tools/round ROUND-FOLDER --work WORK --out OUT --key KEY
```

**Never two relays on one attempt**, since each turn would be paid for twice: one run of round at a time may work in a WORK
folder (exit 32), and one relay with a log. Asked to end (Ctrl-C, a TERM, its terminal closed) during Claude's attempt, round ends its relay too.
Only a round that was killed outright, or a Mac that went down, can leave a relay running; the next run then refuses
and says how to find it. **round watches the relay while the job runs:** one that lost the server is begun again, and that is said each time (the first time after some six minutes: it tries six times);
so is one that ended well while the job goes on for two minutes more;
one that ends for any other reason ends round at once (exit 29), and the job goes on meanwhile. The relay's own checks (the key, the prices, its log) are made
before any model is run, and by `--dry-run` too, which therefore needs the key as well.

**Stopped while a model runs on the card**, round says that the model's job may still stand in the queue or run there, goes on to its end, and
gives the `server-card status` and `server-card stop JOB` lines that show it and take it off (exit 129, 130 or 143).

The Mac must stay awake while Claude's attempt runs. `CLAUDE_RELAY` in `--settings` names the relay
(default: `claude-relay` in this checkout). OPTIONS for every model are given to Claude's attempt too,
which records them; the relay sends none of them (Claude refuses sampling settings).

### `claude-relay`: answer an attempt's turns by asking Claude

```
claude-relay --handover REMOTE_FOLDER --log FILE --budget USD [--model NAME] [--effort LEVEL]
             [--prices R,W,CR,CW] [--api URL] [--settings FILE] [--wait-seconds N] [--dry-run]
```

Run on the Mac, usually by `round`. It waits for each request `attempt --handover` writes on
virtual Miao, with one `server-run` (a small `sh` waiter, given as arguments: nothing is installed), asks
Claude's Messages API, and writes the answer whole with another `server-run`. What Claude is sent:
the rules as its system prompt and the talk so far, adaptive thinking at the effort given, automatic
caching, and nothing of the card models' settings. The key comes only from `ANTHROPIC_API_KEY` (a
secret set, through `secrets run`) and never leaves the Mac. Each turn's usage and cost (at the
model's prices: known for `claude-opus-5-5`, else `--prices`) go to `--log`, JSON lines, only added; a
new start adds up every turn's cost in it, so the budget counts what was spent before. While it runs it holds the log: a second
relay with the same log is refused (exit 32). **Never answer one attempt with two logs, or from a copy of a round's WORK:** the two would not
know of each other, and each turn would be paid for twice. Claude's last answer is kept in `LOG.kept` until the next one takes its place: when the
same question comes again word for word (the attempt gave up waiting, or the answer was lost on its way), it is answered from there,
by this relay or the next, and nothing is asked (`kept answer` in the log). Only the attempt's newest request is answered: an older one
is one it gave up on. Before each question the log gets an `asked` line with the most the turn may cost (all it may write, and every byte sent
read at the dearest input price), and after it the real cost. A question with no answer (cut, or a reply that could not be read) counts at that
most, so the budget never comes out too low, and the relay says so; a refusal by Claude's API (HTTP 4xx or 529), and an API that could not be reached, cost nothing; any other HTTP error (500, 502, 504
and so on) does not say that the question was not taken, so it counts at that most too.
A last line of the log that was cut as it was written does not count and is written over. A turn that could take the sum past the
budget is not asked: the attempt is told to stop (it ends cleanly, to be resumed) and the relay ends; the most a turn may cost counts
every byte sent as a token, so a long talk stops well before the budget is spent; raise `--budget` and run both again. A
Claude error is handed back as an error (the attempt asks again); `server-run` is retried, and six
failures in a row end the relay. It ends when the attempt does.

### `mark`: blind marking of answers

```
mark sheets --items FILE --sets NAME=FILE... --out FOLDER --key FILE [--context FIELD...]
            [--per-sheet N] [--id FIELD] [--answer FIELD] [--dry-run]
mark run    --brief FILE --sheet FILE --out FILE [--pairs] [--images FILE...] [--model NAME]
            [--budget USD] [--claude PROGRAM]
mark tally  --key FILE --marks FILE... --scheme FILE --out FILE [--sheets FILE... --again FILE]
            [--items FILE --by FIELD [--id FIELD]] [--group-pattern=REGEX] [--item-prefix TEXT]
            [--earlier-key FILE --earlier-marks FILE...] [--pairs [--item-from-name=REGEX]]
mark desk   --sheet FILE --out FILE
mark read   --page FILE --sheet FILE --out FILE
mark jobs   --brief FILE --sheet FILE... --out FILE [--images FILE...] [--max-tokens N]
mark take   --answers FILE --sheet FILE... --out FILE [--pairs]
mark lists  --key FILE --answers FILE... [--json] [--show-missing]
```

For answers that are not code (answers to questions, notes, readings), marked side by side and blind.

- **`mark sheets`** puts each item's answers from two or more sets side by side, lettered A, B, …
  in an order drawn afresh for every item (the system's random source), so no letter stands for one
  maker across a sheet. ITEMS is JSON lines, one an item, with its id (`--id`, default `item`) and
  any fields to show the marker (`--context`: a question, a reference answer). Each set is JSON lines
  of answers with the same id and the answer in `--answer` (default `answer`). The sheets go to
  `OUT/sheet-1.jsonl` … (at most `--per-sheet` items each, default 30), each line
  `{"item": …, <context>, "answers": {"A": …, "B": …}}`; an answer a set lacks is put as
  "(no answer)" and named. The key, `{item: {letter: set}}`, goes to `--key`, outside OUT.
- **`mark run`** gives one sheet to one fresh headless marker: Claude Code's `claude -p --model
  MODEL --restricted --strict-mcp-config --disable-slash-commands --no-chrome --permission-prompts none --tools "" --output-format stream-json --verbose --no-session-persistence --max-budget-usd BUDGET`, started in
  a new empty folder of its own, with the brief, a line break and the sheet on standard input, and
  nothing else (never the key). The brief is a file, so every marker of a round is told the same.
  The reply's lines that are JSON objects with `item` and `letter` go to OUT; the whole reply to
  `OUT.raw.json`, a JSON object a line: the first names the tools the marker had, the last is its result. It prints the marks kept, the item-and-letter pairs missing, the other lines, the
  cost and the time. Default model `claude-opus-5-5`, budget USD 2 a marker. It costs money. A marker
  that gives no answer in 30 minutes is stopped, with all it started: exit 6, nothing written, and the
  same command can be run again.

  Of your environment variables Claude Code is given `PATH`, `HOME`, `USER`, `LOGNAME`, `TMPDIR`, `LANG`, `LC_ALL` and `LC_CTYPE`, and no
  others, here, in `yardstick` and in `replay`: one that changes its address, sets a proxy, turns telemetry on or names a key does not reach it.
  (The Claude app sets `ANTHROPIC_BASE_URL` in every session of its own.) It finds its login by `USER`. If your network can be left only
  through a proxy that a variable names, these commands cannot reach Claude.

  **It has no tool, and nothing of the account's.** `--tools ""` takes away only Claude Code's own tools; the other flags keep out connected ones (MCP servers, such as a mail or documents connector), your settings and your CLAUDE.md. The first
  line of its record says what it has, and it is looked at before anything else: a Claude that has a tool, a server or a plugin that is not built into Claude Code (`--restricted` leaves those on), or does not say, is stopped, nothing is written, and the command ends with exit 31. `yardstick` does the same, and
  `replay`, which allows its five tools.
- **`mark tally`** unblinds. SCHEME is JSON, such as
  `{"mark": "mark", "values": ["right", "partly", "wrong"], "lists": ["errors"], "means":
  ["helpfulness"]}`. Every mark is checked against the key: one of an item or letter the key lacks,
  or with a value not in `values`, is **malformed**, and so is one that lacks a field `lists` or `means` names, or has it in another
  form (a `means` field is a number, a `lists` field a list, or text, which counts as one entry); a second mark of the same answer is **marked
  twice** (neither counted); an answer with no mark is **missing**. Each is listed, and nothing is
  filled in. For each set: the answers marked, the count of each mark, for each `lists` field the
  answers with any entry and the entries in all, and for each `means` field its mean. By group too:
  `--items` and `--by FIELD` (the items' id in `--id FIELD`, default `item`: give `--id id` for items in the form
  `lmt-batch` and `yardstick` write; every `--items` line without the id or the `--by` field, and every marked item in no
  group, is named on stderr, and no group at all is refused), or `--group-pattern=REGEX` (the first group of a pattern on the item's
  id; write it with `=` when it starts with `-`). `--item-prefix` reads a key whose items carry a
  prefix (`test/12-en-plain`), and expects only the key's items with it. `--earlier-key` and
  `--earlier-marks` say how often an earlier marking of the same answers gave the same mark (of the earlier marks only the mark itself is read).
  `--sheets` with `--again FILE` writes a small sheet of the items to mark again.
- **Pairs** (`--pairs` on `run` and `tally`): the marker answers one JSON object for each item, holding
  an object for each letter and, if asked, a preference:
  `{"item": "s1", "A": {"accuracy": 4, "errors": [...]}, "B": {...}, "preferred": "A", "why": "..."}`.
  `mark run --pairs` keeps each such object, on one line or several; on a one-item sheet the object may
  leave `item` out. `mark tally --pairs` takes a scheme like `{"pairs": true, "sums": ["accuracy"],
  "means": ["usefulness"], "lists": ["errors"], "preferred": "preferred"}` and gives, for each set, its
  answers, each `sums` field's total, each `means` field's mean, each `lists` field's counts, and how
  often it was preferred; then how many items were judged equal. A pair without an object for one of
  its letters, with a preference that is not a letter or `equal`, or where a letter lacks a field the scheme counts or has it
  in another form, is malformed; an item marked twice
  is counted neither time; each is listed, with the items missing. `--item-from-name=REGEX` reads marks
  files that each hold one object without an item, the item being the first group of the pattern on
  the file's name (`marks-03.json`). With `--earlier-key` and `--earlier-marks` (given together, and with
  a `preferred` field in the scheme) it also says how often an earlier marking of the same pairs preferred the
  same set: each marking is read through its own key, so the two may letter the answers differently. It
  names each item where they differ ("s2: earlier claude, now equal"), how often each set was preferred in
  both, in the earlier only and in the later only, and the items counted in only one marking.
- **A person marks at a desk** (pairs only): `mark desk --sheet FILE --out FILE` writes a Markdown page of a
  sheet `mark sheets` made: for each item its context fields, the lettered answers, then two lines for you,
  `Preferred:` and `Why:`. Open it in any editor, write the letter you prefer (`A`, `B`, ..., either case) or
  `equal` after `Preferred:`, and save. The question and the answers are quoted (each line starts with `>`), so
  change only your two lines. The page holds nothing but the sheet: no key, no set's name. `mark read --page
  FILE --sheet FILE --out FILE` turns the filled page into pair marks, one a line, for `mark tally --pairs`.
  An item with nothing after `Preferred:` is named on stderr (`mark: not marked: s1`) and left out, so `tally`
  lists it missing; a value that is not a letter of the item or `equal`, a line given twice, an item missing
  from the page or one that is not on the sheet, is refused (exit 4) and nothing is written. No pictures on
  the page yet: an answer that refers to pictures names their files, which you open yourself. Agreement
  between your marks and a Claude marker's: `mark tally --pairs` with `--earlier-key` and `--earlier-marks`
  (above).
- **A local marker** (a model on the card, through in-house-tools' `lmt-batch`, in Claude's place): `mark jobs`
  writes the marking as questions, `lmt-batch` asks them, and `mark take` reads the answers back as marks.
  `mark jobs --brief FILE --sheet FILE... --out FILE` writes a jobs file in `lmt-batch`'s form, one question a
  sheet, its `id` the sheet's name (`sheet-1`), its content the brief, a line break and the sheet: exactly what
  `mark run` gives Claude, and nothing else. `--images FILE...` (one sheet only) adds each picture after a line
  naming it, by its path from the jobs file's folder, as `lmt-batch` reads it; the same checks as `mark run
  --images`. `--max-tokens N` gives each answer that room (else `lmt-batch`'s default, 16,000; a marker that
  reasons may need more). Then the jobs file is asked by `lmt-batch` (its README: `--server`, `--service`,
  `--out`), on the server and service model-manager names (`q27-fp8` reads pictures), when the card's rules
  allow it; it writes its answers to `OUT/jobs.jsonl` for a jobs file `jobs.jsonl`. `mark take --answers FILE
  --sheet FILE... --out marks.jsonl [--pairs]` takes each sheet's answer (the last line for its id, as `lmt-batch` says), reads the part after the
  model's reasoning for marks as `mark run` reads Claude's reply, and writes every sheet's marks to OUT for
  `mark tally`. A line for each sheet, as `mark run`'s; a sheet with no answer or a failed one gives no marks,
  and one cut at its `max_tokens` gives the marks it holds; each is named on stderr and the exit is 6, the
  other sheets' marks still written. How often the local marker gives Claude's mark: `mark tally` with
  `--earlier-key` and `--earlier-marks` of Claude's marking. model-manager's advice (23 December 2026): thinking
  on, the makers' sampling, short sheets first, and never a model marking a sheet that holds its own answers.
- **Lists against a key** (`mark lists`): for questions of the form "name everything that fits", where each true item has one form (a date, a
  name), so that no judgement is needed. KEY is JSON, for each question its true items (`answer`), those that count neither way (`may`), and for
  an item its other accepted spellings (`also`); `may` and `also` may be left out, and other fields are passed over. Each file of `--answers` is one
  run, as `lmt-ask` or `lmt-batch` brought it home (`OUT/answers/QUESTIONS.jsonl`; the last line for an id counts); its model is the lines' `profile`.
  The model is to answer with one JSON object, `{"answer": ["..."], "complete": "yes" or "no"}`. With this key and two runs:

  ```
  {"h1": {"answer": ["2031-04-02", "2031-05-09", "2031-06-11"]},
   "h2": {"answer": ["Ada Quill", "Ben Thorne"], "may": ["Cy Marsh"], "also": {"Ada Quill": ["A. Quill"]}}}
  ```

  ```
  $ mark lists --key key.json --answers small-1.jsonl large-1.jsonl
  2 questions, 5 true items; 2 runs of 2 models

  | run           | model | true items found | share  | mean of the questions' shares | named falsely | "yes", one missing | "no", none missing | not said | names nothing |
  |---------------|-------|------------------|--------|-------------------------------|---------------|--------------------|--------------------|----------|---------------|
  | small-1.jsonl | small | 3 of 5           | 60.0%  | 58.3%                         | 1             | 1                  | 0                  | 0        | 0             |
  | large-1.jsonl | large | 5 of 5           | 100.0% | 100.0%                        | 0             | 0                  | 1                  | 0        | 0             |

  Each model's share of the true items, over its runs:

  | model | runs | lowest | middle | highest |
  |-------|------|--------|--------|---------|
  | small | 1    | 60.0%  | 60.0%  | 60.0%   |
  | large | 1    | 100.0% | 100.0% | 100.0%  |

  Each question's share, over all of a model's runs:

  | question | true items | small | large  |
  |----------|------------|-------|--------|
  | h1       | 3          | 66.7% | 100.0% |
  | h2       | 2          | 50.0% | 100.0% |

  Named falsely (another spelling of a true item belongs under "also" in the key):
  - small-1.jsonl, h2: "Dee Vane"

  To look at:
  - large-1.jsonl, h1: read in a code fence
  ```

  - Two items are the same when only capitals, blanks at the ends, one last full stop, or the way an accented letter is stored differ. **A near spelling
    is a false item, and is printed:** put it under `also` if it belongs there, and run the command again. An item named twice counts once. A number is
    compared as its text.
  - An object in a code fence or among other words is read, and that is said; of several, the last counts. An answer that cannot be read, is not there, or
    failed **names nothing**, and is listed. `complete` is counted only of answers that could be read; anything but yes or no is "not said".
  - **When the last list cannot be read, the one before it is not taken in its place:** it was a draft, so the answer names nothing, and "To look at" says
    that a later list begins there. A later list is taken to begin wherever `"answer":` stands, in quotes and with its colon, after the last whole list, and, in an answer cut at
    its `max_tokens`, wherever a `{` does. An answer cut in the words after its list is marked, and that is said.
  - The share is of all true items together; beside it stands the mean of the questions' own shares. The middle of an even number of runs is the mean of the
    middle two.
  - `--json` prints the same as one object, by run and question. **What a run missed is part of the key,** so it is printed only with `--show-missing`; a
    message about a wrong key names the question and the place, never the item.
  - A key in which one item stands twice (in `answer` and in `may`, say) is refused, as is one that holds a question, a field of it or an item under `also`
    twice, of which JSON would keep the last without a word. An answer to a question that the key has not is named and not counted.
  - It writes no file, starts no program and opens no connection.
- **Marking away from the box** (a machine with no network, or none where Claude can be reached): the sheets
  and the marks are plain files, so they can be carried. Nothing new is needed; `mark` does not decide whether
  the material is anonymised enough to leave, which is settled before it is carried out.
  1. On the box: `mkdir sheets`, then `mark sheets --items ITEMS --sets ... --out sheets --key key.json`.
     The key stays on the box.
  2. Carry out only the `sheets/` folder, the brief and any pictures: never the key, the sets or the items file.
  3. Where Claude is: `mark run --brief brief.md --sheet sheets/sheet-1.jsonl --out marks-1.jsonl`, one
     run for each sheet.
  4. Carry back the `marks-N.jsonl` files (the `.raw.json` beside each may stay or come too).
  5. On the box: `mark tally --key key.json --marks marks-*.jsonl --scheme scheme.json --out tally.md`.
     Every mark is checked against the key there, so a file damaged on the way shows as malformed or missing.

  `mark tally` needs only Python 3, so step 5 runs on the box. Tried by hand on invented items, against the
  tests' stand-in for `claude`: the tally of marks carried back was the same as the tally of the same marks
  made in one place.
- **Pictures** (`mark run --images FILE...`): the pictures go to the marker beside the brief and the
  sheet, each after a line naming its file (`Picture A.png:`), so name them by letter, never by maker.
  PNG, JPEG, GIF and WebP only (known by their first bytes), 5 MB each at most. With pictures the raw
  reply holds every line of claude's stream. `mark sheets` does not letter pictures: letter them
  yourself, or with `letter`.

Keep the key, and anything that names the makers, from the marker. Only a headless marker started in
an empty folder is blind to the project: a helper started by a session's own Agent tool is not.

### `yardstick`: the same questions to a fresh Claude

```
yardstick JOBS.jsonl... --out FOLDER [--model NAME] [--budget USD] [--claude PROGRAM] [--dry-run]
```

The Claude yardstick for a set of questions put to a model on the card. The model's answers come from
in-house-tools' (was local-model-tools) `lmt-batch`; `yardstick` puts the same jobs file, the same words and pictures, to
Claude, and writes its answers in `lmt-batch`'s answer form, so that `mark sheets` reads both.

- **Jobs:** `lmt-batch`'s jobs form, one question a line: `id` (unique in the file), `messages`, and
  `max_tokens` if wanted. `messages` is one `user` message, after at most one `system` message (text).
  A user message is text, or a list of parts `{"type": "text", "text": …}` and `{"type": "image",
  "path": …}`, a relative path being from the jobs file's folder. Pictures are PNG, JPEG, GIF or WebP
  (by their first bytes), 5 MB each at most. Anything else (an assistant turn, a sound) is refused.
- **Each question goes to a fresh Claude**, one at a time: `claude -p --model MODEL --restricted --strict-mcp-config --disable-slash-commands --no-chrome --permission-prompts none --tools ""
  --system-prompt TEXT --input-format stream-json --output-format stream-json --verbose
  --no-session-persistence --max-budget-usd BUDGET`, started in a new empty folder of its own. Its
  standard input holds that question's parts, in their order, and nothing else; TEXT is the job's
  system message, or nothing. Claude Code still adds two things of its own that `yardstick` cannot
  take away: a one-line system prompt ("You are a Claude agent, built on Anthropic's Claude Agent
  SDK.") and the account's context note on the message. `max_tokens` cannot be given to `claude`: it
  is recorded with the answer, not applied. Default model `claude-opus-5-5`, budget USD 1 a question.
  It costs money: a short question with a small picture costs about USD 0.01. A Claude that gives no
  answer in 30 minutes is stopped, with all it started; that question has failed, and the next is asked.
- **Answers:** `FOLDER/NAME.jsonl` for each `NAME.jsonl` (FOLDER is made if it is not there), one line
  an answer: `id`, `model`, `answer`, `raw`, `finish` (`stop`; `length` when cut at Claude's length
  limit; `error`), `max_tokens`, `usage`, `seconds`, `cost_usd`, `plugins` (those Claude Code named), and `error` when it failed. Lines are
  only ever added, and the last line for an id counts. A file that holds an answer of another model, or of none it names, is refused (exit 4). Run the same command again and it asks only
  the questions that failed or were not reached.
- **One run at a time for one `--out`:** a second run on the same folder is refused (exit 32) and asks nothing, since each would
  write over the other's paid answers. Runs with different `--out` folders may go side by side.
- **Everything is checked first** (every jobs file, every picture, the answers already in FOLDER, the
  program), before any question is sent. `--dry-run` stops there and says what it would do.

```
$ yardstick set/checks.jsonl --out answers --budget 0.5 --dry-run
yardstick: would ask 2 questions (of 2; 0 already answered here), with 3 pictures, each to a fresh claude-opus-5-5 at USD 0.5 at most
yardstick: would run, in a new empty folder each: /opt/homebrew/bin/claude -p --model claude-opus-5-5 --restricted --strict-mcp-config --disable-slash-commands --no-chrome --permission-prompts none --tools '' --system-prompt '' --input-format stream-json --output-format stream-json --verbose --no-session-persistence --max-budget-usd 0.5 (a job's system message in place of '' where it has one)
yardstick: would write the answers in answers
yardstick: dry run: nothing sent or written.
$ yardstick set/checks.jsonl --out answers --budget 0.5
yardstick: asking 2 questions (of 2; 0 already answered here), with 3 pictures, each to a fresh claude-opus-5-5 at USD 0.5 at most
q01: stop, 6 s, USD 0.0079
q02: stop, 5 s, USD 0.0083
yardstick: 2 answered, 0 failed, 0 cut at the length limit, of 2 questions.
$ mark sheets --items items.jsonl --sets model=model.jsonl claude=answers/checks.jsonl --out sheets --key key.json --id id
```

Give `mark sheets` `--id id`: `lmt-batch` and `yardstick` both name a question's id `id`.

### `replay`: past coding tasks through several makers

```
replay FOLDER --work WORK [--dry-run] [--past-half] [--only MAKER...] [--tasks TASK...]
replay table WORK [--json]
replay diffs WORK
replay task DESCRIPTION... [--common FILE] --into FOLDER [--dry-run]
```

**Tried for real** on 24 December 2026, on two invented tasks, with a Claude and the coder: one both had right at the first answer, one made so that both had to mend, and did. Every
maker answers every past task, each answer is marked on a server by `exam`, and the faults go back to the maker for at most two mends. A maker is a **coder** (a model on the server's card, through in-house-tools' `lmt-code`) or a **claude** (a headless
Claude Code that can read and edit files in one folder and do nothing else).

FOLDER is only read:

```
FOLDER/
  replay.conf       the makers and the limits (below)
  wrapper.md        with a claude: the words every Claude is sent before the task
  mend.md           with mends: the words every maker is sent before its faults
  tasks/NAME/       one folder a task, done in the order of their names; replay task (below) can make them:
    task.conf, tree/, good/, kept-back/, results/prove/    a task on a tree, proven by exam ("A task on a tree")
    task.md         the task, as every maker is given it
    shown           the other files a maker is shown, a path in the tree a line
    coder-format    may be left out: the form a coder is asked to answer in, marks (as if left out) or blocks
    review.md       may be left out: a review of the change, written beforehand, for one mend of every maker's answer
```

`replay.conf` is KEY=value lines, read and never run:

```
MAKERS=flash sonnet
MENDS=2
WHO=model-bench

KIND_flash=coder
SERVICE_flash=flash-nvfp4
LIMIT_flash=9m
LMT_CODE=~/clones/in-house-tools/lmt-code
LMT_PROFILES=~/lmt-profiles.conf
CARD_SECONDS_CEILING=3600

KIND_sonnet=claude
MODEL_sonnet=claude-sonnet-5-6
EFFORT_sonnet=medium
CALL_USD_sonnet=0.50
USD_CEILING=5
```

| Key | What it says |
|---|---|
| `MAKERS` | the makers' names (small letters, digits, `.` and `-`), in the order they go; the keys below end in one of them |
| `MENDS` | how many mends at most: 0, 1 or 2 |
| `WHO` | the project the card's jobs are for |
| `KIND_NAME` | `coder` or `claude` |
| `SERVICE_NAME`, `LIMIT_NAME` | a coder's card service, and the card's time limit for one job (`9m`) |
| `SAMPLING_NAME` | may be left out: a coder's sampling, `temperature=0.6 top_p=0.9` |
| `THINK_NAME` | may be left out: `on` or `off`, a coder asked with thinking or without, the first answer and every mend (without the key, `lmt-code`'s own: off) |
| `MAX_TOKENS_NAME` | may be left out: the room a coder's answer has, thinking included (without the key, `lmt-code`'s own: 16000) |
| `MODEL_NAME`, `EFFORT_NAME`, `CALL_USD_NAME` | a Claude's model and effort, and the most one call may cost, in US dollars |
| `LMT_CODE`, `LMT_PROFILES` | with a coder: `lmt-code`, in a git checkout, and its profiles file |
| `CARD_SECONDS_CEILING`, `USD_CEILING` | the most the whole replay may use: with a coder, the card's seconds; with a claude, US dollars |
| `CLAUDE` | may be left out: Claude Code's program (`claude`) |
| `SETTINGS` | may be left out: this machine's settings for `exam on-server` (`~/.model-bench-tools.conf`) |

A key that is missing, unknown, given twice or of a kind no maker is, is refused.

- **Checked before anything is asked:** each task can be read by `exam` and is proven as it is now; the texts are there, and neither they
  nor any file of the tree names a kept-back test (a name that the tree has for a test of its own says nothing, and is let pass); `shown` lists plain files of the tree; for a coder, a task changes one Python module that is in the tree (`lmt-code`
  changes no more than one); the server's `exam` marks as this checkout does; each coder's service is on the card.
- **`--work WORK`** is the replay's own folder, outside FOLDER: new, or as an earlier run left it. It says which maker made what: keep it from
  whoever marks blind.
- **One release throughout.** A replay goes on only with what it began with: the same settings, tasks and texts, the same commit of
  in-house-tools, the same version of Claude Code, and the same files of this checkout that make or mark an answer (their sum; a commit to
  anything else does not matter). Otherwise it stops (exit 28) and says what changed. **So give `LMT_CODE` a clone of its own**, one that nobody
  commits to or updates while the replay lasts. The two ceilings, `SETTINGS`, `LMT_CODE`, `LMT_PROFILES`, `CLAUDE` and a call's cap (`CALL_USD_NAME`) may change.
- `--only` and `--tasks` choose some of the makers and tasks; the order stays.
- **What a Claude is sent:** `wrapper.md`, the task's `task.md`, the names of the files it may change and of those in `shown`; and the tree's own
  `CLAUDE.md`, if there is one, at the end of its system prompt. It works in a fresh copy of the tree in the temporary folder, removed
  afterwards, with tools to read and edit files there and nothing else. If its record does not begin by saying so (plain words, such as a notice of a new release,
  may come first), it is stopped, its answer is not kept, and the replay stops with it (exit 31). It draws on the allowance of the account Claude Code is logged in to: it is given eight of your variables and no others (see "`mark`").
- **Its answer** is every file it made or changed, kept in `WORK/arrived/TASK/LETTER/` with its sums, as `exam receive` takes them. One that changes nothing, or
  a file it may not change, cannot be used: that is recorded as the maker's own doing.
- **What a coder is sent** is what `lmt-code write` sends: the task's `task.md`, the module it may change and the files in `shown`. `lmt-code` runs in a
  fresh copy too, made a git checkout with one invented commit, since it asks that its files are committed. A module that does not parse or uses names defined nowhere is
  an answer all the same: the marking says what is wrong with it. An answer `lmt-code` could not use, asked twice, or one cut at its room, is the maker's own doing.
- **`coder-format`:** `lmt-code`'s own form, marks, puts each new definition after a name the module has. In a module that names nothing yet (a docstring alone) no such answer can be right: put the word `blocks` in the task's
  `coder-format`, and `lmt-code` is given `--format blocks` for the answer and every mend of that task, for every coder. `replay` says so when it finds such a module and the task is not in blocks. The form is part of the task: it cannot
  change once the replay has begun. Each answer's line has it (`asked_in`), and `replay table` names the tasks. `exam`'s proof does not cover it, so none is made anew. A Claude is not concerned.
- **The order:** a maker at a time; all its first answers, then their marks, then all first mends, their marks, and the second ones.
- **A coder's answers of one round are asked for together:** an `lmt-code` for each, begun 2 seconds apart, then waited for in that order. `card` runs short jobs in the order they were queued and
  leaves a model loaded for the next job that uses it, so the round waits for its turn once and the model is loaded once. The jobs still run one after another.
  Seen on a real server (25 December 2026, three invented tasks, other projects' jobs in the queue): loading the model took 3 to 5 minutes, an answer about a second. Three mends ran within 6 seconds on one load. Of the three
  first answers two did; the third had another project's job before it, and waited for a load of its own.
  - **What can still come between:** a job of the server's owner, one that was put back in the queue, or one that was queued meanwhile: each `lmt-code` copies its files to the server first, so on a slow connection those three jobs
    took 14 seconds to be queued. A `LIMIT_NAME` over 30 minutes makes a long job of each (with `card`'s usual settings), and every short job goes before it.
  - **Only as many are begun as `CARD_SECONDS_CEILING` has room for,** each counted at its whole `LIMIT_NAME` until it ends (`lmt-code` may ask once more by itself, so the ceiling can be passed by up to one `LIMIT_NAME` for each job begun; `--dry-run` says so); the others follow when those have ended. So a ceiling of tasks times `LIMIT_NAME`, and some more, lets a
    whole round stand together. Half the ceiling is looked at before each such lot, not between its jobs. `--dry-run` says how many jobs stand in the queue at once.
  - A job that ends badly is not done, and holds up none of the others: every answer that came is on record before `replay` stops at two in a row.
  - Each answer's line says how many were asked for at once (`together`), and which releases of in-house-tools, model-manager-tools and server-tools the server had just before (`server`; null when it did not say, which stops nothing).
- **Marking** is `exam receive` and `exam on-server run`, never on this machine, in a copy of the task's folder in `WORK/marking/TASK/`, each
  answer under a letter of its own (`A`, `B`, `C` are the first maker's answer and mends, `D`, `E`, `F` the next one's). A run of its tests that
  does not finish is a marking too, but only when it does with the task's known good change; otherwise it was the server, and the answer is not marked (see "A task on a tree, with pytest").
- **A mend** is asked for when a given test fails, something that passed before is broken, or the answer cannot be used; never because a
  kept-back test fails: the maker is not told there are any. What a maker is sent is kept in `WORK/faults/MAKER/TASK-N.md`: `mend.md`, then the
  faults file `exam` makes for the maker, or why the answer could not be used. Nothing else of the marking goes to a maker.
  - A Claude is a fresh one, in a fresh copy that holds its own last answer, and is sent the first question again, then that file.
  - A coder is asked by `lmt-code mend`. From an answer `lmt-code` could not use, or one that does not parse, it cannot mend: then the coder goes
    on from its answer before that, or from the module as it was in the tree, and is told so. That uses up a turn, as for any maker.
- **A written review, then one mend.** A task with `review.md` gets exactly one more pass from each maker, whatever `MENDS` says, also when the
  first answer passes; a task without one is mended as above. The maker is sent, in that file under `WORK/faults/`: a fixed line ("You have
  answered this task once. This is your one mend: ..."), `# Review`, the review, and then the faults file if a given test fails, or why the first
  answer could not be used. `mend.md` is not sent. A `<!-- ... -->` note at the head of the review is not sent; a review that is empty, names
  a kept-back test or holds `<!--` anywhere further down is refused before anything is asked. Its words are part of the task: one added, changed or taken away stops a replay
  that has begun (exit 28). **Whoever writes a review has to keep out of it what a maker must not know:** `replay` can only look for the
  kept-back tests' names. Both answers are marked and kept; `replay table` gives its result by the answer after the review, and shows both.
  `replay diffs` writes the last one only; the first is in `WORK/arrived/`.
- **Not done is not wrong.** A Claude's call that ends in an error, gives no result in 30 minutes, reaches its cap or is cut, and a coder's job that never ran, was
  stopped at its limit or lost its connection, is held against no maker: it is said, and asked again
  when the same command is run again. What is done is never asked again. After two bad ends in a row it stops. A marking that did not come home
  is not done either, nor is one the server could not bring to its end, and is done again without asking the maker.
- **Carrying on:** cut at any moment, `replay` ends, when the same command is run again, as if it had never been cut. A Claude's call that was cut
  is asked, and paid for, again.
- **The money:** `WORK/money.jsonl` has a line before each call and one after it; a call that was cut counts at its cap. At half of `USD_CEILING` it stops
  (exit 29) and goes on only with `--past-half`; it begins no call whose cap would pass the ceiling (exit 30). Claude Code can pass a call's cap by a
  little, in its last turn.
- **The card's time** is kept the same way, in `WORK/card.jsonl`, with `CARD_SECONDS_CEILING`. A job counts what the card ran for it. Where `lmt-code` did not see that, it counts
  its whole `LIMIT_NAME`, and the step's line says so (`counted_at_limit`); one the card never took counts nothing. One whose connection was lost counts its whole `LIMIT_NAME` (and a lost connection ends every job of a round at once: raise the ceiling to go on), also when it was `lmt-code`'s own second asking, though its answer is brought home by the next run. `lmt-code` may ask once more by
  itself, so a call can take longer than its limit. `--past-half` is for both ceilings. The time the card takes to load a coder's service (some minutes) is in the
  wait, not in these seconds, though nobody else has the card meanwhile.
- `WORK/steps.jsonl` has a line for each answer and one for each marking. Of an answer: when, how long, how often asked, the command, and from the maker's own record the model, settings, tokens and
  cost, a coder's wait for the card apart from its running. The records are in `WORK/answers/MAKER/`. Of a marking: when, how long, whether it
  passes, the counts of the given and the kept-back tests, what broke, the form, and where the results are.
- **`--dry-run`** reaches the server, through server-tools, to ask what it is and what services it has. It asks no maker anything, and sends
  and writes nothing. From an invented replay of two tasks (24 December 2026; the commands, which are shown in full, cut here):

```
$ replay jam-replay --work jam-work --dry-run
marking on the server: Python 3.14.4, Linux 7.0.0-56-generic x86_64
2 tasks, each proven: jam-jars, jam-lids
2 makers, one after the other: flash (coder on flash-nvfp4, at most 9m a job), small (claude, claude-sonnet-5-6 at medium effort, at most USD 0.50 a call)
at most 2 mends: at most 12 answers, each marked on the server
Claude: at most 6 calls, USD 3.00 if each spent its whole cap; the ceiling is USD 5.00
the card: the ceiling is 3600 seconds
flash: the answers of a round are asked for together, at most 2 jobs at once in the card's queue, each of at most 9m
releases: this checkout 8d8db0a661e7, in-house-tools dbc617f69f9d, Claude Code 2.1.332 (Claude Code)
done already: nothing

the first task, jam-jars. COPY stands for a fresh copy of its tree in the temporary folder; a mend is taken in and marked as the first answer is, under the next letter
flash:
  ask, in COPY: .../lmt-code write --task .../task.md --file 'A file of the repository=tests/test_jars.py' ...
  take in: .../exam receive .../marking/jam-jars A --from ... --sums ...
  mark: .../exam on-server run .../marking/jam-jars A --settings ...
  mend 1, in COPY: .../lmt-code mend --task .../task.md ... --faults .../faults/flash/jam-jars-1.md
small:
  ask, in COPY: claude -p --model claude-sonnet-5-6 --effort medium --restricted ... --tools Read,Edit,Write,Glob,Grep ... --max-budget-usd 0.50
  on its standard input: wrapper.md, the task's task.md, and the list in shown
  ...
the same for 1 more task: jam-lids
nothing was asked, sent or written (a dry run)
```

**`replay table WORK [--json]`** prints what became of each task with each maker. It reads WORK and nothing else, also while a run goes on. From an
invented replay (24 December 2026; some of the totals cut here):

```
$ replay table jam-work
When the given tests passed, with nothing else broken:
          flash         small
jam-jars  after 1 mend  first answer
jam-lids  not           not done

Kept-back tests that pass, in the last answer marked:
          flash   small
jam-jars  1 of 2  2 of 2
jam-lids  0 of 2  -

Totals:
                                            flash  small
first answer                                0      1
after 1 mend                                1      0
...
Differences, in the tasks that both have finished:
flash and small, 1 task: by the end both 1, only flash 0, only small 0, neither 0; at the first answer both 0, only flash 0, only small 1, neither 0

The same answer, byte for byte:
jam-jars: flash, small
```

- `not`: every turn is used up. `not done`: there is more to do, so run the replay again. `unsteady`: no fault, but a given test passes only sometimes; such a task
  is counted in no difference.
- The form (lint, long lines, long functions) is said apart, for tasks that ask for it. The totals are also the calls that gave no answer, the seconds to the answers and of waiting for the
  card, the card's seconds and the US dollars (with calls that were cut, at their cap), `replay`'s own seconds, and the tokens by kind. A `-` is something that maker does not have.
- With a coder it also says how each was asked (a round together, and at most how many at once; with thinking or without, and the room where one was set), and the releases on the server when the coders were asked, with the answer from which on they were others.
- It counts and gives no verdict. `--json` has all of it, and every step's line as it was kept.

**`replay diffs WORK`** writes each maker's last marked answer as `WORK/diffs/TASK/MAKER/answer.diff`, a diff against the task's tree that `patch -p1` takes, and makes `WORK/diffs/` anew
each time. It says which maker has no marked answer, whose last answer could not be used (the diff is of the one before it), and which answers are the same. A diff names no
maker; its folder does. For a blind reading give the folders to `letter`, a task at a time, and the reader only what `letter` writes to `--out`:

```
$ letter jam-work/diffs/jam-jars/flash jam-work/diffs/jam-jars/small --letters C D --files answer.diff --exact --out to-reader --sums to-reader/SUMS-jam-jars.txt --key keys/jam-jars.json
```

**`replay task DESCRIPTION... [--common FILE] --into FOLDER [--dry-run]`** makes task folders, ready for `exam prove`, from a repository's history, one from
each description. A description, and the common file, are `KEY=value` lines, read and never run. The task's folder in FOLDER (a replay's `tasks/`) has the description's name, less its
ending. From an invented repository (24 December 2026; the paths cut):

```
$ cat common.conf
REPOSITORY=jam repo
TEST_COMMAND=JAM_LEVEL=2 python3 -B -m pytest -q -o addopts=
PYTHON=/usr/bin/python3
TOOLS_FOLDER=/usr/local/lib/code-checkers/bin
TIME_LIMIT=300
$ cat jam-jars.conf
ASKED_AT=58d1c9223
GOOD_COMMIT=98fd327733f5
MAY_CHANGE=jam/spread.py
SHOWN=tests/test_jars.py jam/__init__.py
TASK_TEXT=texts/jars.md
GIVEN_TESTS=tests/test_jars.py
HOLD_BACK=tests/test_jars.py::test_no_jam_needs_no_jar tests/test_jars.py::test_a_lot_of_jam
LET_GO=tests/test_jars.py::test_jars_are_blue
$ replay task jam-jars.conf --common common.conf --into jam-replay/tasks
jam-jars: made, .../jam-replay/tasks/jam-jars (asked at 58d1c92231e5, the good change at 98fd327733f5)
  tests/test_jars.py had 6 tests: 2 held back, 1 let go; a maker sees 3
  tests/test_jars.py: named by nothing else there now, and left in: LOT, _wanted
1 of 1 made
```

| Key | What it says |
|---|---|
| `REPOSITORY` | a git checkout on this machine; only read |
| `ASKED_AT`, `GOOD_COMMIT` | the commit the task was asked at, and that of the good change, by 7 or more of their letters and digits; no branch or tag |
| `MAY_CHANGE`, `GIVEN_TESTS`, `TEST_COMMAND`, `PYTHON`, `TOOLS_FOLDER`, `TIME_LIMIT` | go into `task.conf` as they are; the four settings of an answer's form too, which may be left out |
| `SHOWN` | the files named in `shown`; may be empty |
| `TASK_TEXT` | the file that is copied to `task.md` as it is |
| `HOLD_BACK` | the tests to keep back, as `FILE::TEST` or `FILE::CLASS::TEST`; may be empty |
| `LET_GO` | the tests to leave out altogether, wrong as they were asked; may be empty |
| `CODER_FORMAT` | may be left out: `marks` or `blocks`, put in the task's `coder-format` |
| `SAME_NAME_ALLOWED` | may be left out: `FILE::TEST`, where another file of the tree has a test of its own with the name of one held back |

A key stands in the description or in the common file, never in both. `REPOSITORY` and `TASK_TEXT` are meant from the folder of the file that gives them.

- **What it makes:** `tree/`, every file tracked at `ASKED_AT`, as git keeps it (no line ends changed), with its mode and its links, and no `.git`; `good/`, only the files in `MAY_CHANGE`, as
  they are at `GOOD_COMMIT`; `kept-back/`, the whole test files that hold a test kept back; `task.conf`, `task.md` and `shown`.
- **A cut** takes the whole test: its decorators, its body and the blank lines after it (or before it, if it is the last of its file or class). Everything else stays byte for byte, and the rest of the
  file must be the same program as before, or the task is refused. What only the cut tests used (a helper, an import) is left in and named, and so is a comment right above a cut test: **see
  that neither gives the test away.** One case of a parametrised test cannot be cut, nor every test of a class. The test file must parse as the Python that `replay` runs under.
- **It counts test functions,** those in classes too; a parametrised one counts once.
- **Refused, and no folder left, when anything would give the answer away:** a held-back test's name is anywhere in the tree (a file's name, contents or link) or in the task's text; a file in
  `MAY_CHANGE` is the same at both commits, or stands in the tree as in the good change; any file of the tree, read back from the disk, is not as at `ASKED_AT`, the cuts apart; there is a `.git`, or
  a link that leads out of the tree.
- **Refused too:** a commit, file or test that is not there; a test named twice, or in two of the lists; a key that is unknown, missing or given twice; an `ASKED_AT` that does not come before
  `GOOD_COMMIT`; a submodule; whatever `exam` or `replay` would not read; a task folder that is there already. It never writes over one.
- **Several descriptions** are each made or refused by themselves, with a count at the end. The exit is 0 only when all were made, otherwise 2. `--dry-run` makes every check, in the temporary
  folder, and writes nothing in FOLDER.
- It runs no test and reaches no network: it asks git what is in the checkout, and fetches nothing that a partial clone lacks. Killed outright (`kill -9`), it can leave a folder `.making-...` in FOLDER: remove it.

If FOLDER, the replay itself, is a folder called `table`, `diffs` or `task`, give it as `./table`.


## Errors and exit codes

Every failure is one line on stderr starting `exam:`, saying what happened and what to do.

| Code | Meaning | What to do |
|---|---|---|
| 0 | done as asked (for `prove`: proven) | |
| 2 | bad arguments, settings, sums list or fault file; a `PYTHON` that is Apple's launcher, or on Linux a `PYTHON` or `TOOLS_FOLDER` outside `/usr`; a missing test folder, throwaway program, fault file, stand-in or allowed tool; a table whose rows or figures were changed by hand, or whose results are missing | fix what the message names |
| 3 | a letter was refused (`receive`, `run`, `faults`, `measure`) | read the reason; for a mismatch, ask for the attempt again |
| 4 | not proven (`prove`); a fault planted wrongly (`faults`) | fix the kept-back tests, the throwaway program or the fault file, as the message says |
| 5 | could not run or finish: an attempt on a Mac (`run`, `faults`, `measure`), no sandbox (no `sandbox-exec` on a Mac, no bubblewrap on Linux, or a system that is neither), `PYTHON` missing, a stand-in not executable in its scratch copy, a run hung or recorded no outcomes (for `faults`, the baseline), or two tests of one run that cannot be told apart by name | use `exam on-server`, or Linux with bubblewrap; fix `PYTHON`; look at the raw output |
| 6 | a task on a tree: an answer is not marked, since its tests did not come to their end, twice, and with the known good change neither | mark it again when the machine is less busy; if the good change never ends, `TIME_LIMIT` is too short: `prove` again with a longer one |
| 7 | done, and the results are kept, but a scratch folder could not be removed (the code run in it left folders very deep in one another, or was still writing); `on-server` brings the results home and `replay` counts the marking | the message names each folder left: it may hold the kept-back tests, so remove it by hand |
| 20 | `on-server`: server-tools is not where `SERVER_TOOLS` says | clone it, or set `SERVER_TOOLS` |
| 22 | `on-server`: server-tools refused the server or its settings | see its message; check `SERVER` |
| 23 | `on-server`: the server cannot be reached | it may be stopped, or its address changed |
| 24 | `on-server`: a copy to or from the server failed, its folder could not be made, or this machine failed (a full disk); the copy there is removed. Any verb: an error of this machine that `exam` did not look for, such as an output that closes (`exam ... \| head`) | see the message; run it again |
| 25 | `on-server`: the server is not as expected (its release, Python or a checker); nothing was sent | finish or undo uncommitted changes the message names, install this checkout there, or correct `PYTHON_SAID` or `CHECKERS_SAID` |
| 26 | `on-server`: the run there did not end properly (the connection lost, or `exam` failed) | run it again |
| 27 | `on-server`: a copy is still on a server | `exam on-server clean TEST-FOLDER` once it can be reached |
| 129, 130, 143 | `on-server` was stopped (its terminal closed, Ctrl-C, or a signal); the copy there is removed | the message says whether the results were home already: then there is nothing to mark again |

`letter`'s failures are one line on stderr starting `letter:`.

| Code | Meaning | What to do |
|---|---|---|
| 0 | lettered (or, with `--dry-run`, every check passed) | send OUT; keep the key |
| 2 | bad arguments: a letter not one or two capitals, or given twice; not one letter per attempt; the same attempt twice; a file name with `/` or a line break, or given twice; a folder for OUT, the sums or the key that is not there; the key inside OUT; a mending option without what it needs (`--mends` without `--fixed`, `--diff` without `--diffs`), an earlier letter that is one of this round's, or a `--given` or `--diff` file not among `--files`; a `--given-sums` list that cannot be read or names another letter or file | fix what the message names |
| 3 | already lettered: a letter's folder in OUT, the sums file, the key file or the diffs folder is there already; nothing done | letter into a new folder, or give new names |
| 4 | an attempt is not as required: not a folder; a named file missing, or a folder or symbolic link; with `--exact`, anything else in its folder; an earlier letter not in OUT, or without a file to diff; a given file that differs from the earlier letter's or from its listed sum | look at the attempt's folder, or at what was given |
| 5 | a write failed part-way (a full disk, no permission); what this run wrote is removed | fix the cause and run again |

`attempt`'s failures are one line on stderr starting `attempt:`.

| Code | Meaning | What to do |
|---|---|---|
| 0 | the attempt ran and ended: the log's last event says `why`: `done`, `turns` or `minutes` (a limit), `stuck`, or `stopped` (by the relay) | read the log; after `stopped`, `--resume` |
| 2 | bad arguments or settings: a setting missing or unknown, a limit below its least, an endpoint that is not `http://` or `https://`, a task that is missing or not UTF-8, a `--window` too small for an answer and 4,000 tokens, a `--given` or `--start-from` that is not a folder, or a given folder holding anything but plain files | fix what the message names |
| 3 | the folder is not empty or the log is there already (without `--resume`); with `--resume`, no log to carry on from | give a new folder and log, or `--resume` |
| 5 | `BWRAP` is not a program that can be run, or cannot make the sandbox (asked once, with `true`, before the first turn; bubblewrap's own words are given and nothing is asked of the model) | run on virtual Miao, where it is `/usr/bin/bwrap`; mend bubblewrap on that server |
| 6 | the model did not answer six times in a row, or the last times it was asked before a limit; the log's end says `gave up` | check that the model is served, then `--resume` |

`attempt-report`'s failures are one line on stderr starting `attempt-report:`.

| Code | Meaning | What to do |
|---|---|---|
| 0 | the report is written (or, with `--dry-run`, every check passed) | |
| 2 | bad arguments: a letter not one or two capitals, or given twice; an attempt not given as LETTER=LOG; a log or `--before` file not there; `--mends` or `--before` for a letter not given | fix what the message names |
| 3 | the report file is there already | give a new file |
| 4 | a log that is not an `attempt` log: a line that is not JSON, or no start or end event | give the log `attempt` wrote, of a finished attempt |

`round`'s failures are one line on stderr starting `round:`. A round that stops can always be run
again with the same arguments: it carries on from where it got.

| Code | Meaning | What to do |
|---|---|---|
| 0 | lettered (or, with `--dry-run`, every check passed) | send OUT to the marking; keep WORK and the key from it |
| 2 | bad arguments; `round.conf` or the settings file missing a key, holding an unknown one or a bad value; no `task.md`; `given/` holding a folder; a `review.md` that is empty, not UTF-8 or not a plain file, or LETTERS not giving two for each model with it; OUT not a folder; the key or WORK inside OUT; WORK holding other things; a model's window too small for a turn's allowance; a `LIMIT` over 24 hours with `claude` in MODELS | fix what the message names |
| 3 | the key, a letter's folder in OUT or the sums file is there already | give new names, or a new OUT |
| 20 | server-tools' `server-card` or `server-copy` (with `claude`, `server-job` too) is not in `SERVER_TOOLS` | clone server-tools, or set `SERVER_TOOLS` |
| 22 | server-tools refused the server or its settings; the card's status could not be read | read server-tools' message; check `SERVER_SETTINGS` |
| 23 | the server cannot be reached, or the connection was lost for good (half an hour) while a model's job ran | it may be stopped: round never starts it. A job already queued goes on there: run again once the server can be reached |
| 24 | a copy to or from the server failed | read server-copy's message; run again |
| 25 | a model is not a usable card service, or its service file gives no `ENDPOINT` or `MODEL`; the services could not be read | ask model-manager-tools, or leave the model out |
| 26 | a job of this round is still queued or running on the card | `server-card wait N`, then run again |
| 27 | a model's job did not end its attempt: the card could not start its service, the job was taken off with `card stop`, attempt failed, the card's `LIMIT` was reached, the connection was lost, or the log came home without its end; or Claude's job could not be looked for, started or waited for to its end | read the messages above; run again to carry on |
| 28 | `letter` refused the attempts (an attempt lacks a file in `FILES`); nothing lettered, every attempt kept in WORK | see open question 24: letter by hand, or change `FILES` |
| 29 | `claude-relay` cannot answer Claude's attempt: refused before anything was started, or ended while the job runs | mend what the message says (often the key: run round through its secret set); run again: it goes on with the same job |
| 30 | the round in WORK began with other settings, another task or other given files (only `LIMIT` and `CLAUDE_BUDGET` may change, and a model with no answer at home may be taken out or added) | put it back as it was, or begin again with a new `--work` |
| 32 | another run of round is at work in WORK | wait until it ends, or stop it |
| 129, 130, 143 | asked to end during Claude's attempt (its terminal closed, Ctrl-C, a TERM): the relay is ended too | run again: it goes on with the same job |

`claude-relay`'s failures are one line on stderr starting `claude-relay:`.

| Code | Meaning | What to do |
|---|---|---|
| 0 | the attempt ended, or was told to stop at the budget (or, with `--dry-run`, every check passed) | at the budget: raise `--budget`, then run the relay and resume the attempt |
| 2 | bad arguments: `--budget` not more than 0 (`nan` and `inf` are refused), `--prices` not four numbers, no prices known for the model, `--log` a folder or one that cannot be written, the machine settings refused | fix what the message names |
| 4 | `--log` holds a line that is not the relay's | give its own log, or a new file |
| 5 | `ANTHROPIC_API_KEY` is not set, or holds a space, a line end or another character no key has (it is not shown) | run it through the key's secret set (`secrets run anthropic --need ANTHROPIC_API_KEY -- ...`) |
| 5 | an answer's `usage` does not give `input_tokens` and `output_tokens` as numbers and both cache counts (numbers or null), so its cost cannot be known | do not run it again until that is mended: the turn was paid for |
| 22 | `server-run` refused (exit 120 to 125, or 223: its settings, key or log, or a private drive open on the server); waiting does not mend it | mend what it says, then run it again |
| 20 | server-tools' `server-run` is not in `SERVER_TOOLS` | clone server-tools, or set `SERVER_TOOLS` |
| 23 | `server-run` failed six times in a row | run it again when virtual Miao can be reached: the attempt waits, and asks again |
| 32 | another `claude-relay` is at work with this log | wait until it ends, or stop it (`pgrep -fl claude-relay` shows it) |


`mark`'s failures are one line on stderr starting `mark:`.

| Code | Meaning | What to do |
|---|---|---|
| 0 | done (for `run`, even with marks missing: the tally names them) | |
| 2 | bad arguments: fewer than two sets, a set given twice or not as NAME=FILE, `--per-sheet` below 1, the key inside OUT, OUT not a folder, `--by` without `--items`, `--by` finding no group (no `--items` line with both the id field and the `--by` field: see `--id`), `--again` without `--sheets`, `--earlier-key` with `--pairs`, a file given to `--images` that is not a picture or is over 5 MB, `jobs`: `--images` with more than one sheet, two sheets of the same name, `--max-tokens` below 1; `lists`: a file given twice, or a shortened flag; a file not there, or that cannot be opened | fix what the message names |
| 3 | an output is there already (the key, a sheet in OUT, the marks, the raw reply, the tally, the sheet to mark again, a desk page or the marks read from one, a jobs file) | give a new name |
| 4 | a file not in the form expected: not JSON lines, an item without its id or a context field, an id twice, a key that is not `{item: {letter: set}}`, a scheme without `mark` and `values` (with `--pairs`: without `"pairs": true` and something to count), a sheet line without `item` and `answers`; `take`: an answers line without `id`, or an answer that is not text; `lists`: a key of another form, with a question that has no true item, or with one item in two places, an answers file that names no model or two; a file that is not text in UTF-8 | look at the file the message names |
| 5 | `run`: `claude` is not a program that can be run | install Claude Code, or `--claude PROGRAM` |
| 6 | `run`: `claude` gave no answer in 30 minutes (nothing is written), or it gave no result, an error result, or one that is not text (the raw reply is kept, no marks written); or it was cut at its length limit (its marks ARE written, so give a new `--out` to mark again). `take`: a sheet with no answer, a failed one, or one cut at its `max_tokens`; the other sheets' marks are written. `lists`: an answer that is not there or failed, or one to a question the key has not; the figures are printed, and are not whole | read the message; ask `lmt-batch` (or `lmt-ask`) again for what is named |
| 31 | `run`: the marker had a tool or an MCP server, or did not say what it had, and was stopped; nothing is written | see whether this Claude Code still takes the limits it is started with |

`yardstick`'s failures are one line on stderr starting `yardstick:`. Nothing is sent until every check
has passed.

| Code | Meaning | What to do |
|---|---|---|
| 0 | every question answered (or, with `--dry-run`, every check passed) | give the answers to `mark sheets --id id` |
| 2 | bad arguments: `--budget` not more than 0, `--out` not a folder, two jobs files of one name, a jobs file or picture not there or unreadable, a file that is not a PNG, JPEG, GIF or WebP picture or is over 5 MB | fix what the message names |
| 4 | a file not in the form expected: a jobs file or answers file not JSON lines; a job without an id, with an id twice, with messages other than one user message after at most one system message, a part neither text nor image, or `max_tokens` not a whole number; an answers line without an id, or of another model than `--model` | look at the file and line the message names; for another model, give another `--out` |
| 5 | `claude` is not a program that can be run | install Claude Code, or `--claude PROGRAM` |
| 6 | one or more questions failed (no result, by claude's exit or after 30 minutes, or an error result such as the budget reached); each is written with `finish: error` and what it cost. A result counts whatever claude's exit. At the second failure in a row, the budget reached apart, no more are asked | run the same command again: it asks only those |
| 31 | a Claude had a tool or an MCP server, or did not say what it had, and was stopped; its answer is not kept, and no more were asked | see whether this Claude Code still takes the limits it is started with |
| 32 | another run of `yardstick` is at work with this `--out` | wait until it ends, or stop it |

`replay`'s failures are one line on stderr starting `replay:`. Nothing is asked of any maker until every check has passed.

| Code | Meaning | What to do |
|---|---|---|
| 0 | everything asked for is done; with `--dry-run`: every check passed | |
| 2 | bad arguments, something wrong in FOLDER or WORK, a file that cannot be read or written, or a task that `replay task` refused | fix what the message names |
| 20 | server-tools, `lmt-code`, its profiles file or Claude Code is not there, or `lmt-code` is in no git checkout | as the message says |
| 22, 23 | server-tools refused the server or its settings; the server cannot be reached | see the message above it; `replay` never starts a server |
| 25 | the server would mark otherwise than this checkout, or a coder's service is not there or not usable | as the message says |
| 26 | some answers or markings are not done, or two in a row ended badly | read the reasons, and run the same command again |
| 27 | the copy an answer was marked in, with the kept-back tests, may still be on the server | once the server can be reached, run the same command again: it removes that copy before it marks |
| 28 | the replay in WORK began with something else: a release, a setting, a task or a text changed | put it back as it was, or begin again with a new `--work` |
| 29 | half of `USD_CEILING` is spent, or of `CARD_SECONDS_CEILING` used | the same command with `--past-half` |
| 30 | the next call could pass `USD_CEILING`, or the next job `CARD_SECONDS_CEILING` | raise it, if you mean to |
| 31 | a Claude had other tools than the five it may have, and was stopped | see whether this Claude Code still takes the limits |
| 32 | another run is at work in WORK | wait, or stop it |
| 129, 130, 143 | stopped (its terminal closed, Ctrl-C, or a signal) | the same command carries on |

## Testing

```bash
cd model-bench-tools
.venv/bin/pytest            # 1677 tests; no network, no outside programs
.venv/bin/pytest -m "not slow"  # the 1670 that start no real program
.venv/bin/ruff check .      # lint
```

Coverage is 99% of `modelbenchtools/`. Three parts are not counted:
- the real clock in `cli.py` (tests always set the time);
- `runner_shim.py` and `coverage_wrapper.py`, which `exam` copies into scratch folders and runs in
  another process under the test's Python, where coverage cannot follow them.
  `tests/tier2/test_runner_shim.py` and the coverage tests in `tests/tier2/test_measure.py` pin what
  they do.

- `tests/tier1/`: pure functions (settings, sums lists, fault files, combining runs, `ast` measures,
  reading each tool's output, how `letter` names its letters).
- `tests/tier2/`: the command against stand-ins: `tests/stubs/sandbox-exec` (it logs its arguments
  and runs the command without a sandbox) and `tests/stubs/tools/` for ruff, pylint, vulture, radon
  and coverage (canned output; the coverage stand-in really runs the program, so the wrapper is
  exercised). `test_real_sandbox.py` runs attempts inside the real `/usr/bin/sandbox-exec` with
  the Python behind Apple's launcher and checks that a socket and a write outside the scratch folder are both
  refused. It is skipped where they are not there. `tests/stubs/bwrap-exam` stands in for
  bubblewrap in the same way (`test_linux_sandbox.py`: the exact arguments, the real programs
  hidden, the refusals); no test starts the real bubblewrap. `test_letter.py` runs `letter` on invented
  attempts in each test's own folders; it needs no stand-in, since `letter` starts no program.
  `test_round.py` runs `round` against `tests/stubs/server-tools/`: stand-ins for `server-card` and
  `server-copy` that log their arguments and act on a test folder standing for the server.
  `test_mark_run.py` runs `mark run` against `tests/stubs/claude`, which records its arguments, the folder
  it was started in, what that folder held and its standard input, and answers from a canned reply.
  It also numbers its runs and keeps each run's records apart (`args-N.log`, `stdin-N.txt`, …), with
  a reply or an exit for run N if one is given, for `test_yardstick.py`.
  `test_replay.py`, `test_replay_claude.py`, `test_replay_coder.py` and `test_replay_mark.py` run `replay` on `tests/replays.py`'s invented replay,
  against those stand-ins, `tests/stubs/git` and `tests/stubs/in-house-tools/lmt-code`; `test_replay_table.py` reads folders written as a run writes them. One test cuts a whole replay at every moment there is, in
  turn, and runs it again.
  `test_replay_task.py` runs `replay task` on `tests/histories.py`'s invented history, against `tests/stubs/git-history/git`; the cut itself is in tier 1, `test_replay_cut.py`.
- `tests/tier3/`: checks run by hand against the real thing, not collected by pytest (below).
- Marked slow, as they start a real program on purpose: every test in `test_real_sandbox.py` (the
  real `sandbox-exec` and the Python behind Apple's launcher) and
  `test_real_coverage_counts_only_the_program_whatever_python_files_the_tests_make` in
  `test_measure.py` (the real coverage). About 11 seconds together.

Tier 3, by hand (6 December 2026): the quick start above, run on a scratch copy of
`examples/greet-test` from another working folder, with the real sandbox, ruff 0.17.6 and coverage
7.10.7, gave the output shown. pylint, vulture and radon were not installed, so their output forms
are not yet checked against the real programs.

Tier 3 for `letter`, by hand (10 December 2026): the two invented attempts of `examples/greet-test`
lettered C and D for real in a scratch folder, from another working folder: the dry run, the
lettering, a second run refused with exit 3, and `exam receive --dry-run` reading the sums list
("would receive 2 files" for each). Then a mending round of those two: mended copies lettered E and
F with `--fixed --mends C D`, a given file checked against C and D, a new given file against its
listed sum, a diff of `greet`, and `exam receive --dry-run` reading the new list. The output is in
"Usage".

Tier 3 for `exam` on Linux: `tests/tier3/check_exam_on_linux.py`, to be run on a Linux machine
with the real bubblewrap, as the account that will mark there. It makes an invented test folder in a
new folder under `--scratch` and takes four invented attempts through `exam`: an honest one (run,
faults, measure, table); one whose own tests try to leave the sandbox and pass only if each try is
refused (the network, a write under `/usr`, a file beside the test folder, the test folder, the
account's home, the real `ssh` and `scp`), checked again from outside; one with coin-flip tests (at
least one unsteady); and one that sleeps (hung, and no process left). Run 24 December 2026 on a
rented Linux server (Ubuntu 26.04, Python 3.14.4, bubblewrap 0.11.1; ruff 0.17.6, pylint 3.3.9,
vulture 2.16, radon 6.0.1, coverage 7.10.7), as the unprivileged account that marks there: all 33
checks passed, in 25 seconds. A first run that day failed three: two were faults of the check
itself, and they showed that a program could still write in `/tmp` and at the top of the sandbox
(thrown away with it), which the sandbox has refused since.

```
python3 -I tests/tier3/check_exam_on_linux.py --scratch FOLDER
```

Tier 3 for `exam on-server` (24 December 2026), from a Mac against the same Linux server: the two invented attempts
of `examples/greet-test`, marked on the Mac just before macOS refused attempts, were marked there by
`exam on-server prove`, `run`, `faults` and `measure` (about ten seconds each). Every outcome, count and fault was the
same; `measure` differed only in having pylint, vulture and radon, which the Mac lacked. Then an attempt that sleeps
was stopped by Ctrl-C (exit 130) and, in another run, the ssh connection was cut (exit 26): both times the copy was
removed, and no process, folder or scratch folder of ours was left there.

Tier 3 for `attempt`, on virtual Miao (11 December 2026): `tests/tier3/check_attempt_on_server.py`,
run there from the installed release with virtual Miao's own Python 3.14 and the real bubblewrap
0.11.1, and a stand-in model server on 127.0.0.1 that the script starts itself:

```
python3 -I /data/work/model-bench-tools/current/tests/tier3/check_attempt_on_server.py \
    --scratch /data/work/model-bench-tools/scratch
```

It runs `attempt` six times on invented tasks and checks 41 things: the sandbox (user 65534, no
network, not even the stand-in on the host's loopback, `/usr` read-only, `/data` out of sight, HOME
and `/work`, the checkers on PATH, a command stopped at `--command-seconds`); every tool-call form;
a mending round (`--start-from`, `--given`: a given file cannot be changed by a write or by the
shell; the change counts); the cut-off rule; and the maker's settings, `--keep-reasoning` and
`--window` trimmed by the stand-in's `/tokenize`. All 41 passed. It is not part of the suite
(pytest does not collect it), and it fails six of its sandbox checks if pointed at the stand-in
`tests/stubs/bwrap` on a Mac, which enforces nothing: that is how each was shown able to fail.

Tier 3 for `round`, with a real model (11 December 2026): an invented round (a `greet` program and
its README, with a given `test_greet.py`) on the card service `q27-fp8`, from the Mac. The dry run
printed the expected server-tools lines; the real run sent the task, queued job 806, the card loaded
the model in 3 minutes, `attempt` ended after 4 answers (35 s), and the attempt came home, was
lettered X, and the round's folder on virtual Miao was removed. In the log: the model's write to the
given test was refused, the given test passed in the sandbox, and `given-check` was unchanged. Two
earlier tries stopped as they should: the service's START failing (card exit 130), and the job
taken off the queue by `card stop` (exit 128); each time, the same command carried on.

Tier 3 for `mark` (11 December 2026), on copies in a scratch folder of markings local-llm-trial kept:
`mark tally` reproduced every figure of its refusal tally (762 answers of 762, malformed 0, marked
twice 0; all ten tables, by language and reasoning, means included) and its agreement with an earlier
marking (226 and 230 of 254); one real `mark run` on its 7-question sheet marked all 21 answers (USD
0.36, 30 s), every mark the same as its own; a marker asked what it had been given named no project
file, no project and no memory, only Claude Code's general instructions and the account's email,
which Claude Code attaches itself; and an invented marking with a skipped item and malformed lines had
each named, nothing filled in. Pairs and pictures (12 December 2026): `mark tally --pairs` reproduced
local-llm-trial's coaching tally from copies of its eight pair marks (every total, count and preference
the same); one real `mark run --pairs` on an invented pair and one real `mark run --images` on two
invented pictures came back right (USD 0.05 together).

Tier 3 for `yardstick` (12 December 2026), on invented material in a scratch folder: two invented
pictures (a red and a blue square) and two questions, one with a picture and one with two pictures and a
system message. The dry run printed the line above; the real run asked two fresh Claudes and both
answered right (red; not the same colour), USD 0.016 in all; the same command again asked nothing; and
`mark sheets --id id` lettered its answers beside an invented set in `lmt-batch`'s form. Before that, a
fresh `claude -p --system-prompt ""` asked to quote what it had been given named only the one-line
system prompt and the account's context note; without `--system-prompt` it quoted Claude Code's whole
prompt.

**A task on a tree, by hand** (24 December 2026): on the same rented Linux server, with its own Python 3.14.4, pytest and ruff
0.17.6, `exam on-server` proved the tests' invented task and marked three answers written by hand. The right one passed; the
wrong one was marked so, and its tries to change the tests, write in the account's home folder and reach the network were refused; the third
listed every file it could see, and saw nothing of the test folder but its own copy of the tree. Nothing was left on the server. No real
repository's task has been tried yet.

**`replay task`, by hand** (24 December 2026): with the real git (2.55.0), on an invented repository with a program, a link, Windows line ends and a `.gitattributes`. The tree held the files
at the commit and nothing else, the checkout was as before, `exam prove` proved the folder, and a partial clone was refused and fetched nothing. Every test of this repository's own suite
was cut from its file, one at a time and many at once (1184 cuts): none was refused and none left its test behind.

**Tests that do not come to their end, by hand** (25 December 2026): on the same server, on the tests' invented task. A right answer passed; one that hangs and one that ends Python as pytest starts did not end twice, the known good change did, and
so they were blamed (exit 5); with a good change that hangs from a set time on, as on a server gone slow, the answer was not marked (exit 6).

**What a held Claude has, by hand** (25 December 2026, Claude Code 2.1.332): `mark run` on an invented sheet (four marks of four, USD 0.02) and `yardstick` on two invented questions (USD 0.01). The first line of the record named no tool and no MCP
server, and a Claude asked what it had said none. It names five plugins built into Claude Code itself, which `--restricted` leaves on.

## Known limitations and non-goals

- Tests must be unittest tests. pytest-style tests are not run (they are found as no tests).
- `run`, `faults` and `measure` run on Linux only, `prove` on Linux and macOS. The Linux run was checked
  by hand on one Linux server with invented attempts (see "Testing"). The one small invented test
  marked on both a Mac (Python 3.9.6) and Linux (3.14.4) came out the same; no real test folder has
  been compared, so a program that behaves otherwise under another Python may be marked otherwise. Nothing limits memory or the number of processes, on
  either system.
- A refused program is refused by its real file: if that file has other names (one program that
  serves many commands), they are refused with it, on both systems.
- How pylint's, vulture's and radon's output is read was written from their documentation. The
  by-hand Linux check (24 December 2026) read the real output of pylint 3.3.9, vulture 2.16 (no
  findings) and radon 6.0.1 for one small invented program; other shapes are unchecked. If their
  output is in another form, `measure` records it as unreadable rather than guessing.
- `faults` runs one fault after another, not in parallel.
- The real program a stand-in replaces is found by the stand-in's name: a stand-in kept under
  another name (`fake-ssh`) does not make `/usr/bin/ssh` refused by itself: name the program in
  `REFUSED_PROGRAMS`.
- `attempt` runs only where bubblewrap is (Linux); on the Mac it is tested against a stand-in. It
  has not yet been run on virtual Miao: that waits for a standard way to put this checkout there.
  `round` (a command to test models on a task) is not built yet.
- `letter` copies files at the top of each attempt's folder only (a NAME has no `/`). It does not
  write a mending round's report (how each attempt ended, from the harness's log): that comes with
  the harness.
- Not doing: reading an attempt before it runs, fitting faults to an attempt, judging code quality
  or writing, and deciding to send marks. These stay with a person.

## Notes for users

- 6 December 2026: `exam` stage 1 (`prove`, `receive`, `run`) first released.
- 6 December 2026: stage 2 added: `exam faults`, `exam measure`, `exam table`. `TOOLS_FOLDER` is now
  used, by `measure`. Each `summary.json` written by `faults` and `measure` says which verb wrote it
  (`"kind"`). Nothing in stage 1 changed.
- 6 December 2026: `exam table` now checks every figure already in `results/marks.md` against the raw
  results its column came from, and refuses a figure changed by hand. It keeps
  `results/marks-sources.json` beside the table. New: `exam table TEST-FOLDER --check`. A table written
  before this change has no such record and is refused: move it aside and run `exam table` again.
- 6 December 2026: two new required settings: add `ATTEMPT_EXECUTABLES=` and `EMPTY_MAY_PASS=` (both may
  be empty) to every `exam.conf`; a file without them is refused, naming them. Stand-ins are now
  executable in every scratch copy, and the sandbox refuses the real program each stand-in replaces.
  `prove` accepts tests listed in `EMPTY_MAY_PASS` passing on the empty program.
- 6 December 2026: one more required setting: add `REFUSED_PROGRAMS=` (may be empty) to every `exam.conf`.
  Name there the real programs the sandbox must refuse when a stand-in is kept under another name
  (`standin-ssh` for `ssh`). `prove` and `run` now begin with a line naming the refused programs.
- 7 December 2026: `PYTHON` may no longer be Apple's launcher `/usr/bin/python3`: `prove`, `run`,
  `faults` and `measure` refuse it and name the interpreter to use (with Xcode,
  `/Applications/Xcode.app/Contents/Developer/usr/bin/python3`). Its cache warning reached attempts'
  output inside the sandbox and spoiled results. Each verb now also warns when that line turns up in
  any raw output.
- 7 December 2026: `exam measure`'s coverage now counts only the program (`--include`), and its report
  ignores files that have gone (`--ignore-errors`). A Python file the kept-back tests make no longer
  makes the coverage figure unreadable.
- 10 December 2026: a new command, `letter`, letters finished attempts at random for blind marking
  (see "Usage"). Nothing in `exam` changed.
- 10 December 2026: `letter` can now letter a round whose letters are set, such as a mending round:
  `--fixed`, `--mends`, `--given`, `--given-sums`, `--diff` and `--diffs`. Lettering at random is
  unchanged.
- 10 December 2026: a new command, `attempt`, the harness: one model on one task in the sandbox (see
  "Usage"). Its log has the same events and fields as the harness it replaces.
- 10 December 2026: a new command, `attempt-report`, says how each lettered attempt ended, from its
  log, naming no model (see "Usage").
- 11 December 2026: `attempt` carries out an answer that comes without reasoning unless it was cut off at
  the length limit (before, a model served with a reasoning parser lost such answers). New options, all
  changing nothing unless given: the maker's settings (`--temperature`, `--top-p`, `--top-k`, `--min-p`,
  `--presence-penalty`, `--reasoning-effort`, `--max-tokens`), `--keep-reasoning` and `--window`. The
  log gains `reasoning` in each answer, `settings` in the start, and `trim` and `trim-error` events.
- 11 December 2026: new command `round`: tests models on a task on the server's card, each through
  its card service, brings the attempts home and letters them (README, "round"). It runs the
  `attempt` installed on the server by `server-card install`. Run it again to carry on.
- 11 December 2026: new command `mark` (`sheets`, `run`, `tally`): blind marking of answers that are not code,
  taken over from local-llm-trial (README, "mark"). `mark run` calls Claude and costs money.
- 12 December 2026: `mark` reads pairs marked as one object (`--pairs` on `run` and `tally`, with
  `--item-from-name`) and `mark run --images` sends pictures to the marker. `round` says plainly when
  its job was taken off with `card stop`.
- 12 December 2026: new command `yardstick`: puts a jobs file in `lmt-batch`'s form, with its pictures,
  to a fresh Claude a question, and writes the answers in `lmt-batch`'s answer form for `mark sheets
  --id id` (README, "yardstick"). It costs money. Nothing in `mark` changed.
- 16 December 2026: `mark desk` and `mark read` (a page for a person to mark pairs at a desk, and its reading back as
  marks), and `mark tally --pairs` now reads `--earlier-key` with `--earlier-marks` (it refused them before): the
  agreement between two markings on what was preferred. `mark` also refuses a flag given by its first letters
  (`--sh` for `--sheet`), where before it read one as the full flag. README, "mark".
- 13 December 2026: `mark tally --id FIELD` names the items' id field for `--by` (default `item`; give `--id id` for items
  in `lmt-batch`'s or `yardstick`'s form). With `--by`, every item line without the id or the field, and every marked item
  in no group, is named on stderr; a `--by` that finds no group at all is now refused (exit 2), where before it wrote a
  tally with no groups and said nothing.
- 13 December 2026: `round` takes `claude` in MODELS (with `CLAUDE_MODEL`, `CLAUDE_EFFORT` and `CLAUDE_BUDGET`): Claude's
  attempt through the same harness and sandbox, its turns answered by the new `claude-relay` on the Mac, which asks
  Claude's API with a capped key from a secret set. `attempt` gains `--handover`, `--model-settings` and `--carry-on`
  (nothing changes without them). Run such a round through `secrets run anthropic`; it costs money.
- 13 December 2026: `attempt-report` says "stopped by the relay" and the reason for an attempt the relay stopped at its
  budget (it said "a limit was reached" before); for one carried on after a stop, how its last stretch ended. It refuses
  a shortened flag (`--ou` for `--out`), where before it read one as the full flag.
- 21 December 2026: new machine setting `RUN_AS` for `round` (and `claude-relay`): an account on the server, such as
  `miao`; every `server-copy` of round and `server-run` of the relay is then sent with `--run-as ACCOUNT`, so the
  round's files on the server belong to the account the card's jobs now run as. Not set: nothing changes.
- 22 December 2026 (model-bench's Request 11): with `RUN_AS` set, `round` also sends `--run-as ACCOUNT` to its
  `server-card run` and `server-card status` (not `services`). Without it, since server-tools' change of 22 December,
  `card run` as root was refused (exit 134, "nothing was queued") against the account's queue, so no round could run.
  A round that stopped on that is carried on with the same arguments and `RUN_AS` set: nothing was queued, so each
  model's job is queued afresh in the same round folder.
- 23 December 2026: new recipe under `mark`, "Marking away from the box": how to carry sheets out to be marked
  by Claude elsewhere and carry the marks back to be tallied beside the key. Nothing in `mark` changed.
- 23 December 2026: new `mark jobs` and `mark take`, for a local marker on the card through `lmt-batch`: the
  marking written as `lmt-batch` questions, and its answers read back as marks for `mark tally`. Nothing else in
  `mark` changed; `mark run --images` gives the same messages as before.
- 24 December 2026: `exam prove`, `run`, `faults` and `measure` now also run on Linux, inside
  bubblewrap (`/usr/bin/bwrap`): the sandbox is chosen by the system, and nothing changes on
  macOS. On Linux `PYTHON` (and for `measure`, `TOOLS_FOLDER`) must be under `/usr`. Checked by
  hand on a Linux server with invented attempts the same day (see "Testing").
- 24 December 2026: every `summary.json` written by `prove`, `run`, `faults` and `measure` now says
  where it was made (`"where"`: machine, system, sandbox, Python, and for `measure` each checker's
  version). `measure` starts each checker once more, to ask. Earlier results are read as before.
- 24 December 2026 (model-bench's Request 13): new: `exam on-server VERB TEST-FOLDER [LETTER...]` marks on a Linux
  server and removes its copy there whatever happens; `exam about` says what a machine is. New machine settings
  `SERVER_PYTHON` and `CHECKERS_SAID`. Checked on a real server the same day (see "Testing").
- 24 December 2026 (the same request): **on macOS `exam run`, `faults` and `measure` now refuse** (exit 5): a
  model's code is never tested on the Mac. Use `exam on-server` in their place. `prove`, `receive` and `table`
  are as before, and results made on the Mac earlier are still read.
- 24 December 2026: `measure` no longer calls radon's output unreadable for a program with no function or class: it
  says `no function or class to grade`, and `summary.json` has no average and 0 blocks. No figure in the table of
  marks comes from radon, so none changes. The marking code changed: install this release on a server before
  using `exam on-server` with it.
- 24 December 2026: when `exam on-server` refuses a server whose release is another (exit 25), it now gives the sum
  of the marking code there and here, and says whether this checkout has uncommitted changes to its marking files,
  naming them. What is refused has not changed, and no new release is needed on the server for this.
- 24 December 2026: `round` no longer says only that the server may be stopped when the connection is lost for good
  while a model's job runs (`server-card` exit 143): a job already queued goes on there, and running `round` again
  carries on. The exit code is still 23.
- 24 December 2026 (model-bench's Request 17, first part): a second kind of test folder, for a task on a copy of a repository
  with pytest tests: `task.conf` in place of `exam.conf`, taken by `prove`, `receive`, `run` and `on-server`. Install this
  release on a server before marking a task there; the form of an answer (lint, its fixes, long lines and functions) is
  recorded where the task asks for it; for a folder with an `exam.conf` the installed one still serves.
  Nothing changes for a folder with an `exam.conf`.
- 24 December 2026: `exam prove` for a task on a tree says the tests that pytest skips (one for another system, say), or expects to fail,
  apart from those that are not steady, and `summary.json` has them as `skipped`. An answer's `summary.json` gives `attempt` as its folder
  in the test folder, `attempts/A`, never the server's. Proofs made before still count. The marking code for a task on a tree changed:
  install this release on a server before using `exam on-server` with it.
- 24 December 2026: `replay` is new: past coding tasks through several makers. It makes every check,
  asks every maker, marks each answer on a server, asks for the mends and carries on after a cut; `replay table` says what became of each task, and `replay diffs`
  writes the answers for a blind reading. Tried for real on two invented tasks, a mend by each kind of maker among them.
- 24 December 2026 (model-bench's Request 19): `replay task` is new. It makes a replay's task folders from a repository's history, with the held-back tests cut out, and refuses
  whatever would give the answer away. `replay` itself does nothing otherwise, but its release has changed: a replay already begun would be refused (exit 28).
- 24 December 2026: `mark run` and `yardstick` stop a Claude that gives no answer in 30 minutes, as `replay` does: a call whose connection has died never ended by itself.
  Stopped yourself (Ctrl-C, or the terminal closed), they leave no Claude running.
- 24 December 2026: `replay` and `exam on-server` clear up too when their terminal closes (exit 129): no Claude runs on, and the copy with the kept-back tests is removed from the server, which it is also when this
  machine's disk is full. `replay` accepts no answer of a Claude whose tools it has not seen to be the five, whatever its record says first. A card job whose time is not known counts its whole limit. `replay`'s release has changed.
- 24 December 2026: when a test of the rest of the suite is unsteady, `exam run` for a task on a tree says how many still pass and how many are unsteady; it said "all" of both together. What is recorded has not changed, but the marking code has:
  install this release on a server before using `exam on-server` with a task on a tree. In `replay`, a second asking of `lmt-code`'s own that is lost counts its whole limit too, and an answer that is not done says when a limit was counted.
- 25 December 2026 (model-bench's Request 20): a task's folder may hold `coder-format`: with `blocks` in it, `replay` asks every coder for that task in search/replace blocks. `replay task` writes it from `CODER_FORMAT`.
  Without it nothing changes, but `replay`'s release has: a replay already begun would be refused (exit 28).
- 25 December 2026: `exam on-server`, stopped when the results were home already, says so, and `replay` keeps such a marking. `replay` stops when its terminal closes while an answer is being marked: since the day
  before it cleared up that marking and went on. An error of the system in any verb of `exam` is a line and exit 24, no traceback.
- 25 December 2026 (model-bench's Request 22): in `exam` for a task on a tree, a test whose name carries a path of the run's own folders is one test, not a new one each run: the path is said as `<tree>`, `<scratch>` or `<round>`.
  Before, `prove` said of a sound task that such a test "passed before and does not with the good change (not run)", and `run` told a right answer of a fault it did not have. A proof made before stays good. The marking code has
  changed: install this release on a server before using `exam on-server` with a task on a tree. `replay`'s release has changed too.
- 25 December 2026: `mark run`, `yardstick` and `replay` give Claude Code eight of your environment variables and no others (see "`mark`"); before, the first two gave it all, a changed address or a key among them, and `replay` all but those
  that begin with `ANTHROPIC` or `CLAUDE`. `attempt` asks its model past any proxy (on a server from the next install). `replay`'s release has changed.
- 25 December 2026: `round` finds its own job on the card also when it runs beside others (server-tools' `--shares`), and refuses to run it a second time (exit 26).
- 25 December 2026: `mark run`, `yardstick`, `replay` and `exam on-server`, asked to end in the very moment they start Claude Code, `lmt-code` or server-tools, now stop that too. Before, it could run on by itself, a Claude for up to 30 minutes and on your allowance. It was seen in a
  test on a busy machine, never in use. `replay`'s release has changed.
- 25 December 2026 (gardener's Request 58, point 9): `mark run` and `yardstick` hold their Claudes as `replay` does: no connected tool, none of your settings or CLAUDE.md, and stopped (exit 31) if the first line of the record names more. Before, a marker could have had the
  account's connected tools. `OUT.raw.json` is now always a JSON object a line, as it was with pictures; without them it was one object. To see whether an old marker used a tool: its result's `num_turns` is 1 if it did not.
- 25 December 2026 (gardener's Request 58, point 8), **safety: install this release on a server before running `attempt` or `round` there again.** A write or edit through a link to a folder is refused when it leads outside the attempt's own folder, or to a given file. Before, only a
  link to a file was: a model could have a command make a link to a folder outside, and then write or change files there, as the account that ran the job. To see whether one did: look for `ln -s` in the logs' answers.
- 25 December 2026 (gardener's Request 58, point 1): `round` letters only an attempt that its model or a limit ended. One whose model was gone, or that the relay stopped at Claude's budget, is carried on by the next run (raise `CLAUDE_BUDGET` first); before, the second run
  lettered it as it was. `attempt`'s `end` event says `why`, and failures to answer and answers with no block are counted apart. Attempts of earlier releases are judged by their logs' last events. To see whether an old round lettered one: `attempt-report` says "the model
  stopped answering" or "stopped by the relay" of its log. An attempt cut short that is home already is refused (exit 27). Install this release on a server for `attempt`'s part.
- 25 December 2026 (gardener's Request 58, point 3), `exam` for a program: a test that did not run is counted. When a class or a module of tests cannot be set up, each test in it has that error, not one entry for them all. When a kept-back file cannot be loaded, `run` counts each of its
  proven tests as an error; `prove` now keeps their names (`kept-back-tests.json` in its results), so **run `prove` once more for a test folder proven before**: without it, such a run is said not to have finished (exit 5). `faults` says a fault is caught, with "(did not run)", by a test
  that passed before planting and did not run after it, and "did not finish" where it said "hung". To see whether an old mark is touched: kept-back totals that differ between attempts, and `setUpClass` or `_FailedTest` in the kept outputs. The marking code has changed: install this release on a server.
- 25 December 2026 (gardener's Request 58, point 2): `mark tally` counts a mark only when it has every field the scheme names (`sums`, `means`, `lists`), each in its form; one without is malformed, listed with the reason, and in the `--again` sheet. Before, such a field
  counted as nothing: a total too low, a mean over fewer answers than the column beside it said, a maker with no faults. To see whether an old tally is touched: run it again on the same marks; it is touched if it now names more malformed ones.
- 25 December 2026 (gardener's Request 58, point 4), `exam run` for a task on a tree, and `replay`: a suite or a kept-back run that does not come to its end is made once more, and then tried with the known good change, before it counts against the answer. Where the good change does
  not end either, the answer is not marked (`exam` exit 6), and `replay` marks it when it is run again. Before, one slow moment of the server was held against the maker, who was asked, and paid, for a mend. A suite that an answer really hangs now takes about twice as long to mark.
  `replay table` names each answer whose suite did not end, in old records too: there, nobody tried the good change. The marking code has changed: install this release on a server.
- 25 December 2026 (gardener's Request 58, points 5 and 8), `attempt`: what Claude wrote before it was cut at the length limit is carried out; before, the whole answer was thrown away and Claude was told that no block was found. No empty message goes back into a talk. To see whether an old Claude attempt
  is touched: `"finish": "length"` with `"text": ""` in its log. Only an ordinary file is written, edited, or read at the end: a named pipe a model made could hold the job until its limit. Install this release on a server.
- 25 December 2026 (gardener's Request 58, point 6): `yardstick` refuses an answers file that holds another model's answers (exit 4). Before, the same `--out` with another `--model` filled the first one's gaps, and `mark sheets` lettered the two as one set. To see whether an old file is touched: more than one `model` in it.
- 25 December 2026 (gardener's Request 58, point 7): `exam measure` calls vulture's output unreadable when vulture failed (a program that does not parse, say); before, it said 0 findings. No row of the table of marks uses it. The marking code has changed: install this release on a server.
- 25 December 2026, `attempt`: a model whose answer was cut at the length limit after whole blocks is told that what came after them was not carried out; before, it could believe that a half-written file was there. The log's `start` and `resume` then have `tells_of_a_cut`, and `attempt-report` says which way it was, so do not put attempts of
  before and after beside each other unsaid. Install this release on a server.
- 25 December 2026: `mark run`, `yardstick` and `replay` also stop a Claude (exit 31) that has a plugin which is not built into Claude Code, or does not say which it has: one could bring text or programs of your own machine into a mark. The names are kept: in the raw reply, in `yardstick`'s answer lines, and in `replay`'s steps.
  `replay`'s own files have changed, so one begun before cannot go on (exit 28).
- 25 December 2026 (model-bench's Request 24): new `mark lists`: the lists that models named, marked against a key: the share of the true items each run found, each false item, and whether `"complete"` was rightly said; for each model its lowest, middle and highest run.
  In every verb of `mark`, a file that cannot be opened or is not text in UTF-8 is now a line on stderr, no traceback, and a line of JSON may hold any line separator but a line feed. No earlier mark changes: such a file gave none.
- 25 December 2026 (model-bench's Request 23): `replay` asks for all of a coder's answers of one round together, so that they wait for the card once and its model is loaded once; before, each answer waited for the one before it, and
  then for its own turn, up to 47 minutes for some seconds of work. What a coder is sent has not changed. The seconds to an answer now hold its wait behind the others of its round, so do not compare them with those of an earlier replay; the card's
  seconds can be compared. Each answer's line and `replay table` say how it was asked, and which releases the server had, and from which answer on others. `replay`'s own files have changed, so one begun before cannot go on (exit 28).
- 25 December 2026 (model-bench's Request 10): `round` runs Claude's attempt by server-tools' `server-job`, not as a card job, so that it no longer keeps the card empty and its queue waiting for hours. A run that lost the
  connection goes on with the job that still runs; before, it said to wait for a job that nobody answered. **Before a round with `claude` in MODELS, install a release of server-tools of after 25 December 2026 on the server:** in those before it, starting a `server-job` as root was not safe on a server where models' attempts run.
  Nothing changes for the card's models. The key and the budget are as they were.
- 25 December 2026: **`mark lists` marked a draft where an answer's last list could not be read** (cut at its `max_tokens`, or a comma too many), and did not say so. Such an answer now names nothing and is listed.
  Figures made before: run the command again on the same files; only answers that "To look at" named as "read among other words" or "in a code fence" can change. A key that holds a question twice is now refused.
- 25 December 2026, `round` with `claude`: **two relays could answer one attempt, and each turn was then paid for twice** (round stopped by a TERM and run again, or typed twice). One run at a time now works in a WORK folder, round ends its relay when
  it is asked to end, and a relay counts every cost in its log. round also says at once when its relay ends, and begins it again after a lost connection. Claude's last answer is kept, and a question that comes again word for word is answered from there; a request the attempt gave up on is not asked. `round --dry-run` tries the relay too, so with `claude` it needs the key. `attempt-report` says that it is not for a blind marker.
  The time in which nobody answered is taken off the attempt's clock (**on the server from the next release installed there**; until then it counts against MINUTES, as before). `LIMIT` over 24 hours is refused with the settings.
- 28 December 2026, `replay`: **a coder can be asked with thinking on** (`THINK_NAME=on` in `replay.conf`, `off` to say the
  opposite) **and with more room** (`MAX_TOKENS_NAME=32000`). `replay table` says for each coder how it was asked. `replay`'s own
  files have changed, so a replay begun before cannot go on (exit 28).
- 28 December 2026, `round` and `replay`: **one service file that card cannot use no longer stops everything**: the
  models that can be used run, and only a wanted model that cannot is refused, with why. `replay`'s own files have
  changed, so a replay begun before cannot go on (exit 28).
- 28 December 2026, `round`: **a link or a closed folder a model leaves in its folder no longer keeps its attempt on
  the server.** Only plain files are brought home, closed folders are opened, and of two names that differ only in
  capitals one is brought (a name in `FILES` first); what is left is named, and goes with the round's folder. `round`
  now also uses server-tools' `server-run`.
- 28 December 2026, `attempt`, `claude-relay`: **a sandbox that cannot be made is refused before the first turn**
  (`attempt`, exit 5: it reaches a server with the next install); **the relay ends at once on what `server-run`
  refuses** (exit 22; `round` does not begin it again); **an answer whose cost cannot be known stops the relay** (exit 5).
- 28 December 2026, `replay`: **each answer's seconds are its own**, though asked with others; a stop says how many of the
  coder's jobs may still stand in the card's queue and how to take them off; `--dry-run` says how far
  `CARD_SECONDS_CEILING` can be passed. `attempt-report` says where a model was told of cuts only since a resume, and
  `attempt` logs every word it sends, so a resumed attempt asks the same.
- 30 December 2026, `exam`: **a link that an attempt left in a folder it had closed no longer changes the mode of the file it leads to**
  (before, that file became readable by every account of the machine), and an attempt that closes a folder altogether no longer loses
  its marking. Raw output files are bounded: the first 8 MiB and the last 2 MiB are kept, and what was left out is said there.
  The marking code has changed: `exam on-server` refuses (exit 25) until this release is installed on the server.
- 30 December 2026, `attempt`: a command that prints without end no longer fills the server's memory. What the model is told is as before.
- 30 December 2026, `exam`, `replay`: a scratch folder that cannot be removed no longer loses the marking. It is named on stderr, the results are kept and the exit is 7. A link, a named pipe or a file over 64 MiB left where the outcomes go counts as a run that did not finish; `attempt` neither edits nor compares a file that big.
- 31 December 2026 (not in the shared checkout until gardener has read it): four mends to `round`, `claude-relay`, `attempt` and `exam on-server`.
  A settings file you name with `--settings` must be there: before, a wrong name meant "all defaults", with no check of the checkers' versions.
  `claude-relay`'s budget now counts a turn that was cut at the most it may cost, and a `usage` must give both cache counts. A log whose last
  line was cut can be carried on. `round` stopped while a card's model runs says that the job goes on and how to take it off.
  And `attempt` opens its folder again before the end's checks: a model that had closed it (`chmod`) was logged as having changed the given files.
- 31 December 2026, later (not in the shared checkout either), `claude-relay` and `round`: a key with a line end or a space is refused and
  never shown; an HTTP 5xx counts at the turn's most; a turn that could pass the budget is not asked, so the budget is a ceiling; a budget
  or a price of `nan` or `inf` is refused; the line `round` prints when it is stopped names its job on the card.
- 31 December 2026, later (not in the shared checkout either), `mark` and `yardstick`: an answer that came with a result is kept, with its
  cost, though claude then exited 1 or hung. A marker cut at its length limit is said, and `mark run` exits 6. `yardstick` stops at the second
  failure in a row. `mark run` looks for `--out`'s folder before it asks. `mark sheets` writes the key first and leaves nothing if it cannot
  write all. A key or a `--work` folder that lies inside `--out` through a link is refused (`round`, `mark sheets`; `attempt --handover` in
  `--dir` too). A file that cannot be written is one line, exit 2, in `mark`, `yardstick`, `round` and `attempt-report`.
- 1 January 2027 (not in the shared checkout until gardener has read it). **What a mark says has changed in places.** `exam`: a run that
  hangs or records nothing is run once more before it counts; a fault that hangs twice is said apart (`1 hung`, in the table too); a test
  marked `expectedFailure` counts as skipped, not passed. `round` refuses (exit 30) to go on under other settings, task or given files.
  `replay` refuses a task that begins with a note (`<!--`) and a hand-made tree with a link that leads out. One looping marker answer no
  longer loses the other sheets' marks. `yardstick` goes on after a cut answers file. `exam faults` takes a program that is not UTF-8 and passes
  over an attempt with none. Diffs (`letter --diff`, `replay diffs`, form fixes) say when a last line has no line end. `mark tally` refuses
  `--earlier-key` without `--earlier-marks`; `mark sheets` says when an answer it letters was cut. Ctrl-\\ ends a run like Ctrl-C, and `exam`
  then says so in a line. A `receive`, `letter`, `round` or `on-server` cut half-way can be run again. A line given to be typed names the
  settings and the server. The marking code has changed: `exam on-server` refuses (exit 25) until this release is installed on the server.
- 1 January 2027, later (not in the shared checkout yet). Three mends. `yardstick`: one run at a time for one `--out`; a second is refused (exit 32).
  `exam run`, `faults` and `prove`: a run that did not come to its end and did at its second try is said in a line and kept in `summary.json`
  (`run_again`, `baseline_run_again`). `round`: a model with no answer at home may be taken out with its letter, or one added. The marking code
  has changed: `exam on-server` refuses (exit 25) until this release is installed on the server.
- 1 January 2027, afternoon. `round`: with `review.md` in the round folder each model has a second pass, from its first answer's files, on the
  task and the review, and both answers are lettered (LETTERS then gives two for each model). No new install on the server.
- 2 January 2027, later. `replay table`: "when the given tests passed" names the first answer they passed with, also in a task with a review
  (before, such a task said "after 1 mend" where the first answer passed). Of a coder's thinking it says what was sent, such as
  `reasoning_effort=high`, and "not known" where nothing says; `--json`'s `thinking` holds the same. Only the table changed: a replay that is
  under way goes on. A table printed before this may be wrong in both: print it again.
- 2 January 2027. `replay`: a task may have a `review.md`. Each maker then has exactly one mend with it, whether its answer passes or not
  ("A written review, then one mend"); `replay table` shows the answer as first given and after the review. A replay without one is as before. No
  new install on the server.
- 1 January 2027, afternoon, later (not in the shared checkout yet). Four small mends. `round` passes over a `.DS_Store` in `given/` (before, it was sent
  to the model as a given file, and one that appeared between two runs gave exit 30), and goes on in a `--work` folder where a cut run left only a
  half-written `round.json.new`. `mark sheets` says "cut" only where the last line for an answer was cut. `exam faults` says of a fault that hung
  twice that it is "not counted as caught".

## Contributing

Dev tools go in a `.venv/` here: `python3 -m venv .venv && .venv/bin/pip install -r
requirements-dev.txt`. Every change starts with a failing test.
