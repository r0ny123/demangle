r"""Demangling the symbols out of text that is not only symbols.

`nm` writes an address and a type letter before a name; a crash log writes a frame
number; an objdump listing writes a whole disassembly around one. So the useful operation
over a *file* is not "demangle this name" but "substitute every symbol-shaped word and
copy everything else through" -- which is what `c++filt`, `demumble` and `rustfilt` all
do, and what the `demangle` command does with no arguments.

rustc-demangle ships `demangle_stream` as a crate function rather than only inside
`rustfilt`, and this is the same thing, so a Python caller need neither shell out to the
command nor re-implement its tokeniser:

    >>> import demangle
    >>> demangle.demangle_text("0000000000001139 T _ZN3foo3barEv\n")
    '0000000000001139 T foo::bar()\n'

`find_symbols` is the same scan without the substitution, for a caller who needs to know
*where* in a line a symbol was -- which is the question `microsoftDemangle`'s `n_read`
out-parameter and `llvm-undname --warn-trailing` are asked in C.
"""

import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from typing import NamedTuple, Protocol

from .api import _check_language, _check_limits, _require_text
from .api import demangle as _demangle
from .core.limits import DEFAULT_LIMITS, Limits
from .core.style import DEFAULT_STYLE, Style, get_style

__all__ = ["Found", "demangle_stream", "demangle_text", "find_symbols"]

#: A candidate symbol in mixed text, deliberately wider than any one scheme: a false
#: candidate costs a failed prefix test, a missed one loses a symbol silently. `%` and `#`
#: are Delphi's (without them `@%TAutoDriver$...%@$bnot$xqv` split into a misleading
#: `@$bnot$xqv`). `<` and `>` are excluded so objdump's `call 1050 <_ZN3foo3barEv>`
#: still yields the symbol. An Objective-C method, the one name with a space, gets its
#: own alternative, anchored on `+[`/`-[` and the first `]`.
# Keep non-ASCII bytes and characters with their word: otherwise `_Z3foo` in an
# unreadable `_Z3foo\udcff` would be expanded on its own, corrupting the symbol.
# Non-ASCII punctuation is kept conservatively too, since guessing a boundary can
# change a name that the whole-name API correctly refuses.
TOKEN = re.compile(r"[+-]\[[^\[\]\r\n]*\]|(?:[A-Za-z0-9_$@?.\-+\[\]/:%#]|[^\x00-\x7f\s])+")
_ASCII_TOKEN = re.compile(r"[+-]\[[^\[\]\r\n]*\]|[A-Za-z0-9_$@?.\-+\[\]/:%#]+")

#: A word is offered only if it holds one of these: `I like Pi` must not become
#: `I like int*` (`demumble`'s warning).
TOKEN_MUST_HOLD = re.compile(r"[_$?@\[]")

#: Marker-anchored counterparts of `TOKEN` and `_ASCII_TOKEN`: match only tokens that
#: contain a `TOKEN_MUST_HOLD` character or an Objective-C method form, so plain words
#: are skipped in the C regex engine instead of rejected in Python callbacks.
#: `]` is omitted from the negative lookbehind so a token immediately following an
#: Objective-C method's closing bracket (e.g. `+[Alpha copy_it:]_Z1fv`) still matches.
_CANDIDATE_TOKEN = re.compile(
    r"[+-]\[[^\[\]\r\n]*\]"
    r"|(?<![A-Za-z0-9_$@?.\-+\[/:%#])(?<![^\x00-\x7f\s])"
    r"(?:[A-Za-z0-9.\-+\]/:%#]|[^\x00-\x7f\s])*+"
    r"[_$?@\[]"
    r"(?:[A-Za-z0-9_$@?.\-+\[\]/:%#]|[^\x00-\x7f\s])*+"
)
_ASCII_CANDIDATE_TOKEN = re.compile(
    r"[+-]\[[^\[\]\r\n]*\]"
    r"|(?<![A-Za-z0-9_$@?.\-+\[/:%#])"
    r"[A-Za-z0-9.\-+\]/:%#]*+[_$?@\[][A-Za-z0-9_$@?.\-+\[\]/:%#]*+"
)
_ASCII_WORD_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_$@?.-+[]/:%#")
_SEARCH_MARKER = TOKEN_MUST_HOLD.search
_MATCH_ASCII_CANDIDATE = _ASCII_CANDIDATE_TOKEN.match
_MATCH_CANDIDATE = _CANDIDATE_TOKEN.match


