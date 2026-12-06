"""GNAT's Ada encoding, transcribed from libiberty's `ada_demangle`.

The reference is `ada_demangle` in `libiberty/cplus-dem.c`, reached as
`c++filt --format=gnat`, and it is the only one of the pre-Itanium formats libiberty
kept when the rest were dropped. GCC's `exp_dbug.ads` documents the encoding
normatively; the C is what decides behaviour where the two could be read differently,
because the C is what `c++filt` runs.

The encoding is a dotted path written with `__`, plus a small set of suffixes that say
what *kind* of entity the name is:

    yz__qrs                     yz.qrs
    oper__Oadd                  oper."+"
    p__taskobjTKB               p.taskobj              (a task body)
    prot__lock__getP            prot.lock.get          (a protected subprogram)
    ...__slice_setSR__2         ....slice_set'Read     (a stream operation)
    ...__root_controlledDF      ....root_controlled.Finalize
    p___elabb                   p'Elab_Body

What it does *not* carry is types. An Ada symbol names an entity and stops; there is no
signature to read, so nothing here spells a parameter list. That is why a name this
scheme reads is so nearly an ordinary C identifier, and why detection is the delicate
part rather than the grammar -- see `__init__.py`.

One convention differs from the reference deliberately. Where `ada_demangle` cannot read
a name it returns it wrapped in angle brackets -- `x_E` comes back as `<x_E>` -- which is
`c++filt --format=gnat` saying "not mine" in the only channel it has. This raises
`DemangleFailure` instead, and `demangle()` then returns the name unchanged, which is
this library's way of saying the same thing. The corpus records the reference's `<...>`
rows as the name unchanged for that reason.
"""

from ...core.errors import LimitExceeded, ReadError
from ...core.limits import DEFAULT_LIMITS

__all__ = ["AdaSymbol", "DemangleFailure", "demangle_ada"]


class DemangleFailure(ReadError):
    """The name is not one GNAT wrote, or not one this can read.

    The reference's `goto unknown`. Every path that reaches it corresponds to one there.
    """


#: The reference's `operators[][2]`.
_OPERATORS = {
    "Oabs": "abs",
    "Oand": "and",
    "Omod": "mod",
    "Onot": "not",
    "Oor": "or",
    "Orem": "rem",
    "Oxor": "xor",
    "Oeq": "=",
    "One": "/=",
    "Olt": "<",
    "Ole": "<=",
    "Ogt": ">",
    "Oge": ">=",
    "Oadd": "+",
    "Osubtract": "-",
    "Oconcat": "&",
    "Omultiply": "*",
    "Odivide": "/",
    "Oexpon": "**",
}

#: Longest first, so `Oadd` is not read as `Oa`.
_OPERATOR_KEYS = sorted(_OPERATORS, key=len, reverse=True)

#: `___`-introduced compiler-generated operations: the reference's `special[][2]`.
_SPECIAL = {
    "_elabb": "'Elab_Body",
    "_elabs": "'Elab_Spec",
    "_size": "'Size",
    "_alignment": "'Alignment",
    "_assign": '.":="',
}

_SPECIAL_KEYS = sorted(_SPECIAL, key=len, reverse=True)

_STREAM = {"R": "'Read", "W": "'Write", "I": "'Input", "O": "'Output"}

_CONTROLLED = {"F": ".Finalize", "A": ".Adjust"}

#: Stripped before anything else, as the reference does.
_LIBRARY_PREFIX = "_ada_"


class AdaSymbol:
    """One demangled GNAT name.

    `text` is the whole spelling. `parts` are the dot-separated components in order,
    which is what the tree is built from: an Ada name is a path and nothing else, and
    splitting `text` on `.` would be wrong the moment a component is `.":="` or the
    entity carries a `.Finalize`.
    """

    __slots__ = ("evidence", "parts", "text", "unread")

    def __init__(self, text, parts, evidence, unread=""):
        self.text = text
        self.parts = tuple(parts)
        #: What the reference stopped without reading: several suffixes abandon the
        #: rest (`...controllerDF__2` drops the `__2`). `detect` declines such names.
        self.unread = unread
        #: Which GNAT-specific encodings this name carried; empty for one
        #: indistinguishable from a C name. `detect` reads this.
        self.evidence = frozenset(evidence)

    def __repr__(self):
        return f"AdaSymbol({self.text!r})"


def _is_lower(ch):
    return "a" <= ch <= "z"


def _is_digit(ch):
    return "0" <= ch <= "9"


