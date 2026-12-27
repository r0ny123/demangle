"""Reading Free Pascal's symbol names.

Free Pascal builds a symbol out of `$`-delimited parts in `make_mangledname`
(`compiler/symdef.pas`), and nothing in the toolchain reads one back. So the grammar here
is a transcription of that function and of the three others that feed it, and the
correctness argument is the one Go and Nim use: the parts this splits out, rejoined with
the separators the compiler uses, must reproduce the symbol exactly.

The shape, from the compiler's own comment:

    [<kind> "_$"] <unit or "P$"program> ["$_$" <scope>] ["_$$_" <name and parameters>]

* **kind** is one of nine markers saying the symbol is a table rather than code -- `VMT`,
  `RTTI`, `INIT`, `IID`, `IIDSTR`, `RESSTR`, `WRPR` -- or that it is data rather than a
  routine: `U` for a variable and `TC` for a typed constant.
* **scope** is the classes and records the thing is nested in, joined by `_$_`, and then
  any enclosing procedures. A method's scope ends in a bare `_$_`, which is why
  `TWIDGET_$__$$_AREA` has that run of underscores in it.
* **name and parameters** is the routine name, then `$` and a type per parameter, then
  `$$` and the result type.

**Case does not come back.** Pascal is case-insensitive and the compiler upper-cases
identifiers before it mangles them, so `Add` and `ADD` are one symbol. Nothing can undo
that, and this does not pretend to.

**A long parameter list does not come back either.** Over about 12 characters the
compiler replaces the whole list with `$crc` and a checksum, and over 100 characters it
does the same to a scope with `$CRC`. Both are reported as what they are rather than
guessed at.
"""

import contextlib
import re

from ...core.cache import Handoff
from ...core.errors import LimitExceeded, ReadError
from ...core.limits import DEFAULT_LIMITS

__all__ = ["FIRST_CHARACTERS", "DemangleFailure", "PascalSymbol", "detect", "parse_pascal_symbol"]

#: Markers in front of a unit name, from `rtti_mangledname`, `tstaticvarsym.mangledname`,
#: `TVMTWriter` and the interface-table writers.
KINDS = {
    "RTTI": "run-time type information for",
    "INIT": "initialisation type information for",
    "VMT": "virtual method table for",
    "IID": "interface identifier for",
    "IIDSTR": "interface identifier string for",
    "RESSTR": "resource string",
    "WRPR": "interface wrapper for",
    "TC": "typed constant",
    "U": "variable",
}

#: Longest first, so `IIDSTR` is not read as `IID`.
_KIND_PATTERN = re.compile(r"^(" + "|".join(sorted(KINDS, key=len, reverse=True)) + r")_\$(?!\$)")

_SECTION = re.compile(r"^(INIT|FINALIZE)\$_\$([A-Za-z0-9_.]+)\Z")

#: An assembler-local label, not a declaration.
_LABEL = re.compile(r"^_\$([A-Za-z0-9_.]+)\$_(L[a-z][0-9]+)\Z")

#: What replaces an over-long name part: a whole parameter list, or inside a generic
#: type's name after the parameter count.
_CHECKSUM = re.compile(r"^(?:CRC|crc)[0-9A-Fa-f]{8}(?:\.[A-Za-z0-9_.]+)?\Z|^[0-9]+\Z")
_ELIDED_PARAMETERS = re.compile(r"^(?:CRC|crc)[0-9A-Fa-f]{8}\Z")

#: Written with the parameter separator though parameterless: `AVL_TREE_$$_init$` is
#: `AVL_TREE.init()`, while `MYUNIT_$$_ADD$` has an empty parameter and is refused.
_UNIT_SECTIONS = frozenset({"init", "finalize", "init_implicit", "finalize_implicit"})

