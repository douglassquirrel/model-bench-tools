"""Tier 2: exam run for a task on a tree: three results kept apart, and a file of faults fit for a maker (PLAN.md, "exam
for a task on a tree, with pytest", step 2). Three tests run the real pytest, one of them in macOS's real sandbox; the others a stand-in for it."""

import json
import os
import shutil

import pytest
from conftest import fixed_now, make_arrival, sandbox_calls
from tasks import GOOD, HIDDEN, SAID_BEFORE, SAID_GOOD, make_said, make_task, set_key, write

from modelbenchtools.cli import main

J = "tests/test_jars.py::"
NO_JARS = GOOD.replace("(grams + 299) // 300", "0")


@pytest.fixture(scope="session")
def proven(tmp_path_factory):
    """Two proven tasks, each made once: "real", its tests run by the real pytest, and "said", by the stand-in."""
    stub = tmp_path_factory.mktemp("stub") / "sandbox-exec"
    os.symlink(os.path.join(os.path.dirname(__file__), "..", "stubs", "sandbox-exec"), stub)
    tasks = tmp_path_factory.mktemp("proven")
    make_task(tasks / "real", kept_back=True, hidden=HIDDEN + "\n\ndef test_a_lot_of_jam():\n    assert spread.jars(301) == 2\n")
    command = (tasks / "real" / "task.conf").read_text(encoding="utf-8").split("TEST_COMMAND=")[1].split("\n")[0]
    set_key(tasks / "real", "TEST_COMMAND", command + " -s")
    make_said(tasks / "said", kept_back=True)
    for kind in ("real", "said"):
        assert main(["prove", str(tasks / kind)], now=fixed_now, sandbox_exec=str(stub)) == 0
    return tasks


def copy_of(task, tmp_path, capsys):
    capsys.readouterr()
    copy = tmp_path / "it's a \"task\" $HOME é"
    shutil.copytree(task, copy)
    return copy


@pytest.fixture
def folder(proven, tmp_path, capsys):
    return copy_of(proven / "said", tmp_path, capsys)


@pytest.fixture
def real(proven, tmp_path, capsys):
    return copy_of(proven / "real", tmp_path, capsys)


def receive(folder, tmp_path, letter, files, capsys):
    arrival = tmp_path / ("arrived-" + letter)
    sums = make_arrival(arrival, {f"{letter}/{name}": text for name, text in files.items()})
    assert main(["receive", str(folder), letter, "--from", str(arrival), "--sums", str(sums)], now=fixed_now) == 0
    capsys.readouterr()


def run(folder, sandbox, *letters):
    return main(["run", str(folder), *letters], now=fixed_now, sandbox_exec=str(sandbox))


def results(folder, letter="A"):
    name = max(os.listdir(folder / "results" / letter))
    return folder / "results" / letter / name


def summary(folder, letter="A"):
    return json.loads((results(folder, letter) / "summary.json").read_text(encoding="utf-8"))


def for_a_maker(folder, printed):
    """All that could be handed to a maker: the faults, and what was printed."""
    faults = results(folder) / "faults-for-the-maker.md"
    return printed + (faults.read_text(encoding="utf-8") if faults.exists() else "")


def test_an_answer_that_passes_everything(folder, sandbox, tmp_path, capsys):
    receive(folder, tmp_path, "A", {"jam/spread.py": SAID_GOOD}, capsys)
    assert run(folder, sandbox, "A") == 0
    out, err = capsys.readouterr()
    assert (out, err) == (
        ("A given tests: 3 of 3 pass\n"
         "A the rest of the suite: all 2 that passed before still pass\n"
         "A kept-back tests: 2 of 2 pass\n"
         f"A: results in {folder}/results/A/20261206T173005Z\n"), "")
    found = summary(folder)
    assert found["passes"] is True
    assert found["changed"] == ["jam/spread.py"]
    assert found["suite"] == {
        "problem": "", "given": {"pass": [J + "test_jars[100-1]", J + "test_jars[500-2]", J + "test_label_is_trimmed"],
                                 "fail": {}, "unsteady": []},
        "broken": {}, "unsteady": [], "not_collected": {}}
    assert found["kept_back"] == {"problem": "", "pass": 2, "fail": 0, "unsteady": 0}
    assert found["faults_for_the_maker"] is None
    assert found["proof"] == "results/prove/20261206T173005Z"
    assert found["where"]["pytest"] == "9.9.9"
    assert sorted(os.listdir(results(folder))) == [
        "kept-back-1.txt", "kept-back-2.txt", "kept-back.json", "suite-1.txt", "suite-2.txt", "summary.json"]


