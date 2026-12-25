"""replay task: a replay's task folders, made from a repository's history (PLAN.md, "replay task"). Whatever would give the answer or a
held-back test away is refused, and then there is no folder."""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import stat
import sys
import tempfile
from dataclasses import dataclass, field

from modelbenchtools.errors import ExamError
from modelbenchtools.replaycopy import remove
from modelbenchtools.replaycut import cut
from modelbenchtools.replayfolder import CODER_FORMAT, _check_tree, _sent_text, _shown, the_format
from modelbenchtools.replaygit import Repository
from modelbenchtools.settings import _parse, _unquote
from modelbenchtools.stopping import unstoppable
from modelbenchtools.task import FORM_KEYS, _defines, _words, file_of, read_task

# task.conf's own keys, which go into it as they are given.
SAME_KEYS = ("TEST_COMMAND", "PYTHON", "TOOLS_FOLDER", "TIME_LIMIT")
KEYS = ("REPOSITORY", "ASKED_AT", "GOOD_COMMIT", "MAY_CHANGE", "SHOWN", "TASK_TEXT", "GIVEN_TESTS", "HOLD_BACK", "LET_GO", *SAME_KEYS)
OPTIONAL = ("SAME_NAME_ALLOWED", "CODER_FORMAT", *FORM_KEYS)
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def _parser():
    parser = argparse.ArgumentParser(
        prog="replay task", allow_abbrev=False,
        description="Make a replay's task folders from a repository's history, one from each DESCRIPTION. Whatever would give the good change "
        "or a held-back test away is refused, and leaves no folder. The repository is only read, and no test is run.")
    parser.add_argument("descriptions", metavar="DESCRIPTION", nargs="+",
                        help="a file of KEY=value lines, read and never run; the task's folder has its name, less the ending")
    parser.add_argument("--common", metavar="FILE", help="KEY=value lines that hold for every DESCRIPTION")
    parser.add_argument("--into", metavar="FOLDER", required=True,
                        help="where the task folders go: a replay's tasks/. None that is there already is written over")
    parser.add_argument("--dry-run", action="store_true", help="make every check, and write nothing there")
    return parser


def _values(path):
    try:
        with open(path, encoding="utf-8") as handle:
            found = _parse(path, handle.read())
    except UnicodeDecodeError:
        raise ExamError(f"{path} is not UTF-8 text.", 2) from None
    # A path is meant from where the file that gives it stands.
    for key in ("REPOSITORY", "TASK_TEXT"):
        if found.get(key):
            found[key] = os.path.join(os.path.dirname(path), os.path.expanduser(found[key]))
    return found


def _unknown(values):
    return [key for key in values if key not in KEYS + OPTIONAL]


@dataclass
class Description:
    """values: every setting, by its key; those that name several things as lists too, in lists."""

    name: str
    values: dict[str, str]
    lists: dict[str, list[str]]

    def tests(self, key, file):
        """The tests that the setting key names in this file, without the file."""
        return [name.split("::", 1)[1] for name in self.lists[key] if file_of(name) == file]


def _check_tests(lists):
    for key in ("HOLD_BACK", "LET_GO"):
        for name in lists[key]:
            if "::" not in name:
                raise ExamError(f"{key} names {name}: name single tests, as FILE::TEST.", 2)
            if "[" in name:
                raise ExamError(f"{key} names {name}, one case of a test: only a whole test can be cut.", 2)
    for name in lists["HOLD_BACK"]:
        if name in lists["LET_GO"]:
            raise ExamError(f"{name} is in HOLD_BACK and in LET_GO.", 2)
    for name in lists["GIVEN_TESTS"]:
        for key in ("HOLD_BACK", "LET_GO"):
            if name.split("[")[0] in lists[key]:
                raise ExamError(f"{name} is in GIVEN_TESTS and in {key}.", 2)
    held = {name.split("::")[-1] for name in lists["HOLD_BACK"]}
    for name in lists["SAME_NAME_ALLOWED"]:
        if name.count("::") != 1 or name.split("::")[1] not in held:
            raise ExamError(f"SAME_NAME_ALLOWED names {name}, which is not FILE::TEST for a test in HOLD_BACK.", 2)
    for name in lists["MAY_CHANGE"]:
        if name in map(file_of, lists["HOLD_BACK"] + lists["LET_GO"]):
            raise ExamError(f"{name} is in MAY_CHANGE, and tests are to be cut from it: an answer would replace it whole.", 2)


