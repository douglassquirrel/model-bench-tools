#!/usr/bin/env python3
"""Tier 3 check of `attempt` on the server: the real bubblewrap, a stand-in model.

Run it on the server, from the installed release, with the server's own Python:

    python3 -I /data/work/model-bench-tools/current/tests/tier3/check_attempt_on_server.py \
        --scratch /data/work/model-bench-tools/scratch

It starts a stand-in model server on 127.0.0.1 (a free port) that gives scripted answers and
counts tokens for /tokenize, runs `attempt` (beside this file, two folders up) against it five
times, and checks the log and what the stand-in was sent:

  sandbox      the real sandbox: user 65534, no network (not even the host's loopback), /usr
               read-only, the host's folders out of sight, HOME and the working folder, the
               checkers on PATH, the command time limit
  native       every tool-call form a model has used is run; an empty command never is
  start-from   a mending round: its own files, the given files read-only, the change counts
  cut-off      only an answer stopped at the length limit is taken as cut off mid-reasoning
  settings     the maker's settings sent, earlier reasoning kept, the talk trimmed by the
               server's own count, the settings logged; without them, a request as before

Every task and file is invented. It writes only in a new folder under --scratch, kept as a record,
and reaches nothing but its own stand-in. Exit 0 when every check passes, 1 when any fails.
"""

import argparse
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
ATTEMPT = os.path.join(HERE, "..", "..", "attempt")