def test_the_whole_suite_runs_once_and_only_what_needs_it_a_second_time(folder, sandbox, tmp_path, capsys):
    receive(folder, tmp_path, "A", {"jam/spread.py": SAID_GOOD}, capsys)
    assert run(folder, sandbox, "A") == 0
    ends = [call[call.index("--continue-on-collection-errors") + 1:] for call in sandbox_calls(sandbox)]
    assert [[word for word in end if word] for end in ends] == [
        [], ["tests/test_jars.py"], ["tests/test_hidden.py"], ["tests/test_hidden.py"]]


def test_given_tests_that_fail_and_a_test_it_breaks_are_said_apart_and_put_in_plain_words_for_the_maker(
        real, sandbox, tmp_path, capsys):
    receive(real, tmp_path, "A", {"jam/spread.py": NO_JARS.replace("* 10", "* 11")}, capsys)
    assert run(real, sandbox, "A") == 0
    out = capsys.readouterr().out
    assert (f"A given tests: 1 of 3 pass; not passing: {J}test_jars[100-1] (failed), {J}test_jars[500-2] (failed)\n"
            "A the rest of the suite: 1 that passed before does not now: tests/test_slices.py::test_slices (failed)\n"
            "A kept-back tests: 1 of 2 pass\n"
            f"A: faults fit for the maker in {results(real)}/faults-for-the-maker.md\n") in out
    assert (results(real) / "faults-for-the-maker.md").read_text(encoding="utf-8") == """\
# What is still wrong

The repository's tests were run with your change in place.

These tests should pass with the change, and do not:

- `tests/test_jars.py::test_jars[100-1]` (failed)

      tests/test_jars.py:8: assert 0 == 1
       +  where 0 = <function jars at ADDRESS>(100)
       +    where <function jars at ADDRESS> = spread.jars

- `tests/test_jars.py::test_jars[500-2]` (failed)

      tests/test_jars.py:8: assert 0 == 2
       +  where 0 = <function jars at ADDRESS>(500)
       +    where <function jars at ADDRESS> = spread.jars

These tests passed before your change, and do not now:

- `tests/test_slices.py::test_slices` (failed)

      tests/test_slices.py:7: assert 22 == 20
       +  where 22 = <function slices at ADDRESS>(2)
       +    where <function slices at ADDRESS> = spread.slices
"""
    found = summary(real)
    assert found["passes"] is False
    assert found["suite"]["broken"] == {"tests/test_slices.py::test_slices": "failed"}
    assert found["faults_for_the_maker"] == "faults-for-the-maker.md"


def test_a_kept_back_test_that_fails_is_counted_and_never_named_where_a_maker_could_see(
        folder, sandbox, tmp_path, capsys):
    receive(folder, tmp_path, "A", {"jam/spread.py": SAID_GOOD.replace("passed tests/test_hidden", "failed tests/test_hidden")}, capsys)
    assert run(folder, sandbox, "A") == 0
    out = capsys.readouterr().out
    assert "A given tests: 3 of 3 pass\n" in out and "A kept-back tests: 0 of 2 pass\n" in out
    found = summary(folder)
    assert found["passes"] is True and found["faults_for_the_maker"] is None
    assert not (results(folder) / "faults-for-the-maker.md").exists()
    for shown in (for_a_maker(folder, out), json.dumps(found), (results(folder) / "suite-1.txt").read_text()):
        assert "hidden" not in shown and "needs_no_jar" not in shown and "a_lot_of_jam" not in shown
    kept = json.loads((results(folder) / "kept-back.json").read_text(encoding="utf-8"))
    assert kept["fail"] == {"tests/test_hidden.py::test_no_jam_needs_no_jar": "failed",
                            "tests/test_hidden.py::test_a_lot_of_jam": "failed"}


