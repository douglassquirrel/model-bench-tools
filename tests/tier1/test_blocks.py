"""Tier 1: reading a model's answer into acts (PLAN.md, "Step 2", attempt). The forms are those
the harness attempt replaces was found to need, written here as invented commands."""

import pytest

from modelbenchtools.blocks import read_blocks


def call(body, function="run"):
    """A model's own tool-call form, as the models wrote it."""
    return f"\n\n<tool_call>\n<function={function}>\n{body}</function>\n</tool_call>"


def test_reads_the_blocks_asked_for_in_order():
    text = ('Some words.\n<write path="a.py">\nprint(1)\n</write>\nmore words\n'
            '<edit path="a.py">\n<old>\nprint(1)\n</old>\n<new>\nprint(2)\n</new>\n</edit>\n'
            "<run>python3 a.py</run>\n")
    assert read_blocks(text) == [("write", "a.py", "print(1)"),
                                 ("edit", "a.py", "print(1)", "print(2)"),
                                 ("run", "python3 a.py")]


def test_two_run_blocks_with_words_between():
    assert read_blocks("<run>echo a</run>\ntext\n<run>echo b</run>") == [
        ("run", "echo a"), ("run", "echo b")]


def test_an_answer_with_no_block_has_no_acts():
    assert read_blocks("I will now think about the task.") == []


def test_an_empty_run_block_is_an_empty_command():
    assert read_blocks("<run>  </run>") == [("run", "  ")]


@pytest.mark.parametrize("body, command", [
    ("<parameter=ls -la; echo ---; cat notes.md\n</parameter>\n", "ls -la; echo ---; cat notes.md"),
    ("<parameter=python3 dump.py 3 9 > out.txt 2>&1; cat < out.txt; echo MARK\n</parameter>\n",
     "python3 dump.py 3 9 > out.txt 2>&1; cat < out.txt; echo MARK"),
    ("<parameter=python3 -c \"\nimport re\nprint(1 > 0)\n\"; echo M\n</parameter>\n",
     "python3 -c \"\nimport re\nprint(1 > 0)\n\"; echo M"),
    ("<parameter>python3 -c 'print(1234)'\n</parameter>\n", "python3 -c 'print(1234)'"),
    ("<parameter=command>\nls -la\n</parameter>\n", "ls -la"),
    ("<parameter=code>\nls > x.txt\n</parameter>\n", "ls > x.txt"),
    ("sed -n 240,262p test_prog.py; echo ===\n</parameter>\n", "sed -n 240,262p test_prog.py; echo ==="),
    ("<parameter=ls>out.txt; cat out.txt\n</parameter>\n", "ls>out.txt; cat out.txt"),
], ids=["command-as-name", "angle-brackets", "several-lines", "no-name", "proper", "other-name",
        "no-opening-tag", "word-then-angle"])
def test_reads_each_native_run_form_as_its_command(body, command):
    assert read_blocks(call(body)) == [("run", command)]


@pytest.mark.parametrize("function", ["run", "bash", "shell", "execute"])
def test_every_name_of_the_run_function(function):
    assert read_blocks(call("<parameter=command>\nls\n</parameter>\n", function)) == [("run", "ls")]


def test_an_empty_native_call_is_an_empty_command():
    assert read_blocks(call("<parameter=\n</parameter>\n")) == [("run", "")]


def test_reads_native_write_and_edit_forms():
    write = call("<parameter=path>\nb.txt\n</parameter>\n<parameter=content>\nhello\n</parameter>\n",
                 "write_file")
    edit = call("<parameter=file_path>\nb.txt\n</parameter>\n<parameter=old_string>\nhello\n"
                "</parameter>\n<parameter=new_string>\nhi\n</parameter>\n", "str_replace")
    assert read_blocks(write + edit) == [("write", "b.txt", "hello"), ("edit", "b.txt", "hello", "hi")]


def test_a_native_write_without_its_content_is_no_act():
    assert read_blocks(call("<parameter=path>\nb.txt\n</parameter>\n", "write")) == []


def test_an_unknown_native_function_is_no_act():
    assert read_blocks(call("<parameter=query>\nweather\n</parameter>\n", "search")) == []


def test_a_native_edit_missing_its_new_text_is_no_act():
    assert read_blocks(call("<parameter=path>\nb.txt\n</parameter>\n<parameter=old>\nx\n"
                            "</parameter>\n", "edit")) == []
