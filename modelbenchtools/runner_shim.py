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
import traceback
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
        self._note(test, "skipped")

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


def _named(loader, names):
    """(the suite of the modules named, those that could not be loaded): whatever stops one as it loads, the others run."""
    suite, lost = unittest.TestSuite(), []
    for name in names:
        try:
            suite.addTests(loader.loadTestsFromName(name))
        except (Exception, SystemExit):  # noqa: BLE001 - whatever the file does as it loads, its tests did not run
            traceback.print_exc()
            lost.append(name)
    return suite, lost


def _each(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from _each(test)
        else:
            yield test


def _count_those_that_did_not_run(outcomes, loaded):
    """unittest says a class or a module that could not be set up, or skips itself there, as one entry of its own and nothing of the tests in it.
    Here each of them has that outcome, and the entry goes."""
    entries = set()
    for test, its_class, its_module in loaded:
        if test not in outcomes:
            entry = next((said for said in (f"setUpClass ({its_class})", f"setUpModule ({its_module})") if said in outcomes), None)
            outcomes[test] = outcomes.get(entry, "error")
            entries.add(entry)
    for entry in entries - {None}:
        del outcomes[entry]


def main(arguments):
    out = arguments[arguments.index("--out") + 1]
    if "--about" in arguments:
        with open(arguments[arguments.index("--about") + 1], "w", encoding="utf-8") as handle:
            json.dump({"python": ".".join(str(part) for part in sys.version_info[:3])}, handle)
    sys.path.insert(0, os.getcwd())
    loader = unittest.TestLoader()
    lost = []
    if "--modules" in arguments:
        suite, lost = _named(loader, arguments[arguments.index("--modules") + 1:])
    else:
        suite = _discover(loader)
    loaded = [(test.id(), unittest.util.strclass(type(test)), type(test).__module__) for test in _each(suite)]
    runner = unittest.TextTestRunner(stream=sys.stderr, verbosity=2, resultclass=Recorder)
    result = runner.run(suite)
    _count_those_that_did_not_run(result.outcomes, loaded)
    result.outcomes.update({f"unittest.loader._FailedTest.{name}": "error" for name in lost})
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(result.outcomes, handle, indent=1, sort_keys=True)


if __name__ == "__main__":
    main(sys.argv[1:])
