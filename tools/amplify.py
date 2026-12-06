#!/usr/bin/env python3
"""Blow real names up to tens of kilobytes and time how long each takes to answer.

Every name is answered by `demangle()`, `parse()` or `detect()` under the default limits,
in a style drawn with it, and reported when it takes longer than `--budget` seconds,
raises what the call does not document, spells a control character, or raises the
process's peak memory by more than `--memory` MiB. Why, and what it has found:
docs/testing.md. The draw is seeded, so a finding reproduces exactly. POSIX only.

Usage
-----
    tools/amplify.py                     2000 names per corpus, the fixed draw
    tools/amplify.py --minutes 30        as many as fit, every corpus in turn
    tools/amplify.py --seed 7            a different draw
    tools/amplify.py --corpus msvc       only corpora whose filename holds this
"""

import argparse
import contextlib
import itertools
import math
import random
import re
import resource
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from invariants import corpora

import demangle
from demangle.core.limits import DEFAULT_LIMITS, has_control_character

#: Long enough to reach the paths that look at a name before refusing it for its length,
#: which is where JNI's detection was quadratic.
MAX_LENGTH = 4 * DEFAULT_LIMITS.max_input

_DIGITS = re.compile(r"\d+")
#: What reads as a reference to something earlier in some scheme: Itanium `S1_`/`T_`,
#: Rust `B4_`, D `QBa`, Swift `A3a`/`Sa`, g++ 2.x `T1`/`N2_1`/`B0`/`K0`, Delphi `t1`, an
#: MSVC digit. Repeating one after a long target is what most budget bugs needed.
_REFERENCE = re.compile(r"[ST][0-9A-Z]*_|[BQ][0-9A-Za-z]*?[_a-z]|A\d*[A-Za-z]|S[a-z]|[TNBKt]\d+_?|\d")


