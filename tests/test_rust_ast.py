"""The Rust tree `parse()` returns.

The invariant that matters most is not any individual shape: it is that a tree spells
what `demangle()` spells, for every symbol, always. `tests/test_conformance.py` checks that
over every corpus name rather than over examples, because the whole design claim of
`schemes/rust/nodes.py` is that the two cannot diverge -- a claim worth testing against
the corpora rather than asserting in a docstring.

Every mangled name below is real: taken from the conformance corpora, which were
produced by running `rustfilt` over symbols read out of shipped binaries. Inventing a
v0 name by hand is a good way to write a test that passes against a malformed input.
"""

import pytest

import demangle
from demangle.core.errors import DemanglingError
from demangle.schemes.rust.nodes import Symbol

from .conftest import corpus_files, load_corpus
from .test_parity import STYLE_SAMPLES

NAMES = [name for corpus in corpus_files() if corpus.startswith("rust-") for name, _ in load_corpus(corpus)]


class TestTheCorpusTrees:
    def test_the_corpus_is_not_empty(self):
        # A silent zero here would make the check below vacuously true.
        assert len(NAMES) > 5000

    def test_no_corpus_name_comes_back_as_a_bare_leaf(self):
        """`walk()` reaches the nodes below the root; the tree is not a single leaf."""
        leaves = []
        for name in NAMES:
            try:
                tree = demangle.parse(name)
            except DemanglingError:
                continue
            if len(list(tree.walk())) <= 1:
                leaves.append(name)
        assert leaves == []


class TestShape:
    def test_a_plain_path_is_its_components(self):
        tree = demangle.parse("_ZN4core3fmt9Formatter3pad17h9b2b3a0e5b4d1b31E")
        assert tree.kind == "symbol"
        assert [node.text for node in tree.find("name")] == ["core", "fmt", "Formatter", "pad"]

    def test_the_legacy_hash_is_kept_although_it_is_not_spelled(self):
        """It is the only thing telling two monomorphisations of one function apart."""
        tree = demangle.parse("_ZN4core3fmt9Formatter3pad17h9b2b3a0e5b4d1b31E")
        assert isinstance(tree, Symbol)
        assert tree.hash == "9b2b3a0e5b4d1b31"
        assert "9b2b3a0e5b4d1b31" not in tree.spell()

    def test_a_v0_path(self):
        tree = demangle.parse("_RNvCsdEttCVZFADF_8features10btree_work")
        assert tree.spell() == "features::btree_work"
        assert [node.text for node in tree.find("name")] == ["features", "btree_work"]

    def test_generic_arguments_are_reachable_without_reparsing_the_text(self):
        tree = demangle.parse("_RINvCsdEttCVZFADF_8features15generic_closurecEB2_")
        generics = next(tree.find("template"))
        assert generics.base.text == "features::generic_closure"
        assert [argument.text for argument in generics.arguments] == ["char"]

    def test_an_impl_names_its_self_type_and_its_trait(self):
        tree = demangle.parse("_RINvMCsdEttCVZFADF_8featuresINtB3_6HoldermE7convertyEB3_")
        impl = next(tree.find("impl"))
        assert impl.self_type.text == "features::Holder<u32>"
        # An inherent impl, so there is no trait -- and a caller can tell without
        # looking for `" as "` in the spelling.
        assert impl.trait is None

    def test_a_closure_is_a_namespace_with_its_disambiguator(self):
        tree = demangle.parse("_RNCNvCskpvhNVs9Wdo_7library4bump0B3_")
        namespace = next(tree.find("namespace"))
        assert namespace.tag == "C"
        assert namespace.disambiguator == 0
        assert namespace.text == "::{closure#0}"

    def test_a_const_argument_is_a_literal(self):
        tree = demangle.parse("_RINvCsdEttCVZFADF_8features10const_boolKb0_EB2_")
        assert [node.text for node in tree.find("literal")] == ["false"]

    def test_a_type_says_which_shape_it_is(self):
        tree = demangle.parse("_RINvCsdEttCVZFADF_8features15generic_closurecEB2_")
        types = [node for node in tree.walk() if node.kind == "type"]
        assert [node.form for node in types] == ["basic"]


class TestSharedKinds:
    """`name`, `template` and `literal` mean the same thing in every scheme.

    A tool walking trees from a mixed binary should not need to know which language
    produced one to ask for its identifiers.
    """

    @pytest.mark.parametrize("language", sorted(STYLE_SAMPLES))
    def test_every_scheme_yields_named_components(self, language):
        """Ada spells its components `component`; every other scheme says `name`."""
        tree = demangle.parse(STYLE_SAMPLES[language], language=language)
        assert [node.text for node in tree.find("component" if language == "ada" else "name")]


