"""The structured builder: a tree a caller can walk.

`demangle()` answers "what does this name say". `parse()` answers "what are its parts" --
which namespace, which template arguments, how many parameters and of what types. Tools
that rename functions, group symbols by library, or match call signatures need the
second, and recovering it by pattern-matching the string is not workable: C++
declaration syntax nests, and nesting is what regular expressions cannot follow.

Every node re-emits itself into any builder through `build()`. That is what keeps this
module free of rendering logic: turning a tree back into text drives `SpellingBuilder`
over it, so there is exactly one implementation of declarator placement in the package
and a tree can never disagree with the fast path. It also means a new output format --
JSON, HTML, a token stream -- is a builder, not a second traversal to keep in sync.
"""

import inspect
import sys
from collections.abc import Iterable, Iterator
from typing import Any, ClassVar, TypeVar, overload

from .builder import Builder
from .errors import LimitExceeded, recursion_error_lost
from .style import Style, get_style

__all__ = [
    "AST_BUILDER",
    "Array",
    "AstBuilder",
    "Builtin",
    "Decorated",
    "Expression",
    "Function",
    "Literal",
    "MemberPointer",
    "Name",
    "Node",
    "Pack",
    "ParameterPack",
    "Pointer",
    "Qualified",
    "Qualify",
    "RValueReference",
    "Raw",
    "Reference",
    "Special",
    "Template",
    "VendorQualify",
    "builder_for",
]


def rendered(produce):
    """Run a rendering call, reporting a stack overflow as the bound it is.

    `max_depth` bounds the *parse*. Rendering the tree afterwards is a second walk with
    frames of its own -- `build` and every scheme's `render` are genuinely recursive over
    the node shapes -- so a tree that was well inside the limit can still be deeper than
    the interpreter's stack. That comes back as the bound it is rather than as
    `RecursionError`, which this package's contract says cannot escape. `demangle()` on
    the same name still answers, because it never builds the tree.

    The mangled name is not available here: a node knows its own shape and not the bytes
    it came from.
    """
    try:
        return produce()
    except RecursionError as error:
        raise LimitExceeded("", "recursion depth", sys.getrecursionlimit()) from error
    except TypeError as error:
        if not recursion_error_lost(error):
            raise
        raise LimitExceeded("", "recursion depth", sys.getrecursionlimit()) from error


_N = TypeVar("_N", bound="Node")