def lengthen(rng, name, max_length):
    """`name` with one length-prefixed identifier made long, so that whatever refers back
    to it stands for a lot: `(text, times)` pairs as `amplify` returns."""
    found = []
    for number in _DIGITS.finditer(name):
        if len(number.group()) > 6:
            continue
        count, end = int(number.group()), number.end()
        if 0 < count <= len(name) - end and name[end : end + count].isidentifier():
            found.append((number.start(), end, count))
    if not found:
        return [(name, 1)]
    start, end, count = rng.choice(found)
    length = _log_uniform(rng, 100, max_length // 2)
    return [(name[:start] + str(length), 1), (name[end], length), (name[end + count :], 1)]


def _log_uniform(rng, low, high):
    return int(math.exp(rng.uniform(math.log(low), math.log(high))))


def amplify(rng, name, max_length):
    """`name` with up to three of its pieces repeated or its counts made huge, as `(text,
    times)` pairs whose concatenation is the new name.

    Two repeats around a middle nest; a repeat inside a repeated piece's neighbour builds
    on a back-reference. Pieces are mostly a token or two long, the size of what amplifies.
    Half the time an identifier is made long first, and a reference is what repeats.
    """
    parts = lengthen(rng, name, max_length) if rng.random() < 0.5 else [(name, 1)]
    references = len(parts) > 1
    for _ in range(rng.choice((1, 1, 2, 2, 3))):
        length = sum(len(text) * times for text, times in parts)
        room = max_length - length
        candidates = [at for at, (text, times) in enumerate(parts) if times == 1 and text]
        if room < 2 or not candidates:
            break
        at = rng.choice(candidates)
        text = parts[at][0]
        numbers = list(_DIGITS.finditer(text))
        if numbers and rng.random() < 0.3:
            number = rng.choice(numbers)
            start, end = number.span()
            middle = [(str(_log_uniform(rng, 2, 10**20)), 1)]
            if rng.random() < 0.3:
                middle = [(rng.choice("019"), _log_uniform(rng, 2, room))]
        else:
            spans = [match.span() for match in _REFERENCE.finditer(text)] if references else []
            if spans:
                start, end = rng.choice(spans)
            else:
                start = rng.randrange(len(text))
                end = min(len(text), start + 1 + int(rng.expovariate(1 / 3)))
            middle = [(text[start:end], max(2, _log_uniform(rng, 2, room) // (end - start)))]
        parts[at : at + 1] = [(text[:start], 1), *middle, (text[end:], 1)]
    return [(text, times) for text, times in parts if text]


def expression(parts, call, style):
    pieces = " + ".join(repr(text) if times == 1 else f"{text!r} * {times}" for text, times in parts)
    if call == "detect":
        return f"demangle.detect({pieces})"
    return f"demangle.{call}({pieces}, style={style!r})"


def answer(call, name, style):
    """What `call` says of `name`, or a reason it is a finding."""
    if call == "detect":
        demangle.detect(name)
    elif call == "parse":
        with contextlib.suppress(demangle.DemanglingError):
            str(demangle.parse(name, style=style))
    else:
        spelled = demangle.demangle(name, style=style)
        if spelled != name and has_control_character(spelled):
            return f"spelled a control character: {spelled[:200]!r}"
    return None


class _OverBudget(BaseException):
    """Not an `Exception`, which `demangle()` would take for a name it cannot read."""


def _alarm(signum, frame):
    raise _OverBudget


def timed(call, name, style, cutoff):
    """Seconds `call` took, or `cutoff` when it was stopped there, and any exception or
    other finding."""
    signal.setitimer(signal.ITIMER_REAL, cutoff)
    started = time.perf_counter()
    try:
        found = answer(call, name, style)
    except _OverBudget:
        return cutoff, None
    except BaseException as exc:
        return time.perf_counter() - started, f"raised {type(exc).__name__}: {exc}"
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    return time.perf_counter() - started, found


def peak_mib():
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1 << 20) if sys.platform == "darwin" else peak / 1024


def problem(parts, call, style, budget, memory):
    """Why the name `parts` spell is a finding, or None. A slow answer is timed twice so a
    stalled runner is not reported."""
    name = "".join(text * times for text, times in parts)
    before = peak_mib()
    seconds, found = timed(call, name, style, 10 * budget)
    grown = peak_mib() - before
    if found is not None:
        return found
    if grown > memory:
        return f"peak memory grew {grown:.0f} MiB on {len(name)} characters"
    if seconds > budget:
        demangle.cache_clear()
        seconds = min(seconds, timed(call, name, style, 10 * budget)[0])
        if seconds > budget:
            return f"took {seconds:.2f} s on {len(name)} characters"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--count", type=int, default=2000, help="names per corpus; ignored with --minutes")
    parser.add_argument("--minutes", type=float, help="draw until this much time has passed")
    parser.add_argument("--seed", type=int, default=0, help="the draw; fixed by default")
    parser.add_argument("--corpus", help="only corpora whose filename holds this")
    parser.add_argument("--budget", type=float, default=1.0, help="seconds a name may take")
    parser.add_argument("--memory", type=float, default=256, help="MiB a name may add to the peak")
    parser.add_argument("--max-length", type=int, default=MAX_LENGTH, help="longest name drawn")
    arguments = parser.parse_args()

    selected = corpora(arguments.corpus)
    if not selected:
        parser.error("no usable conformance corpora found")
    signal.signal(signal.SIGALRM, _alarm)
    rng = random.Random(arguments.seed)
    styles = demangle.styles()
    deadline = None if arguments.minutes is None else time.monotonic() + 60 * arguments.minutes
    rounds = itertools.count() if deadline else range(arguments.count)

    drawn = 0
    found = []
    for _ in rounds:
        if deadline and time.monotonic() > deadline:
            break
        for corpus, seeds, _alphabet in selected:
            parts = amplify(rng, rng.choice(seeds), arguments.max_length)
            style = rng.choice(styles)
            call = rng.choice(("demangle", "demangle", "parse", "detect"))
            drawn += 1
            reason = problem(parts, call, style, arguments.budget, arguments.memory)
            if reason:
                found.append((corpus, reason, expression(parts, call, style)))
                print(f"{corpus}: {reason}\n    {found[-1][2]}", flush=True)

    print(f"\n{drawn} names from {len(selected)} corpora, seed {arguments.seed}: {len(found)} finding(s)")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