def _iter_candidates(text: str) -> Iterator[re.Match[str]]:
    """Yield candidate token matches in `text` by jumping between `TOKEN_MUST_HOLD` markers."""
    search = _SEARCH_MARKER
    marker = search(text)
    if marker is None:
        return
    ascii_text = text.isascii()
    match_at = _MATCH_ASCII_CANDIDATE if ascii_text else _MATCH_CANDIDATE
    word_chars = _ASCII_WORD_CHARS
    pos = 0
    while marker is not None:
        start = marker.start()
        if ascii_text:
            while start > pos and text[start - 1] in word_chars:
                start -= 1
        else:
            while start > pos:
                ch = text[start - 1]
                if ch in word_chars or (ord(ch) > 0x7F and not ch.isspace()):
                    start -= 1
                else:
                    break
        cm = match_at(text, start)
        if cm is None:  # pragma: no cover
            pos = marker.end()
            marker = search(text, pos)
            continue
        yield cm
        pos = cm.end()
        marker = search(text, pos)


def _sub_candidates(text: str, replace: Callable[[str], str]) -> str:
    """Substitute candidate tokens in `text`, skipping non-marker runs via `TOKEN_MUST_HOLD`."""
    search = _SEARCH_MARKER
    marker = search(text)
    if marker is None:
        return text
    ascii_text = text.isascii()
    match_at = _MATCH_ASCII_CANDIDATE if ascii_text else _MATCH_CANDIDATE
    word_chars = _ASCII_WORD_CHARS
    pos = 0
    pieces: list[str] | None = None
    changed = False
    while marker is not None:
        start = marker.start()
        if ascii_text:
            while start > pos and text[start - 1] in word_chars:
                start -= 1
        else:
            while start > pos:
                ch = text[start - 1]
                if ch in word_chars or (ord(ch) > 0x7F and not ch.isspace()):
                    start -= 1
                else:
                    break
        cm = match_at(text, start)
        if cm is None:  # pragma: no cover
            pos = marker.end()
            marker = search(text, pos)
            continue
        word = cm.group()
        replacement = replace(word)
        end = cm.end()
        next_marker = search(text, end)
        if pieces is None and next_marker is None:
            if replacement == word:
                return text
            return f"{text[:start]}{replacement}{text[end:]}"
        if pieces is None:
            pieces = []
        if replacement != word:
            changed = True
        pieces.append(text[pos:start])
        pieces.append(replacement)
        pos = end
        marker = next_marker
    if not changed or pieces is None:
        return text
    pieces.append(text[pos:])
    return "".join(pieces)


#: A marker or two, then one identifier: `@Override`, `@@Base`, `.text`. `@Name` and
#: `@@Name` are Delphi symbols, but also annotations, decorators, attributes and ELF
#: version suffixes; a reading that only drops the marker or adds its name tells a
#: caller nothing, so the filter declines it (`demangle()` still reads them). The
#: identifier may carry dots (`@GLIBCXX_3.4`, `@Swift.MainActor`).
_MARKER_AND_NAME = re.compile(r"[@.]+([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*)\Z")


#: A code offset after a symbol: objdump's `<_ZN3foo3barEv+0x10>`, a backtrace's
#: `_ZN3foo3barEv+16`, a kernel's `f+0x1c/0x40`. `+` stays in the token for the names
#: that hold one, so the offset is only taken off a word that does not read whole.
_OFFSET = re.compile(r"\+(?:0x[0-9A-Fa-f]+|[0-9]+)(?:/(?:0x[0-9A-Fa-f]+|[0-9]+))?\Z")


def _says_only_what_the_word_says(word, spelled):
    """Whether a reading of `word` adds nothing but the marker's name. See above."""
    match = _MARKER_AND_NAME.fullmatch(word)
    if match is None:
        return False
    identifier = match.group(1)
    return spelled == identifier or spelled.endswith(" " + identifier)


class Found(NamedTuple):
    """One symbol inside a longer string, and what it says."""

    start: int
    """Index of the first character of the mangled name."""

    end: int
    """Index one past its last character, so `text[start:end]` is the name."""

    mangled: str
    """The name as it appeared."""

    demangled: str
    """Its readable spelling."""


