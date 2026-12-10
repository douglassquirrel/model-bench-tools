"""Tier 2: letter, run in-process (PLAN.md, "letter"). The attempts are invented here."""

import json
import os

import pytest
from conftest import sha256

from modelbenchtools.letter import main

PROGRAM = "#!/bin/sh\necho invented attempt {n}\n"


@pytest.fixture
def round_(tmp_path):
    """Two invented attempts, an empty out folder and a keys folder beside it."""
    sources = []
    for n, name in enumerate(["alpha-model", "beta-model"], start=1):
        folder = tmp_path / "round" / name
        folder.mkdir(parents=True)
        (folder / "prog").write_text(PROGRAM.format(n=n), encoding="utf-8")
        os.chmod(folder / "prog", 0o755)
        (folder / "DIARY.md").write_text(f"# diary {n}\n", encoding="utf-8")
        sources.append(folder)
    (tmp_path / "out").mkdir()
    (tmp_path / "keys").mkdir()
    return tmp_path, sources


def arguments(tmp_path, sources, *more):
    return [*map(str, sources), "--letters", "G", "H", "--files", "prog", "DIARY.md",
            "--out", str(tmp_path / "out"), "--sums", str(tmp_path / "out" / "SUMS-G-H.txt"),
            "--key", str(tmp_path / "keys" / "key-G-H.json"), *more]


def reverse(items):
    items.reverse()


def test_letters_each_attempt_and_writes_the_sums_and_the_key(round_, capsys):
    tmp_path, (alpha, beta) = round_
    assert main(arguments(tmp_path, [alpha, beta]), shuffle=reverse) == 0
    out = tmp_path / "out"
    assert (out / "G" / "prog").read_text() == PROGRAM.format(n=2)
    assert (out / "H" / "prog").read_text() == PROGRAM.format(n=1)
    assert (out / "G" / "DIARY.md").read_text() == "# diary 2\n"
    assert sorted(os.listdir(out)) == ["G", "H", "SUMS-G-H.txt"]
    assert (out / "SUMS-G-H.txt").read_text() == "".join(
        f"{sha256(out / letter / name)}  {letter}/{name}\n"
        for letter in "GH" for name in ("prog", "DIARY.md"))
    key = json.loads((tmp_path / "keys" / "key-G-H.json").read_text())
    assert key == {"G": str(beta), "H": str(alpha)}
    printed = capsys.readouterr().out
    assert printed == (f"lettered G and H into {out}; key written to "
                       f"{tmp_path / 'keys' / 'key-G-H.json'} (not shown)\n"
                       + (out / "SUMS-G-H.txt").read_text())


def test_draws_the_letters_with_the_systems_random_source(round_, monkeypatch):
    from modelbenchtools import letter

    drawn = []

    class FakeSystemRandom:
        def shuffle(self, items):
            drawn.append(list(items))
            items.reverse()

    monkeypatch.setattr(letter.random, "SystemRandom", FakeSystemRandom)
    tmp_path, (alpha, beta) = round_
    assert letter.main(arguments(tmp_path, [alpha, beta])) == 0
    assert drawn == [[str(alpha), str(beta)]]
    assert json.loads((tmp_path / "keys" / "key-G-H.json").read_text()) == {
        "G": str(beta), "H": str(alpha)}


def test_copies_keep_their_permission_bits_but_not_their_times(round_):
    tmp_path, sources = round_
    for source in sources:
        for name in ("prog", "DIARY.md"):
            os.utime(source / name, (946684800, 946684800))
    assert main(arguments(tmp_path, sources), shuffle=reverse) == 0
    for letter in "GH":
        copy = tmp_path / "out" / letter / "prog"
        assert os.stat(copy).st_mode & 0o777 == 0o755
        assert os.stat(copy).st_mtime != 946684800
        assert os.stat(tmp_path / "out" / letter / "DIARY.md").st_mtime != 946684800


def bad(tmp_path, sources, change):
    """The standard arguments with one change applied (a function of the argument list)."""
    return change(arguments(tmp_path, sources))


def swap(old, new):
    def change(argv):
        at = argv.index(old)
        return argv[:at] + new + argv[at + 1:]
    return change