#: `overloaded_names` in `compiler/symtable.pas`. Written with a leading `$`, which keeps
#: them distinct when lower-cased for a section name.
OPERATORS = {
    "plus": "+",
    "minus": "-",
    "star": "*",
    "slash": "/",
    "equal": "=",
    "greater": ">",
    "lower": "<",
    "greater_or_equal": ">=",
    "lower_or_equal": "<=",
    "not_equal": "<>",
    "sym_diff": "><",
    "starstar": "**",
    "as": "as",
    "in": "in",
    "is": "is",
    "or": "or",
    "and": "and",
    "div": "div",
    "mod": "mod",
    "not": "not",
    "shl": "shl",
    "shr": "shr",
    "xor": "xor",
    "assign": ":=",
    "explicit": "explicit",
    "enumerator": "enumerator",
    "initialize": "initialize",
    "finalize": "finalize",
    "addref": "addref",
    "copy": "copy",
    "inc": "inc",
    "dec": "dec",
}

#: The other two names the compiler writes with a leading `$`.
CLASS_ROUTINES = {"class_constructor": "class constructor", "class_destructor": "class destructor"}

_TABLES = {"_o2s": "ordinal-to-string table", "_s2o": "string-to-ordinal table"}

_INDIRECT = "$indirect"

#: What a symbol opens with. Every form above starts with a kind marker, a unit's or a
#: program's identifier (`P$` for a program), `INIT$_$`/`FINALIZE$_$` or a label's `_$`,
#: and a Pascal identifier starts with a letter or `_` (`&begin` declares `BEGIN`; the `&`
#: is not part of the name). So nothing else can begin one -- in particular not MSVC's
#: `?` or Swift's `$s`, which carry the `$` this scheme screens on. The parser itself
#: takes any unit text, so `detect` checks this too: without it `?A_$$_B@@3HA`, MSVC's
#: `int A_$$_B`, was read as a routine `B@@3HA` in a unit `?A`.
FIRST_CHARACTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_"


class DemangleFailure(ReadError):
    """The name is not one this parser reads."""


class PascalSymbol:
    """One parsed Free Pascal symbol."""

    __slots__ = (
        "elided",
        "indirect",
        "kind",
        "lead",
        "name",
        "parameters",
        "raw",
        "raw_scope",
        "raw_signature",
        "result",
        "scope",
        "text",
        "unit",
        "wrapped",
    )

    def __init__(
        self,
        raw,
        text,
        kind,
        unit="",
        scope=(),
        name="",
        parameters=(),
        result=None,
        indirect=False,
        raw_scope="",
        raw_signature="",
        elided=False,
        wrapped=None,
        lead="",
    ):
        self.raw = raw
        self.text = text
        #: One of `KINDS`, or `routine`, `section`, `label`.
        self.kind = kind
        self.unit = unit
        self.scope = tuple(scope)
        self.name = name
        self.parameters = tuple(parameters)
        self.result = result
        self.indirect = indirect
        #: The scope as written; the split is not reversible (classes join with `_$_`,
        #: procedures with `_`).
        self.raw_scope = raw_scope
        #: True when a checksum replaced the parameter list, so empty `parameters` means
        #: "not recorded" rather than "none".
        self.elided = elided
        #: The name and signature as written, since an elided list cannot be expanded.
        self.raw_signature = raw_signature
        #: For a `WRPR`, the entry index and forwarded-to method as spelled text.
        self.wrapped = wrapped
        #: What `text` says before the unit: `virtual method table for `, `program `.
        self.lead = lead

    @property
    def qualified(self):
        """`UNIT.CLASS.NAME`, the part a caller usually wants."""
        return ".".join([part for part in (self.unit, *self.scope) if part] + ([self.name] if self.name else []))