class Node:
    """Base class for every parsed component.

    `__slots__` throughout: a single C++ symbol can be a few hundred nodes and a binary
    a few hundred thousand symbols, so per-instance dictionaries are not affordable.
    """

    __slots__ = ("size",)
    _arity = 1
    kind: ClassVar[str] = "node"
    """What the node is, as a string to switch on: `"function"`, `"pointer"`, `"name"`.

    `demangle.node_kinds()` lists every value a tree can hold."""
    _node_fields: ClassVar[tuple[type | None, tuple[str, ...]]] = (None, ())

    #: The fields a positional `match` sees, in constructor order. Written out on every
    #: class here so type checkers see it; a scheme's own nodes get one derived in
    #: `__init_subclass__`. `tests/test_api_surface.py` keeps the two in agreement.
    __match_args__ = ()

    # `size`: an upper bound on this subtree's rendered length, set by `AstBuilder`.
    # `_arity` on declarator nodes counts the rendered pack members. A wrapper
    # applies to every member, so its width must be multiplied without walking the
    # subtree. Absent metadata means one scalar (including scheme-specific nodes).
    # Carried so the output bound is checked in constant time on a tree with shared
    # subtrees; erring high is the safe direction.

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if "__match_args__" not in cls.__dict__:
            cls.__match_args__ = _match_args(cls)

    def children(self) -> tuple[Any, ...]:
        """Direct children, in source order. Leaves return an empty tuple."""
        return ()

    def to_dict(self) -> dict[str, Any]:
        """The subtree as plain data -- dicts, lists and strings -- for `json.dumps`.

        Every node becomes a dict with a `kind` and the fields that node kind has, so the
        *role* of each child survives: a `function` has `returns`, `parameters` and
        `name`, not three anonymous children. A field holding a node becomes a nested
        dict and one holding a sequence of them becomes a list; anything else -- a
        spelling, a qualifier list, a flag -- is carried as it is.

        `kind` is the vocabulary to switch on, and `demangle.node_kinds()` is all of it.

        A node reached more than once is written out once, with an `id`, and afterwards
        as `{"$ref": id}`. This is not a size optimisation, it is the difference between
        terminating and not: the structure is a *graph*, not a tree. Itanium's
        substitutions make a component reachable from several places, and a Rust node
        names its own children twice over -- `parts` orders them and `base` and
        `arguments` say what they are -- so writing each occurrence out in full doubles
        per level. A real symbol from the Rust toolchain costs seconds and hundreds
        of megabytes that way, and there is no bound on how much worse it can get.
        """
        return rendered(lambda: _emit(self, _shared_nodes(self), {}))

    def build(self, builder: Builder) -> Any:
        """Re-emit this subtree into `builder`, returning its handle."""
        raise NotImplementedError

    def walk(self) -> Iterator[Any]:
        """Yield this node and every descendant, depth first.

        Iterative rather than recursive, and not for speed: a `yield from` per level
        means one interpreter frame per level for the whole traversal, so a tree well
        inside `max_depth` -- which bounds the *parse*, in frames of a different size --
        could still exhaust the stack here. An explicit stack cannot.
        """
        stack = [self]
        while stack:
            node = stack.pop()
            yield node
            children = node.children()
            if children:
                stack.extend(reversed(children))

    @overload
    def find(self, kind: type[_N]) -> Iterator[_N]: ...
    @overload
    def find(self, kind: str) -> Iterator[Any]: ...
    def find(self, kind: "str | type[Node]") -> Iterator[Any]:
        """Yield every descendant of the given kind, including this node.

        `kind` is a `kind` string or a node class. A class also matches its subclasses,
        and tells a type checker which fields the nodes have:

            >>> import demangle
            >>> from demangle.core.ast import Name
            >>> [name.text for name in demangle.parse("_ZN3foo3barEv").find(Name)]
            ['foo', 'bar']
        """
        if isinstance(kind, type):
            return (node for node in self.walk() if isinstance(node, kind))
        return (node for node in self.walk() if node.kind == kind)

    def render(self) -> str:
        """The text of this subtree, under the default spelling policy.

        `spell()` is the method to reach for -- it takes the `style` the tree was parsed
        under, which this cannot. A scheme whose spelling rules do not fit C++
        declarator syntax carries its fragments as text and renders by concatenating
        them, so `render()` is what its own nodes and its own tests use, and `spell()`
        delegates to it.

        It is defined on the base class so every node answers it: walking a tree and
        asking each node for its text -- the obvious thing to do with `walk()` -- must
        not fail partway through on a `Decorated` wrapper or an Itanium node. For a node
        that carries pre-rendered text this is that text; for one spelled from structure
        it is `spell()` with no declarator, which is the same string.
        """
        return self.spell()

    def spell(self, declarator: str = "", style: str | Style | None = None) -> str:
        """Render as declaration text.

        `style` selects the spelling policy, and should be the style the tree was parsed
        under: some choices -- whether a `std::` abbreviation is expanded, for instance --
        are made during parsing and are already baked into the tree, so spelling a
        gnu-parsed tree with LLVM's builder gives a mixture of the two.
        """
        builder = get_style(style).spelling_builder
        return rendered(lambda: builder.spell(self.build(builder), declarator))

    def __str__(self) -> str:
        return self.spell()

    def _fields(self):
        """Every declared slot in the class hierarchy, outermost base first.

        Takes a class as readily as an instance -- `Node._fields(SomeClass)` -- because
        `__match_args__` is computed before any instance of that class exists.

        `self.__slots__` alone gives only the most-derived class's, which is empty for
        `Pointer`, `Reference` and every other node whose state lives on a shared base --
        so comparing on it would make all of them equal regardless of content.
        """
        cls = self if isinstance(self, type) else type(self)
        owner, fields = cls._node_fields
        if owner is not cls:
            names = []
            for klass in reversed(cls.__mro__):
                slots = klass.__dict__.get("__slots__", ())
                # Python accepts one slot as a string as well as a sequence.
                if isinstance(slots, str):
                    slots = (slots,)
                for slot in slots:
                    if slot not in ("size", "_arity", "__dict__", "__weakref__") and slot not in names:
                        names.append(slot)
            # Fields belong to the class, not each node: serialization visits the same
            # shapes thousands of times. Tag the cache with its owner so subclasses
            # cannot inherit a parent's incomplete fields, while repeated reads avoid
            # constructing and looking up a class dictionary view.
            fields = tuple(names)
            cls._node_fields = (cls, fields)
        return fields

    def __repr__(self):  # pragma: no cover - debugging aid
        fields = ", ".join(f"{slot}={getattr(self, slot, None)!r}" for slot in self._fields())
        return f"{type(self).__name__}({fields})"

    def __eq__(self, other):
        if type(self) is not type(other):
            return NotImplemented
        return _equal_nodes(self, other)

    def __hash__(self):
        return _hash_node(self)


