"""Tier 2: exam's own test runner, run as a program on invented tests (PLAN.md, "How a test
suite is run")."""

import json
import os
import subprocess
import sys

import pytest

SHIM = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                    "modelbenchtools", "runner_shim.py")

MIXED = '''\
import unittest

class Mixed(unittest.TestCase):
    def test_passes(self):
        pass

    def test_fails(self):
        self.assertEqual(1, 2)

    def test_errors(self):
        raise RuntimeError("boom")

    @unittest.skip("not today")
    def test_skipped(self):
        pass

    @unittest.expectedFailure
    def test_expected_failure(self):
        self.assertEqual(1, 2)

    @unittest.expectedFailure
    def test_unexpected_success(self):
        pass

    def test_subtest_fails(self):
        for n in (1, 2):
            with self.subTest(n=n):
                self.assertEqual(n, 1)
'''


def run_shim(cwd, *arguments):
    out = os.path.join(str(cwd), "outcomes.json")
    done = subprocess.run([sys.executable, SHIM, "--out", out, *arguments], cwd=str(cwd),
                          capture_output=True, text=True, check=False)
    with open(out, encoding="utf-8") as handle:
        return json.load(handle), done


def test_records_each_outcome_of_named_modules(tmp_path):
    (tmp_path / "test_mixed.py").write_text(MIXED)
    outcomes, done = run_shim(tmp_path, "--modules", "test_mixed")
    assert outcomes == {
        "test_mixed.Mixed.test_passes": "passed",
        "test_mixed.Mixed.test_fails": "failed",
        "test_mixed.Mixed.test_errors": "error",
        "test_mixed.Mixed.test_skipped": "skipped",
        "test_mixed.Mixed.test_expected_failure": "passed",
        "test_mixed.Mixed.test_unexpected_success": "failed",
        "test_mixed.Mixed.test_subtest_fails": "failed",
    }
    assert "test_fails" in done.stderr


def test_a_module_that_will_not_import_is_an_error(tmp_path):
    (tmp_path / "test_broken.py").write_text("import nothing_called_this\n")
    outcomes, _done = run_shim(tmp_path, "--modules", "test_broken")
    assert list(outcomes.values()) == ["error"]
    assert "test_broken" in next(iter(outcomes))


def test_discovers_tests_at_the_top_and_in_a_tests_folder_without_init(tmp_path):
    (tmp_path / "test_top.py").write_text(
        "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_inner.py").write_text(
        "import unittest\nclass U(unittest.TestCase):\n    def test_b(self):\n        pass\n")
    outcomes, _done = run_shim(tmp_path, "--discover")
    assert outcomes == {"test_top.T.test_a": "passed", "test_inner.U.test_b": "passed"}


def test_finds_no_tests_and_says_so_with_an_empty_record(tmp_path):
    outcomes, _done = run_shim(tmp_path, "--discover")
    assert outcomes == {}


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_says_which_python_it_runs_under_before_any_test_is_loaded(tmp_path):
    (tmp_path / "test_top.py").write_text(
        "import json\nimport unittest\n\nFOUND = json.load(open('about.json'))\n\n\n"
        "class Top(unittest.TestCase):\n    def test_it_is_there_already(self):\n"
        "        self.assertIn('python', FOUND)\n")
    about = tmp_path / "about.json"
    outcomes, _done = run_shim(tmp_path, "--about", str(about), "--modules", "test_top")
    assert outcomes == {"test_top.Top.test_it_is_there_already": "passed"}
    assert json.loads(about.read_text()) == {
        "python": ".".join(str(part) for part in sys.version_info[:3])}