def _split_signature(suffix):
    """`NAME` then `$<type>` per parameter then `$$<type>` for the result.

    A generic type is written `NAME$<count>$CRC<hex>`, so a piece that is only a count or
    a checksum belongs to the type in front of it and is not a parameter of its own.
    """
    # A leading `$` (operator, class constructor/destructor) is part of the name.
    leading = ""
    if suffix.startswith("$"):
        leading, suffix = "$", suffix[1:]
    # Over about twelve characters the compiler replaces the parameter list with a checksum.
    at = suffix.find("$")
    if at > 0 and _ELIDED_PARAMETERS.match(suffix[at + 1 :]):
        return leading + suffix[:at], None, None

    pieces = suffix.split("$")
    merged = []
    for piece in pieces:
        if merged and merged[-1] != "" and _CHECKSUM.match(piece):
            merged[-1] += "$" + piece
        else:
            merged.append(piece)
    name, rest = leading + merged[0], merged[1:]
    parameters = []
    result = None
    at = 0
    while at < len(rest):
        # An empty piece is the `$$` that marks the result.
        if rest[at] == "":
            if at + 1 < len(rest):
                result_piece = rest[at + 1]
                if not result_piece:
                    raise DemangleFailure("empty result type")
                if result is not None:
                    raise DemangleFailure("multiple result types")
                result = result_piece
                at += 2
                continue
            if name in _UNIT_SECTIONS:
                # A lone trailing separator is legal only for the compiler's own sections.
                parameters.append(rest[at])
                at += 1
                continue
            raise DemangleFailure("empty parameter type")
        parameters.append(rest[at])
        at += 1
    return name, parameters, result


def _rejoin(name, parameters, result, elided=None):
    if elided is not None:
        return name + "$" + elided
    out = name
    for parameter in parameters:
        out += "$" + parameter
    if result is not None:
        out += "$$" + result
    return out


def spell_routine_name(name):
    """`$plus` is `operator +`; `$class_constructor` is what it says."""
    if not name.startswith("$"):
        return name
    inner = name[1:]
    if inner in OPERATORS:
        return f"operator {OPERATORS[inner]}"
    if inner in CLASS_ROUTINES:
        return CLASS_ROUTINES[inner]
    return name


def _spell_signature(qualified, parameters, result):
    if parameters is None:
        return qualified + "(<parameters elided by the compiler>)"
    out = qualified
    if parameters:
        out += "(" + ", ".join(parameters) + ")"
    if result is not None:
        out += ": " + result
    return out


def _parse_wrapper(raw, unit, suffix, indirect):
    """`WRPR`: the thunk that lets a class satisfy an interface.

    Its suffix is not a signature but four parts the compiler joins with `_$_`: the
    class, the interface, which entry of the interface's table this is, and the whole
    mangled name of the method that implements it. So the last part is parsed as a symbol
    in its own right.
    """
    parts = suffix.split("_$_")
    if len(parts) < 4:
        return None
    owner, interface, index, rest = parts[0], parts[1], parts[2], "_$_".join(parts[3:])
    truncated = "$CRC" in rest
    implementation = rest
    nested = _KIND_PATTERN.match(rest)
    # A wrapper forwards to a method, never to another wrapper; reading one inside
    # another would recurse once per level of a crafted name.
    if nested is None or nested.group(1) != "WRPR":
        with contextlib.suppress(DemangleFailure):
            implementation = _read(rest).text
    tail = " (name truncated by the compiler)" if truncated else ""
    text = f"interface wrapper for {unit}.{owner}.{interface} #{index}: {implementation}{tail}"
    if indirect:
        text += " (indirect reference)"
    return PascalSymbol(
        raw,
        text,
        "WRPR",
        unit=unit,
        scope=(owner, interface),
        name=suffix,
        indirect=indirect,
        raw_signature=suffix,
        wrapped=(index, implementation, tail),
    )


def parse_pascal_symbol(name, limits=DEFAULT_LIMITS):
    """Parse `name`, returning a `PascalSymbol`, or raise `DemangleFailure`.

    Raises `LimitExceeded` for a name past `limits.max_input`.
    """
    if len(name) > limits.max_input:
        raise LimitExceeded(name, "input length", limits.max_input)
    return _read(name)


