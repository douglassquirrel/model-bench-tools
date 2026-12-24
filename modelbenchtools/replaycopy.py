"""The copy of a task's tree that a maker works in, and what it changed there (PLAN.md, "replay", step 2)."""

from __future__ import annotations

import contextlib
import filecmp
import os
import shutil
import tempfile

from modelbenchtools.onserver import _unstoppable
from modelbenchtools.sums import sum_of
from modelbenchtools.task import LEFT_OVERS


def _open_up(folder):
    """Every file and folder made the maker's to change, and ours to remove."""
    for top, folders, names in os.walk(folder):
        os.chmod(top, os.stat(top).st_mode | 0o700)
        for name in folders + names:
            path = os.path.join(top, name)
            if not os.path.islink(path):
                os.chmod(path, os.stat(path).st_mode | (0o700 if name in folders else 0o200))


def remove(path):
    """A file, or a folder with all that is in it, though it be closed to writing."""
    if os.path.isdir(path) and not os.path.islink(path):
        _open_up(path)
        shutil.rmtree(path)
    else:
        os.remove(path)


@contextlib.contextmanager
def fresh_copy(task):
    """A new copy of the tree, and nothing else of the task, in a folder of its own away from every project; removed at the end."""
    outside = os.path.realpath(tempfile.mkdtemp(prefix="replay-"))
    copy = os.path.join(outside, "tree")
    try:
        shutil.copytree(task.tree, copy, symlinks=True, copy_function=shutil.copy, ignore=shutil.ignore_patterns(*LEFT_OVERS))
        _open_up(copy)
        yield copy
    finally:
        with _unstoppable():
            remove(outside)


def _files(folder):
    """Each file and link under folder, by its path in it."""
    for top, folders, names in os.walk(folder):
        links = [name for name in folders if os.path.islink(os.path.join(top, name))]
        # A coder's copy is made a checkout; a task's tree never is one.
        folders[:] = [name for name in folders if name not in (*LEFT_OVERS, ".git")]
        for name in names + links:
            if name not in LEFT_OVERS:
                yield os.path.relpath(os.path.join(top, name), folder)


def _same(one, other):
    links = [os.path.islink(path) for path in (one, other)]
    if any(links):
        return all(links) and os.readlink(one) == os.readlink(other)
    return filecmp.cmp(one, other, shallow=False)


def changes(tree, copy):
    """([the copy's files that are new or not as in the tree], [the tree's that are gone])."""
    before, after = set(_files(tree)), set(_files(copy))
    changed = [name for name in after
               if name not in before or not _same(os.path.join(tree, name), os.path.join(copy, name))]
    return sorted(changed), sorted(before - after)


def lay_over(copy, arrived, letter, names):
    """Those of the files names that this answer changed, put into the copy as it had them."""
    for name in names:
        source, path = os.path.join(arrived, letter, name), os.path.join(copy, name)
        if os.path.isfile(source):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            shutil.copyfile(source, path)


def put_in_place(copy, names, arrived, letter):
    """The answer's plain files as arrived/LETTER/, and LETTER.sums beside it, as exam receive takes them. What a run that was cut
    left there is no answer on record, and is replaced."""
    target = os.path.join(arrived, letter)
    if os.path.isdir(target):
        shutil.rmtree(target)
    os.makedirs(target)
    lines = []
    for name in names:
        source, path = os.path.join(copy, name), os.path.join(target, name)
        if os.path.isfile(source) and not os.path.islink(source):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            shutil.copyfile(source, path)
            lines.append(f"{sum_of(path)}  {letter}/{name}\n")
    with open(target + ".sums", "w", encoding="utf-8") as handle:
        handle.writelines(lines)
