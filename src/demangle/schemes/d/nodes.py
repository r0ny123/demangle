"""The D symbol tree.

The same parts-in-order shape as the Rust and Go trees: a node is the fragments it was
built from, so rendering concatenates and a tree cannot spell a symbol differently from
the text path.

What a caller wants from a D symbol is which module it belongs to, whether it is a
method, and what a template was instantiated with -- none of which survives splitting the
spelling on `.`, because a template argument list contains dots of its own.
"""

from ...core.ast import PartsNode

__all__ = ["DName", "Path", "Symbol", "build", "render"]


def render(part):
    """The text of a fragment, which is a string or a node."""
    return part if isinstance(part, str) else part.render()


class DName(PartsNode):
    """One path component."""

    __slots__ = ()
    kind = "name"


class Path(PartsNode):
    """The dotted path: module, then the entity within it."""

    __slots__ = ()
    kind = "path"


class Symbol(PartsNode):
    """A whole D symbol.

    `generated` is the prefix the reference gives a compiler-generated symbol -- an
    initializer, a vtable, a ClassInfo -- and empty for an ordinary one.
    """

    __slots__ = ("generated",)
    kind = "symbol"

    def __init__(self, parts, generated=""):
        super().__init__(parts)
        self.generated = generated


def build(symbol):
    """Assemble the tree for a parsed `DSymbol`."""
    parts = []
    if symbol.generated:
        parts.append(symbol.generated)
    components = symbol.components if symbol.path else []
    inner = []
    for index, component in enumerate(components):
        if index:
            inner.append(".")
        inner.append(DName((component,)))
    parts.append(Path(inner))
    if symbol.suffix:
        parts.append(symbol.suffix)
    return Symbol(parts, generated=symbol.generated)