def _equal_nodes(left, right):
    """Compare each node pair once, including redundant fields in scheme graphs."""
    root_left, root_right = left, right
    pending = [(left, right)]
    seen = set()
    while pending:
        left, right = pending.pop()
        if left is right:
            continue
        if (
            type(left) is type(right)
            and isinstance(left, Node)
            and (type(left).__eq__ is Node.__eq__ or (left is root_left and right is root_right))
        ):
            pair = (id(left), id(right))
            if pair in seen:
                continue
            seen.add(pair)
            for field in reversed(left._fields()):
                pending.append((getattr(left, field, None), getattr(right, field, None)))
        elif type(left) is type(right) and type(left) in (tuple, list):
            # Sequence equality treats identical elements as equal without calling
            # their comparison, including a node occurring in both sequences.
            pair = (id(left), id(right))
            if pair in seen:
                continue
            seen.add(pair)
            if len(left) != len(right):
                return False
            pending.extend(
                (left[index], right[index]) for index in range(len(left) - 1, -1, -1) if left[index] is not right[index]
            )
        elif not bool(left == right):
            return False
    return True


class _Prehashed:
    """Give tuple hashing a child's exact hash, without expanding it again.

    Using the integer itself would change the result: Python hashes large integers
    modulo its hash prime, whereas a node's returned hash can occupy the whole word.
    """

    __slots__ = ("value",)

    def __init__(self, value):
        self.value = value

    def __hash__(self):
        return self.value


def _hash_value(value, hashes):
    if isinstance(value, Node) and type(value).__hash__ is Node.__hash__:
        return _Prehashed(hashes[id(value)])
    if type(value) is tuple:
        return tuple(_hash_value(item, hashes) for item in value)
    return value


class _DeepHash(Exception):
    pass


_ACTIVE = object()


def _hash_freeze(sequence, depth, hashes):
    if depth > 64:
        raise _DeepHash
    values = []
    for value in sequence:
        if isinstance(value, Node) and type(value).__hash__ is Node.__hash__:
            values.append(_Prehashed(_hash_visit(value, depth + 2, hashes)))
        elif type(value) is tuple:
            values.append(_hash_freeze(value, depth + 1, hashes))
        else:
            values.append(value)
    return tuple(values)


def _hash_visit(node, depth, hashes):
    key = id(node)
    cached = hashes.get(key)
    if cached is not None:
        if cached is _ACTIVE:
            raise TypeError("cannot hash a cyclic Node graph")
        return cached
    if depth > 64:
        raise _DeepHash
    hashes[key] = _ACTIVE
    fields = node._fields()
    if len(fields) == 1:
        value = getattr(node, fields[0], None)
        if isinstance(value, Node) and type(value).__hash__ is Node.__hash__:
            val = _Prehashed(_hash_visit(value, depth + 1, hashes))
        elif type(value) is tuple or isinstance(value, list):
            val = _hash_freeze(value, depth, hashes)
        else:
            val = value
        result = hash((type(node).__name__, val))
    else:
        values = []
        for field in fields:
            value = getattr(node, field, None)
            if isinstance(value, list):
                value = tuple(value)
            if isinstance(value, Node) and type(value).__hash__ is Node.__hash__:
                values.append(_Prehashed(_hash_visit(value, depth + 1, hashes)))
            elif type(value) is tuple:
                values.append(_hash_freeze(value, depth, hashes))
            else:
                values.append(value)
        result = hash((type(node).__name__, *values))
    hashes[key] = result
    return result


_INTERNAL_HASH_CODES = (
    _hash_visit.__code__,
    _hash_freeze.__code__,
    Node._fields.__code__,
    _Prehashed.__init__.__code__,
    _Prehashed.__hash__.__code__,
)


def _hash_node(root):
    try:
        return _hash_visit(root, 0, {})
    except _DeepHash:
        return _hash_node_iterative(root)
    except RecursionError as error:
        # A lowered interpreter limit or a deep caller can bind before our guard.
        # An explicit error from a foreign hash/getter is its policy, however: do
        # not retry it, or a stateful override could hide its original failure.
        traceback = error.__traceback__
        while traceback is not None and traceback.tb_next is not None:
            traceback = traceback.tb_next
        if traceback is not None and traceback.tb_frame.f_code not in _INTERNAL_HASH_CODES:
            raise
        return _hash_node_iterative(root)


def _hash_node_iterative(root):
    """Compute structural hashes in graph order, without retained mutable-node state."""
    hashes = {}
    active = set()
    pending = [(root, None)]
    while pending:
        node, values = pending.pop()
        key = id(node)
        if key in hashes:
            continue
        if values is not None:
            hashes[key] = hash((type(node).__name__, *(_hash_value(value, hashes) for value in values)))
            active.remove(key)
            continue
        if key in active:
            raise TypeError("cannot hash a cyclic Node graph")
        values = []
        for field in node._fields():
            value = getattr(node, field, None)
            # Only a field's list was historically made hashable; nested lists
            # still raise TypeError, matching Python's tuple hash semantics.
            values.append(tuple(value) if isinstance(value, list) else value)
        children = []
        inspect = list(values)
        while inspect:
            value = inspect.pop()
            if isinstance(value, Node) and type(value).__hash__ is Node.__hash__:
                children.append(value)
            elif type(value) is tuple:
                # A tuple subclass can override hashing; treat it as an opaque value.
                inspect.extend(value)
        if not children:
            # Leaves and scalar sequences need no proxies or second visit.
            hashes[key] = hash((type(node).__name__, *values))
            continue
        active.add(key)
        pending.append((node, values))
        pending.extend((child, None) for child in children)
    return hashes[id(root)]