def find_symbols(
    text: str,
    *,
    language: str | Sequence[str] | None = None,
    style: str | Style | None = DEFAULT_STYLE,
    limits: Limits = DEFAULT_LIMITS,
) -> Iterator[Found]:
    """Yield every symbol in `text` that this library can read, in order.

    Only the ones it *can* read: a word that looks symbol-shaped and does not demangle is
    not a symbol, and is left out rather than reported as one that spells itself.

    The spans do not overlap and are in increasing order, so a caller can rebuild the
    string around them -- which is all `demangle_text` does.

    Raises:
        TypeError: `text` is not a `str`.
        ValueError: as `demangle()`.
    """
    # Validated here: a text with no symbols would never reach `demangle`.
    _require_text(text)
    language = _check_language(language)
    get_style(style)
    _check_limits(limits)
    return _find_symbols(text, language=language, style=style, limits=limits)


def _find_symbols(
    text: str,
    *,
    language: str | Sequence[str] | None,
    style: str | Style | None,
    limits: Limits,
) -> Iterator[Found]:
    for match in _iter_candidates(text):
        found = _read(match.group(), language, style, limits)
        if found is not None:
            name, spelled = found
            yield Found(match.start(), match.start() + len(name), name, spelled)


def _read(word, language, style, limits):
    """The symbol `word` starts with and its spelling, or `None` if it holds none.

    The symbol is the whole word, or the word less a trailing code offset.
    """
    spelled = _demangle(word, language=language, style=style, limits=limits)
    if spelled == word:
        offset = _OFFSET.search(word) if "+" in word else None
        if offset is None:
            return None
        return _read(word[: offset.start()], language, style, limits)
    if word[0] in "@." and _says_only_what_the_word_says(word, spelled):
        return None
    return word, spelled


def _make_replacer(
    language: str | Sequence[str] | None,
    style: str | Style | None,
    limits: Limits,
) -> Callable[[str], str]:
    """Build the candidate substitution callback once for a text or stream scan."""

    def replace(word: str) -> str:
        found = _read(word, language, style, limits)
        if found is None:
            return word
        name, spelled = found
        return spelled + word[len(name) :]

    return replace


def demangle_text(
    text: str,
    *,
    language: str | Sequence[str] | None = None,
    style: str | Style | None = DEFAULT_STYLE,
    limits: Limits = DEFAULT_LIMITS,
) -> str:
    """Substitute every symbol in `text`, copying everything else through unchanged.

    Never raises over the text, for the reason `demangle()` does not: this is run over
    whole files, and one unreadable word must not end the run. Like `demangle()`, it
    raises `ValueError` when `language` or `style` is not a registered name, or `limits`
    is not a `Limits`, and `TypeError` when `text` is not a `str`.
    """
    _require_text(text)
    language = _check_language(language)
    get_style(style)
    _check_limits(limits)
    return _demangle_text(text, language=language, style=style, limits=limits)


def _demangle_text(
    text: str,
    *,
    language: str | Sequence[str] | None,
    style: str | Style | None,
    limits: Limits,
) -> str:
    """`demangle_text` with its arguments already validated, for the callers that loop."""
    if not _SEARCH_MARKER(text):
        return text
    return _sub_candidates(text, _make_replacer(language, style, limits))


class _Writer(Protocol):
    def write(self, text: str, /) -> object: ...


def demangle_stream(
    fin: Iterable[str],
    fout: _Writer,
    *,
    language: str | Sequence[str] | None = None,
    style: str | Style | None = DEFAULT_STYLE,
    limits: Limits = DEFAULT_LIMITS,
) -> None:
    """`demangle_text` over a file, a line at a time.

    A line at a time rather than all at once, so this stays a pipe: someone watching
    `nm ... | demangle` should not have to wait for the input to end. `fin` is anything
    iterable by lines and `fout` anything with `write`.

    Encoding is the caller's: a symbol table holds bytes and they are not reliably UTF-8,
    so open both ends with `errors="surrogateescape"` if the input is one. The `demangle`
    command does exactly that.
    """
    language = _check_language(language)
    get_style(style)
    _check_limits(limits)
    replace = _make_replacer(language, style, limits)
    write = fout.write
    sub = _sub_candidates
    for line in fin:
        write(sub(line, replace))
