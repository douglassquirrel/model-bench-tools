"""Reading a model's answer: its write, edit and run blocks, and its own tool-call forms read as
blocks (PLAN.md, "Step 2", attempt). An act is ("write", path, text), ("edit", path, old, new) or
("run", command); a run whose command is blank is kept, so that the harness can say nothing ran."""

import re

_BLOCK = re.compile(
    r"<write path=\"([^\"]+)\">\n?(.*?)\n?</write>"
    r"|<edit path=\"([^\"]+)\">\s*<old>(.*?)</old>\s*<new>(.*?)</new>\s*</edit>"
    r"|<run>(.*?)</run>",
    re.DOTALL,
)
_CALL = re.compile(r"<tool_call>\s*<function=(\w+)>(.*?)</function>\s*(?:</tool_call>)?", re.DOTALL)
_RUN = ("run", "bash", "shell", "execute")
_WRITE = ("write", "write_file", "create")
_EDIT = ("edit", "edit_file", "str_replace")


def _argument(body, *names):
    for name in names:
        found = (re.search(rf"<parameter={name}>\n?(.*?)\n?</parameter>", body, re.DOTALL)
                 or re.search(rf"<{name}>\n?(.*?)\n?</{name}>", body, re.DOTALL))
        if found:
            return found.group(1)
    return None


def _native_command(body):
    command = _argument(body, "cmd", "command", "input")
    if command is None:
        # The command written where the parameter's name goes: "<parameter=ls -la\n</parameter>".
        found = re.search(r"<parameter=(.*?)\n?</parameter>", body, re.DOTALL)
        if found:
            text = found.group(1)
            named = re.match(r"\w+>\n", text)
            command = text[named.end():] if named else text
    if command is None:
        command = re.sub(r"</?(?:parameter|function|tool_call)(?:=\w+)?>", "", body).strip()
    return command


def _native(match):
    function, body = match.group(1), match.group(2)
    if function in _RUN:
        return f"<run>{_native_command(body)}</run>"
    if function in _WRITE:
        path, text = _argument(body, "path", "file_path", "filename"), _argument(body, "content", "text")
        return f'<write path="{path}">\n{text}\n</write>' if path and text is not None else ""
    if function in _EDIT:
        path = _argument(body, "path", "file_path")
        old = _argument(body, "old", "old_string", "old_str")
        new = _argument(body, "new", "new_string", "new_str")
        if path and old is not None and new is not None:
            return f'<edit path="{path}">\n<old>{old}</old>\n<new>{new}</new>\n</edit>'
    return ""


def read_blocks(text):
    acts = []
    for match in _BLOCK.finditer(_CALL.sub(_native, text)):
        write, written, edit, old, new, command = match.groups()
        if write is not None:
            acts.append(("write", write, written))
        elif edit is not None:
            acts.append(("edit", edit, old.strip("\n"), new.strip("\n")))
        else:
            acts.append(("run", command))
    return acts
