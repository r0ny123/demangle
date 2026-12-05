# Threat model

demangle is a pure-Python library that turns mangled symbol names into readable declarations.
Every name is untrusted: it comes from a symbol table in a binary the caller didn't produce, often
malware. What is in and out of scope, and the defences already in place, are in `SECURITY.md`.
Read that first; this file only adds how to rate and where to look.

## Where input enters

Every function `src/demangle/__init__.py` exports, and the `demangle` command line
(`cli.py`, `filter.py`). Each scheme reads names in
`src/demangle/schemes/<scheme>/`; the shared reader, limits and cache are in `src/demangle/core/`.
`integrations/` holds IDA, Binary Ninja and Ghidra scripts that write the output into a database;
`playground/` renders it in a browser page.

## Severity

- Critical: code execution, or reading or writing files, from a name.
- High: a name within the default `Limits` that hangs the caller, takes memory far beyond its
  length, or kills the process (stack overflow, a crash in the mypyc-compiled build); any
  exception other than `DemanglingError` escaping `demangle()` for a string; script injection
  in the playground.
- Medium: superlinear but bounded work under the default `Limits`, control characters or
  terminal escapes reaching output, output that differs between runs or threads.
- Low: output that names a different declaration than the reference demangler does, in a way
  that would mislead someone reading a disassembly.

Spellings that differ from a reference without changing meaning are conformance bugs, not
security reports. Cost above `Limits` a caller raised on purpose is out of scope.

## How to exercise it

The image has the test suite and the reference demanglers built (`llvm-cxxfilt`, `llvm-undname`,
`c++filt` and the ones under `tools/*-reference/`). `tools/repro.py NAME` puts one name to this
library and every reference. `tools/amplify.py` times names grown to the input bound,
`tools/mutate.py` and `tools/enumerate.py` compare damaged and enumerated names against the
references, and `tools/invariants.py` checks the entry points agree with each other.

## Leave alone

`tools/`, `benchmarks/`, `docs/` and `tests/` are development code that never ships.