def _read_description(path, name, common, common_path):
    own = _values(path)
    for key in own:
        if key in common:
            raise ExamError(f"{key} is given here and in {common_path}: give it in one of them.", 2)
    values = {**common, **own}
    for problem, keys in (("unknown", _unknown(values)), ("missing", [key for key in KEYS if key not in values])):
        if keys:
            raise ExamError(f"{problem} setting {', '.join(keys)}.", 2)
    lists = {}
    for key in ("MAY_CHANGE", "SHOWN", "GIVEN_TESTS", "HOLD_BACK", "LET_GO", "SAME_NAME_ALLOWED"):
        try:
            lists[key] = _words(path, {key: values.get(key, "")}, key)
        except ExamError:
            raise ExamError(f"{key} has a quote that is not closed.", 2) from None
        for each in lists[key]:
            if lists[key].count(each) > 1:
                raise ExamError(f"{key} names {each} twice.", 2)
    if not lists["MAY_CHANGE"]:
        raise ExamError("MAY_CHANGE names no file.", 2)
    _check_tests(lists)
    if "CODER_FORMAT" in values:
        the_format("CODER_FORMAT", values["CODER_FORMAT"])
    return Description(name, values, lists)


@dataclass
class Past:
    """What the repository says of a task. tree, good: {path: Entry} of the whole tree at ASKED_AT and of the good change's files.
    whole, answer: {path: bytes} of the same. cuts: {path: Cut} for the tree's cut files, kept_back: {path: Cut} for the whole ones."""

    asked: str
    change: str
    tree: dict
    good: dict
    whole: dict[str, bytes]
    answer: dict[str, bytes]
    cuts: dict = field(default_factory=dict)
    kept_back: dict = field(default_factory=dict)

    def wanted(self, name):
        """The bytes that the file name of the tree is to have."""
        return self.cuts[name].data if name in self.cuts else self.whole[name]


def _plain(key, name, files, when):
    if name not in files or not files[name].is_plain:
        raise ExamError(f"{key} names {name}, which is not a plain file at {when}.", 2)


def _check_entries(tree):
    for name, entry in tree.items():
        if ".git" in name.lower().split("/"):
            raise ExamError(f"{name} is in the repository at ASKED_AT: a .git may hold the answer in its history.", 2)
        if entry.is_submodule:
            raise ExamError(f"{name} is another repository (a submodule) at ASKED_AT, which cannot be copied from this one.", 2)


def _look_up(described):
    """The task as the repository has it, with its tests cut."""
    values, lists = described.values, described.lists
    repository = Repository(values["REPOSITORY"])
    asked, change = (repository.commit(key, values[key]) for key in ("ASKED_AT", "GOOD_COMMIT"))
    if not repository.is_before(asked, change):
        raise ExamError(f"ASKED_AT ({asked[:12]}) is not an ancestor of GOOD_COMMIT ({change[:12]}): the good change must be made on what the "
                        "task was asked of.", 2)
    tree, after = repository.files(asked), repository.files(change)
    _check_entries(tree)
    for name in lists["MAY_CHANGE"]:
        _plain("MAY_CHANGE", name, after, "GOOD_COMMIT")
        if name in tree and tree[name].name == after[name].name:
            raise ExamError(f"{name} is the same at ASKED_AT and at GOOD_COMMIT, so the tree would hold the answer: take it out of MAY_CHANGE, or "
                            "name another commit.", 2)
    for key in ("HOLD_BACK", "LET_GO"):
        for name in lists[key]:
            _plain(key, file_of(name), tree, "ASKED_AT")
    good = {name: after[name] for name in lists["MAY_CHANGE"]}
    past = Past(asked, change, tree, good, repository.contents(tree), repository.contents(good))
    for file in sorted(set(map(file_of, lists["HOLD_BACK"] + lists["LET_GO"]))):
        held, let_go = (described.tests(key, file) for key in ("HOLD_BACK", "LET_GO"))
        past.cuts[file] = cut(file, past.whole[file], held + let_go)
        if held:
            past.kept_back[file] = cut(file, past.whole[file], let_go)
    return past


