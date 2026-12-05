#!/usr/bin/env python3
"""Blow real names up to tens of kilobytes and time how long each takes to answer.

Every name is answered by `demangle()` under the default limits, in a style drawn with
it, and reported when it takes longer than `--budget` seconds, raises, or raises the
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
from demangle.core.limits import DEFAULT_LIMITS

#: Long enough to reach the paths that look at a name before refusing it for its length,
#: which is where JNI's detection was quadratic.
MAX_LENGTH = 4 * DEFAULT_LIMITS.max_input

_DIGITS = re.compile(r"\d+")


def _log_uniform(rng, low, high):
    return int(math.exp(rng.uniform(math.log(low), math.log(high))))


def amplify(rng, name, max_length):
    """`name` with up to three of its pieces repeated or its counts made huge, as `(text,
    times)` pairs whose concatenation is the new name.

    Two repeats around a middle nest; a repeat inside a repeated piece's neighbour builds
    on a back-reference. Pieces are mostly a token or two long, the size of what amplifies.
    """
    parts = [(name, 1)]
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
            start = rng.randrange(len(text))
            end = min(len(text), start + 1 + int(rng.expovariate(1 / 3)))
            middle = [(text[start:end], max(2, _log_uniform(rng, 2, room) // (end - start)))]
        parts[at : at + 1] = [(text[:start], 1), *middle, (text[end:], 1)]
    return [(text, times) for text, times in parts if text]


def expression(parts, style):
    pieces = " + ".join(repr(text) if times == 1 else f"{text!r} * {times}" for text, times in parts)
    return f"demangle.demangle({pieces}, style={style!r})"


class _OverBudget(BaseException):
    """Not an `Exception`, which `demangle()` would take for a name it cannot read."""


def _alarm(signum, frame):
    raise _OverBudget


def timed(name, style, cutoff):
    """Seconds `demangle()` took, or `cutoff` when it was stopped there, and any exception."""
    signal.setitimer(signal.ITIMER_REAL, cutoff)
    started = time.perf_counter()
    try:
        demangle.demangle(name, style=style)
    except _OverBudget:
        return cutoff, None
    except BaseException as exc:
        return time.perf_counter() - started, exc
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    return time.perf_counter() - started, None


def peak_mib():
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1 << 20) if sys.platform == "darwin" else peak / 1024


def problem(parts, style, budget, memory):
    """Why the name `parts` spell is a finding, or None. A slow answer is timed twice so a
    stalled runner is not reported."""
    name = "".join(text * times for text, times in parts)
    before = peak_mib()
    seconds, exc = timed(name, style, 10 * budget)
    grown = peak_mib() - before
    if exc is not None:
        return f"raised {type(exc).__name__}: {exc}"
    if grown > memory:
        return f"peak memory grew {grown:.0f} MiB on {len(name)} characters"
    if seconds > budget:
        demangle.cache_clear()
        seconds = min(seconds, timed(name, style, 10 * budget)[0])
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
            drawn += 1
            reason = problem(parts, style, arguments.budget, arguments.memory)
            if reason:
                found.append((corpus, reason, expression(parts, style)))
                print(f"{corpus}: {reason}\n    {found[-1][2]}", flush=True)

    print(f"\n{drawn} names from {len(selected)} corpora, seed {arguments.seed}: {len(found)} finding(s)")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
