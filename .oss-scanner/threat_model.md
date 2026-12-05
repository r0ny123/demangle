# Threat model

Scope, the defences already in place and the one known quadratic case are in `SECURITY.md`.
Read that first; this file only adds how to rate a finding and where to look.

## Where input enters

Every function `src/demangle/__init__.py` exports, and the `demangle` command line
(`src/demangle/cli.py`). `src/demangle/filter.py` takes whole text and finds the names in it.
Each scheme reads names in `src/demangle/schemes/<scheme>/`; the shared reader, limits and cache
are in `src/demangle/core/`. CPython wheels on PyPI also ship a mypyc-compiled build of the
Itanium path. `integrations/` holds IDA, Binary Ninja and Ghidra scripts that write the output
into a database, and `playground/` renders it in a browser page.

## Severity

- Critical: code execution, or reading or writing files, from a name.
- High: one name of any length taking over 1 s or adding over 256 MiB to peak memory under the
  default `Limits` (the thresholds `tools/amplify.py` uses), or killing the process (stack
  overflow, a crash in the compiled build); any exception escaping `demangle()` or `demangleb()`
  for the name itself, or anything but `DemanglingError` escaping the strict entry points
  (`demangle_strict`, `parse`, `signature` and the rest). A bad `language`, `style` or `limits`
  argument raising is by design. Script injection in the playground.
- Medium: superlinear work under the default `Limits` that stays under those thresholds, other
  than the Itanium substitution table `SECURITY.md` describes; control characters or terminal
  escapes reaching output; output that differs between runs or threads.
- Low: output that names a different declaration than the reference demangler does, in a way
  that would mislead someone reading a disassembly, unless a
  `tests/conformance/*-reference-defects.txt` entry or an `ACCEPTED` rule in `tools/enumerate.py`
  already says the reference is the one that is wrong.

## How to exercise it

`python -m pytest` runs the suite in about five minutes. The image has the reference demanglers
built (`llvm-cxxfilt`, `llvm-undname`, `c++filt` and the ones under `tools/*-reference/`);
`tools/repro.py NAME` puts one name to this library and every reference. `docs/testing.md`
describes the fuzzers: `tools/amplify.py`, `mutate.py`, `enumerate.py` and `invariants.py`.

The compiled build is installed in `/opt/compiled`. The tools put `src/` first on `sys.path`, so
run them and the suite with `PYTHONPATH=/opt/compiled` from a copy of the checkout with `src/`
moved aside, as CI's `compiled` job does.

The playground's Pyodide runtime and a browser are not in the image, so review `playground/*.js`
by reading it.

## Don't report

Findings in `tools/`, `benchmarks/`, `docs/` or `tests/`, other than `tools/hatch_build.py` and
`docs/build.py`: they are not in the wheel and only run on a maintainer's machine or in CI.