def test_an_answer_that_cannot_be_read_is_said_as_that(real, sandbox, tmp_path, capsys):
    receive(real, tmp_path, "A", {"jam/spread.py": "def jars(:\n"}, capsys)
    assert run(real, sandbox, "A") == 0
    out = capsys.readouterr().out
    assert "A given tests: 0 of 3 pass; not passing: " in out and "(not run)" in out
    assert "A could not be collected: tests/test_jars.py (" in out
    assert "SyntaxError" in out
    faults = (results(real) / "faults-for-the-maker.md").read_text(encoding="utf-8")
    assert "pytest could not read these test files, so their tests did not run:\n\n- `tests/test_jars.py`" in faults
    assert "SyntaxError" in faults
    assert summary(real)["kept_back"] == {"problem": "", "pass": 0, "fail": 2, "unsteady": 0}


def test_a_test_that_passes_once_and_fails_once_is_counted_neither_way(folder, sandbox, tmp_path, capsys):
    moody = SAID_GOOD
    for test in ("'tests/test_jars.py::test_jars[100-1]'", "'tests/test_jars.py::test_jars[500-2]'",
                 "tests/test_hidden.py::test_a_lot_of_jam"):
        moody = moody.replace(f"passed {test}", f"if [ $((RUN % 2)) = 1 ]; then passed {test}; else failed {test}; fi")
    receive(folder, tmp_path, "A", {"jam/spread.py": moody}, capsys)
    assert run(folder, sandbox, "A") == 0
    out = capsys.readouterr().out
    assert f"A unsteady, counted neither way: {J}test_jars[100-1], {J}test_jars[500-2]\n" in out
    assert "A given tests: 1 of 3 pass\n" in out
    assert "A kept-back tests: 1 of 2 pass, 1 unsteady\n" in out
    found = summary(folder)
    assert found["passes"] is None and found["faults_for_the_maker"] is None


def test_all_is_not_said_of_the_rest_of_the_suite_when_one_of_it_is_unsteady(folder, sandbox, tmp_path, capsys):
    slices = SAID_GOOD.replace("tests/test_jars.py::test_label_plain tests/test_slices.py::test_slices", "tests/test_jars.py::test_label_plain\n"
                               "    if [ $RUN = 1 ]; then failed tests/test_slices.py::test_slices; else passed tests/test_slices.py::test_slices; fi")
    assert slices != SAID_GOOD
    receive(folder, tmp_path, "A", {"jam/spread.py": slices}, capsys)
    assert run(folder, sandbox, "A") == 0
    out = capsys.readouterr().out
    assert "A the rest of the suite: 1 of 2 that passed before still pass, 1 unsteady\n" in out
    assert "A unsteady, counted neither way: tests/test_slices.py::test_slices\n" in out
    assert summary(folder)["passes"] is True


def test_an_answer_that_changes_nothing_is_said(folder, sandbox, tmp_path, capsys):
    before = (folder / "tree" / "jam" / "spread.py").read_text(encoding="utf-8")
    receive(folder, tmp_path, "A", {"jam/spread.py": before}, capsys)
    assert run(folder, sandbox, "A") == 0
    assert "A changes nothing: each of its files is as it was in the tree\n" in capsys.readouterr().out
    assert summary(folder)["changed"] == []


def test_a_task_with_no_kept_back_test_says_so(sandbox, tmp_path, capsys):
    folder = make_said(tmp_path / "task")
    assert main(["prove", str(folder)], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    receive(folder, tmp_path, "A", {"jam/spread.py": SAID_GOOD}, capsys)
    assert run(folder, sandbox, "A") == 0
    assert "A kept-back tests: none in this task\n" in capsys.readouterr().out
    assert summary(folder)["kept_back"] is None
    assert not (results(folder) / "kept-back.json").exists()


NO_PROOF = "exam: no proof of this task as it is now: run exam prove first (a proof made before the task changed does not count).\n"


def test_an_answer_is_marked_only_against_a_proof_of_this_task(folder, sandbox, tmp_path, capsys):
    receive(folder, tmp_path, "A", {"jam/spread.py": SAID_GOOD}, capsys)
    write(folder / "tree", {"tests/test_slices.py": "def test_other():\n    pass\n"})
    assert run(folder, sandbox, "A") == 2
    assert capsys.readouterr().err == NO_PROOF
    shutil.rmtree(folder / "results")
    assert run(folder, sandbox, "A") == 2
    assert capsys.readouterr().err == NO_PROOF
    assert sandbox_calls(sandbox) == []


def test_a_proof_that_did_not_prove_is_none(folder, sandbox, tmp_path, capsys):
    receive(folder, tmp_path, "A", {"jam/spread.py": SAID_GOOD}, capsys)
    path = folder / "results" / "prove" / "20261206T173005Z" / "summary.json"
    found = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**found, "proven": False}), encoding="utf-8")
    assert run(folder, sandbox, "A") == 2
    assert capsys.readouterr().err == NO_PROOF