class TestUnchangedGuarantees:
    def test_demangle_is_unaffected_by_asking_for_a_tree_first(self):
        name = "_RINvCsdEttCVZFADF_8features10const_boolKb0_EB2_"
        first = demangle.demangle(name)
        demangle.parse(name)
        assert demangle.demangle(name) == first

    def test_a_malformed_name_still_raises_rather_than_returning_a_broken_tree(self):
        with pytest.raises(DemanglingError):
            demangle.parse("_RNvNtCs1234_7mycrate3foo")

    def test_the_output_bound_is_enforced_on_the_tree_path_too(self):
        from demangle.core.limits import Limits

        name = "_RINvCsdEttCVZFADF_8features15generic_closurecEB2_"
        with pytest.raises(DemanglingError):
            demangle.parse(name, limits=Limits(max_output=4))


def _v0_base62(n: int) -> str:
    if n == 0:
        return "_"
    n -= 1
    alphabet = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    digits = []
    while True:
        digits.append(alphabet[n % 62])
        n //= 62
        if n == 0:
            break
    return "".join(reversed(digits)) + "_"


def _v0_backref(offset: int) -> str:
    return "B" + _v0_base62(offset)


def _nested_tuple_dag(depth: int) -> str:
    body = "INvC1a1f"
    offsets = [len(body)]
    body += "TbbE"
    for _ in range(depth):
        b = _v0_backref(offsets[-1])
        offsets.append(len(body))
        body += f"T{b}{b}E"
    return "_R" + body + "E"


def _nested_path_dag(depth: int) -> str:
    body = "INvC1a1f"
    offsets = [len(body)]
    body += "C1a"
    for _ in range(depth):
        b = _v0_backref(offsets[-1])
        offsets.append(len(body))
        body += f"YNt{b}1x{b}"
    return "_R" + body + "E"


def _nested_const_dag(depth: int) -> str:
    body = "INvC1a1fK"
    offsets = [len(body)]
    body += "b1_"
    for _ in range(depth):
        b = _v0_backref(offsets[-1])
        body += "K"
        offsets.append(len(body))
        body += f"T{b}{b}E"
    return "_R" + body + "E"


class TestTreeSinkBackrefMemoization:
    @pytest.mark.parametrize(
        ("builder", "depth"),
        [
            (_nested_tuple_dag, 8),
            (_nested_path_dag, 8),
            (_nested_const_dag, 8),
        ],
        ids=["tuple-type-dag", "path-dag", "const-dag"],
    )
    def test_nested_backref_dags_match_demangle_and_stay_linear(self, monkeypatch, builder, depth):
        """Each unique backreference target is parsed once rather than O(2^D) times."""
        from demangle.schemes.rust._v0 import Printer

        sym = builder(depth)
        expected = demangle.demangle_strict(sym)

        calls = 0
        orig = Printer.backref_printer

        def counted(self, offset=None):
            nonlocal calls
            calls += 1
            return orig(self, offset)

        monkeypatch.setattr(Printer, "backref_printer", counted)
        demangle.cache_clear()
        tree = demangle.parse(sym)
        assert tree.render() == expected
        # Without memoization, depth 8 calls backref_printer ~1000 times (O(2^D)).
        assert calls == depth

    def test_splat_prefixed_backref_type_preserves_prefix_and_node_on_hit(self):
        body = "INvC1a1f"
        offset = len(body)
        body += "wTbbE"
        b = _v0_backref(offset)
        sym = "_R" + body + b + b + "E"

        demangle.cache_clear()
        expected = demangle.demangle_strict(sym)
        tree = demangle.parse(sym)

        assert tree.render() == expected
        assert expected == "a::f::<#[splat] (bool, bool), #[splat] (bool, bool), #[splat] (bool, bool)>"
        generics = next(tree.find("template"))
        assert len(generics.arguments) == 3
        assert [arg.kind for arg in generics.arguments] == ["type", "type", "type"]
        assert [arg.form for arg in generics.arguments] == ["tuple", "tuple", "tuple"]
        assert [arg.text for arg in generics.arguments] == ["(bool, bool)"] * 3
        # The second backreference hits the TreeSink memo and reuses the cached Type node.
        assert generics.arguments[1] is generics.arguments[2]

    def test_const_backref_with_variant_path_preserves_mixed_parts_on_hit(self):
        # `V` const mixes Path nodes and punctuation strings in a single backreferenced const.
        body = "INvC1a1fK"
        offset = len(body)
        body += "VC1aS1xb1_E"
        b = _v0_backref(offset)
        sym = "_R" + body + "K" + b + "K" + b + "E"

        demangle.cache_clear()
        expected = demangle.demangle_strict(sym)
        tree = demangle.parse(sym)
        assert tree.render() == expected
        assert expected == "a::f::<{a { x: true }}, {a { x: true }}, {a { x: true }}>"

    def test_dag_operations_succeed_on_memoized_rust_v0_trees(self):
        import json

        sym = _nested_tuple_dag(6)
        demangle.cache_clear()
        first = demangle.parse(sym)
        demangle.cache_clear()
        second = demangle.parse(sym)

        assert first == second
        assert hash(first) == hash(second)

        as_dict = first.to_dict()
        encoded = json.dumps(as_dict)
        assert '"$ref"' in encoded

        walked = list(first.walk())
        assert len(walked) > 1

        sig = demangle.signature(sym)
        assert sig.language == "rust"
        assert sig.namespace == "a::f"
        assert sig.demangled == demangle.demangle_strict(sym)
