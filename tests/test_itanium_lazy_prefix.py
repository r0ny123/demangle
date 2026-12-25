"""Deferred qualified prefix assembly in Itanium substitution entries.

Nested names record every interior `<prefix>` as a substitution candidate (ABI 5.1.10).
Building `builder.qualified(parts)` eagerly on every component is O(k^2) for a name of
depth `k` even when no `S<seq-id>_` ever references an interior prefix. Recording
`_LazyPrefix` placeholders and materialising them on demand in `substitution()` keeps
nested-name parsing O(k) while preserving exact output, substitution numbering,
`to_dict()` object identity, template-specialisation guards, and `_PREFIX_BUDGET`.
"""

import pytest

import demangle
from demangle.core.ast import AstBuilder, Function, Qualified
from demangle.core.errors import LimitExceeded, ParseError
from demangle.core.limits import Limits
from demangle.core.spelling import SpellingBuilder
from demangle.schemes.itanium.options import ItaniumOptions
from demangle.schemes.itanium.parser import _PREFIX_BUDGET, ItaniumParser
from demangle.schemes.itanium.substitutions import _LazyPrefix


class _CountingSpellingBuilder(SpellingBuilder):
    def __init__(self):
        super().__init__()
        self.qualified_calls = 0
        self.qualified_parts = 0

    def qualified(self, parts):
        self.qualified_calls += 1
        self.qualified_parts += len(parts)
        return super().qualified(parts)


class _CountingAstBuilder(AstBuilder):
    def __init__(self):
        super().__init__()
        self.qualified_calls = 0
        self.qualified_parts = 0

    def qualified(self, parts):
        self.qualified_calls += 1
        self.qualified_parts += len(parts)
        return super().qualified(parts)


def _deep_nested_name(depth: int) -> str:
    return "_ZN" + "4seg0" * (depth - 1) + f"4s{depth:03d}" + "Ev"


class TestLazyPrefixScaling:
    """Deep nested names without interior back-references stay O(1) qualified() calls and O(k) parts."""

    @pytest.mark.parametrize("depth", [25, 100, 200])
    def test_spelling_builder_calls_qualified_once(self, depth):
        symbol = _deep_nested_name(depth)
        builder = _CountingSpellingBuilder()
        result = ItaniumParser(symbol, builder, Limits(), ItaniumOptions()).parse()

        assert builder.qualified_calls == 1
        assert builder.qualified_parts == depth
        expected = "::".join(["seg0"] * (depth - 1) + [f"s{depth:03d}"]) + "()"
        assert builder.spell(result) == expected

    @pytest.mark.parametrize("depth", [25, 100, 200])
    def test_ast_builder_calls_qualified_once(self, depth):
        symbol = _deep_nested_name(depth)
        builder = _CountingAstBuilder()
        node = ItaniumParser(symbol, builder, Limits(), ItaniumOptions()).parse()

        assert builder.qualified_calls == 1
        assert builder.qualified_parts == depth
        expected = "::".join(["seg0"] * (depth - 1) + [f"s{depth:03d}"]) + "()"
        assert str(node) == expected

    def test_unreferenced_interior_prefixes_stay_lazy_in_table(self):
        symbol = _deep_nested_name(10)
        parser = ItaniumParser(symbol, SpellingBuilder(), Limits(), ItaniumOptions())
        parser.parse()
        # Index 0 is length-1 (`seg0`); indices 1..8 are interior prefixes of length 2..9.
        assert len(parser.subs) == 9
        assert not isinstance(parser.subs._entries[0], _LazyPrefix)
        assert all(isinstance(entry, _LazyPrefix) for entry in parser.subs._entries[1:])