def _write(folder, name, data, runs=False):
    path = os.path.join(folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "xb") as handle:
        handle.write(data)
    os.chmod(path, 0o755 if runs else 0o644)


def write_tree(tree, past):
    """The repository as it was at ASKED_AT, but for the cuts. The links come last, so that nothing is written through one."""
    os.mkdir(tree)
    for name in sorted(past.tree, key=lambda name: past.tree[name].is_link):
        entry = past.tree[name]
        try:
            if entry.is_link:
                path = os.path.join(tree, name)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                os.symlink(os.fsdecode(past.whole[name]), path)
            else:
                _write(tree, name, past.wanted(name), entry.runs)
        except (FileExistsError, NotADirectoryError) as error:
            raise ExamError(f"{name} cannot be written beside the tree's other files ({error.strerror}): this disk may not tell names apart "
                            "that differ only in capitals.", 2) from None


def _on_disk(tree):
    """{path: (its mode's kind, its bytes or where it leads)} for all that is in the tree now."""
    found = {}
    for top, folders, names in os.walk(tree):
        links = [name for name in folders if os.path.islink(os.path.join(top, name))]
        for name in names + links:
            path = os.path.join(top, name)
            if os.path.islink(path):
                held = "link", os.fsencode(os.readlink(path))
            else:
                with open(path, "rb") as handle:
                    held = "program" if os.stat(path).st_mode & stat.S_IXUSR else "file", handle.read()
            found[os.path.relpath(path, tree)] = held
    return found


def _check_as_it_was(there, past):
    """Read back from the disk: no answer in it, and nothing but the files at ASKED_AT, with the cuts."""
    for name, data in past.answer.items():
        if name in there and there[name][1] == data:
            raise ExamError(f"{name} stands in the tree as it is at GOOD_COMMIT: a maker would be given the answer.", 2)
    wanted = {name: ("link" if entry.is_link else "program" if entry.runs else "file", past.wanted(name)) for name, entry in past.tree.items()}
    for name in sorted({*wanted, *there}):
        if wanted.get(name) != there.get(name):
            raise ExamError(f"{name} in the tree is not as it is at ASKED_AT, the cuts apart: the tree cannot be trusted.", 2)


def _check_links(tree, there):
    top = os.path.realpath(tree)
    for name, (kind, target) in sorted(there.items()):
        if kind != "link":
            continue
        target = os.fsdecode(target)
        reads = os.path.normpath(os.path.join(os.path.dirname(name), target))
        leads = os.path.realpath(os.path.join(tree, name))
        if os.path.isabs(target) or reads.split("/")[0] == ".." or os.path.commonpath([top, leads]) != top:
            raise ExamError(f"{name} is a link that leads out of the tree, to {target}: a maker would see what is there.", 2)


def _word(name):
    return re.compile(rb"(?<![A-Za-z0-9_])" + re.escape(name.encode()) + rb"(?![A-Za-z0-9_])")


