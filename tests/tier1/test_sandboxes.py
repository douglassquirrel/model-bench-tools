"""Tier 1: which sandbox exam uses on which system, and the command line each one is given
(PLAN.md, "exam on Linux in bubblewrap, and marked on a server", step 2). Nothing is started."""

import os

import pytest

from modelbenchtools.errors import ExamError

BWRAP_FIXED = [
    "--unshare-all", "--die-with-parent", "--new-session", "--uid", "65534", "--gid", "65534",
    "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
    "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/sbin", "/sbin",
    "--ro-bind", "/etc/alternatives", "/etc/alternatives", "--ro-bind", "/etc/passwd", "/etc/passwd",
    "--proc", "/proc", "--dev", "/dev"]


def test_macos_gets_sandbox_exec_and_linux_gets_bubblewrap_each_at_its_system_path():
    from modelbenchtools.sandboxes import Sandbox, choose

    assert choose("darwin") == Sandbox("sandbox-exec", "/usr/bin/sandbox-exec")
    assert choose("linux") == Sandbox("bwrap", "/usr/bin/bwrap")


def test_a_sandbox_program_named_by_the_caller_is_the_one_used_whatever_the_system():
    from modelbenchtools.sandboxes import Sandbox, choose

    assert choose("linux", sandbox_exec="/x/sandbox-exec") == Sandbox("sandbox-exec",
                                                                      "/x/sandbox-exec")
    assert choose("darwin", bwrap="/x/bwrap") == Sandbox("bwrap", "/x/bwrap")


def test_a_system_that_is_neither_macos_nor_linux_is_refused_with_exit_5():
    from modelbenchtools.sandboxes import choose

    with pytest.raises(ExamError) as refused:
        choose("win32")
    assert refused.value.code == 5
    assert refused.value.message == (
        "exam runs a model's code only inside a sandbox: sandbox-exec on macOS, bubblewrap on "
        "Linux. This system (win32) has neither, so prove, run, faults and measure do not run "
        "here.")


def test_the_sandbox_exec_line_is_the_profile_the_scratch_folder_and_each_refused_program():
    from modelbenchtools.sandboxes import PROFILE, Sandbox

    line = Sandbox("sandbox-exec", "/x/sandbox-exec").line(
        ["/p/python3", "a b"], "/s/work", "/s", deny_exec=["/usr/bin/ssh", "/bin/ls"],
        read_only=["/t/ruff.toml"])
    assert line == [
        "/x/sandbox-exec", "-p",
        PROFILE + '(deny process-exec (literal (param "REAL_1")))\n'
                  '(deny process-exec (literal (param "REAL_2")))\n',
        "-D", "SCRATCH=/s", "-D", "REAL_1=/usr/bin/ssh", "-D", "REAL_2=/bin/ls",
        "/p/python3", "a b"]
    assert "(deny network*)" in PROFILE and "(deny file-write*)" in PROFILE


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_bubblewrap_line_shows_only_usr_and_the_scratch_folder_and_ends_with_the_command():
    from modelbenchtools.sandboxes import Sandbox

    line = Sandbox("bwrap", "/x/bwrap").line(["/usr/bin/python3", "run.py"], "/s/work", "/s")
    assert line == ["/x/bwrap", *BWRAP_FIXED, "--bind", "/s", "/s", "--remount-ro", "/", "--chdir", "/s/work",
                    "/usr/bin/python3", "run.py"]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_the_bubblewrap_line_binds_a_file_to_read_and_hides_each_real_program_once(tmp_path):
    from modelbenchtools.sandboxes import Sandbox

    real = tmp_path / "ssh-real"
    real.write_text("")
    link = tmp_path / "ssh"
    os.symlink(real, link)
    other = tmp_path / "ls"
    other.write_text("")
    real, other = os.path.realpath(real), os.path.realpath(other)
    line = Sandbox("bwrap", "/x/bwrap").line(
        ["/usr/bin/python3"], "/s", "/s", deny_exec=[str(link), real, other],
        read_only=["/t/ruff.toml"])
    assert line == ["/x/bwrap", *BWRAP_FIXED, "--bind", "/s", "/s",
                    "--ro-bind", "/t/ruff.toml", "/t/ruff.toml",
                    "--ro-bind", "/dev/null", real, "--ro-bind", "/dev/null", other,
                    "--remount-ro", "/", "--chdir", "/s", "/usr/bin/python3"]


@pytest.mark.xfail(strict=True, reason="waiting for the code")
def test_quotes_newlines_dollars_and_other_scripts_reach_bubblewrap_as_single_arguments():
    from modelbenchtools.sandboxes import Sandbox

    scratch = "/tmp/it's a \"scratch\" $HOME\nfolder é"
    command = ["/usr/bin/python3", "--out", scratch + "/out $(id).json", "; rm -rf ~"]
    line = Sandbox("bwrap", "/x/bwrap").line(command, scratch + "/work", scratch)
    assert line[len(BWRAP_FIXED) + 1:] == ["--bind", scratch, scratch, "--remount-ro", "/", "--chdir",
                                           scratch + "/work", *command]


def test_a_path_is_shown_on_linux_only_if_it_really_lies_under_usr(tmp_path):
    from modelbenchtools.sandboxes import shown_on_linux

    assert shown_on_linux("/usr/bin/python3")
    assert not shown_on_linux("/usrlocal/bin/python3")
    assert not shown_on_linux(str(tmp_path / "python3"))
    outside = tmp_path / "real-python"
    outside.write_text("")
    assert not shown_on_linux(str(outside))
