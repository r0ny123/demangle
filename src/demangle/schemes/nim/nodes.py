"""The Nim symbol tree.

The same parts-in-order shape as the Rust, Go and D trees: a node is the fragments it was
built from, so rendering concatenates and the tree cannot spell a symbol differently from
the text path.

Splitting the spelling on `.` would not do: a Nim module path holds `/`, and a routine
name can be `.` itself -- `dot___ops_17` is the operator `.`, whose demangling is
`ops..`. The tree hands the two halves over already separated.
"""

from ...core.ast import PartsNode

__all__ = ["NimName", "Path", "Symbol", "build"]


class NimName(PartsNode):
    """A routine or variable name, with its escapes undone."""

    __slots__ = ()
    kind = "name"


class Path(PartsNode):
    """The module the symbol belongs to, as a path with `/` separators."""

    __slots__ = ()
    kind = "path"


class Symbol(PartsNode):
    """A whole Nim symbol.

    `nim_kind` is what the mangling said this is -- `routine`, `type`, `type-info`,
    `marker` or `temporary` -- which the spelling alone does not always make plain.
    """

    __slots__ = ("nim_kind",)
    kind = "symbol"

    def __init__(self, parts, nim_kind):
        super().__init__(parts)
        self.nim_kind = nim_kind


def build(symbol):
    """Assemble the tree for a parsed `NimSymbol`."""
    if symbol.kind == "routine":
        return Symbol([Path([symbol.module]), ".", NimName([symbol.name])], symbol.kind)
    if symbol.name:
        prefix = symbol.text[: len(symbol.text) - len(symbol.name)]
        return Symbol([prefix, NimName([symbol.name])], symbol.kind)
    return Symbol([symbol.text], symbol.kind)
