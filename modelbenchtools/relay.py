"""claude-relay: answers an attempt's turns, handed over in files on the server, by asking Claude's
API from the Mac (PLAN.md, "The Claude reference attempt", step 2b; Settled 30). It reaches the
server only through server-tools' server-run, and Claude only at the API given; the key comes from
ANTHROPIC_API_KEY and never leaves the Mac. Each turn's usage and cost go to its log, only added."""

import argparse
import contextlib
import hashlib
import json
import math
import os
import shlex
import subprocess
import sys
import time

from modelbenchtools import claude
from modelbenchtools.linelog import Lines
from modelbenchtools.onlyone import only_one
from modelbenchtools.roundconf import RoundError, default_settings, read_machine
from modelbenchtools.stopping import unstoppable

# Run on the server by sh, given as arguments: $1 the hand-over folder, $2 the seconds to wait.
# It prints "ended", or "request K" and the newest request while it has no answer, or "waiting". An older
# one without an answer is one the attempt gave up on: it would be paid for, and read by nobody.
WAITER = """d=$1; n=$2; i=0
while :; do
  if [ -f "$d/ended" ]; then echo ended; exit 0; fi
  best=
  for f in "$d"/request-*.json; do
    [ -f "$f" ] || continue
    k=${f##*/request-}; k=${k%.json}
    if [ -z "$best" ] || [ "$k" -gt "$best" ]; then best=$k; fi
  done
  if [ -n "$best" ] && [ ! -f "$d/answer-$best.json" ]; then echo "request $best"; cat "$d/request-$best.json"; exit 0; fi
  if [ "$i" -ge "$n" ]; then echo waiting; exit 0; fi
  sleep 1; i=$((i+1))
done"""
# Run on the server by sh: the answer on standard input, $2 bytes of it, written whole to $1. A connection that is
# lost looks there like the end of what was sent, so what came is counted before it is put in place.
WRITER = 'cat > "$1.tmp" && [ $(wc -c < "$1.tmp") -eq "$2" ] && mv "$1.tmp" "$1"'
EFFORTS = ("low", "medium", "high", "xhigh", "max")
_FAILURES = 6
# server-run's own refusals (its settings, host key, key or log; a private drive open on the server), which waiting does not mend. Every
# other exit is tried again: 255 the connection, 126 its time limit, and the command's own, as a written answer that arrived short.
_REFUSALS = (*range(120, 126), 223)