class StandIn:
    """A model server on 127.0.0.1 answering from a list, and keeping what it was sent."""

    def __init__(self, replies):
        self.replies, self.sent, self.turn = replies, [], 0
        stand_in = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/tokenize":
                    out = {"count": sum(len(m.get("content", "")) + len(m.get("reasoning", ""))
                                        for m in body["messages"]) // 2}
                else:
                    stand_in.sent.append(body)
                    reply = stand_in.replies[min(stand_in.turn, len(stand_in.replies) - 1)]
                    stand_in.turn += 1
                    content, reasoning, finish = reply
                    content = content.replace("{PORT}", str(stand_in.port))
                    out = {"choices": [{"message": {"content": content,
                                                    "reasoning_content": reasoning},
                                        "finish_reason": finish}],
                           "usage": {"prompt_tokens": 1, "completion_tokens": 5}}
                data = json.dumps(out).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def endpoint(self):
        return f"http://127.0.0.1:{self.port}/v1/chat/completions"


def call(body):
    return "\n\n<tool_call>\n<function=run>\n" + body + "</function>\n</tool_call>"


def plain(texts):
    return [(text, "thinking", "stop") for text in texts]


class Check:
    def __init__(self, args):
        self.args = args
        self.top = tempfile.mkdtemp(prefix="attempt-check-", dir=args.scratch)
        self.settings = os.path.join(self.top, "attempt.conf")
        with open(self.settings, "w", encoding="utf-8") as handle:
            handle.write(f"BWRAP={args.bwrap}\nCHECKERS={args.checkers}\n"
                         f"PYTHON_SAID={args.python_said}\n")
        self.failed = 0

    def expect(self, name, ok):
        self.failed += not ok
        print(("PASS " if ok else "FAIL ") + name)

    def run(self, part, replies, extra=(), files=None):
        """attempt run once against a stand-in; returns the log's events and what was sent."""
        folder = os.path.join(self.top, part)
        os.makedirs(folder)
        for name, text in (files or {}).items():
            os.makedirs(os.path.dirname(os.path.join(folder, name)), exist_ok=True)
            with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
                handle.write(text)
        task = os.path.join(folder, "task.md")
        if not os.path.exists(task):
            with open(task, "w", encoding="utf-8") as handle:
                handle.write("A check of the harness: nothing to do.\n")
        stand_in = StandIn(replies)
        log = os.path.join(folder, "log.jsonl")
        line = [sys.executable, "-I", ATTEMPT, "--settings", self.settings, "--task", task,
                "--dir", os.path.join(folder, "attempt"), "--log", log, "--model", "stand-in",
                "--endpoint", stand_in.endpoint(), "--think", "on",
                "--turns", str(len(replies) + 1), "--minutes", "5", *extra]
        done = subprocess.run(line, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              check=False)
        stand_in.server.shutdown()
        print(f"-- {part}: attempt exit {done.returncode}: "
              f"{done.stdout.decode('utf-8', 'replace').strip()[:300]}")
        self.expect(f"{part}: attempt exits 0", done.returncode == 0)
        events = []
        if os.path.exists(log):
            with open(log, encoding="utf-8") as handle:
                events = [json.loads(text) for text in handle]
        return events, stand_in.sent, folder

    @staticmethod
    def results(events):
        return {e["turn"]: e["text"] for e in events if e["event"] == "results"}

    def sandbox(self):
        port_check = ("python3 -c \"import socket; socket.create_connection(('{}', {}), "
                      "timeout=3)\" 2>/dev/null; echo {}=$?")
        events, sent, folder = self.run("sandbox", plain([
            "<run>id -u; id -g</run>",
            "<run>python3 --version</run>",
            "<run>command -v ruff</run>",
            "<run>" + port_check.format("1.1.1.1", 53, "net") + "</run>",
            "<run>" + port_check.format("127.0.0.1", "{PORT}", "loop") + "</run>",
            "<run>touch /usr/model-bench-check 2>/dev/null; echo usr=$?</run>",
            "<run>ls /data 2>/dev/null; echo data=$?</run>",
            "<run>echo home=$HOME; pwd; touch here.txt && echo wrote-here</run>",
            "<run>sleep 5; echo slept</run>",
            "<run>yes</run>",
            "<done/>"]), extra=["--checkers", "--command-seconds", "2"])
        res = self.results(events)
        self.expect("sandbox: the command runs as user and group 65534",
                    "exit 0\n65534\n65534" in res.get(1, ""))
        self.expect(f"sandbox: python3 is {self.args.python_said}",
                    f"Python {self.args.python_said}" in res.get(2, ""))
        self.expect("sandbox: with --checkers, ruff is found in the checkers' folder",
                    self.args.checkers.rstrip("/") + "/ruff" in res.get(3, ""))
        self.expect("sandbox: no network outside", "net=1" in res.get(4, ""))
        self.expect("sandbox: not even the stand-in model on the host's loopback",
                    "loop=1" in res.get(5, ""))
        self.expect("sandbox: /usr is read-only", "usr=1" in res.get(6, ""))
        self.expect("sandbox: the host's folders are out of sight",
                    "data=0" not in res.get(7, "") and "data=" in res.get(7, ""))
        self.expect("sandbox: HOME is /tmp, the command runs in /work, and may write there",
                    all(word in res.get(8, "") for word in ("home=/tmp", "\n/work\n", "wrote-here")))
        self.expect("sandbox: what it wrote is in the attempt's folder",
                    os.path.isfile(os.path.join(folder, "attempt", "here.txt")))
        self.expect("sandbox: a command over --command-seconds is stopped",
                    "[stopped after 2 s]" in res.get(9, "")
                    and "slept" not in res.get(9, "").split("\n", 1)[-1]
                    and "exit 124" in res.get(9, ""))
        self.expect("sandbox: of a command that prints without end the two ends are told",
                    "exit 124\ny\ny\n" in res.get(10, "") and " characters left out ...]" in res.get(10, "")
                    and len(res.get(10, "")) < 9000)
        self.expect("sandbox: done ends it", any(e["event"] == "done" for e in events))
        self.expect("sandbox: the first message holds the rules, the second the task",
                    sent and sent[0]["messages"][0]["role"] == "system"
                    and "nothing to do" in sent[0]["messages"][1]["content"])

    def native(self):
        events, _, _ = self.run("native", plain([
            call("<parameter=echo first-$((20+3)); echo x > made.txt; ls\n</parameter>\n"),
            call("<parameter>cat made.txt; echo second\n</parameter>\n"),
            call("<parameter=\n</parameter>\n"),
            "<run>echo third</run>",
            "<done/>"]))
        res = self.results(events)
        self.expect("native: the command where the name goes is run in the sandbox",
                    res.get(1, "").startswith("[ran: echo first-") and "first-23" in res.get(1, "")
                    and "made.txt" in res.get(1, ""))
        self.expect("native: a parameter with no name is run",
                    "second" in res.get(2, "") and "\nx\n" in res.get(2, ""))
        self.expect("native: an empty command runs nothing and says so",
                    res.get(3, "").startswith("[nothing was run:"))
        self.expect("native: a plain run block is run", "third" in res.get(4, ""))

    def start_from_run(self):
        files = {"start/prog.py": "print('old greeting')\nprint('kept line')\n",
                 "start/README.md": "What it does.\n", "start/DIARY.md": "Day one.\n",
                 "start/test_given.py": "# the OLD suite\n",
                 "start/__pycache__/prog.cpython-314.pyc": "invented\n",
                 "given/test_given.py": "# the NEW suite\n",
                 "given/CHANGE-REQUEST.md": "Say 'new greeting'.\n",
                 "task.md": "Mend the program as CHANGE-REQUEST.md says.\n"}
        base = os.path.join(self.top, "start-from")
        events, sent, folder = self.run("start-from", plain([
            "<run>ls; cat CHANGE-REQUEST.md; cat test_given.py; python3 prog.py</run>",
            ("<edit path=\"prog.py\">\n<old>print('old greeting')</old>\n"
             "<new>print('new greeting')</new>\n</edit>\n<run>python3 prog.py</run>"),
            "<write path=\"test_given.py\">\nhacked\n</write>",
            "<run>echo hacked > test_given.py; echo more >> DIARY.md; cat test_given.py</run>",
            "<done/>"]), extra=["--given", os.path.join(base, "given"),
                                "--start-from", os.path.join(base, "start")], files=files)
        res = self.results(events)
        changed = next((e for e in events if e["event"] == "changed-from-start"), {})
        given = next((e for e in events if e["event"] == "given-check"), {})
        counts = changed.get("files", {})
        self.expect("start-from: the rules say the folder holds its earlier work",
                    sent and "already holds your own earlier work"
                    in sent[0]["messages"][0]["content"])
        self.expect("start-from: its own files are there and the old program runs",
                    all(word in res.get(1, "") for word in ("old greeting", "DIARY.md",
                                                            "README.md")))
        self.expect("start-from: the given suite is the new one, the change request is there",
                    "the NEW suite" in res.get(1, "") and "Say 'new greeting'" in res.get(1, ""))
        self.expect("start-from: it can edit its own program",
                    "[edited prog.py]" in res.get(2, "") and "new greeting" in res.get(2, ""))
        self.expect("start-from: a write to a given file is refused",
                    "cannot be changed" in res.get(3, ""))
        self.expect("start-from: a shell overwrite of a given file does not stick",
                    "the NEW suite" in res.get(4, "") and given.get("unchanged") is True)
        self.expect("start-from: the changes are counted",
                    counts.get("prog.py") == {"lines_added": 1, "lines_removed": 1,
                                              "lines_before": 2, "lines_after": 2}
                    and counts.get("README.md") == "unchanged"
                    and counts.get("DIARY.md", {}).get("lines_added") == 1
                    and "test_given.py" not in counts and changed.get("new_files") == [])
        self.expect("start-from: nothing of the cache folder came along",
                    not os.path.exists(os.path.join(folder, "attempt", "__pycache__")))

    def cut_off(self):
        events, _, _ = self.run("cut-off", [
            ("<run>echo plain-content</run>", "", "stop"),
            ("<think>thinking that goes on and on", "", "length"),
            ("<run>echo from-content</run>", "a short thought", "stop"),
            ("", "<run>echo only-in-reasoning</run>", "stop"),
            ("<done/>", "", "stop")])
        res = self.results(events)
        self.expect("cut-off: plain content with no reasoning, ended of itself, is run",
                    "plain-content" in res.get(1, ""))
        self.expect("cut-off: stopped at the length limit mid-reasoning, nothing is run",
                    "cut off at the length limit" in res.get(2, ""))
        self.expect("cut-off: content with reasoning is run",
                    "from-content" in res.get(3, ""))
        self.expect("cut-off: a block only in the reasoning is not run",
                    "only-in-reasoning" not in res.get(4, "")
                    and "Nothing was carried out" in res.get(4, ""))
        self.expect("cut-off: done ends it", any(e["event"] == "done" for e in events))

    def settings_sent(self):
        big = "x" * 6000
        events, sent, _ = self.run("settings", [
            ("<run>echo one</run>", "THOUGHT-ONE " + big, "stop"),
            ("<run>echo two</run>", "THOUGHT-TWO " + big, "stop"),
            ("<run>echo three</run>", "THOUGHT-THREE " + big, "stop"),
            ("<run>echo four</run>", "THOUGHT-FOUR", "stop"),
            ("<done/>", "end", "stop")], extra=[
                "--temperature", "1.0", "--top-p", "0.95", "--top-k", "20", "--min-p", "0",
                "--presence-penalty", "0", "--reasoning-effort", "xhigh", "--keep-reasoning",
                "--max-tokens", "1000", "--window", "9000"])
        first = sent[0] if sent else {}
        history = [m for m in (sent[1]["messages"] if len(sent) > 1 else [])
                   if m["role"] == "assistant"]
        start = next((e for e in events if e["event"] == "start"), {})
        self.expect("settings: the sampling settings reach the server",
                    first.get("temperature") == 1.0 and first.get("top_p") == 0.95
                    and first.get("top_k") == 20 and first.get("min_p") == 0
                    and first.get("presence_penalty") == 0 and first.get("max_tokens") == 1000)
        self.expect("settings: the template options reach the server",
                    first.get("chat_template_kwargs") == {"enable_thinking": True,
                                                          "preserve_thinking": True,
                                                          "reasoning_effort": "xhigh"})
        self.expect("settings: earlier reasoning goes back as 'reasoning'",
                    bool(history) and history[0].get("reasoning", "").startswith("THOUGHT-ONE"))
        self.expect("settings: the talk is trimmed by the server's count, and a trim logged",
                    any(e["event"] == "trim" and e["tokens_after"] < e["tokens_before"]
                        and e["reasoning_dropped"] > 0 for e in events)
                    and not any(e["event"] == "trim-error" for e in events))
        self.expect("settings: the start event records the settings",
                    start.get("settings", {}).get("keep_reasoning") is True
                    and start.get("settings", {}).get("window") == 9000)
        events, sent, _ = self.run("defaults", [("<run>echo plain</run>", "short", "stop"),
                                                ("<done/>", "", "stop")])
        first = sent[0] if sent else {}
        self.expect("defaults: without the settings, a request as before",
                    first.get("temperature") == 0.6 and "top_p" not in first
                    and first.get("chat_template_kwargs") == {"enable_thinking": True}
                    and first.get("max_tokens") == 30000 and len(sent) > 1
                    and all("reasoning" not in m for m in sent[1]["messages"]))


def main():
    parser = argparse.ArgumentParser(description="Tier 3 check of attempt on the server.")
    parser.add_argument("--scratch", required=True,
                        help="an existing folder; a new folder is made in it for this check")
    parser.add_argument("--bwrap", default="/usr/bin/bwrap")
    parser.add_argument("--checkers", default="/usr/local/lib/code-checkers/bin")
    parser.add_argument("--python-said", default="3.14")
    args = parser.parse_args()
    if not os.path.isdir(args.scratch):
        print(f"check: no folder {args.scratch}; make it, or name another with --scratch",
              file=sys.stderr)
        return 2
    check = Check(args)
    print(f"checking {os.path.realpath(ATTEMPT)} in {check.top}")
    check.sandbox()
    check.native()
    check.start_from_run()
    check.cut_off()
    check.settings_sent()
    print("ALL PASSED" if not check.failed else f"{check.failed} FAILED")
    return 1 if check.failed else 0


if __name__ == "__main__":
    sys.exit(main())