def _nodes_in(value):
    """Every node a field's value holds, directly or inside a sequence."""
    if isinstance(value, Node):
        return (value,)
    if not isinstance(value, (list, tuple)):
        return ()
    nodes = []
    for item in value:
        if isinstance(item, Node):
            nodes.append(item)
        elif isinstance(item, (list, tuple)):
            nodes.extend(_nodes_in(item))
    return nodes


def _shared_nodes(root):
    """The nodes `to_dict` will reach more than once, by identity.

    Visits each distinct node's fields once, so this is linear in the graph however
    badly the expansion of it would blow up.
    """
    visited = set()
    shared = set()
    stack = [root]
    while stack:
        node = stack.pop()
        key = id(node)
        if key in visited:
            shared.add(key)
            continue
        visited.add(key)
        for field in node._fields():
            value = getattr(node, field, None)
            if isinstance(value, Node):
                stack.append(value)
            elif isinstance(value, (list, tuple)):
                for item in value:
                    if isinstance(item, Node):
                        stack.append(item)
                    elif isinstance(item, (list, tuple)):
                        stack.extend(_nodes_in(item))
    return shared


def _emit(node, shared, ids):
    """One node as plain data, writing a repeat as a reference to its first appearance."""
    key = id(node)
    if key in ids:
        return {"$ref": ids[key]}
    out = {"kind": node.kind}
    if key in shared:
        # Registered first, so a node that reaches itself writes a reference.
        ids[key] = len(ids)
        out["id"] = ids[key]
    for field in node._fields():
        out[field] = _plain(getattr(node, field, None), shared, ids)
    return out


def _plain(value, shared, ids):
    """A field value as plain data, converting nodes and sequences of them."""
    if isinstance(value, Node):
        return _emit(value, shared, ids)
    if isinstance(value, (list, tuple)):
        return [_plain(item, shared, ids) for item in value]
    return value


def _match_args(cls):
    """A subclass's constructor parameters, as attribute names, for `__match_args__`.

    Taken from the constructor rather than from `__slots__` because positional matching
    is positional *in the constructor* -- `Array(inner, dimension)` matches in that
    order, and the slots happen to be alphabetical. A parameter that does not become an
    attribute of the same name would make every position after it mean the wrong thing,
    so a class with one gets no positional matching at all rather than a misleading
    tuple; `Literal`'s `type_` is the one such parameter here, and loses its underscore.
    """
    try:
        parameters = list(inspect.signature(cls.__init__).parameters)[1:]
    except (TypeError, ValueError):  # pragma: no cover - a builtin or C-level __init__
        return ()
    fields = set(Node._fields(cls))
    names = []
    for parameter in parameters:
        name = parameter.rstrip("_")
        if name not in fields:
            return ()
        names.append(name)
    return tuple(names)


def _render_parts(node, memo):
    """Render a `PartsNode` DAG while memoizing shared subtrees by identity."""
    key = id(node)
    cached = memo.get(key)
    if cached is not None:
        return cached
    out = "".join(
        [
            part
            if isinstance(part, str)
            else (_render_parts(part, memo) if type(part).render is PartsNode.render else part.render())
            for part in node.parts
        ]
    )
    memo[key] = out
    return out


class PartsNode(Node):
    """A node that is the text fragments and child nodes it was built from, in output order.

    Rendering concatenates them, so a scheme whose spelling is strictly linear cannot
    have a tree that disagrees with its text path. `build()` hands a foreign builder
    finished text: re-emitting the shape through the shared builder would spell it as
    C++. `declarator` and `style` are accepted to match `Node.spell` and ignored.
    """

    __slots__ = ("parts",)
    __match_args__ = ("parts",)

    def __init__(self, parts):
        self.parts = tuple(parts)
        total = 0
        for part in self.parts:
            total += len(part) if isinstance(part, str) else part.size
        self.size = total

    def children(self):
        return tuple(part for part in self.parts if isinstance(part, Node))

    def render(self):
        return _render_parts(self, {})

    def spell(self, declarator="", style=None):
        return rendered(self.render)

    def build(self, builder):
        return builder.raw(self.render())

    @property
    def text(self):
        """The rendered text, so a caller can read a node without spelling a whole tree."""
        return self.render()


class Builtin(Node):
    """A primitive type."""

    __slots__ = ("spelling",)
    kind = "builtin"
    __match_args__ = ("spelling",)

    def __init__(self, spelling: str) -> None:
        self.spelling = spelling

    def build(self, builder):
        return builder.builtin(self.spelling)


class Name(Node):
    """A single identifier."""

    __slots__ = ("text",)
    kind = "name"
    __match_args__ = ("text",)

    def __init__(self, text: str) -> None:
        self.text = text

    def build(self, builder):
        return builder.name(self.text)


