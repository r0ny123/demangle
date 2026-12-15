# Reviewing demangle

Every name this library reads may come from a hostile binary. Most bugs that shipped here
were not wrong spellings but a short name costing far more than its length, so check cost
before style. The threat model and severities are in `SECURITY.md`.

## Treat as Important

- Work that grows with the input but is not charged to a bound while the name is read:
  recursion that doesn't count toward the caller's `limits.max_depth`, a back reference,
  substitution or deferred production expanded or re-read without a budget, a search that
  retries every split or candidate, a string built by `+=` or prepending inside a loop.
  Ask what bounds each new loop, recursion and copy, and in terms of what.
- A private ceiling (a module constant depth or count) where the caller's `Limits` should
  decide, or a new path that skips the bound the others share.
- A memo or cache whose key changes on every step, so it never hits, or whose size nothing
  bounds. A memo that fixes one blow-up often moves the cost somewhere uncounted.
- An exported reader or `detect()` that reads a name before checking `max_input`.
- Anything but `DemanglingError` escaping a strict entry point or an exported reader:
  `int()` over an unbounded digit run, `str.isdigit()` or `\d` (both accept non-ASCII
  digits; use `[0-9]`), `ValueError`, `UnicodeEncodeError`, `RecursionError`.
- A decoder (hex, percent, punycode, `_0XXXX` escapes) whose result can put C0 or C1
  controls or bidi overrides into the output without passing `has_control_character`.
- Output that differs from the scheme's reference demangler in `CONFORMANCE.md` with no
  test vector saying why.

A pull request that fixes a bug gets the same cost check on its fix: several past fixes
shipped a new quadratic path or memory blow-up of their own.

## Leave alone

Naming, docstring wording and formatting (ruff and ty run in CI), and the bounded quadratic
Itanium substitution table that `SECURITY.md` describes.