@pytest.mark.parametrize("change, message", [
    (swap("G", ["g"]), "'g': a LETTER is one or two capital letters, such as A or AB"),
    (swap("G", ["ABC"]), "'ABC': a LETTER is one or two capital letters, such as A or AB"),
    (swap("G", ["H"]), "the letter H is given twice"),
    (swap("H", ["H", "I"]), "2 attempts but 3 letters: give one letter for each attempt"),
    (swap("prog", ["bin/prog"]), ("'bin/prog': give a file's name in the attempt's folder, "
                                  "without /")),
    (swap("prog", ["DIARY.md"]), "the file name DIARY.md is given twice"),
    (lambda argv: argv[:-1] + [argv[argv.index("--out") + 1] + "/key.json"],
     "the key would go out with the attempts: put it outside"),
])
def test_refuses_bad_arguments_and_writes_nothing(round_, capsys, change, message):
    tmp_path, sources = round_
    assert main(bad(tmp_path, sources, change), shuffle=reverse) == 2
    err = capsys.readouterr().err
    assert err.startswith("letter: ")
    assert message in err
    assert os.listdir(tmp_path / "out") == [] and os.listdir(tmp_path / "keys") == []


def test_refuses_the_same_attempt_twice(round_, capsys):
    tmp_path, (alpha, _beta) = round_
    assert main(arguments(tmp_path, [alpha, alpha]), shuffle=reverse) == 2
    assert f"the attempt {alpha} is given twice" in capsys.readouterr().err
    assert os.listdir(tmp_path / "out") == []


@pytest.mark.parametrize("option, what", [("--out", "out"), ("--sums", "sums"),
                                          ("--key", "key")])
def test_refuses_a_folder_that_is_not_there(round_, capsys, option, what):
    tmp_path, sources = round_
    argv = arguments(tmp_path, sources)
    nowhere = tmp_path / "nowhere"
    argv[argv.index(option) + 1] = str(nowhere if option == "--out" else nowhere / "f")
    assert main(argv, shuffle=reverse) == 2
    assert f"no folder at {nowhere}" in capsys.readouterr().err
    assert not nowhere.exists()


def test_missing_options_are_bad_arguments_without_a_traceback(capsys):
    assert main(["somewhere"]) == 2
    err = capsys.readouterr().err
    assert "the following arguments are required: --letters" in err
    assert "Traceback" not in err


@pytest.mark.parametrize("there", ["out/H", "out/SUMS-G-H.txt", "keys/key-G-H.json"])
def test_refuses_to_letter_again_and_changes_nothing(round_, capsys, there):
    tmp_path, sources = round_
    if there == "out/H":
        (tmp_path / there).mkdir()
    else:
        (tmp_path / there).write_text("earlier\n", encoding="utf-8")
    before = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*"))
    assert main(arguments(tmp_path, sources), shuffle=reverse) == 3
    err = capsys.readouterr().err
    assert f"already lettered: nothing done ({tmp_path / there} is there)" in err
    assert sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*")) == before
    if there != "out/H":
        assert (tmp_path / there).read_text() == "earlier\n"


def _remove_folder(beta):
    for name in ("prog", "DIARY.md"):
        (beta / name).unlink()
    beta.rmdir()
    return f"{beta} is not a folder"


def _remove_file(beta):
    (beta / "DIARY.md").unlink()
    return f"{beta}: DIARY.md is missing"


def _folder_in_place(beta):
    (beta / "DIARY.md").unlink()
    (beta / "DIARY.md").mkdir()
    return f"{beta}: DIARY.md is not a plain file"


def _link_in_place(beta):
    (beta / "DIARY.md").unlink()
    (beta / "DIARY.md").symlink_to("/etc/hosts")
    return f"{beta}: DIARY.md is not a plain file"


@pytest.mark.parametrize("spoil", [_remove_folder, _remove_file, _folder_in_place, _link_in_place])
def test_refuses_an_attempt_without_the_named_files(round_, capsys, spoil):
    tmp_path, (alpha, beta) = round_
    message = spoil(beta)
    assert main(arguments(tmp_path, [alpha, beta]), shuffle=reverse) == 4
    err = capsys.readouterr().err
    assert message in err
    assert "Traceback" not in err
    assert os.listdir(tmp_path / "out") == [] and os.listdir(tmp_path / "keys") == []