class Raw(Node):
    """Text whose spelling the scheme fixes outright, with no further structure."""

    __slots__ = ("text",)
    kind = "raw"
    __match_args__ = ("text",)

    def __init__(self, text: str) -> None:
        self.text = text

    def build(self, builder):
        return builder.raw(self.text)


class Literal(Node):
    """A constant value, such as a non-type template argument."""

    __slots__ = ("type", "value")
    kind = "literal"
    __match_args__ = ("type", "value")

    def __init__(self, type_: Node | None, value: str) -> None:
        self.type = type_
        self.value = value

    def children(self):
        return (self.type,) if self.type is not None else ()

    def build(self, builder):
        return builder.literal(self.type.build(builder) if self.type else None, self.value)


class Expression(Node):
    """A constant expression appearing in a type or a template argument.

    `parts` interleaves fixed text with operand subtrees, in output order, exactly as
    the parser reported them -- so rendering concatenates and cannot spell the
    expression differently from the text path. `form` says which shape it is: `binary`,
    `unary`, `call`, `conditional`, `sizeof`, and so on.

    Brackets, where the spelling needs them, are plain parts. Precedence is settled by
    the parser before it reports the production, because only the parser knows what the
    operand was; a consumer reading the tree sees the operands, not the punctuation.
    """

    __slots__ = ("form", "parts")
    kind = "expression"
    __match_args__ = ("form", "parts")

    def __init__(self, form: str, parts: Iterable[Node | str]) -> None:
        self.form = form
        self.parts = tuple(parts)

    def children(self):
        return tuple(p for p in self.parts if isinstance(p, Node))

    @property
    def operands(self):
        """Just the operands, without the punctuation between them."""
        return self.children()

    def build(self, builder):
        return builder.expression(self.form, [p if isinstance(p, str) else p.build(builder) for p in self.parts])


class Qualified(Node):
    """A scoped name, `a::b::c`, outermost part first."""

    __slots__ = ("parts",)
    kind = "qualified"
    __match_args__ = ("parts",)

    def __init__(self, parts: Iterable[Node]) -> None:
        self.parts = tuple(parts)

    def children(self):
        return self.parts

    def build(self, builder):
        return builder.qualified([part.build(builder) for part in self.parts])


class Template(Node):
    """A template specialisation, `base<arguments...>`."""

    __slots__ = ("angle_space", "arguments", "base")
    kind = "template"
    __match_args__ = ("base", "arguments", "angle_space")

    def __init__(self, base: Node, arguments: Iterable[Node], angle_space: bool = True) -> None:
        self.base = base
        self.arguments = tuple(arguments)
        #: Whether a style separating consecutive `>` should do so here. False after an
        #: empty trailing pack, where GNU c++filt writes `A<B<int>>`.
        self.angle_space = angle_space

    def children(self):
        return (self.base, *self.arguments)

    def build(self, builder):
        return builder.template(self.base.build(builder), [a.build(builder) for a in self.arguments], self.angle_space)


class Qualify(Node):
    """Qualifiers applied to a type, written on the right.

    `cv` says whether they are cv-qualifiers. `_Complex` and `_Imaginary` arrive here
    too and are not, which matters only because a repeated cv-qualifier collapses under
    the `gnu` style and a repeated `_Imaginary` does not. Carried on the node so that a
    tree spells what the text path spelled.
    """

    __slots__ = ("_arity", "cv", "inner", "qualifiers")
    kind = "qualify"
    __match_args__ = ("inner", "qualifiers", "cv")

    def __init__(self, inner: Node, qualifiers: Iterable[str], cv: bool = True) -> None:
        self.inner = inner
        self.qualifiers = tuple(qualifiers)
        self.cv = cv

    def children(self):
        return (self.inner,)

    def build(self, builder):
        return builder.qualify(self.inner.build(builder), self.qualifiers, cv=self.cv)


class _Unary(Node):
    __slots__ = (
        "_arity",
        "inner",
    )
    __match_args__ = ("inner",)

    def __init__(self, inner: Node) -> None:
        self.inner = inner

    def children(self):
        return (self.inner,)


class Pointer(_Unary):
    """A pointer to `inner`: `int*`."""

    __slots__ = ()
    kind = "pointer"
    __match_args__ = ("inner",)

    def build(self, builder):
        return builder.pointer(self.inner.build(builder))


class Reference(_Unary):
    """An lvalue reference to `inner`: `int&`."""

    __slots__ = ()
    kind = "reference"
    __match_args__ = ("inner",)

    def build(self, builder):
        return builder.reference(self.inner.build(builder))


class RValueReference(_Unary):
    """An rvalue reference to `inner`: `int&&`."""

    __slots__ = ()
    kind = "rvalue_reference"
    __match_args__ = ("inner",)

    def build(self, builder):
        return builder.rvalue_reference(self.inner.build(builder))


