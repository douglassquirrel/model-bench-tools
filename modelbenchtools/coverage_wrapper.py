#!/usr/bin/env python3
"""exam's coverage wrapper. exam measure puts a copy of this file where the program would be, so
that the kept-back tests, which start the program with a clean environment, start it under
coverage. Where coverage, the program and the data file are is read from coverage-wrapper.json
beside this file: never written into this text. It must keep running under Python 3.9."""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(HERE, "coverage-wrapper.json"), encoding="utf-8") as handle:
    WHERE = json.load(handle)

os.execv(WHERE["coverage"], [WHERE["coverage"], "run", "--branch", "--parallel-mode",
                             "--include=" + WHERE["program"],
                             "--data-file=" + WHERE["data"], WHERE["program"], *sys.argv[1:]])