def test_exact_refuses_an_attempt_holding_anything_else(round_, capsys):
    tmp_path, (alpha, beta) = round_
    (beta / "run.log").write_text("which model ran\n", encoding="utf-8")
    (beta / "cache").mkdir()
    assert main(arguments(tmp_path, [alpha, beta], "--exact"), shuffle=reverse) == 4
    assert f"{beta} holds more than the named files: cache, run.log" in capsys.readouterr().err
    assert os.listdir(tmp_path / "out") == []


def test_without_exact_other_files_are_left_behind(round_):
    tmp_path, (alpha, beta) = round_
    (beta / "run.log").write_text("which model ran\n", encoding="utf-8")
    assert main(arguments(tmp_path, [alpha, beta]), shuffle=reverse) == 0
    assert sorted(os.listdir(tmp_path / "out" / "G")) == ["DIARY.md", "prog"]


def test_a_copy_that_fails_part_way_leaves_nothing_behind(round_, capsys, monkeypatch):
    from modelbenchtools import letter

    real_copy = letter.shutil.copy
    calls = []

    def failing_copy(source, destination):
        calls.append(destination)
        if len(calls) == 3:
            raise OSError(28, "No space left on device")
        return real_copy(source, destination)

    monkeypatch.setattr(letter.shutil, "copy", failing_copy)
    tmp_path, sources = round_
    assert main(arguments(tmp_path, sources), shuffle=reverse) == 5
    err = capsys.readouterr().err
    assert "could not write the lettered attempts (No space left on device)" in err
    assert "what this run wrote is removed" in err
    assert os.listdir(tmp_path / "out") == [] and os.listdir(tmp_path / "keys") == []


def test_a_key_that_cannot_be_written_leaves_nothing_behind(round_, capsys):
    tmp_path, sources = round_
    os.chmod(tmp_path / "keys", 0o500)
    try:
        assert main(arguments(tmp_path, sources), shuffle=reverse) == 5
    finally:
        os.chmod(tmp_path / "keys", 0o700)
    assert "Permission denied" in capsys.readouterr().err
    assert os.listdir(tmp_path / "out") == [] and os.listdir(tmp_path / "keys") == []


def test_dry_run_checks_everything_says_what_it_would_write_and_writes_nothing(round_, capsys):
    tmp_path, sources = round_
    drawn = []
    assert main(arguments(tmp_path, sources, "--dry-run"), shuffle=drawn.append) == 0
    assert capsys.readouterr().out == (
        f"would letter G and H: 2 attempts, 2 files each, into {tmp_path / 'out'}; "
        f"sums to {tmp_path / 'out' / 'SUMS-G-H.txt'}; key to {tmp_path / 'keys' / 'key-G-H.json'}"
        "\n")
    assert drawn == []
    assert os.listdir(tmp_path / "out") == [] and os.listdir(tmp_path / "keys") == []


def test_dry_run_refuses_what_a_real_run_would_refuse(round_, capsys):
    tmp_path, (alpha, beta) = round_
    (beta / "prog").unlink()
    assert main(arguments(tmp_path, [alpha, beta], "--dry-run"), shuffle=reverse) == 4
    assert f"{beta}: prog is missing" in capsys.readouterr().err


def test_three_letters_are_named_in_plain_english(round_, capsys):
    tmp_path, sources = round_
    third = tmp_path / "round" / "gamma-model"
    third.mkdir()
    (third / "prog").write_text(PROGRAM.format(n=3), encoding="utf-8")
    (third / "DIARY.md").write_text("# diary 3\n", encoding="utf-8")
    argv = arguments(tmp_path, [*sources, third])
    argv[argv.index("H") + 1:argv.index("H") + 1] = ["I"]
    assert main(argv, shuffle=reverse) == 0
    assert capsys.readouterr().out.startswith(f"lettered G, H and I into {tmp_path / 'out'};")
    assert (tmp_path / "out" / "G" / "prog").read_text() == PROGRAM.format(n=3)


def test_runs_as_a_program_and_shows_help():
    import subprocess
    import sys

    checkout = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    done = subprocess.run([sys.executable, os.path.join(checkout, "letter"), "--help"],
                          capture_output=True, text=True, cwd="/", check=False)
    assert done.returncode == 0
    assert done.stdout.startswith("usage: letter")
    for option in ("--letters", "--files", "--out", "--sums", "--key", "--exact", "--dry-run"):
        assert option in done.stdout