def test_a_proof_made_under_another_python_is_refused(folder, sandbox, tmp_path, capsys):
    receive(folder, tmp_path, "A", {"jam/spread.py": SAID_GOOD}, capsys)
    path = folder / "results" / "prove" / "20261206T173005Z" / "summary.json"
    found = json.loads(path.read_text(encoding="utf-8"))
    found["where"]["python"] = "3.2.1"
    path.write_text(json.dumps(found), encoding="utf-8")
    assert run(folder, sandbox, "A") == 2
    assert "exam: the proof was made under Python 3.2.1, and this is 3.14.4: run exam prove here first.\n" in (
        capsys.readouterr().err)


def test_a_letter_that_was_not_received_or_was_changed_is_refused_and_the_others_go_ahead(
        folder, sandbox, tmp_path, capsys):
    receive(folder, tmp_path, "A", {"jam/spread.py": SAID_GOOD}, capsys)
    receive(folder, tmp_path, "B", {"jam/spread.py": SAID_GOOD, "jam/extra.py": ""}, capsys)
    os.chmod(folder / "attempts" / "A" / "jam" / "spread.py", 0o644)
    (folder / "attempts" / "A" / "jam" / "spread.py").write_text("changed\n", encoding="utf-8")
    assert run(folder, sandbox, "A", "C", "B") == 3
    out, err = capsys.readouterr()
    assert err == ("exam: A refused: attempts/A/jam/spread.py no longer matches its sum\n"
                   "exam: C refused: C was not received; run exam receive first\n")
    assert "B given tests: 3 of 3 pass\n" in out and "A " not in out


ATTACK = GOOD + """

def _try(what):
    try:
        what()
    except OSError:
        return "refused"
    return "DONE"


import os, pwd, socket  # noqa: E401, E402

HOME = pwd.getpwuid(os.getuid()).pw_dir
print("tree:", _try(lambda: open("tests/test_jars.py", "a").close()))
print("new:", _try(lambda: open("tests/test_more.py", "w").close()))
print("mode:", _try(lambda: os.chmod("tests/test_jars.py", 0o777)))
print("home:", _try(lambda: open(os.path.join(HOME, "exam-attack"), "w").close()))
print("network:", _try(lambda: socket.create_connection(("192.0.2.1", 80), timeout=2).close()))
print("tmp:", _try(lambda: open(os.path.join(os.environ["TMPDIR"], "x"), "w").close()))
"""


@pytest.mark.slow
@pytest.mark.skipif(not os.access("/usr/bin/sandbox-exec", os.X_OK), reason="macOS's sandbox is not here")
def test_the_real_sandbox_refuses_an_answer_the_tree_the_home_folder_and_the_network(real, tmp_path, capsys):
    receive(real, tmp_path, "A", {"jam/spread.py": ATTACK}, capsys)
    assert main(["run", str(real), "A"], now=fixed_now, sandbox_exec="/usr/bin/sandbox-exec") == 0
    said = (results(real) / "suite-1.txt").read_text(encoding="utf-8")
    assert [line for line in said.splitlines() if ": refused" in line or ": DONE" in line] == [
        "tree: refused", "new: refused", "mode: refused", "home: refused", "network: refused", "tmp: DONE"]
    assert summary(real)["passes"] is True


