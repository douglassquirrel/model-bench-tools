"""exam's own test runner. exam copies this file into each run's scratch folder and runs it with
the test's Python (3.9 or later), inside the sandbox. It runs unittest and writes each test's
outcome (passed, failed, error, skipped) to a JSON file; the usual verbose output goes to stderr.

    runner_shim.py --out FILE --modules MODULE...   run the named test modules, from this folder
    runner_shim.py --out FILE --discover            find test*.py here, and in any first-level
                                                    folder of tests with no __init__.py

With --about FILE it first writes there, before any test is loaded, which Python it runs under.

Standard library only. It must keep running under Python 3.9.
"""

import json
import os
import sys
import unittest


class Recorder(unittest.TextTestResult):
    def __init__(self, *arguments, **keywords):
        super().__init__(*arguments, **keywords)
        self.outcomes = {}

    def _note(self, test, outcome):
        self.outcomes[test.id()] = outcome

    def addSuccess(self, test):
        super().addSuccess(test)
        if test.id() not in self.outcomes:
            self._note(test, "passed")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._note(test, "failed")

    def addError(self, test, err):
        super().addError(test, err)
        self._note(test, "error")

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._note(test, "skipped")

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self._note(test, "passed")

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._note(test, "failed")

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            failed = issubclass(err[0], test.failureException)
            self._note(test, "failed" if failed else "error")


def _discover(loader):
    suite = loader.discover(".", pattern="test*.py", top_level_dir=".")
    for name in sorted(os.listdir(".")):
        folder = os.path.join(".", name)
        if (not name.startswith(".") and os.path.isdir(folder)
                and not os.path.exists(os.path.join(folder, "__init__.py"))
                and any(f.startswith("test") and f.endswith(".py") for f in os.listdir(folder))):
            suite.addTests(loader.discover(folder, pattern="test*.py", top_level_dir=folder))
    return suite


def main(arguments):
    out = arguments[arguments.index("--out") + 1]
    if "--about" in arguments:
        with open(arguments[arguments.index("--about") + 1], "w", encoding="utf-8") as handle:
            json.dump({"python": ".".join(str(part) for part in sys.version_info[:3])}, handle)
    sys.path.insert(0, os.getcwd())
    loader = unittest.TestLoader()
    if "--modules" in arguments:
        suite = loader.loadTestsFromNames(arguments[arguments.index("--modules") + 1:])
    else:
        suite = _discover(loader)
    runner = unittest.TextTestRunner(stream=sys.stderr, verbosity=2, resultclass=Recorder)
    result = runner.run(suite)
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(result.outcomes, handle, indent=1, sort_keys=True)


if __name__ == "__main__":
    main(sys.argv[1:])