def _state(folder):
    return sorted((str(p.relative_to(folder)), p.stat().st_mtime_ns, p.stat().st_mode,
                   sha256(p) if p.is_file() else None) for p in folder.rglob("*"))


def test_leaves_every_attempt_exactly_as_it_was(round_):
    tmp_path, sources = round_
    before = [_state(source) for source in sources]
    assert main(arguments(tmp_path, sources), shuffle=reverse) == 0
    assert [_state(source) for source in sources] == before


def test_never_names_an_attempt_in_what_it_prints(round_, capsys):
    tmp_path, sources = round_
    assert main(arguments(tmp_path, sources)) == 0
    printed = capsys.readouterr()
    for text in (printed.out, printed.err):
        assert "alpha-model" not in text and "beta-model" not in text
        assert str(tmp_path / "round") not in text


def test_opens_no_network_connection_and_starts_no_program(round_, monkeypatch):
    import socket
    import subprocess

    def refuse(*_arguments, **_keywords):
        raise AssertionError("letter tried to open a socket or start a program")

    for module, name in ((socket, "socket"), (socket, "create_connection"),
                         (subprocess, "Popen"), (os, "system"), (os, "execv")):
        monkeypatch.setattr(module, name, refuse)
    tmp_path, sources = round_
    assert main(arguments(tmp_path, sources), shuffle=reverse) == 0


ODD = ["it's \"quoted\"", "back\\slash", "$HOME and `x`", "<script>", "café — NFC",
       "café NFD", "with spaces.md"]


def test_odd_file_and_folder_names_are_data(tmp_path, capsys):
    sources = []
    for n, folder_name in enumerate(["$(rm -rf x) 'a'/x</script>", "naïve \"b\""], start=1):
        folder = tmp_path / "round" / folder_name
        folder.mkdir(parents=True)
        for name in ODD:
            (folder / name).write_text(f"{n} {name}\n", encoding="utf-8")
        sources.append(folder)
    (tmp_path / "out").mkdir()
    argv = [*map(str, sources), "--letters", "A", "B", "--files", *ODD,
            "--out", str(tmp_path / "out"), "--sums", str(tmp_path / "sums.txt"),
            "--key", str(tmp_path / "key.json")]
    assert main(argv, shuffle=reverse) == 0
    for name in ODD:
        assert (tmp_path / "out" / "A" / name).read_text(encoding="utf-8") == f"2 {name}\n"
    lines = (tmp_path / "sums.txt").read_text(encoding="utf-8").splitlines()
    assert [line.split("  ", 1)[1] for line in lines] == [f"{x}/{n}" for x in "AB" for n in ODD]
    assert json.loads((tmp_path / "key.json").read_text(encoding="utf-8")) == {
        "A": str(sources[1]), "B": str(sources[0])}


@pytest.mark.parametrize("name", ["two\nlines", "carriage\rreturn"])
def test_refuses_a_file_name_a_sums_line_cannot_hold(round_, capsys, name):
    tmp_path, sources = round_
    argv = arguments(tmp_path, sources)
    argv[argv.index("prog")] = name
    assert main(argv, shuffle=reverse) == 2
    assert f"{name!r}: a file name with a line break cannot go in the sums list" in (
        capsys.readouterr().err)


def test_the_sums_list_is_one_exam_receive_reads(round_):
    from modelbenchtools.sums import read_sums

    tmp_path, sources = round_
    assert main(arguments(tmp_path, sources), shuffle=reverse) == 0
    out = tmp_path / "out"
    assert read_sums(out / "SUMS-G-H.txt") == {
        f"{letter}/{name}": sha256(out / letter / name)
        for letter in "GH" for name in ("prog", "DIARY.md")}


# A round whose letters are set: a mending round (PLAN.md, "letter", open question 18).

def test_fixed_gives_the_letters_in_the_order_given_without_a_draw(round_):
    tmp_path, (alpha, beta) = round_
    drawn = []
    assert main(arguments(tmp_path, [alpha, beta], "--fixed"), shuffle=drawn.append) == 0
    assert drawn == []
    assert (tmp_path / "out" / "G" / "prog").read_text() == PROGRAM.format(n=1)
    assert json.loads((tmp_path / "keys" / "key-G-H.json").read_text()) == {
        "G": str(alpha), "H": str(beta)}


