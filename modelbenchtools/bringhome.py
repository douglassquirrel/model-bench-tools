"""Run on the server by round, sent as text to python3 -I -c (so it imports nothing of ours): copies what of an attempt's folder can be
brought home into a new folder, and prints what was left as JSON, {"left": [[name, why]]} (Request 110). A model's commands can leave
links, closed folders and names a Mac takes for one, and server-copy cannot bring those home.

Arguments: the attempt's folder, the folder to make, then the names that matter most (FILES), which win over a name like them."""

import json
import os
import shutil
import stat
import sys


def choose(entries, first):
    """([name brought], [(name left, why)]) from [(path under the folder, "file", "link" or "other")]. Names in first are taken first."""
    brought, left, files, folders = [], [], {}, {}
    for name, kind in sorted(entries, key=lambda entry: (entry[0] not in first, entry[0])):
        if kind != "file":
            left.append((name, "a link" if kind == "link" else "not a plain file"))
            continue
        parts = name.casefold().split("/")
        above = ["/".join(parts[:end]) for end in range(1, len(parts))]
        whole = "/".join(parts)
        clash = files.get(whole) or folders.get(whole) or next((files[each] for each in above if each in files), None)
        if clash:
            left.append((name, f"its name differs only in capitals from {clash!r}"))
            continue
        files[whole] = name
        for end, each in enumerate(above, 1):
            folders.setdefault(each, "/".join(name.split("/")[:end]))
        brought.append(name)
    return brought, left


def entries(top, under=""):
    """Everything in the folder but its folders, which are opened on the way: a model can close them."""
    folder = os.path.join(top, under)
    os.chmod(folder, stat.S_IMODE(os.lstat(folder).st_mode) | stat.S_IRWXU)
    for name in sorted(os.listdir(folder)):
        path = os.path.join(under, name)
        mode = os.lstat(os.path.join(top, path)).st_mode
        if stat.S_ISDIR(mode):
            yield from entries(top, path)
        else:
            yield path, "link" if stat.S_ISLNK(mode) else "file" if stat.S_ISREG(mode) else "other"


def main(source, target, first):
    shutil.rmtree(target, ignore_errors=True)
    os.makedirs(target)
    brought, left = choose(list(entries(source)), first)
    for name in brought:
        here, there = os.path.join(source, name), os.path.join(target, name)
        os.makedirs(os.path.dirname(there), exist_ok=True)
        os.chmod(here, stat.S_IMODE(os.lstat(here).st_mode) | stat.S_IRUSR)
        shutil.copy(here, there)
    print(json.dumps({"left": left}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
