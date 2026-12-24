"""Tier 1: whole tests cut out of a test file (PLAN.md, "replay task")."""

import pytest

waiting = pytest.mark.xfail(strict=True, reason="waiting for the code")
pytestmark = waiting


def cut(source, *names):
    from modelbenchtools.replaycut import cut

    return cut("tests/test_a.py", source.encode(), list(names))


def text(source, *names):
    return cut(source, *names).data.decode()


def refused(source, *names):
    from modelbenchtools.errors import ExamError

    with pytest.raises(ExamError) as caught:
        cut(source, *names)
    assert caught.value.code == 2
    return caught.value.message


ONE = "def test_one():\n    assert 1\n"
TWO = "def test_two():\n    assert 2\n"
THREE = "def test_three():\n    assert 3\n"
ALL = f"{ONE}\n\n{TWO}\n\n{THREE}"


def test_a_test_between_two_others_goes_with_the_blank_lines_after_it():
    assert text(ALL, "test_two") == f"{ONE}\n\n{THREE}"


def test_the_first_test_of_a_file():
    assert text(ALL, "test_one") == f"{TWO}\n\n{THREE}"


def test_the_last_test_goes_with_the_blank_lines_before_it_so_that_none_end_the_file():
    assert text(ALL, "test_three") == f"{ONE}\n\n{TWO}"
    assert text(ALL, "test_three", "test_two") == ONE


def test_the_last_test_of_a_file_that_ends_without_a_newline():
    assert text(ALL.rstrip("\n"), "test_three") == f"{ONE}\n\n{TWO}"


def test_every_decorator_goes_with_its_test_however_many_lines_it_takes():
    decorated = '@pytest.mark.parametrize("a", [\n    1,\n\n    2,\n])\n@pytest.mark.parametrize("b", [1])\n' + TWO
    assert text(f"import pytest\n\n\n{ONE}\n\n{decorated}\n\n{THREE}", "test_two") == f"import pytest\n\n\n{ONE}\n\n{THREE}"


def test_a_test_in_a_class():
    source = ("class TestA:\n    def test_one(self):\n        pass\n\n    async def test_two(self):\n        pass\n\n"
              "    def test_three(self):\n        pass\n\n\n" + ONE)
    assert text(source, "TestA::test_two") == source.replace("    async def test_two(self):\n        pass\n\n", "")
    assert text(source, "TestA::test_three") == source.replace("\n    def test_three(self):\n        pass\n", "")


def test_a_comment_that_ends_a_test_goes_with_it_and_the_next_ones_stays():
    source = f"{ONE}\n\n{TWO}    # and that is two\n\n\n# Three is another matter\n{THREE}"
    assert text(source, "test_two") == f"{ONE}\n\n# Three is another matter\n{THREE}"


def test_lines_that_end_as_windows_ends_them_and_text_that_is_not_ascii_stay_as_they_are():
    source = f"# café \x0c\n{ALL}".replace("\n", "\r\n")
    assert text(source, "test_two") == f"# café \x0c\n{ONE}\n\n{THREE}".replace("\n", "\r\n")


def test_a_text_in_a_test_that_looks_like_another_test_is_part_of_it():
    held = 'def test_two():\n    assert """\n\ndef test_one():\n    pass\n"""\n'
    assert text(f"{ONE}\n\n{held}\n\n{THREE}", "test_two") == f"{ONE}\n\n{THREE}"


def test_it_counts_the_tests_there_were_and_are():
    found = cut(f"{ALL}\n\nclass TestA:\n    def test_four(self):\n        pass\n\n    def helper(self):\n        pass\n", "test_two")
    assert (found.before, found.after) == (4, 3)


def test_what_only_the_cut_test_named_is_left_and_said():
    source = ("import math\nimport os.path\nfrom json import dumps as said, loads\n\nBIG = 9\nsmall = BIG\n\n\n"
              "@pytest.fixture\ndef jar():\n    return 1\n\n\ndef _own(n):\n    return _own(n - 1)\n\n\n"
              '@pytest.mark.usefixtures("jar")\ndef test_two(tmp_path):\n    assert _own(math.pi) == said(BIG) == os.path.sep\n\n\n'
              "def test_three():\n    assert os.path.sep\n")
    found = cut(source, "test_two")
    assert found.unused == ["_own", "jar", "math", "said"]
    assert b"import math" in found.data and b"def _own" in found.data


def test_a_comment_right_above_a_cut_test_is_left_and_said_by_its_line():
    source = f"{ONE}\n\n# Two is the hard one\n{TWO}\n\n{THREE}"
    found = cut(source, "test_two")
    assert found.data.decode() == f"{ONE}\n\n# Two is the hard one\n{THREE}"
    assert found.comments == [5]


def test_nothing_to_cut_changes_nothing():
    found = cut(ALL)
    assert (found.data.decode(), found.before, found.after, found.unused, found.comments) == (ALL, 3, 3, [], [])


@pytest.mark.parametrize("name, said", [
    ("test_four", "tests/test_a.py has no test test_four"),
    ("TestA::test_one", "tests/test_a.py has no test TestA::test_one"),
    ("test_one::test_two", "tests/test_a.py has no test test_one::test_two"),
])
def test_a_test_that_is_not_there_is_refused(name, said):
    assert refused(ALL, name) == said + ": name it as pytest does, FILE::TEST or FILE::CLASS::TEST."


def test_a_test_the_file_defines_twice_is_refused():
    assert refused(ALL + "\n\n" + ONE, "test_one") == ("tests/test_a.py defines test_one twice: which of them is meant cannot be "
                                                      "told.")


def test_a_class_left_with_nothing_in_it_is_refused():
    source = f"class TestA:\n    def test_one(self):\n        pass\n\n\n{TWO}"
    assert refused(source, "TestA::test_one") == ("tests/test_a.py: without the tests to be cut, the class TestA would have nothing in it "
                                                  "and the file would not parse: leave one of its tests in.")


def test_a_file_this_python_cannot_parse_is_refused():
    import sys

    assert refused("def test_one(:\n", "test_one") == (
        f"tests/test_a.py does not parse as Python {sys.version_info[0]}.{sys.version_info[1]}, which replay runs under, so no test can be "
        "cut from it.")


def test_a_cut_that_would_take_or_leave_anything_else_is_refused():
    # The decorator's @ stands on a line of its own, where the parser does not say it is.
    source = f"@(\n    print\n)\n{ONE}\n\n{TWO}"
    assert refused(source, "test_one") == ("tests/test_a.py: test_one cannot be cut cleanly from it: the rest of the file would not stay "
                                          "as it is.")


def test_a_test_that_a_cut_one_named_is_no_helper_left_over():
    assert cut(f"{ONE}\n\ndef test_two():\n    test_one()\n", "test_two").unused == []