class Pack(_Unary):
    """A parameter pack expansion."""

    __slots__ = ()
    kind = "pack"
    __match_args__ = ("inner",)

    def build(self, builder):
        return builder.pack(self.inner.build(builder))


class ParameterPack(Node):
    """A pack of concrete template arguments."""

    __slots__ = (
        "_arity",
        "members",
    )
    kind = "parameter_pack"
    __match_args__ = ("members",)

    def __init__(self, members: Iterable[Node]) -> None:
        self.members = tuple(members)

    def children(self):
        return self.members

    def build(self, builder):
        return builder.parameter_pack([member.build(builder) for member in self.members])


class MemberPointer(Node):
    """A pointer to member, `Type Owner::*`."""

    __slots__ = ("_arity", "inner", "owner")
    kind = "member_pointer"
    __match_args__ = ("owner", "inner")

    def __init__(self, owner: Node, inner: Node) -> None:
        self.owner = owner
        self.inner = inner

    def children(self):
        return (self.owner, self.inner)

    def build(self, builder):
        return builder.member_pointer(self.owner.build(builder), self.inner.build(builder))


class Array(Node):
    """An array type. An empty `dimension` means an unbounded array."""

    __slots__ = ("_arity", "dimension", "inner")
    kind = "array"
    __match_args__ = ("inner", "dimension")

    def __init__(self, inner: Node, dimension: str) -> None:
        self.inner = inner
        self.dimension = dimension

    def children(self):
        return (self.inner,)

    def build(self, builder):
        return builder.array(self.inner.build(builder), self.dimension)


class VendorQualify(Node):
    """A vendor extended qualifier, spelled after the type it applies to."""

    __slots__ = ("_arity", "inner", "qualifier")
    kind = "vendor_qualify"
    __match_args__ = ("inner", "qualifier")

    def __init__(self, inner: Node, qualifier: str) -> None:
        self.inner = inner
        self.qualifier = qualifier

    def children(self):
        return (self.inner,)

    def build(self, builder):
        return builder.vendor_qualify(self.inner.build(builder), self.qualifier)


class Function(Node):
    """A function type, or a whole function declaration when `name` is present."""

    __slots__ = ("name", "parameters", "returns", "suffix")
    kind = "function"
    __match_args__ = ("returns", "parameters", "suffix", "name")

    def __init__(
        self, returns: Node | None, parameters: Iterable[Node], suffix: str = "", name: Node | None = None
    ) -> None:
        self.returns = returns
        self.parameters = tuple(parameters)
        self.suffix = suffix
        self.name = name

    def children(self):
        head = (self.returns,) if self.returns is not None else ()
        tail = (self.name,) if self.name is not None else ()
        return (*head, *self.parameters, *tail)

    def build(self, builder):
        return builder.function(
            self.returns.build(builder) if self.returns is not None else None,
            [parameter.build(builder) for parameter in self.parameters],
            self.suffix,
            self.name.build(builder) if self.name is not None else None,
        )


class Decorated(Node):
    """A symbol plus what the symbol table appended to it.

    `decoration` keeps its separator: `"@@GLIBCXX_3.4"`, `".cold"`. A tool that wants
    the undecorated entity walks to `inner`; one that wants to know which clone or which
    library version this is reads `decoration`.
    """

    __slots__ = ("decoration", "inner")
    kind = "decorated"
    __match_args__ = ("inner", "decoration")

    def __init__(self, inner: Node, decoration: str) -> None:
        self.inner = inner
        self.decoration = decoration

    def children(self) -> tuple[Any, ...]:
        return (self.inner,)

    def build(self, builder: Builder) -> Any:
        return builder.decorated(self.inner.build(builder), self.decoration)


class Special(Node):
    """A symbol *about* an entity: `vtable for Foo`, `typeinfo for Bar`."""

    __slots__ = ("inner", "label")
    kind = "special"
    __match_args__ = ("label", "inner")

    def __init__(self, label: str, inner: Node) -> None:
        self.label = label
        self.inner = inner

    def children(self):
        return (self.inner,)

    def build(self, builder):
        return builder.special(self.label, self.inner.build(builder))


#: An empty pack, which is what a declarator applied to one becomes. Stateless, so shared.
_EMPTY_PACK = ParameterPack(())
_EMPTY_PACK.size = 0
_EMPTY_PACK._arity = 0


def _sizes(nodes):
    """The widths of `nodes`, added up.

    Written as a loop rather than `sum(node.size for node in nodes)`. A generator is a
    frame resumed once per element, and this is asked of every qualified name, every
    template argument list, every parameter list and every pack -- seven times per name
    over the Itanium corpus. The loop is several times faster for three nodes.
    `spelling.py` says the same thing about its joins.
    """
    n = len(nodes)
    if n == 1:
        return nodes[0].size
    if n == 2:
        return nodes[0].size + nodes[1].size
    if not n:
        return 0
    total = 0
    for node in nodes:
        total += node.size
    return total


