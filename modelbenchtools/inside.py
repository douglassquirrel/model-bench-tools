"""Whether one path lies in a folder, by their real paths: a link, or /tmp for /private/tmp on a Mac, must not take a key or a
work folder unseen into what a marker or a model reads."""

import os


def inside(path, folder):
    path, folder = os.path.realpath(path), os.path.realpath(folder)
    return path == folder or path.startswith(folder.rstrip("/") + "/")