def _check_names(there, lists):
    """No file of the tree names a held-back test, by its own name, but where that name is allowed."""
    for name in lists["SAME_NAME_ALLOWED"]:
        file, word = name.split("::")
        own = re.compile(rb"^[ \t]*(?:async[ \t]+)?def[ \t]+" + re.escape(word.encode()) + rb"[ \t]*\(", re.MULTILINE)
        if not file.endswith(".py") or there.get(file, ("link",))[0] == "link" or not own.search(there[file][1]):
            raise ExamError(f"SAME_NAME_ALLOWED names {name}, but the tree has no such file with a test of that name.", 2)
    for word in sorted({name.split("::")[-1] for name in lists["HOLD_BACK"]}):
        look = _word(word)
        found = [name for name, (_kind, data) in sorted(there.items())
                 if (look.search(os.fsencode(name)) or look.search(data)) and f"{name}::{word}" not in lists["SAME_NAME_ALLOWED"]]
        if found:
            raise ExamError(f"{word}, a held-back test, is named in the tree, in {', '.join(found)}, where a maker would see it: hold back another "
                            "test, or, if that file has a test of its own of that name, say so in SAME_NAME_ALLOWED.", 2)


def _line(key, value):
    """KEY=value, so that it is read back as it is."""
    return f"{key}={value}\n" if _unquote(value.strip()) == value else f'{key}="{value}"\n'


def _write_rest(folder, described, past):
    """All of the task folder but its tree."""
    values, lists = described.values, described.lists
    for name, entry in past.good.items():
        _write(os.path.join(folder, "good"), name, past.answer[name], entry.runs)
    for name, whole in past.kept_back.items():
        _write(os.path.join(folder, "kept-back"), name, whole.data, past.tree[name].runs)
    with open(values["TASK_TEXT"], "rb") as handle:
        _write(folder, "task.md", handle.read())
    _write(folder, "shown", "".join(name + "\n" for name in lists["SHOWN"]).encode())
    if "CODER_FORMAT" in values:
        _write(folder, CODER_FORMAT, (values["CODER_FORMAT"] + "\n").encode())
    settings = [("MAY_CHANGE", values["MAY_CHANGE"]), ("TEST_COMMAND", values["TEST_COMMAND"]), ("GIVEN_TESTS", values["GIVEN_TESTS"]),
                ("KEPT_BACK_TESTS", values["HOLD_BACK"]), *((key, values[key]) for key in (*SAME_KEYS[1:], *FORM_KEYS) if key in values)]
    _write(folder, "task.conf", (f"# Made by replay task: asked at {past.asked}, the good change at {past.change}\n"
                                 + "".join(_line(*setting) for setting in settings)).encode())


def _check_as_replay_does(folder, described):
    """What exam and replay will ask of the folder, but for its proof."""
    shown = os.path.join(folder, "shown")
    try:
        task = read_task(folder)
        _check_tree(task)
        _sent_text(os.path.join(folder, "task.md"), [task])
        _shown(shown, "".join(name + "\n" for name in described.lists["SHOWN"]), task)
    except ExamError as error:
        # The folder is not there for whoever reads this: say it of the description.
        said = error.message.replace(os.path.join(folder, "task.conf") + ": ", "").replace(shown + " ", "SHOWN ")
        raise ExamError(said.replace(os.path.join(folder, "task.md"), described.values["TASK_TEXT"]).replace(folder + "/", ""), 2) from None
    for name in described.lists["GIVEN_TESTS"]:
        parts = name.split("[")[0].split("::")
        if parts[1:] and not _defines(os.path.join(task.tree, parts[0]), parts[1:]):
            raise ExamError(f"GIVEN_TESTS names {name}, which is not there.", 2)


def _already(target):
    return ExamError(f"{target} is there already, and replay task never writes over one.", 2)


def _put_in_place(built, target):
    """The folder under its own name, in one step, and never over another: mkdir refuses what is there, and rename takes its empty place."""
    with unstoppable():
        try:
            os.mkdir(target)
        except FileExistsError:
            raise _already(target) from None
        try:
            os.rename(built, target)
        except OSError:
            os.rmdir(target)
            raise


@contextlib.contextmanager
def _workshop(into, dry_run):
    """A folder to build in, beside the tasks, or, in a dry run, in the temporary folder; removed at the end with what is in it."""
    folder = os.path.realpath(tempfile.mkdtemp(prefix=".making-", dir=None if dry_run else into))
    try:
        yield folder
    finally:
        with unstoppable():
            remove(folder)