STANDIN = "#!/bin/sh\necho invented stand-in\n"


@pytest.fixture
def mending(tmp_path):
    """K and L already lettered in OUT; two invented attempts that mend them, M and N to be."""
    out = tmp_path / "out"
    for letter, n in (("K", 1), ("L", 2)):
        (out / letter).mkdir(parents=True)
        (out / letter / "prog").write_text(PROGRAM.format(n=n), encoding="utf-8")
        (out / letter / "DIARY.md").write_text(f"# diary {n}\n", encoding="utf-8")
        (out / letter / "standin").write_text(STANDIN, encoding="utf-8")
    sources = []
    for name, n in (("mends-k", 1), ("mends-l", 2)):
        folder = tmp_path / "round2" / name
        folder.mkdir(parents=True)
        (folder / "prog").write_text(PROGRAM.format(n=n) + "echo mended\n", encoding="utf-8")
        (folder / "DIARY.md").write_text(f"# diary {n}\nmended\n", encoding="utf-8")
        (folder / "standin").write_text(STANDIN, encoding="utf-8")
        (folder / "test_mending.py").write_text(f"# invented new tests for {n}\n",
                                                encoding="utf-8")
        sources.append(folder)
    (tmp_path / "keys").mkdir()
    return tmp_path, sources


def mending_arguments(tmp_path, sources, *more):
    return [*map(str, sources), "--letters", "M", "N", "--fixed", "--mends", "K", "L",
            "--files", "prog", "DIARY.md", "standin", "test_mending.py",
            "--out", str(tmp_path / "out"), "--sums", str(tmp_path / "out" / "SUMS-M-N.txt"),
            "--key", str(tmp_path / "keys" / "key-M-N.json"), *more]


def test_mends_letters_a_round_that_mends_earlier_letters(mending, capsys):
    tmp_path, (one, two) = mending
    assert main(mending_arguments(tmp_path, [one, two], "--given", "standin")) == 0
    out = tmp_path / "out"
    assert sorted(os.listdir(out)) == ["K", "L", "M", "N", "SUMS-M-N.txt"]
    assert (out / "N" / "prog").read_text() == PROGRAM.format(n=2) + "echo mended\n"
    assert json.loads((tmp_path / "keys" / "key-M-N.json").read_text()) == {
        "M": str(one), "N": str(two)}


def test_given_refuses_a_given_file_changed_since_the_earlier_letter(mending, capsys):
    tmp_path, (one, two) = mending
    (two / "standin").write_text(STANDIN + "echo changed\n", encoding="utf-8")
    assert main(mending_arguments(tmp_path, [one, two], "--given", "standin")) == 4
    assert "N: standin differs from L/standin; nothing was lettered" in capsys.readouterr().err
    assert sorted(os.listdir(tmp_path / "out")) == ["K", "L"]


def test_mends_refuses_an_earlier_letter_that_is_not_in_out(mending, capsys):
    tmp_path, sources = mending
    argv = mending_arguments(tmp_path, sources)
    argv[argv.index("L")] = "J"
    assert main(argv) == 4
    assert f"J is not lettered in {tmp_path / 'out'}" in capsys.readouterr().err
    assert sorted(os.listdir(tmp_path / "out")) == ["K", "L"]


def test_given_refuses_a_file_the_earlier_letter_does_not_have(mending, capsys):
    tmp_path, sources = mending
    assert main(mending_arguments(tmp_path, sources, "--given", "test_mending.py")) == 4
    assert "M: test_mending.py differs from K/test_mending.py" in capsys.readouterr().err


@pytest.mark.parametrize("change, message", [
    (lambda argv: [a for a in argv if a != "--fixed"], "--mends needs --fixed"),
    (swap("L", ["L", "J"]), "2 letters but 3 earlier letters: give one earlier letter for each"),
    (swap("L", ["l"]), "'l': a LETTER is one or two capital letters, such as A or AB"),
    (swap("L", ["N"]), "N cannot mend itself or another letter of this round"),
    (lambda argv: argv + ["--given", "README.md"], "--given README.md is not among --files"),
    (lambda argv: [a for a in argv if a not in ("--mends", "K", "L")] + ["--given", "standin"],
     "--given needs --mends"),
])
def test_refuses_bad_mending_arguments(mending, capsys, change, message):
    tmp_path, sources = mending
    assert main(change(mending_arguments(tmp_path, sources))) == 2
    assert message in capsys.readouterr().err
    assert sorted(os.listdir(tmp_path / "out")) == ["K", "L"]