class RelayError(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.message, self.code = message, code


def _parser():
    parser = argparse.ArgumentParser(
        prog="claude-relay", description="Answer an attempt's turns, handed over in files on the "
        "server (attempt --handover), by asking Claude's API from this Mac.")
    parser.add_argument("--handover", metavar="REMOTE_FOLDER", required=True,
                        help="the attempt's --handover folder, on the server")
    parser.add_argument("--log", metavar="FILE", required=True,
                        help="the relay's log of each turn's usage and cost (JSON lines, added to)")
    parser.add_argument("--budget", metavar="USD", required=True,
                        help="the most the attempt may cost; counts what the log says was spent")
    parser.add_argument("--model", default="claude-opus-5-5")
    parser.add_argument("--effort", choices=EFFORTS, default="high")
    parser.add_argument("--prices", metavar="R,W,CR,CW",
                        help="USD a million tokens read, written, read from and written to the "
                        "cache (known for claude-opus-5-5)")
    parser.add_argument("--api", metavar="URL", default="https://api.anthropic.com")
    parser.add_argument("--settings", metavar="FILE",
                        help="this machine's settings (~/.model-bench-tools.conf): SERVER_TOOLS, "
                        "SERVER_SETTINGS, SERVER")
    parser.add_argument("--wait-seconds", type=int, default=600, metavar="N",
                        help="how long one look on the server waits for a request (600)")
    parser.add_argument("--dry-run", action="store_true",
                        help="check everything and say what would run; ask and write nothing")
    return parser


def _budget(text):
    try:
        value = float(text)
    except ValueError:
        value = 0
    if not (math.isfinite(value) and value > 0):
        raise RelayError(f"--budget {text}: give the most the attempt may cost, in US dollars, "
                         "more than 0.", 2)
    return value


def _prices(a):
    if a.prices is None:
        if a.model not in claude.PRICES:
            raise RelayError(f"no prices for {a.model}: give --prices READ,WRITTEN,CACHE_READ,"
                             "CACHE_WRITE (USD a million tokens).", 2)
        return claude.PRICES[a.model]
    try:
        figures = [float(word) for word in a.prices.split(",")]
    except ValueError:
        figures = []
    if len(figures) != 4 or not all(map(math.isfinite, figures)):
        raise RelayError(f"--prices {a.prices}: give four numbers, READ,WRITTEN,CACHE_READ,"
                         "CACHE_WRITE (USD a million tokens).", 2)
    return dict(zip(("input", "output", "cache_read", "cache_write"), figures))


@contextlib.contextmanager
def _own_log(path, dry_run):
    """The log held by this relay alone, and made if it is not there; a dry run makes none, but is refused as the relay would be."""
    if os.path.isdir(path):
        raise RelayError(f"--log {path} is a folder; give a file for the relay's log (JSON lines, "
                         "only added).", 2)
    if not dry_run:
        try:
            with open(path, "a", encoding="utf-8"):
                pass
        except OSError as error:
            raise RelayError(f"--log {path} cannot be written ({error.strerror}): name a file in a folder that is there.", 2) from None
    busy = RelayError(f"another claude-relay is at work with the log {path}: two would ask Claude everything twice, and each turn would be paid for "
                      "twice. Wait until it ends, or stop it (pgrep -fl claude-relay shows it).", 32)
    with only_one(path, busy) if os.path.exists(path) else contextlib.nullcontext():
        yield


class _Spent:
    """What a log's lines say was spent. Every turn's cost is added up: spent_usd is only what the relay that wrote the line knew of.
    A turn that was asked and has no answer counts at its cap, so that a cut hides nothing."""

    def __init__(self):
        self.answered, self.cut, self._asked = 0.0, [], None

    def read(self, event):
        if not isinstance(event, dict) or "event" not in event:
            raise ValueError
        if isinstance(event.get("cost_usd"), (int, float)):
            self.answered += event["cost_usd"]
        if event["event"] == "asked":
            self._close()
            self._asked = float(event["cap_usd"])
        elif event["event"] == "turn" or event.get("not_billed"):
            self._asked = None

    def _close(self):
        if self._asked is not None:
            self.cut.append(self._asked)
            self._asked = None

    def total(self):
        self._close()
        return self.answered + sum(self.cut)


def _spent(path):
    """(what the log says was spent, the log)."""
    found = _Spent()
    log = Lines(path, found.read, lambda number: RelayError(
        f"{path}, line {number}, is not a line of the relay's log; give its own log, or a new file.", 4))
    return found, log


class _Kept:
    """Claude's last answer, in a file beside the log until the next one takes its place: it is paid for. That it was written on the server does not say
    that the attempt read it: one that gave up waiting asks the same again under a new number, and a question that comes again word for word is one
    whose answer the attempt never had. It is kept with the sum of what was asked, of whom, and for which attempt."""

    def __init__(self, a):
        self.a, self.path = a, a.log + ".kept"

    def _question(self, body):
        asked = {"handover": self.a.handover.rstrip("/"), "asked": claude.request(body, self.a.model, self.a.effort)}
        return hashlib.sha256(json.dumps(asked, sort_keys=True).encode()).hexdigest()

    def put(self, body, answer, k):
        """The answer kept. Where it cannot be, that is said: it is in hand, and goes to the attempt all the same."""
        try:
            with open(self.path + ".tmp", "w", encoding="utf-8") as handle:
                json.dump({"question": self._question(body), "answer": answer}, handle)
            os.replace(self.path + ".tmp", self.path)
        except OSError as error:
            print(f"request {k}: its answer could not be kept here ({error.strerror}): if it is lost on its way, it is bought again", flush=True)

    def answer_to(self, body):
        """The answer kept for this question, or None."""
        try:
            with open(self.path, encoding="utf-8") as handle:
                kept = json.load(handle)
            return kept["answer"] if kept["question"] == self._question(body) else None
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError):
            print(f"claude-relay: {self.path} cannot be read, so the answer it kept, if any, is lost", flush=True)
            return None


def _shown(number):
    return f"{number:g}"