def _read(name):
    found = _LABEL.match(name)
    if found is not None:
        unit, label = found.groups()
        return PascalSymbol(name, f"assembler label {label} in {unit}", "label", unit=unit, name=label)

    found = _SECTION.match(name)
    if found is not None:
        which, unit = found.groups()
        word = "initialisation" if which == "INIT" else "finalisation"
        return PascalSymbol(name, f"{word} of {unit}", "section", unit=unit, name=which)

    indirect = name.endswith(_INDIRECT)
    body = name[: -len(_INDIRECT)] if indirect else name

    table = None
    for ending, description in _TABLES.items():
        if body.endswith(ending):
            table = description
            body = body[: -len(ending)]
            break

    kind = None
    found = _KIND_PATTERN.match(body)
    if found is not None:
        kind = found.group(1)
        body = body[found.end() :]

    at = body.find("_$$_")
    if at < 0:
        raise DemangleFailure("no unit-and-name separator")
    left, suffix = body[:at], body[at + 4 :]
    if not left or not suffix:
        raise DemangleFailure("empty unit or name")

    scope_at = left.find("$_$")
    if scope_at >= 0:
        unit, raw_scope = left[:scope_at], left[scope_at + 3 :]
    else:
        unit, raw_scope = left, ""
    if not unit:
        raise DemangleFailure("empty unit")

    if kind == "WRPR":
        wrapper = _parse_wrapper(name, unit, suffix, indirect)
        if wrapper is None:
            raise DemangleFailure("not a wrapper name")
        return wrapper

    # A method with nothing else around it leaves an empty last piece; anything there
    # instead is the chain of enclosing procedures, joined with a bare `_`.
    scope = [piece for piece in raw_scope.split("_$_") if piece] if raw_scope else []

    # `P$` keeps a program's symbols apart from a unit of the same name.
    is_program = unit.startswith("P$")
    spelled_unit = unit[2:] if is_program else unit
    qualified = ".".join([spelled_unit, *scope])

    lead = "" if kind is None else f"{KINDS[kind]} "
    if table is not None:
        lead = f"{table} for {lead}"
    if is_program:
        lead = f"program {lead}"

    if kind is None:
        name_part, parameters, result = _split_signature(suffix)
        elided = suffix[len(name_part) + 1 :] if parameters is None else None
        if _rejoin(name_part, parameters, result, elided) != suffix:
            raise DemangleFailure("the signature does not read back")
        text = _spell_signature(f"{qualified}.{spell_routine_name(name_part)}", parameters, result)
        symbol = PascalSymbol(
            name,
            lead + text,
            "routine",
            unit=unit,
            scope=scope,
            name=name_part,
            parameters=parameters if parameters is not None else (),
            result=result,
            indirect=indirect,
            raw_scope=raw_scope,
            raw_signature=suffix,
            elided=parameters is None,
            lead=lead,
        )
    else:
        symbol = PascalSymbol(
            name,
            f"{lead}{qualified}.{suffix}",
            kind,
            unit=unit,
            scope=scope,
            name=suffix,
            indirect=indirect,
            raw_scope=raw_scope,
            raw_signature=suffix,
            lead=lead,
        )

    if indirect:
        symbol.text += " (indirect reference)"
    return symbol


_READING = Handoff()


def detect(name):
    """Whether `name` is one this reads.

    The `$` in a Free Pascal symbol is not legal in a C identifier on most targets, and
    the separators are distinctive enough that the shape alone is a fair test -- but this
    parses anyway, because the parse is what establishes that the parts rejoin to the
    input.
    """
    if not name or name[0] not in FIRST_CHARACTERS or "$" not in name:
        return False
    if len(name) > DEFAULT_LIMITS.max_input:
        # Not read: detection does not know the caller's bound, and a `$` is too little
        # to claim a name on.
        return False
    try:
        symbol = parse_pascal_symbol(name)
    except DemangleFailure:
        return False
    _READING.keep(name, symbol)
    return True