class TestLazyPrefixBackReferences:
    """Interior prefix back-references materialise exact spellings, ASTs, and object identity."""

    def test_interior_prefix_back_references_s_s0_s1(self):
        # S_ = a, S0_ = a::b, S1_ = a::b::c
        symbol = "_ZN1a1b1c1dES_S0_S1_"
        expected = "a::b::c::d(a, a::b, a::b::c)"
        assert demangle.demangle_strict(symbol) == expected
        tree = demangle.parse(symbol)
        assert str(tree) == expected
        sig = demangle.signature(symbol)
        assert sig.namespace == "a::b::c"
        assert sig.base_name == "d"

    def test_template_prefix_mutated_by_I_preserves_unspecialised_tail(self):
        # S_ = a, S0_ = a::b (unspecialised), S1_ = a::b<int> (specialised)
        # Parameter 1 (`NS0_IcEE`) back-references S0_ after `I` mutated parts[-1] to `b<int>`.
        # Parameter 2 (`S1_`) back-references the specialised prefix `a::b<int>`.
        symbol = "_ZN1a1bIiE1cENS0_IcEES1_"
        expected = "a::b<int>::c(a::b<char>, a::b<int>)"
        assert demangle.demangle_strict(symbol) == expected
        tree = demangle.parse(symbol)
        assert str(tree) == expected

    def test_repeated_back_references_preserve_identity_and_to_dict_refs(self):
        # S0_ = a::b (length-2 lazy prefix), referenced twice as parameter types.
        symbol = "_Z1fN1a1b1cES0_S0_"
        expected = "f(a::b::c, a::b, a::b)"
        assert demangle.demangle_strict(symbol) == expected

        tree = demangle.parse(symbol)
        assert str(tree) == expected
        assert isinstance(tree, Function)
        params = tree.parameters
        assert len(params) == 3
        assert isinstance(params[1], Qualified)
        assert params[1] is params[2]

        payload = tree.to_dict()
        param_dicts = payload["parameters"]
        assert "id" in param_dicts[1]
        assert param_dicts[2] == {"$ref": param_dicts[1]["id"]}

    def test_invalid_specialisation_chaining_rejected(self):
        # Single-component specialisation chaining.
        with pytest.raises(ParseError):
            demangle.demangle_strict("_Z1fN1AIiEIcEE")
        # Multi-component lazy prefix marked specialised=True, back-referenced with further args.
        with pytest.raises(ParseError):
            demangle.demangle_strict("_Z1fN1a1AIiE1bENS1_IcEE")
        # Materialised once as a standalone type, then reused as a prefix with further args.
        with pytest.raises(ParseError):
            demangle.demangle_strict("_Z1fN1a1AIiE1bES1_NS1_IcEE")

    def test_prefix_budget_exhaustion_matches_exact_threshold(self):
        # 35 segments of 1 char (`1a`):
        #   final output `a::a::...::a()` has length 3*35 = 105.
        #   interior prefixes (lengths 1..34) have sizes 1, 4, ..., 100 -> sum = 1717.
        # With `_PREFIX_BUDGET = 16`:
        #   max_output=107 -> budget 1712 (< 1717) while final output 105 <= 107 -> must fail.
        #   max_output=108 -> budget 1728 (>= 1717) and final output 105 <= 108 -> must succeed.
        symbol = "_ZN" + "1a" * 35 + "Ev"
        assert _PREFIX_BUDGET * 107 == 1712 < 1717
        assert _PREFIX_BUDGET * 108 == 1728 >= 1717

        tight = Limits(max_output=107)
        with pytest.raises(LimitExceeded):
            demangle.demangle_strict(symbol, limits=tight)
        with pytest.raises(LimitExceeded):
            demangle.parse(symbol, limits=tight)

        exact = Limits(max_output=108)
        expected = "::".join(["a"] * 35) + "()"
        assert demangle.demangle_strict(symbol, limits=exact) == expected
        assert str(demangle.parse(symbol, limits=exact)) == expected

    def test_lazy_prefix_never_reaches_builder(self):
        seen = []
        builder = AstBuilder()
        methods = [n for n in dir(type(builder)) if not n.startswith("_") and callable(getattr(builder, n, None))]

        def watch(original):
            def wrapper(*arguments, **keywords):
                for value in (*arguments, *keywords.values()):
                    candidates = value if isinstance(value, list | tuple) else (value,)
                    seen.extend(v for v in candidates if isinstance(v, _LazyPrefix))
                return original(*arguments, **keywords)

            return wrapper

        for name in methods:
            setattr(builder, name, watch(getattr(builder, name)))

        for sym in (
            _deep_nested_name(30),
            "_ZN1a1b1c1dES_S0_S1_",
            "_ZN1a1bIiE1cENS0_IcEES1_",
            "_Z1fN1a1b1cES0_S0_",
        ):
            ItaniumParser(sym, builder, Limits(), ItaniumOptions()).parse()

        assert seen == []