def _make(described, into, dry_run):
    """The task's folder made and put in place, or, in a dry run, only made and looked at. What the repository says of it is returned."""
    target, lists = os.path.join(into, described.name), described.lists
    if os.path.lexists(target):
        raise _already(target)
    repository = described.values["REPOSITORY"]
    if os.path.isdir(repository) and os.path.commonpath([os.path.realpath(repository), os.path.realpath(into)]) == os.path.realpath(repository):
        raise ExamError(f"--into {into} is inside the repository {repository}, which is only read: give a folder outside it.", 2)
    past = _look_up(described)
    with _workshop(into, dry_run) as workshop:
        built = os.path.join(workshop, described.name)
        tree = os.path.join(built, "tree")
        os.mkdir(built)
        write_tree(tree, past)
        there = _on_disk(tree)
        _check_as_it_was(there, past)
        _check_links(tree, there)
        _check_names(there, lists)
        _write_rest(built, described, past)
        _check_as_replay_does(built, described)
        if not dry_run:
            _put_in_place(built, target)
    return past


def _count(number, one):
    return f"{number} {one}{'' if number == 1 else 's'}"


def _say(described, past, into, dry_run):
    print(f"{described.name}: {'can be made' if dry_run else 'made'}, {os.path.join(into, described.name)} (asked at {past.asked[:12]}, the good "
          f"change at {past.change[:12]})")
    for file, made in past.cuts.items():
        held, let_go = (len(described.tests(key, file)) for key in ("HOLD_BACK", "LET_GO"))
        print(f"  {file} had {_count(made.before, 'test')}: {held} held back, {let_go} let go; a maker sees {made.after}")
        if made.unused:
            print(f"  {file}: named by nothing else there now, and left in: {', '.join(made.unused)}")
        for line in made.comments:
            print(f"  {file}: a comment right above a test that was cut is left in (line {line} at ASKED_AT): see that it does not give the test "
                  "away")
    for name in described.lists["SAME_NAME_ALLOWED"]:
        print("  allowed: {} has a {} of its own".format(*name.split("::")))


def _named(paths):
    """{a task's name: its description}, in the order given."""
    found = {}
    for path in map(os.path.abspath, paths):
        name = os.path.splitext(os.path.basename(path))[0]
        if not _NAME.fullmatch(name):
            raise ExamError(f"a task's folder has its description's name, and {path} gives none that will do: use letters, digits, '.', '-' and "
                            "'_', a letter or a digit first.", 2)
        if name in found:
            raise ExamError(f"two descriptions are named {name}, and a task's folder has its description's name: rename one.", 2)
        found[name] = path
    return found


def make_tasks(words):
    """replay task's own arguments, words, done. The exit: 0 when every task was made."""
    arguments = _parser().parse_args(words)
    into, dry_run = os.path.abspath(arguments.into), arguments.dry_run
    paths = _named(arguments.descriptions)
    if not os.path.isdir(into):
        raise ExamError(f"no folder at {into}: make it first, or give another --into.", 2)
    common_path = arguments.common and os.path.abspath(arguments.common)
    common = _values(common_path) if common_path else {}
    if _unknown(common):
        raise ExamError(f"{common_path}: unknown setting {', '.join(_unknown(common))}.", 2)
    made = 0
    for name, path in paths.items():
        try:
            described = _read_description(path, name, common, common_path)
            past = _make(described, into, dry_run)
        except ExamError as error:
            problem = error.message
        except OSError as error:
            problem = f"cannot read {error.filename}: {error.strerror}."
        else:
            _say(described, past, into, dry_run)
            made += 1
            continue
        sys.stdout.flush()
        print(f"replay: {name}: refused: {problem}", file=sys.stderr)
    refused = len(paths) - made
    print(f"{made} of {len(paths)} {'can be made' if dry_run else 'made'}" + (f", {refused} refused" if refused else "")
          + (" (a dry run: nothing was written)" if dry_run else ""))
    return 2 if refused else 0