class AstBuilder(Builder):
    """Builds `Node` trees. The backend behind `parse()`.

    One instance serves every call. The only state is the leaf table below, which is a
    cache and does not make an answer depend on what was parsed before it.

    Each method records on the node it builds an upper bound on that subtree's rendered
    length, which is what makes `size()` constant time. Over-estimating is deliberate --
    the number enforces `max_output`, where erring high is the safe direction -- and it
    is carried rather than measured because the tree is a graph with shared subtrees, and
    walking it would be exponential in exactly the cases the bound exists to stop.

    Leaves are interned; nothing else is. Measured over the 5,913 trees of the shipped
    libstdc++: leaves are 55% of all nodes and repeat 49 times over on average -- 15,654
    `builtin` instances hold 32 distinct spellings, 8,807 `raw` instances hold 16.
    Interning them costs nothing because a leaf is keyed by its *text*, so a lookup is
    one string hash and no comparison of subtrees; it is 40% less memory over that corpus
    and, because allocating fewer objects is less work than allocating more, about 6%
    faster as well.

    Composite nodes are not interned: a composite hashes by walking its children, so
    building that table would cost several times the whole parse to save memory a caller
    may not be short of.
    `Node.__eq__` still compares composites by value, so a caller wanting to deduplicate
    a particular result can.
    """

    __slots__ = ("_builtins", "_names", "_raws", "_style")

    #: Bound on distinct leaves held, so a tool walking unrelated binaries cannot
    #: accumulate without end. Cleared wholesale when full.
    MAX_LEAVES = 4096

    def __init__(self, style=None):
        self._builtins = {}
        self._names = {}
        self._raws = {}
        # A registered name where there is one, so re-registering is picked up; else the
        # one-off style object. See `builder_for`.
        self._style = style

    def builtin(self, spelling):
        found = self._builtins.get(spelling)
        if found is not None:
            return found
        if len(self._builtins) >= self.MAX_LEAVES:
            self._builtins.clear()
        node = Builtin(spelling)
        node.size = len(spelling)
        self._builtins[spelling] = node
        return node

    def name(self, text):
        found = self._names.get(text)
        if found is not None:
            return found
        if len(self._names) >= self.MAX_LEAVES:
            self._names.clear()
        node = Name(text)
        node.size = len(text)
        self._names[text] = node
        return node

    def raw(self, text):
        found = self._raws.get(text)
        if found is not None:
            return found
        if len(self._raws) >= self.MAX_LEAVES:
            self._raws.clear()
        node = Raw(text)
        node.size = len(text)
        self._raws[text] = node
        return node

    def expression(self, form, parts):
        size = 0
        for part in parts:
            size += len(part) if isinstance(part, str) else part.size
        node = Expression(form, parts)
        node.size = size
        return node

    def literal(self, kind, value):
        node = Literal(kind, value)
        node.size = len(value) + (kind.size if kind else 0)
        return node

    def qualified(self, parts):
        n = len(parts)
        node = Qualified(parts)
        if n == 1:
            node.size = parts[0].size
        elif n == 2:
            node.size = parts[0].size + parts[1].size + 2
        else:
            node.size = _sizes(parts) + (2 * (n - 1) if n > 1 else 0)
        return node

    def template(self, base, arguments, angle_space=True):
        n = len(arguments)
        node = Template(base, arguments, angle_space)
        if n == 1:
            node.size = base.size + arguments[0].size + 5
        elif n == 2:
            node.size = base.size + arguments[0].size + arguments[1].size + 7
        else:
            node.size = base.size + _sizes(arguments) + 2 * n + 3
        return node

    def qualify(self, inner, qualifiers, cv=True):
        if not qualifiers:
            return inner
        if type(inner) is ParameterPack and not inner.members:
            return _EMPTY_PACK
        width = 0
        for qualifier in qualifiers:
            width += len(qualifier) + 1
        arity = getattr(inner, "_arity", 1)
        node = Qualify(inner, qualifiers, cv=cv)
        node.size = inner.size + width * arity
        if arity != 1:
            node._arity = arity
        return node

    def pointer(self, inner):
        if type(inner) is ParameterPack and not inner.members:
            return _EMPTY_PACK
        arity = getattr(inner, "_arity", 1)
        node = Pointer(inner)
        node.size = inner.size + 3 * arity
        if arity != 1:
            node._arity = arity
        return node

    def reference(self, inner):
        if type(inner) is ParameterPack and not inner.members:
            return _EMPTY_PACK
        arity = getattr(inner, "_arity", 1)
        node = Reference(inner)
        node.size = inner.size + 3 * arity
        if arity != 1:
            node._arity = arity
        return node

    def rvalue_reference(self, inner):
        if type(inner) is ParameterPack and not inner.members:
            return _EMPTY_PACK
        arity = getattr(inner, "_arity", 1)
        node = RValueReference(inner)
        node.size = inner.size + 4 * arity
        if arity != 1:
            node._arity = arity
        return node

    def member_pointer(self, owner, inner):
        # A pointer to a member of no class at all is no pointer.
        if (type(owner) is ParameterPack and not owner.members) or (type(inner) is ParameterPack and not inner.members):
            return _EMPTY_PACK
        owner_arity = getattr(owner, "_arity", 1)
        inner_arity = getattr(inner, "_arity", 1)
        if owner_arity != 1 and inner_arity != 1:
            # Two packs expand in step, as the spelling does.
            arity = min(owner_arity, inner_arity)
            width = owner.size + inner.size + 5 * arity
        else:
            arity = owner_arity * inner_arity
            width = owner.size * inner_arity + inner.size * owner_arity + 5 * arity
        node = MemberPointer(owner, inner)
        node.size = width
        if arity != 1:
            node._arity = arity
        return node

    def array(self, inner, dimension):
        if type(inner) is ParameterPack and not inner.members:
            return _EMPTY_PACK
        arity = getattr(inner, "_arity", 1)
        node = Array(inner, dimension)
        node.size = inner.size + (len(dimension) + 4) * arity
        if arity != 1:
            node._arity = arity
        return node

    def function(self, returns, parameters, suffix="", name=None):
        width = (returns.size + 1 if returns is not None else 0) + (name.size if name is not None else 0)
        width += _sizes(parameters) + 2 * len(parameters) + len(suffix) + 2
        node = Function(returns, parameters, suffix, name)
        node.size = width
        return node

    def pack(self, inner):
        node = Pack(inner)
        node.size = inner.size + 3
        return node

    def parameter_pack(self, members):
        # Nested packs are spliced, as `SpellingBuilder.pack_of` does: otherwise a pack
        # of one empty pack prints a stray separator (`f(int, , nn::Up)`) and `Dp`
        # expands to a different arity than the spelling path.
        # A nested pack's arity and size already cover its members, so nesting costs one
        # copy of them per level rather than a walk.
        flattened = []
        arity = size = 0
        for member in members:
            if type(member) is ParameterPack:
                flattened.extend(member.members)
                size += member.size
            else:
                flattened.append(member)
                size += member.size + 2
            arity += getattr(member, "_arity", 1)
        node = ParameterPack(flattened)
        node.size = size
        if arity != 1:
            node._arity = arity
        return node

    def vendor_qualify(self, inner, qualifier):
        if type(inner) is ParameterPack and not inner.members:
            return _EMPTY_PACK
        arity = getattr(inner, "_arity", 1)
        node = VendorQualify(inner, qualifier)
        node.size = inner.size + (len(qualifier) + 1) * arity
        if arity != 1:
            node._arity = arity
        return node

    def special(self, label, inner):
        node = Special(label, inner)
        node.size = inner.size + len(label)
        return node

    def decorated(self, inner, decoration):
        # GNU labels each clone separately; counting punctuation keeps the bound
        # constant time in the subtree size, including numeric suffix components.
        overhead = max(10, 9 * decoration.count(".")) if decoration.startswith(".") else 10
        node = Decorated(inner, decoration)
        node.size = inner.size + len(decoration) + overhead
        return node

    def spell(self, handle, declarator=""):
        return handle.spell(declarator, style=self._style)

    def size(self, handle):
        return handle.size

    def members(self, handle):
        """The members of a parameter pack, or None if this is not one."""
        return handle.members if type(handle) is ParameterPack else None