def demangle_ada(mangled, limits=DEFAULT_LIMITS):
    """Read a GNAT-encoded name, or raise `DemangleFailure`.

    Raises `LimitExceeded` for a name past `limits.max_input`; nothing else here bounds
    the work.

    A transcription of `ada_demangle`, following its control flow rather than
    re-deriving the grammar: the loop, the ordered suffix tests, and every `goto
    unknown`. Comments name the reference's own.
    """
    if not mangled:
        raise DemangleFailure("empty name")
    if len(mangled) > limits.max_input:
        raise LimitExceeded(mangled, "input length", limits.max_input)

    evidence = set()
    text = mangled
    if text.startswith(_LIBRARY_PREFIX):
        # "Discard leading _ada_, which is used for library level subprograms."
        text = text[len(_LIBRARY_PREFIX) :]
        evidence.add("library-prefix")

    # "All ada unit names are lower-case."
    if not text or not _is_lower(text[0]):
        raise DemangleFailure("an Ada unit name starts with a lower-case letter")

    out = []
    parts = []
    at = 0
    size = len(text)

    def rest(offset=0):
        """The character at `at + offset`, or "" past the end -- the reference's `p[n]`.

        The C reads one past the last character freely, because the string is NUL
        terminated and `p[1] == 0` is a meaningful test. Returning "" keeps those tests
        readable here without a length check at every one.
        """
        index = at + offset
        return text[index] if index < size else ""

    while True:
        start = at
        if _is_lower(rest()):
            # "An identifier, which is always lower case."
            at += 1
            # `_` continues the identifier only before a lower-case letter or digit, so
            # `x_E` leaves `_E` for the exception-marker test.
            while (
                _is_lower(rest()) or _is_digit(rest()) or (rest() == "_" and (_is_lower(rest(1)) or _is_digit(rest(1))))
            ):
                at += 1
            out.append(text[start:at])
            parts.append(text[start:at])
        elif rest() == "O":
            # "An operator name."
            for key in _OPERATOR_KEYS:
                if text.startswith(key, at):
                    at += len(key)
                    spelled = f'"{_OPERATORS[key]}"'
                    out.append(spelled)
                    parts.append(spelled)
                    evidence.add("operator")
                    break
            else:
                raise DemangleFailure("not a GNAT operator name")
        else:
            # "Not a GNAT encoding."
            raise DemangleFailure("not a GNAT encoding")

        # Suffixes: sequential `if`s in the reference, two of which can fire for one
        # name. Order and independence change readings; keep both.
        if rest() == "T" and rest(1) == "K":
            evidence.add("task")
            if rest(2) == "B" and rest(3) == "":
                # "Subprogram for task body."
                at += 3
                break
            if rest(2) == "_" and rest(3) == "_":
                # "Inner declarations in a task."
                at += 4
                out.append(".")
                continue
            raise DemangleFailure("not a GNAT task encoding")

        if rest() == "E" and rest(1) == "":
            # "Exception name." -- the reference declines these.
            raise DemangleFailure("an exception name is not demangled")

        if rest() in ("P", "N") and rest(1) == "":
            # "Protected type subprogram."
            evidence.add("protected")
            at += 1
            break

        if rest() in ("N", "S") and rest(1) == "":
            # "Enumerated type name table." Only `S` can reach here: `N` broke above.
            raise DemangleFailure("an enumerated type name table is not demangled")

        if rest() == "X":
            # "Body nested."
            evidence.add("body-nested")
            at += 1
            while rest() in ("n", "b"):
                at += 1

        if rest() == "S" and rest(1) != "" and rest(2) in ("_", ""):
            # "Stream operations."
            name = _STREAM.get(rest(1))
            if name is None:
                raise DemangleFailure("not a GNAT stream operation")
            at += 2
            out.append(name)
            parts.append(name)
            evidence.add("stream")
        elif rest() == "D":
            # "Controlled type operation."
            name = _CONTROLLED.get(rest(1))
            if name is None:
                raise DemangleFailure("not a GNAT controlled-type operation")
            out.append(name)
            parts.append(name)
            evidence.add("controlled")
            at += 2
            break

        if rest() == "_":
            if rest(1) == "_":
                # "Standard separator.  Handled first."
                at += 2
                if _is_digit(rest()):
                    # "Overloading number."
                    evidence.add("overload")
                    at += 1
                    while _is_digit(rest()) or (rest() == "_" and _is_digit(rest(1))):
                        at += 1
                    if rest() == "X":
                        evidence.add("body-nested")
                        at += 1
                        while rest() in ("n", "b"):
                            at += 1
                elif rest() == "_" and rest(1) != "_":
                    # "Special names."
                    for key in _SPECIAL_KEYS:
                        if text.startswith(key, at):
                            at += len(key)
                            out.append(_SPECIAL[key])
                            parts.append(_SPECIAL[key])
                            evidence.add("special")
                            break
                    else:
                        raise DemangleFailure("not a GNAT special name")
                    break
                else:
                    out.append(".")
                    continue
            elif rest(1) in ("B", "E"):
                # "Entry Body or barrier Evaluation."
                evidence.add("entry-body")
                at += 2
                while _is_digit(rest()):
                    at += 1
                if rest() == "s" and rest(1) == "":
                    at += 1
                    break
                raise DemangleFailure("not a GNAT entry body")
            else:
                raise DemangleFailure("not a GNAT separator")

        if rest() == "." and _is_digit(rest(1)):
            # "Nested subprogram."
            evidence.add("nested-subprogram")
            at += 2
            while _is_digit(rest()):
                at += 1

        if rest() == "":
            # "End of mangled name."
            break
        raise DemangleFailure("trailing characters after a complete GNAT name")

    return AdaSymbol("".join(out), parts, evidence, text[at:])