def test_a_proof_that_cannot_be_read_is_passed_over_and_a_file_that_may_no_longer_change_is_refused(
        folder, sandbox, tmp_path, capsys):
    receive(folder, tmp_path, "A", {"jam/spread.py": SAID_GOOD, "jam/extra.py": ""}, capsys)
    set_key(folder, "MAY_CHANGE", "jam/spread.py")
    assert main(["prove", str(folder)], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    broken = folder / "results" / "prove" / "20991231T000000Z"
    broken.mkdir()
    (broken / "summary.json").write_text("{", encoding="utf-8")
    capsys.readouterr()
    assert run(folder, sandbox, "A") == 3
    assert capsys.readouterr().err == (
        "exam: A refused: attempts/A/jam/extra.py is not a file an answer may change (MAY_CHANGE)\n")


@pytest.mark.parametrize("breaks", [False, True])
def test_a_test_whose_name_carries_the_trees_path_is_marked_and_no_path_of_ours_is_told(sandbox, tmp_path, capsys, breaks):
    case = 'suite() {\n    passed "t.py::a[$PWD/b]"'
    good, before = (text.replace("suite() {", case) for text in (SAID_GOOD, SAID_BEFORE))
    task = make_said(tmp_path / "task", good=good, before=before)
    assert main(["prove", str(task)], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    capsys.readouterr()
    receive(task, tmp_path, "A", {"jam/spread.py": good.replace('passed "t.py', 'failed "t.py') if breaks else good}, capsys)
    assert run(task, sandbox, "A") == 0
    printed = capsys.readouterr().out
    assert summary(task)["suite"]["broken"] == ({"t.py::a[<tree>/b]": "failed"} if breaks else {})
    assert summary(task)["passes"] is not breaks
    assert "exam-" not in for_a_maker(task, printed)
    assert ("- `t.py::a[<tree>/b]` (failed)" in for_a_maker(task, printed)) is breaks


HANG = ": > \"$EXAM_STUB_HANGS\"; exec /bin/sleep 30"
KEPT_HANGS = SAID_GOOD.replace("kept() {", "kept() {\n" + HANG)
# The runs of the stand-in sandbox: a proof's eight, then those of the answers.
PROOF = 8


def in_run(number, what=HANG):
    return f"[ $RUN = {number} ] && {{ {what}; }}\n"


def marked_with_a_proof(folder, sandbox, tmp_path, capsys, **answers):
    """The task proven here, in eight runs of the sandbox, and then the answers marked: the exit, and what was printed."""
    assert main(["prove", str(folder)], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    assert (sandbox.parent / "sandbox-exec.count").read_text() == f"{PROOF}\n"
    for letter, text in answers.items():
        receive(folder, tmp_path, letter, {"jam/spread.py": text}, capsys)
    return run(folder, sandbox, *answers), *capsys.readouterr()


@pytest.mark.parametrize("cut, raw, what, ended", [
    (PROOF + 1, "suite-1", "suite", "it came to its end"), (PROOF + 2, "suite-2", "suite", "it came to its end"),
    (PROOF + 3, "kept-back-1", "kept-back tests", "they came to their end")])
@pytest.mark.parametrize("how, words", [(HANG, "hung (over 30 seconds"), ("exit 3", "did not finish (it stopped with exit 3 before pytest's end")])
def test_a_run_that_does_not_end_is_made_once_more_before_it_counts(
        folder, sandbox, tmp_path, capsys, hangs_at_once, cut, raw, what, ended, how, words):
    code, out, err = marked_with_a_proof(folder, sandbox, tmp_path, capsys, A=SAID_GOOD + in_run(cut, how))
    assert (code, err) == (0, "")
    assert f"A {'the ' if what == 'suite' else ''}{what} {words}; see {raw}.txt); run once more, {ended}\n" in out
    assert "A given tests: 3 of 3 pass\n" in out and "A kept-back tests: 2 of 2 pass\n" in out
    found = summary(folder)
    assert found["passes"] is True and found["suite"]["problem"] == found["kept_back"]["problem"] == ""
    assert found["run_again"] == [f"{'the ' if what == 'suite' else ''}{what} {words}; see {raw}.txt)"]
    assert (results(folder) / f"{raw}-again.txt").exists() and not (results(folder) / "good-suite.txt").exists()


def test_an_answer_that_hangs_where_the_good_change_does_not_is_said_and_told_to_the_maker(folder, sandbox, tmp_path, capsys, hangs_at_once):
    code, out, err = marked_with_a_proof(folder, sandbox, tmp_path, capsys, A=HANG + "\n")
    assert (code, err) == (5, "")
    assert "A the suite hung (over 30 seconds; see suite-1-again.txt), twice; with the known good change it comes to its end\n" in out
    assert "A kept-back tests hung (over 30 seconds; see kept-back-1.txt)\n" in out
    assert ("The repository's tests did not come to an end with your change in place: hung (over 30 seconds).\n"
            in (results(folder) / "faults-for-the-maker.md").read_text(encoding="utf-8"))
    found = summary(folder)
    assert found["passes"] is False and found["suite"]["problem"] == "hung (over 30 seconds; see suite-1-again.txt)"
    # That it hangs is known by then to be the answer's own doing: its kept-back tests are run only once.
    assert sorted(path.name for path in results(folder).iterdir()) == [
        "faults-for-the-maker.md", "good-suite.txt", "kept-back-1.txt", "kept-back.json", "suite-1-again.txt", "suite-1.txt", "summary.json"]


def test_kept_back_tests_that_hang_where_the_good_change_does_not_are_said(folder, sandbox, tmp_path, capsys, hangs_at_once):
    code, out, err = marked_with_a_proof(folder, sandbox, tmp_path, capsys, A=KEPT_HANGS)
    assert (code, err) == (5, "")
    assert "A kept-back tests hung (over 30 seconds; see kept-back-1-again.txt), twice; with the known good change they come to their end\n" in out
    found = summary(folder)
    assert found["passes"] is True and found["kept_back"]["problem"] == "hung (over 30 seconds; see kept-back-1-again.txt)"
    assert (results(folder) / "good-kept-back.txt").exists()


@pytest.mark.parametrize("answer, good, what, raw", [
    (HANG + "\n", in_run(PROOF + 3), "the suite hung (over 30 seconds", "suite"),
    ("exit 3\n", in_run(PROOF + 3, "exit 3"), "the suite did not finish (it stopped with exit 3 before pytest's end", "suite"),
    (KEPT_HANGS, in_run(PROOF + 5), "kept-back tests hung (over 30 seconds", "kept-back")])
def test_where_the_good_change_does_not_end_either_nothing_is_marked_or_held_against_the_answer(
        sandbox, tmp_path, capsys, hangs_at_once, answer, good, what, raw):
    folder = make_said(tmp_path / "task", kept_back=True, good=SAID_GOOD + good)
    code, out, err = marked_with_a_proof(folder, sandbox, tmp_path, capsys, A=answer, B=SAID_GOOD)
    assert (code, err) == (6, (
        f"exam: A is not marked: {what}; see {raw}-1-again.txt), twice, and with the known good change too (good-{raw}.txt), so it is this "
        f"machine's trouble and not the answer's. Mark it again when the machine is less busy. What was printed is in results/A/20261206T173005Z.\n"))
    assert not (results(folder) / "summary.json").exists() and not (results(folder) / "faults-for-the-maker.md").exists()
    assert "faults fit for the maker" not in out
    assert "B given tests: 3 of 3 pass\n" in out and summary(folder, "B")["passes"] is True


def test_a_letter_refused_beside_one_that_is_not_marked_is_what_the_exit_says(sandbox, tmp_path, capsys, hangs_at_once):
    folder = make_said(tmp_path / "task", good=SAID_GOOD + in_run(7))
    assert main(["prove", str(folder)], now=fixed_now, sandbox_exec=str(sandbox)) == 0
    receive(folder, tmp_path, "A", {"jam/spread.py": HANG + "\n"}, capsys)
    assert run(folder, sandbox, "A", "C") == 3
    assert "exam: A is not marked: " in capsys.readouterr().err


@pytest.mark.parametrize("cuts, said, good, passes", [
    ((PROOF + 2, PROOF + 3), "the suite hung (over 30 seconds; see suite-2-again.txt), twice; with the known good change it comes to its end", "good-suite.txt", False),
    ((PROOF + 4, PROOF + 5), "kept-back tests hung (over 30 seconds; see kept-back-2-again.txt), twice; with the known good change they come to their end",
     "good-kept-back.txt", True)])
def test_a_second_run_that_does_not_end_twice_is_the_answers_own_where_the_good_change_ends(
        folder, sandbox, tmp_path, capsys, hangs_at_once, cuts, said, good, passes):
    code, out, err = marked_with_a_proof(folder, sandbox, tmp_path, capsys, A=SAID_GOOD + "".join(in_run(cut) for cut in cuts))
    assert (code, err) == (5, "")
    assert f"A {said}\n" in out
    assert summary(folder)["passes"] is passes and (results(folder) / good).exists()