AST_BUILDER = AstBuilder()

#: One tree builder per style: a parser sometimes flattens a subtree to text mid-build
#: (a conversion operator's type), and that must use the same style as the tree.
_BUILDERS = {None: AST_BUILDER}


def builder_for(style):
    """The tree builder for `style`.

    A *registered* style is held by name, so one registered again under a name it already
    had is picked up rather than remembered, and the common path -- `parse(name)`, whose
    style is the string `"llvm"` -- is a dictionary lookup.

    A style *object* that is not the registered one under its name gets its own builder,
    holding the object. Keyed by name it would be wrong in both directions: a composed
    style like `demangle.style("llvm", msvc={...})` keeps the name `"llvm"` and would
    silently be served the registered style's builder, and a style whose name is not
    registered at all would make `parse()` raise `unknown style` from inside the parser
    while `demangle()` accepts the very same object. Building one per call matches the
    bargain `demangle()` makes for a style object: it is not cached either.

    `setdefault` rather than a lock: two threads arriving together each build one and
    the loser's is discarded, which costs an allocation and cannot produce two builders
    in use for one style.
    """
    if isinstance(style, Style):
        try:
            registered = get_style(style.name)
        except ValueError:
            registered = None
        if registered is not style:
            return AstBuilder(style)
        style = style.name
    found = _BUILDERS.get(style)
    if found is None:
        found = _BUILDERS.setdefault(style, AstBuilder(style))
    return found
