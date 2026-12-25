import string

from ._v0 import _is_symbol_like, _strip_llvm_suffix

#: Sets rather than `in string.digits` (a substring search); tested per character.
_DIGITS = frozenset(string.digits)
_HEXDIGITS = frozenset(string.hexdigits)

#: Lowercase only, as the reference's `'0'..='9' | 'a'..='f'`: it leaves `$u00AB$` literal.
_LOWER_HEXDIGITS = frozenset(string.digits + "abcdef")

_UNESCAPED = {"SP": "@", "BP": "*", "RF": "&", "LT": "<", "GT": ">", "LP": "(", "RP": ")", "C": ","}


class UnableToLegacyDemangle(Exception):
    def __init__(self, given_str, message="Not able to demangle the given string using LegacyDemangler"):
        self.message = message
        self.given_str = given_str
        super().__init__(self.message)

    def __str__(self):
        return f"[{self.given_str}] {self.message}"


class LegacyDemangler:
    def __init__(self, keep_hash: bool = False):
        self.keep_hash = keep_hash

    def demangle(self, inpstr: str, limit: int) -> str:
        """Demangle to text.

        `limit` is accepted for one signature across both grammars; this one builds its
        output linearly in the length of the input, so there is nothing here that can
        outrun the bound the caller checks afterwards.
        """
        return self._run(inpstr)

    def structure(self, inpstr: str, limit: int):
        """Demangle to a tree, which renders to exactly what `demangle` returns.

        The same pass builds both. `_run` records where each path component begins and
        ends in the string it is assembling, and the tree is those spans with the text
        between them kept as it stands -- so concatenating the tree reproduces the
        string character for character rather than approximating it.
        """
        from . import nodes

        text = self._run(inpstr)
        parts = []
        at = 0
        for start, end in self.spans:
            if start > at:
                parts.append(text[at:start])
            parts.append(nodes.RustName((text[start:end],)))
            at = end
        if at < len(text):
            parts.append(text[at:])
        path = nodes.Path(parts)
        return nodes.Symbol((path,), hash=self.hash, suffix=self.suffix)

    def _run(self, inpstr: str) -> str:
        self.spans: list[tuple[int, int]] = []
        self.hash: str | None = None
        self.suffix = ""

        original_inpstr = inpstr
        if inpstr.startswith("__ZN"):
            inpstr = inpstr[4:]
        elif inpstr.startswith("_ZN"):
            inpstr = inpstr[3:]
        elif inpstr.startswith("ZN"):
            # Some symbol tables have already had the leading underscore stripped.
            inpstr = inpstr[2:]
        else:
            raise UnableToLegacyDemangle(original_inpstr)

        # The reference refuses any byte with bit 7 set.
        if not inpstr.isascii():
            raise UnableToLegacyDemangle(original_inpstr)

        inpstr = _strip_llvm_suffix(inpstr)

        parts: list[str] = []
        out_len = 0
        cursor = 0
        limit = len(inpstr)
        ele = 0
        digits = _DIGITS
        spans = self.spans

        while cursor < limit and inpstr[cursor] != "E":
            ch = inpstr[cursor]
            if ch not in digits:
                raise UnableToLegacyDemangle(original_inpstr)

            # By index: slicing per digit is quadratic in the symbol's length.
            length = ord(ch) - 48
            cursor += 1
            while cursor < limit and (ch := inpstr[cursor]) in digits:
                length = length * 10 + (ord(ch) - 48)
                # Once the length exceeds the whole input it cannot become valid.
                # Bound arithmetic before a malicious digit run builds a huge integer.
                if length > limit:
                    raise UnableToLegacyDemangle(original_inpstr)
                cursor += 1

            if cursor + length > limit:
                raise UnableToLegacyDemangle(original_inpstr)

            # Slice only this component. Copying the remaining path for each element
            # makes a path with many short components quadratic in its input length.
            rest = inpstr[cursor : cursor + length]
            cursor += length

            # The trailing hash disambiguates monomorphisations; `rustfilt` and Ghidra
            # omit it.
            if cursor < limit and inpstr[cursor] == "E" and self.is_rust_hash(rest):
                self.hash = rest[1:]
                break

            if ele != 0:
                parts.append("::")
                out_len += 2

            component = out_len

            if "$" not in rest:
                if "." in rest:
                    rest = rest.replace("..", "::")
                parts.append(rest)
                out_len += len(rest)
                spans.append((component, out_len))
                ele += 1
                continue

            if rest[:2] == "_$":
                rest = rest[1:]

            # Keep a cursor into the component: slicing its remaining suffix at
            # every escape makes a long escaped identifier quadratic.
            position = 0
            end = len(rest)
            dollar = -1
            while position < end:
                head = rest[position]
                if head == ".":
                    if rest[position + 1 : position + 2] == ".":
                        parts.append("::")
                        out_len += 2
                        position += 2
                    else:
                        parts.append(".")
                        out_len += 1
                        position += 1

                elif head == "$":
                    # A missing closing `$` or an empty escape stops the loop
                    # where the reference does.
                    closing = rest.find("$", position + 1)
                    if closing < position + 2:
                        break
                    escape = rest[position + 1 : closing]

                    if escape[0] == "u":
                        hex_digits = escape[1:]
                        if not hex_digits:
                            break

                        if not _LOWER_HEXDIGITS.issuperset(hex_digits):
                            break

                        c = int(hex_digits, 16)
                        # `char::from_u32` refuses surrogates (which `chr` accepts) and
                        # anything past U+10FFFF; the reference also keeps controls literal.
                        if c > 0x10FFFF or 0xD800 <= c <= 0xDFFF:
                            break
                        if c < 0x20 or 0x7F <= c <= 0x9F:
                            break
                        parts.append(chr(c))
                        out_len += 1

                        position = closing + 1
                        continue

                    else:
                        unescaped = _UNESCAPED.get(escape)
                        if unescaped is None:
                            break
                        parts.append(unescaped)
                        out_len += 1
                        position = closing + 1
                        continue

                else:
                    # Reuse the next escape across intervening dot segments instead
                    # of rescanning the whole suffix for every segment.
                    if dollar < position:
                        dollar = rest.find("$", position)
                    if dollar == -1:
                        # Left to right, as the reference pairs them: `...` is `::.`.
                        tail = rest[position:].replace("..", "::")
                        parts.append(tail)
                        out_len += len(tail)
                        position = end
                        break
                    dot = rest.find(".", position)
                    if dot == -1 or dollar < dot:
                        chunk = rest[position:dollar]
                        parts.append(chunk)
                        out_len += len(chunk)
                        position = dollar
                    else:
                        chunk = rest[position:dot]
                        parts.append(chunk)
                        out_len += len(chunk)
                        position = dot
            if position < end:
                tail = rest[position:]
                parts.append(tail)
                out_len += len(tail)
            spans.append((component, out_len))
            ele += 1

        # The hash, spelled as rustc-demangle's `{}` does (`{:#}` suppresses it), before
        # the vendor suffix. `is not None`: a bare `h` is spelled `::h`.
        if self.keep_hash and self.hash is not None:
            parts.append("::h")
            parts.append(self.hash)

        # What follows the closing `E` is kept only as a `.`-introduced vendor suffix, as
        # the reference does; otherwise `_ZN3fooE.llvm moocow` would read as `foo`.
        if cursor >= limit or inpstr[cursor] != "E":
            raise UnableToLegacyDemangle(original_inpstr)
        self.suffix = inpstr[cursor + 1 :]
        if self.suffix:
            if not (self.suffix.startswith(".") and _is_symbol_like(self.suffix)):
                raise UnableToLegacyDemangle(original_inpstr)
            parts.append(self.suffix)

        return "".join(parts)

    def is_rust_hash(self, s):
        """`h` followed by hex digits, which is the reference's whole test.

        `s` has already had its length prefix consumed, so the hash component of
        `_ZN3foo17h0123456789abcdefE` arrives here as `h0123456789abcdef`. There is no
        arm for the length-prefixed spelling, testing `s` for `17h`; it could never fire.
        The prefix scan takes the *maximal* run of digits, so `s` never begins with one --
        `19` followed by `17h...` reads as the length 1917, and the name is refused before
        this is reached at all.
        """
        return s.startswith("h") and _HEXDIGITS.issuperset(s[1:])