def given_list(tmp_path, entries):
    """A sums list of what was given, written beside the round, from {"M/name": path}."""
    path = tmp_path / "given-sums.txt"
    path.write_text("".join(f"{sha256(p)}  {name}\n" for name, p in entries.items()),
                    encoding="utf-8")
    return path


def test_given_sums_accepts_files_that_are_what_was_given(mending):
    tmp_path, (one, two) = mending
    given = given_list(tmp_path, {"M/test_mending.py": one / "test_mending.py",
                                  "N/test_mending.py": two / "test_mending.py"})
    assert main(mending_arguments(tmp_path, [one, two], "--given-sums", str(given))) == 0


def test_given_sums_refuses_a_file_that_is_not_what_was_given(mending, capsys):
    tmp_path, (one, two) = mending
    given = given_list(tmp_path, {"M/test_mending.py": one / "test_mending.py",
                                  "N/test_mending.py": one / "test_mending.py"})
    assert main(mending_arguments(tmp_path, [one, two], "--given-sums", str(given))) == 4
    assert (f"N: test_mending.py is not what was given (its sum in {given}); nothing was "
            "lettered") in capsys.readouterr().err
    assert sorted(os.listdir(tmp_path / "out")) == ["K", "L"]


@pytest.mark.parametrize("listed, message", [
    ("K/test_mending.py", "K/test_mending.py: K is not one of the letters given"),
    ("M/notes.txt", "M/notes.txt: notes.txt is not among --files"),
    ("M/sub/test_mending.py", "M/sub/test_mending.py: sub/test_mending.py is not among --files"),
])
def test_given_sums_refuses_a_path_that_names_no_lettered_file(mending, capsys, listed, message):
    tmp_path, (one, two) = mending
    given = given_list(tmp_path, {listed: one / "test_mending.py"})
    assert main(mending_arguments(tmp_path, [one, two], "--given-sums", str(given))) == 2
    err = capsys.readouterr().err
    assert f"{tmp_path / 'given-sums.txt'}: {message}" in err


def test_given_sums_refuses_a_list_it_cannot_read_or_that_is_not_there(mending, capsys):
    tmp_path, sources = mending
    (tmp_path / "broken.txt").write_text("not a sums line\n", encoding="utf-8")
    assert main(mending_arguments(tmp_path, sources, "--given-sums",
                                  str(tmp_path / "broken.txt"))) == 2
    assert "line 1 is not '<64 hex digits>  <path>'" in capsys.readouterr().err
    assert main(mending_arguments(tmp_path, sources, "--given-sums",
                                  str(tmp_path / "nowhere.txt"))) == 2
    assert f"no list of given files at {tmp_path / 'nowhere.txt'}" in capsys.readouterr().err


def test_given_sums_needs_fixed(round_, capsys):
    tmp_path, sources = round_
    (tmp_path / "given.txt").write_text("", encoding="utf-8")
    assert main(arguments(tmp_path, sources, "--given-sums", str(tmp_path / "given.txt"))) == 2
    assert "--given-sums needs --fixed" in capsys.readouterr().err


def expected_diff(old_path, new_path, old_label, new_label):
    import difflib

    old = old_path.read_text(encoding="utf-8").splitlines(keepends=True)
    new = new_path.read_text(encoding="utf-8").splitlines(keepends=True)
    return "".join(difflib.unified_diff(old, new, old_label, new_label))


def test_diff_writes_a_diff_of_each_named_file_against_the_earlier_letter(mending, capsys):
    tmp_path, sources = mending
    diffs = tmp_path / "out" / "M-N-diffs"
    assert main(mending_arguments(tmp_path, sources, "--diff", "prog", "standin",
                                  "--diffs", str(diffs))) == 0
    out = tmp_path / "out"
    assert sorted(os.listdir(diffs)) == ["K-to-M-prog.diff", "K-to-M-standin.diff",
                                         "L-to-N-prog.diff", "L-to-N-standin.diff"]
    assert (diffs / "L-to-N-prog.diff").read_text() == expected_diff(
        out / "L" / "prog", out / "N" / "prog", "L/prog", "N/prog")
    assert "+echo mended\n" in (diffs / "L-to-N-prog.diff").read_text()
    assert (diffs / "K-to-M-standin.diff").read_text() == ""
    assert capsys.readouterr().out.endswith(f"diffs written to {diffs}\n")


