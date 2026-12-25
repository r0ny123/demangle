"""The contract a mangling scheme implements.

A language is a `LanguagePlugin`. Nothing in `core` imports a language module at import
time, and no language imports another, so a scheme can be developed, tested, replaced or
shipped separately from everything else here.

Adding one means providing three things and registering them. It does not mean
understanding the rest of the codebase, which is the point: the project should be
approachable to a contributor who knows one ABI well and nothing else about it.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from .ast import Node
from .errors import LimitExceeded, NotMangledError
from .limits import Limits

__all__ = ["LanguagePlugin", "check_input", "wants_structure"]


@dataclass(frozen=True, slots=True)
class LanguagePlugin:
    """One mangling scheme."""

    name: str
    """Stable identifier, used in the API and on the command line: `itanium`, `msvc`."""

    detect: Callable[[str], bool]
    """Cheap test for "is this plausibly mine".

    Called on every symbol a caller offers, including the great majority that are not
    mangled at all, so it must not allocate or parse. A prefix comparison is the
    expected shape. False negatives lose symbols; false positives only cost a failed
    parse, so err towards accepting.

    The exception is a scheme whose names carry no marker, `gnuv2`, `codewarrior` and
    `ada` among them. Its `detect` screens with a substring test and then parses the
    whole name, and it must not err towards accepting: it is ordered after the
    marked schemes, and what justifies it is a measured false-positive count of zero over
    the other schemes' corpora and over real symbol tables.
    """

    parse: Callable[..., Any]
    """`parse(mangled, builder, limits=..., options=...) -> handle`.

    Raises `NotMangledError` or `ParseError` on failure; never returns a partial result.
    """

    parse_type: Callable[..., Any] | None = None
    """`parse_type(mangled, builder, limits=..., options=...) -> handle`, or None.

    A *type* encoding rather than a whole symbol -- `Pi` for `int*`, an MSVC `.PEAX`, a
    Swift type string. This is what `typeinfo` names, RTTI descriptors and vtable
    entries carry, and it is a separate entry point because a type encoding carries no
    marker saying which scheme it belongs to: `i` is a valid Itanium type and a valid
    anything-else, so it can only be read when a caller says which scheme to read it as.

    None for a scheme with no type grammar of its own, which is most of them: Go, Nim,
    Free Pascal and JNI names carry types only as text they already spell.
    """

    node_kinds: tuple[str, ...] = ()
    """Every `kind` string a tree from this scheme can hold.

    The published vocabulary. `parse()` returns a walkable tree, and without this a
    caller building on it has to read the source to learn what to switch on -- which is
    what `swift-demangle`'s `kind=` dumps and libiberty's hundred `DEMANGLE_COMPONENT_*`
    enumerators exist to avoid. `demangle.node_kinds()` is the whole of it, and
    `tests/test_api_surface.py::TestThePublishedVocabulary`
    checks it against every corpus so it cannot drift.
    """

    description: str = ""
    """One line, shown by `demangle --list-languages`."""

    aliases: Sequence[str] = field(default_factory=tuple)
    """Other names callers may use: `gnu` and `gcc` both mean `itanium`."""

    options_type: type | None = None
    """The dataclass this language accepts as `options`, if it takes any."""

    symbol_table_decorations: bool = False
    """Whether names in this scheme may carry symbol-table decorations.

    True for schemes that appear in ELF and Mach-O symbol tables, where the linker
    appends version suffixes and the compiler appends clone suffixes. It must stay False
    for MSVC, whose decorated names use `@` as their own scope separator and would be
    truncated at the first one.
    """

    spells_what_it_reads: bool = False
    """Whether a control character can reach a spelling only by being in the name.

    True lets `parse()` skip spelling a tree to look for one when the name holds none.
    It must stay False for a scheme that decodes anything into text: Go's `%1b`, JNI's
    `_0001b`, punycode. Itanium string literals are decoded too, but spelled escaped.
    """

    validates_control_characters: bool = False
    """Whether `parse()`/`parse_type()` already check the rendered output for control characters.

    True lets `parse()` skip re-walking a returned `Node` tree in `_printable()` when the
    scheme already produced and validated the full spelling during tree construction.
    """

    first_characters: str = ""
    """The characters a name of this scheme may begin with, if they are not all of them.

    An optimisation, and one the registry checks rather than trusts: a name whose first
    character is not in here is never offered to `detect`. Leave it empty -- the default
    -- for a scheme whose names have no fixed start, which costs nothing but a call. A
    wide set still pays where it leaves out another scheme's opening: Nim and Free Pascal
    declare the letters and `_`, so neither is asked about an MSVC `?` name.

    Getting it wrong loses symbols silently, so the rule is narrow: put a character here
    only if `detect` returns False for *every* name that does not begin with one of
    them. `tests/test_core.py` checks the built-in schemes against their own corpora.
    """

    priority: int = 100
    """Detection order, lower first.

    Matters only where two schemes share a prefix. Rust's legacy scheme *is* Itanium
    mangling, so Rust must be offered the name first or every Rust symbol demangles as
    a C++ one.
    """


def check_input(mangled: str, limits: Limits) -> None:
    """Refuse an empty name, or one over `limits.max_input`, before anything reads it."""
    if not mangled:
        raise NotMangledError(mangled, "empty name")
    if len(mangled) > limits.max_input:
        raise LimitExceeded(mangled, "input length", limits.max_input)


#: `wants_structure`'s answer per builder class.
_STRUCTURED: dict[type, bool] = {}


def wants_structure(builder: Any) -> bool:
    """Whether `builder` collects a tree rather than text.

    The `Builder` protocol has no flag for this and needs none: `AstBuilder` hands back
    `Node`s and `SpellingBuilder` `Spelling`s, so asking for the cheapest product says
    which it is. A third-party builder gets text unless its products are `Node`s, because
    text is the answer every builder can use and a tree of a scheme's own nodes is not.
    """
    cls = type(builder)
    answer = _STRUCTURED.get(cls)
    if answer is None:
        answer = _STRUCTURED[cls] = isinstance(builder.raw(""), Node)
    return answer


def finish(mangled: str, symbol: Any, builder: Any, limits: Limits, build: Callable[[Any], Any]) -> Any:
    """Hand a read `symbol` to `builder`: `build(symbol)` for a tree, else its `text`.

    Raises `LimitExceeded` when the text is longer than `limits.max_output`.
    """
    if len(symbol.text) > limits.max_output:
        raise LimitExceeded(mangled, "output length", limits.max_output)
    if wants_structure(builder):
        return build(symbol)
    return builder.raw(symbol.text)