class _Relay:
    def __init__(self, a, machine, settings_path, clock, sleep):
        self.a, self.clock, self.sleep = a, clock, sleep
        self.program = os.path.join(machine.server_tools, "server-run")
        if not os.access(self.program, os.X_OK):
            raise RelayError(f"server-tools' server-run is not in {machine.server_tools}; clone "
                             f"server-tools there, or set SERVER_TOOLS in {settings_path} to the "
                             "folder it is in.", 20)
        self.base = [self.program, "--settings", machine.server_settings]
        if machine.server:
            self.base += ["--server", machine.server]
        if machine.run_as:
            self.base += ["--run-as", machine.run_as]

    def wait_line(self):
        return [*self.base, "--timeout", "15m", "--args", "sh", "-c", WAITER, "sh",
                self.a.handover, str(self.a.wait_seconds)]

    def write_line(self, k, length):
        return [*self.base, "--stdin", "--args", "sh", "-c", WRITER, "sh",
                f"{self.a.handover.rstrip('/')}/answer-{k}.json", str(length)]

    def hand_over(self, k, answer):
        text = json.dumps(answer)
        self.server_run(self.write_line(k, len(text)), text)

    def server_run(self, line, given=None):
        """server-run's output, retried after a failure; six failures in a row end the relay."""
        for tried in range(1, _FAILURES + 1):
            done = subprocess.run(line, input=given, capture_output=True, text=True, check=False)
            if done.returncode == 0:
                return done.stdout
            said = (done.stderr.strip().splitlines() or ["no message"])[-1][:300]
            if done.returncode in _REFUSALS:
                raise RelayError(f"server-run refused (exit {done.returncode}: {said}); waiting does not mend that, so the relay "
                                 "stopped. Mend what it says, then run it again: the attempt waits, and asks again.", 22)
            if tried < _FAILURES:
                self.sleep(30)
        raise RelayError(f"server-run failed {_FAILURES} times in a row (exit {done.returncode}: "
                         f"{said}); the relay stopped. Run it again when the server can be "
                         "reached: the attempt waits, and asks again.", 23)


def _log(path, **event):
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")


def _request(text, k):
    try:
        body = json.loads(text)
    except ValueError:
        body = None
    if not (isinstance(body, dict) and isinstance(body.get("messages"), list)
            and isinstance(body.get("max_tokens"), int)):
        return None, (f"request {k} is not a request the relay can read (JSON with model, "
                      "max_tokens and messages)")
    return body, None


def _run(a, clock, sleep):
    budget = _budget(a.budget)
    prices = _prices(a)
    home = os.path.expanduser("~")
    settings_path = a.settings or default_settings(home)
    try:
        machine = read_machine(settings_path, home)
    except RoundError as error:
        raise RelayError(error.message, error.code) from None
    try:
        key = claude.key_from_environment()
    except claude.ClaudeError as error:
        raise RelayError(str(error), 5) from None
    relay = _Relay(a, machine, settings_path, clock, sleep)
    with _own_log(a.log, a.dry_run):
        return _answer_turns(a, relay, budget, prices, key)