def test_diff_keeps_bytes_that_are_not_utf8(mending):
    tmp_path, sources = mending
    (tmp_path / "out" / "K" / "prog").write_bytes(b"old \xff\n")
    (sources[0] / "prog").write_bytes(b"new \xfe\n")
    diffs = tmp_path / "diffs"
    assert main(mending_arguments(tmp_path, sources, "--diff", "prog",
                                  "--diffs", str(diffs))) == 0
    text = (diffs / "K-to-M-prog.diff").read_bytes()
    assert b"-old \xff\n" in text and b"+new \xfe\n" in text


def test_diff_refuses_diffs_folder_that_is_there_already(mending, capsys):
    tmp_path, sources = mending
    (tmp_path / "diffs").mkdir()
    assert main(mending_arguments(tmp_path, sources, "--diff", "prog",
                                  "--diffs", str(tmp_path / "diffs"))) == 3
    assert f"already lettered: nothing done ({tmp_path / 'diffs'} is there)" in (
        capsys.readouterr().err)
    assert sorted(os.listdir(tmp_path / "out")) == ["K", "L"]


def test_diff_refuses_a_file_the_earlier_letter_does_not_have(mending, capsys):
    tmp_path, sources = mending
    assert main(mending_arguments(tmp_path, sources, "--diff", "test_mending.py",
                                  "--diffs", str(tmp_path / "diffs"))) == 4
    assert "K has no test_mending.py to diff against" in capsys.readouterr().err
    assert not (tmp_path / "diffs").exists()


@pytest.mark.parametrize("more, message", [
    (["--diff", "prog"], "--diff needs --diffs, the folder to write the diffs in"),
    (["--diffs", "DIFFS"], "--diffs needs --diff, the files to diff"),
    (["--diff", "README.md", "--diffs", "DIFFS"], "--diff README.md is not among --files"),
    (["--diff", "prog", "--diffs", "NOWHERE/diffs"], "no folder at NOWHERE"),
])
def test_refuses_bad_diff_arguments(mending, capsys, more, message):
    tmp_path, sources = mending
    more = [m.replace("DIFFS", str(tmp_path / "diffs")).replace("NOWHERE", str(tmp_path / "x"))
            for m in more]
    assert main(mending_arguments(tmp_path, sources, *more)) == 2
    assert message.replace("NOWHERE", str(tmp_path / "x")) in capsys.readouterr().err
    assert not (tmp_path / "diffs").exists()


def test_diff_needs_mends(round_, capsys):
    tmp_path, sources = round_
    assert main(arguments(tmp_path, sources, "--fixed", "--diff", "prog",
                          "--diffs", str(tmp_path / "diffs"))) == 2
    assert "--diff needs --mends" in capsys.readouterr().err


def test_a_failure_after_the_diffs_removes_them_too(mending, capsys):
    tmp_path, sources = mending
    os.chmod(tmp_path / "keys", 0o500)
    try:
        assert main(mending_arguments(tmp_path, sources, "--diff", "prog",
                                      "--diffs", str(tmp_path / "diffs"))) == 5
    finally:
        os.chmod(tmp_path / "keys", 0o700)
    assert sorted(os.listdir(tmp_path / "out")) == ["K", "L"]
    assert not (tmp_path / "diffs").exists()


def test_dry_run_says_the_letters_are_set_and_where_the_diffs_go(mending, capsys):
    tmp_path, sources = mending
    assert main(mending_arguments(tmp_path, sources, "--diff", "prog", "--diffs",
                                  str(tmp_path / "diffs"), "--dry-run")) == 0
    assert capsys.readouterr().out == (
        f"would letter M and N (set, not drawn): 2 attempts, 4 files each, into "
        f"{tmp_path / 'out'}; sums to {tmp_path / 'out' / 'SUMS-M-N.txt'}; key to "
        f"{tmp_path / 'keys' / 'key-M-N.json'}; diffs to {tmp_path / 'diffs'}\n")
    assert sorted(os.listdir(tmp_path / "out")) == ["K", "L"]