def _ask(a, clock, prices, key, body, k, spent, kept):
    """One question asked of Claude: the answer for the attempt, and what it cost, or may have."""
    started = clock()
    sent = claude.request(body, a.model, a.effort)
    cap = claude.most(sent, prices)
    _log(a.log, event="asked", request=int(k), cap_usd=round(cap, 6))
    try:
        reply = claude.ask(a.api, sent, key)
    except claude.ClaudeError as error:
        cost = 0 if error.not_billed else cap
        _log(a.log, event="error", request=int(k), error=str(error), **({"not_billed": True} if error.not_billed else {}))
        print(f"request {k}: error: {error}", flush=True)
        if cost:
            print(f"request {k}: counted at the most it may cost, USD {cost:.2f}", flush=True)
        return {"error": str(error), "seconds": round(clock() - started, 1)}, cost
    seconds = round(clock() - started, 1)
    text, reasoning, usage, finish = claude.answer(reply)
    try:
        cost = claude.cost(usage, prices)
    except claude.ClaudeError as error:
        _log(a.log, event="error", request=int(k), error=str(error))
        raise RelayError(f"{error}. This turn was paid for and is not in the cost on record, so the relay stopped; do not run it "
                         "again until that is mended.", 5) from None
    spent += cost
    answer = {"text": text, "reasoning": reasoning, "usage": usage, "finish": finish, "seconds": seconds}
    # Both or neither: an answer that is kept is one whose cost is on record.
    with unstoppable():
        _log(a.log, event="turn", request=int(k), finish=finish, usage=usage, seconds=seconds,
             cost_usd=round(cost, 6), spent_usd=round(spent, 6))
        kept.put(body, answer, k)
    read = sum(usage.get(name) or 0 for name in (
        "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    print(f"request {k}: {finish}, {read} in / {usage.get('output_tokens') or 0} out, "
          f"USD {cost:.4f} (USD {spent:.2f} of {_shown(_budget(a.budget))} spent)", flush=True)
    return answer, cost


def _answer_turns(a, relay, budget, prices, key):
    """Each request answered until the attempt ends, or the next turn could pass the budget."""
    found, log = _spent(a.log)
    spent, kept = found.total(), _Kept(a)
    if found.cut:
        count = len(found.cut)
        print(f"claude-relay: {count} turn{' was' if count == 1 else 's were'} asked and never answered: "
              f"{'it is' if count == 1 else 'each is'} counted at the most it may cost, USD {sum(found.cut):.2f}"
              f"{'' if count == 1 else ' in all'}, in what was spent")
    if not a.dry_run:
        log.mend()
    else:
        print("claude-relay: would wait for each request with:")
        print("  " + shlex.join(relay.wait_line()))
        print(f"would ask {a.model} at effort {a.effort} at {a.api}/v1/messages, budget USD "
              f"{_shown(budget)} (USD {spent:.2f} spent before), and write each answer with:")
        print("  " + shlex.join(relay.write_line("K", "BYTES")))
        print("claude-relay: dry run: nothing asked or written.")
        return 0
    _log(a.log, event="start", model=a.model, effort=a.effort, budget_usd=budget, api=a.api,
         handover=a.handover, prices=prices)
    print(f"claude-relay: {a.model} at effort {a.effort}, budget USD {_shown(budget)} (USD "
          f"{spent:.2f} spent before); turns handed over in {a.handover} on the server",
          flush=True)
    answered = False
    while True:
        out = relay.server_run(relay.wait_line())
        head, _, rest = out.partition("\n")
        if head == "ended" and answered:
            _log(a.log, event="ended", spent_usd=round(spent, 6))
            print(f"claude-relay: the attempt ended; USD {spent:.2f} spent in all")
            return 0
        if not head.startswith("request "):
            relay.sleep(1)
            continue
        k = head.split()[1]
        body, problem = _request(rest, k)
        paid_for = None if problem else kept.answer_to(body)
        cap = 0 if problem or paid_for else claude.most(claude.request(body, a.model, a.effort), prices)
        if problem:
            answer = {"error": problem}
            _log(a.log, event="error", request=int(k), error=problem)
            print(f"request {k}: error: {problem}", flush=True)
        elif paid_for:
            answer = paid_for
            _log(a.log, event="kept answer", request=int(k))
            print(f"request {k}: answered with what Claude had said to the same question; nothing asked", flush=True)
        elif spent + cap > budget:
            why = (f"the budget of USD {_shown(budget)} would be passed (USD {spent:.2f} spent, and this turn may cost up to "
                   f"USD {cap:.2f})")
            relay.hand_over(k, {"stop": why})
            _log(a.log, event="stop", request=int(k), spent_usd=round(spent, 6))
            print(f"request {k}: {why}: told the attempt to stop")
            print("claude-relay: the attempt was told to stop at the budget; run the relay again "
                  "with a higher --budget before resuming it")
            return 0
        else:
            answer, cost = _ask(a, relay.clock, prices, key, body, k, spent, kept)
            spent += cost
        relay.hand_over(k, answer)
        answered = True


def main(argv=None, clock=time.monotonic, sleep=time.sleep):
    try:
        arguments = _parser().parse_args(argv)
    except SystemExit as leaving:
        if leaving.code == 0:
            raise
        return leaving.code if isinstance(leaving.code, int) else 2
    try:
        return _run(arguments, clock, sleep)
    except RelayError as error:
        print(f"claude-relay: {error.message}", file=sys.stderr)
        return error.code
