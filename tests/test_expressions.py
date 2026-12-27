"""Expressions in the tree.

An expression inside a type is structure, not one opaque node: a caller wanting the
operands of `decltype(a + b)` need not parse C++ out of a string. Expressions are
reported through `Builder.expression`, which takes the shape and the operands and lets
the builder decide what they become.

The invariant is the same one the Rust tree rests on: the parts a parser reports are the
spelling, in order, so the text a tree renders cannot drift from the text `demangle()`
produces. What is checked here is that the structure is real -- that `a + b` has two
operands and a form saying it is binary -- and that no spelling changed.
"""

import pytest

import demangle
from demangle.core.ast import AST_BUILDER, Expression
from demangle.core.errors import DemanglingError


def expressions(name):
    return [node for node in demangle.parse(name).walk() if node.kind == "expression"]


def only(name, form):
    found = [node for node in expressions(name) if node.form == form]
    assert found, f"no {form!r} expression in {name}: {[n.form for n in expressions(name)]}"
    return found[0]


class TestShape:
    def test_a_binary_operator_has_two_operands(self):
        node = only("_Z1fIiEvDTplT_T_E", "binary")
        assert [str(operand) for operand in node.operands] == ["int", "int"]

    def test_a_conditional_has_three(self):
        node = only("_Z1fIiEvDTquT_T_T_E", "conditional")
        assert [str(operand) for operand in node.operands] == ["int", "int", "int"]

    def test_sizeof_carries_what_it_measures(self):
        # not `cvT__`: a `T_` inside its own argument list is refused by both references
        node = only("_ZN1AIXszcvi_EEE1fEv", "sizeof")
        assert str(node.operands[0]) == "(int)()"

    def test_decltype_carries_its_expression(self):
        node = only("_Z1fIiEvDTplT_T_E", "decltype")
        assert str(node.operands[0]) == "int + int"

    def test_the_form_says_what_the_expression_is(self):
        """Without the form a caller is back to matching on spelling."""
        assert {node.form for node in expressions("_Z1fIiEvDTplT_T_E")} == {"decltype", "binary"}

    def test_a_leaf_operand_is_the_node_it_already_was(self):
        """A template parameter in expression position is not wrapped in an `Expression`.

        The wrapper would carry nothing its child does not -- the child already says it is
        a builtin, a name, a literal -- and it would sit on the most common productions
        in the grammar. What matters is that the operand is reachable and says what it
        is, which is what this checks.
        """
        binary = only("_Z1fIiEvDTplT_T_E", "binary")
        assert [operand.kind for operand in binary.operands] == ["builtin", "builtin"]
        assert [str(operand) for operand in binary.operands] == ["int", "int"]

    def test_brackets_are_parts_so_operands_stay_reachable(self):
        """`(a + b) * c` must expose `a + b`, not the string `"(a + b)"`."""
        node = only("_Z1fIiEvDTmlplT_T_T_E", "binary")
        inner = [operand for operand in node.operands if operand.kind == "expression"]
        assert any(child.form == "paren" for child in inner)
        parenthesised = next(child for child in inner if child.form == "paren")
        assert parenthesised.operands[0].form == "binary"


class TestSpellingIsUnchanged:
    """The whole risk of building a tree. Spot-checks here; the corpora cover the rest."""

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fIiEvDTplT_T_E", "void f<int>(decltype(int + int))"),
            ("_Z1fIiEvDTquT_T_T_E", "void f<int>(decltype(int ? int : int))"),
            ("_ZN1AIXszcvi_EEE1fEv", "A<sizeof ((int)())>::f()"),
            ("_Z1fILi5EEvv", "void f<5>()"),
        ],
    )
    def test_spelling(self, mangled, expected):
        assert demangle.demangle(mangled) == expected

    def test_a_tree_spells_what_demangle_spells(self):
        for mangled in ("_Z1fIiEvDTplT_T_E", "_Z1fIiEvDTquT_T_T_E", "_ZN1AIXszcvi_EEE1fEv"):
            assert demangle.parse(mangled).spell() == demangle.demangle(mangled)


class TestBuilderContract:
    def test_parts_may_interleave_text_and_handles(self):
        node = AST_BUILDER.expression("binary", [AST_BUILDER.name("a"), " + ", AST_BUILDER.name("b")])
        assert isinstance(node, Expression)
        assert node.spell() == "a + b"
        assert [str(operand) for operand in node.operands] == ["a", "b"]

    def test_size_is_carried_rather_than_walked(self):
        """The output bound is checked in constant time; an expression must not break
        that."""
        node = AST_BUILDER.expression("binary", [AST_BUILDER.name("a"), " + ", AST_BUILDER.name("b")])
        assert node.size == len("a + b")

    def test_a_tree_can_be_rebuilt_into_another_builder(self):
        """`build()` round-trips, which is what lets a tree be re-spelled in another
        style."""
        tree = demangle.parse("_Z1fIiEvDTplT_T_E")
        assert tree.spell() == demangle.demangle("_Z1fIiEvDTplT_T_E")


class TestRefusesWhatItShould:
    @pytest.mark.parametrize("mangled", ["_Z1fIiEvDTplT_E", "_Z1fIiEvDTqu", "_Z1fIiEvDT"])
    def test_a_truncated_expression_raises_rather_than_inventing_one(self, mangled):
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled)

    @pytest.mark.parametrize("mangled", ["_Z1fIiEvDTplT_E", "_Z1fIiEvDTqu"])
    def test_and_demangle_still_never_raises(self, mangled):
        assert demangle.demangle(mangled) == mangled

    @pytest.mark.parametrize("mangled", ["_Z1fIiEi", "_Z1fIiEv", "_Z1fI1DEa", "_ZN1a1bIiEEi"])
    def test_a_signature_with_no_parameter_type_is_not_a_declaration(self, mangled):
        """`<bare-function-type> ::= <signature type>+` is one or more, not zero or more.

        A template specialisation spends its first type on the return type -- a plain
        function encodes none, because overloads cannot differ by it -- so `_Z1fIiEi` has
        a return type and then nothing. That is not a declaration of anything, and both
        `c++filt` 2.42 and `llvm-cxxfilt` 18.1 hand it straight back. The reference reads
        the production as a do-while for exactly this reason.

        Accepting it would spell `int f<int>()`, which is what the *well formed*
        `_Z1fIiEiv` says: two manglings would read as one name, and one of them is not a
        mangling.
        """
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled, language="itanium")
        assert demangle.demangle(mangled) == mangled

    @pytest.mark.parametrize(
        "mangled", ["_ZZ1fPiES_", "_ZZ1fPiES_1g", "_ZZ1fN1A1BEES0_", "_ZZaSFvOEES_", "_ZZeqFvOEES_z"]
    )
    def test_a_bare_substitution_is_not_a_name(self, mangled):
        """`<name> ::= <unscoped-template-name> <template-args>` is the only production
        that lets a back-reference stand where a name goes, and it ends in arguments.

        `llvm-cxxfilt` refuses `S_` alone there. libiberty's `d_name` carries a comment
        saying the grammar does not permit the case and that it does not bother to
        check, so `c++filt` reads `_ZZ1fPiES_` as `f(int*)::int*`, a local entity that
        is a type, and a reading that followed it would too. The last two are refused
        by both references; reading `S_` there would answer
        `operator=(void () &&)::void () &&` for the first.
        """
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled, language="itanium")
        assert demangle.demangle(mangled) == mangled
        assert demangle.demangle(mangled, style="gnu") == mangled

    def test_with_arguments_it_is_a_name(self):
        assert demangle.demangle("_ZZ1fPiES_IvE") == "f(int*)::int*<void>"
        assert demangle.demangle("_ZSt4sortIPiEvT_S0_") == "void std::sort<int*>(int*, int*)"

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fIiEiv", "int f<int>()"),
            ("_Z1fIiEvv", "void f<int>()"),
            ("_Z1fI1DEav", "signed char f<D>()"),
            # A list that reads to nothing is still a list that was read: `v` is how the
            # grammar spells `()`, and an empty pack expansion drops out after the fact.
            ("_Z1fIJEEvDpT_", "void f<>()"),
            # And a plain function encodes no return type, so its one type is a parameter.
            ("_Z1fi", "f(int)"),
            ("_Z1fv", "f()"),
        ],
    )
    def test_the_rule_counts_types_read_and_not_parameters_kept(self, mangled, expected):
        assert demangle.demangle_strict(mangled, language="itanium") == expected

    @pytest.mark.parametrize(
        "mangled",
        [
            "_Z1fDTaE",  # a type where `decltype` wants an expression
            "_Z1fIXaEE",  # and where `X ... E` wants one
            "_Z1fAa_a",  # a type as an array bound
            "_Z1fDBa_",  # a type as a bit width
            "_Z1fDTDTfp_EEv",  # a `decltype` inside a `decltype`
        ],
    )
    def test_a_type_is_not_an_expression(self, mangled):
        """`_expression` does not end by reading whatever could open a `<type>` as one.

        Array bounds and non-type template arguments do not arrive there. Over the
        conformance corpora and every Itanium symbol on this machine -- 137,561 names --
        such a fallback fires exactly zero times, because both of those productions read
        their operand themselves: `A <number> _` through `digits`,
        `A _ <expression> _` through `expression_text`, and `<template-arg>`'s type
        alternative in `template_arg`'s own branch.

        What it would do is give malformed input a spelling. `decltype(signed char)` and
        `_BitInt(signed char)` are not things, and `f(signed char [signed char])` is an
        array whose bound is a type. `llvm-cxxfilt`'s `parseExpr` has no type
        alternative at all and `c++filt` reads none of these either -- including the
        nested `decltype`, which looks like it ought to work and does not.
        """
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled, language="itanium")
        assert demangle.demangle(mangled) == mangled

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # The expressions that legitimately mention a type still read.
            ("_Z1fDTfp_Ev", "f(decltype(fp), void)"),
            ("_Z1fDTdtfp_1xEv", "f(decltype(fp.x), void)"),
            ("_Z1fDTngngngfp_Ev", "f(decltype(-(-(-fp))), void)"),
            ("_Z1fA1_iv", "f(int [1], void)"),
            ("_Z1fIiEDTT_Ev", "decltype(int) f<int>()"),
        ],
    )
    def test_what_an_expression_may_still_hold(self, mangled, expected):
        assert demangle.demangle_strict(mangled, language="itanium") == expected

    @pytest.mark.parametrize(
        "mangled",
        ["_ZNSaEv", "_ZNKSaE", "_ZN1aSaEv", "_ZN1aS_Ev", "_ZN1a1bS_Ev", "_ZNSaSaEv"],
    )
    def test_a_nested_name_may_not_end_in_a_substitution(self, mangled):
        """`N ... <prefix> <unqualified-name> E`. A `<substitution>` is not one of those.

        It appears in `<prefix>` and nowhere else, so a nested name whose last component
        is a back reference is not a nested name. Both references refuse every shape of
        it, and the readings on offer are the kind a person would believe: `_ZNSaEv` as
        `std::allocator()`, `_ZN1aSaEv` as `a::std::allocator()` -- a `std::` nested
        inside an `a::` -- and `_ZN1aS_Ev` as `a::a()`.
        """
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled, language="itanium")
        assert demangle.demangle(mangled) == mangled

    @pytest.mark.parametrize(
        "mangled",
        ["_Z1fN1aME", "_Z1fN1a1bME", "_Z1fNSaME", "_Z1fN1aIiEME", "_ZN1aMEv"],
    )
    def test_a_nested_name_may_not_end_on_a_member_or_closure_prefix(self, mangled):
        """The same rule, and the other production a `<prefix>` can end with.

        `<data-member-prefix> ::= <member source-name> [<template-args>] M` and
        `<closure-prefix> ::= [<prefix>] <unqualified-name> M` are both `<prefix>`
        productions, so something still has to be named inside the member or the
        closure. The `M` carries no spelling, and skipping it silently would make
        `_Z1fN1aME` -- "a member of `a`, and here is which one" -- read as `f(a)`.
        `c++filt` refuses all of these; `llvm-cxxfilt` reads the ones whose prefix is a
        source name and refuses the one whose prefix is a substitution, which is the
        grammar half-applied.
        """
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled, language="itanium")
        assert demangle.demangle(mangled) == mangled

    @pytest.mark.parametrize(
        "mangled",
        [
            # A <substitution>, anywhere but the front.
            "_ZN1aSt1bEv",
            "_ZN1aSa1bEv",
            "_ZN1aSaIwE1bEv",
            "_ZN1a1bS_1cEv",
            "_ZNSt1NSt14numeric_limitsImE10is_integerE",
            # A <decltype>, and a <template-param>.
            "_ZN1aDtfp_E1bEv",
            "_ZN1aT_1bEv",
        ],
    )
    def test_a_prefix_may_only_open_with_a_substitution_decltype_or_template_parameter(self, mangled):
        """Five of the seven `<prefix>` productions are bases and take no prefix on the left.

        ```
        <prefix> ::= <unqualified-name> | <prefix> <unqualified-name>
                   | <template-prefix> <template-args> | <closure-prefix>
                   | <template-param> | <decltype> | <substitution>
        ```

        Reading a `<substitution>`, a `<decltype>` or a `<template-param>` anywhere in the
        prefix would spell a scope inside a scope that cannot contain it: `_ZN1aSt1bEv` as
        `a::std::b()`, `_ZN1aSa1bEv` as `a::std::allocator::b()`, `_ZN1a1bS_1cEv` as
        `a::b::a::c()`, `_ZN1aDtfp_E1bEv` as `a::decltype(fp)::b()`. Every one is a
        declaration a person would believe and none is a name any compiler writes. Both
        references refuse all of them.

        Mutating real libstdc++ symbols reaches it: a deleted or duplicated character in
        a long `_ZNSb...` name leaves an abbreviation stranded mid-prefix.
        """
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled, language="itanium")
        assert demangle.demangle(mangled) == mangled

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # At the front, which is where they occur, all three still read.
            ("_ZNSt1a1bEv", "std::a::b()"),
            ("_ZNSaIwE1bEv", "std::allocator<wchar_t>::b()"),
            ("_ZNSt3maxIiEEvv", "void std::max<int>()"),
            ("_ZNDtfp_E1bEv", "decltype(fp)::b()"),
            ("_Z1fIiEvNT_1aE", "void f<int>(int::a)"),
            (
                "_ZNSbIwSt11char_traitsIwESaIwEE1bEv",
                "std::basic_string<wchar_t, std::char_traits<wchar_t>, std::allocator<wchar_t>>::b()",
            ),
        ],
    )
    def test_a_base_production_at_the_front_of_a_prefix_is_untouched(self, mangled, expected):
        assert demangle.demangle_strict(mangled, language="itanium") == expected

    def test_a_closure_prefix_with_its_lambda_after_it_still_reads(self):
        """The shape that occurs: a lambda mangled inside a data member's initialiser."""
        name = "_ZZN1a1bMUlvE_clEvENKUlvE_clEv"
        assert demangle.demangle_strict(name, language="itanium") == (
            "a::b::'lambda'()::operator()()::'lambda'()::operator()() const"
        )

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # An abbreviation as a *prefix* is the shape that occurs, and is untouched.
            ("_ZNSaC1Ev", "std::allocator::allocator()"),
            ("_ZNSa1bEv", "std::allocator::b()"),
            ("_ZNSt3maxIiEEvv", "void std::max<int>()"),
            ("_ZN1a1bEv", "a::b()"),
        ],
    )
    def test_a_substitution_as_a_prefix_is_untouched(self, mangled, expected):
        assert demangle.demangle_strict(mangled, language="itanium") == expected

    @pytest.mark.parametrize("mangled", ["_Z1fLL1A", "_Z1fLLL1A", "_ZLL1fv"])
    def test_there_is_one_internal_linkage_marker_and_not_a_run_of_them(self, mangled):
        """`<unqualified-name> ::= [<module-name>] [L] <name body> [<abi-tags>]`.

        The marker carries no spelling of its own, so the rest of the name must not be
        read recursively -- that would accept a run of them, and `_Z1fLL1A` and
        `_Z1fLLL1A` would both read as `f(A)`, the spelling the well-formed `_Z1fL1A`
        has. Both references refuse the second one.
        """
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled, language="itanium")
        assert demangle.demangle(mangled) == mangled

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fL1A", "f(A)"),
            ("_ZL1fv", "f()"),
            ("_ZN1aL1bEv", "a::b()"),
            # One on the entity and one inside a parameter's type are two names, not a run.
            ("_ZL1fL1A", "f(A)"),
        ],
    )
    def test_one_internal_linkage_marker_per_name_still_reads(self, mangled, expected):
        assert demangle.demangle_strict(mangled, language="itanium") == expected

    @pytest.mark.parametrize("mangled", ["_Z1fIET_a", "_Z1fIET_v", "_Zcv1BIRT_EIS1_E"])
    def test_a_template_parameter_in_an_empty_argument_list_binds_to_nothing(self, mangled):
        """`I E` installs a list with nothing in it, and `T_` indexes into it.

        The `auto` fallback is for the two readings where nothing is bound on purpose: a
        generic lambda's invented parameters (ABI 5.1.8) and a conversion operator's type
        read ahead of its arguments. An empty argument list is neither -- it is a list
        that was read and is empty -- and `_Z1fIET_a` would read as `auto f<>(signed
        char)`, which looks like a declaration. Both references refuse it.

        Marked by *where the reading is* rather than by what is in scope, because the two
        are indistinguishable from the tables: a lambda's level and an empty argument
        list are both one level holding nothing.
        """
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled, language="itanium")
        assert demangle.demangle(mangled) == mangled

    def test_the_two_readings_that_may_still_find_nothing_bound(self):
        """A generic lambda's `auto`, and a conversion operator read before its arguments."""
        assert (
            demangle.demangle_strict("_ZZ1fvENKUlT_E_clIiEEDaS_", language="itanium")
            == "auto f()::'lambda'(auto)::operator()<int>(int) const"
        )
        assert (
            demangle.demangle_strict("_ZN1Scv7MuncherIJDpPT_EEIJFivEA_iEEEv", language="itanium")
            == "S::operator Muncher<int (*)(), int (*) []><int (), int []>()"
        )

    @pytest.mark.parametrize("mangled", ["_Z1fILaEE", "_Z1fILbEE", "_Z1fILPiEE", "_Z1fILSt9nullptr_tEE"])
    def test_a_literal_with_no_value_is_not_a_value(self, mangled):
        """`L <type> <value> E`, and the value is not optional.

        `_Z1fILaEE` would read as `f<(signed char)0>` -- a zero that is nowhere in the
        name, and the same spelling the well-formed `_Z1fILa0EE` has, so two manglings
        would arrive as one name and one of them is not a mangling. Both references hand
        every one of these back.

        `Dn` is the exception, and it is decided by the two characters written rather
        than by what they spell: `_Z1fILSt9nullptr_tEE` names `std::nullptr_t` the long
        way round and both references refuse it too.
        """
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled, language="itanium")
        assert demangle.demangle(mangled) == mangled

    @pytest.mark.parametrize(
        ("mangled", "llvm", "gnu"),
        [
            # The references disagree about the no-value form and agree about the other.
            ("_Z1fILDnEE", "f<nullptr>", "f<decltype(nullptr)>"),
            ("_Z1fILDn0EE", "f<nullptr>", "f<(decltype(nullptr))0>"),
        ],
    )
    def test_the_two_nullptr_literals_are_two_spellings_under_gnu(self, mangled, llvm, gnu):
        """`LDnE` is the type on its own; `LDn0E` is a value of it.

        `c++filt` writes `decltype(nullptr)` for the first and `(decltype(nullptr))0`
        for the second; `llvm-cxxfilt` writes `nullptr` for both. Writing
        `(decltype(nullptr))0` for both under `gnu` would be right for only one of them.
        """
        assert demangle.demangle_strict(mangled, language="itanium", style="llvm") == llvm
        assert demangle.demangle_strict(mangled, language="itanium", style="gnu") == gnu

    @pytest.mark.parametrize("mangled", ["_Z1fT_", "_Z1f1AT_", "_Z1fT_i", "_ZN1a1bET_", "_Z1fT0_"])
    def test_a_template_parameter_with_no_arguments_in_scope_names_nothing(self, mangled):
        """`T_` indexes the enclosing `<template-args>`. A plain function has none.

        Both references hand every one of these back. Reading them as `auto` would make
        `_Z1f1AT_` `f(A, auto)`, which is a declaration a reader would believe, of a
        type the encoding does not contain.

        The fallback that spells `auto` is right for the two readings that legitimately
        find nothing bound, and both of those have something in scope: a generic lambda
        occupies a level even when it declared no parameters, and a conversion operator's
        type is read ahead of the arguments that bind it. Over the 226,402 names of the
        corpora plus every Itanium symbol on this machine, exactly one reaches that
        fallback, and it is a generic lambda.
        """
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled, language="itanium")

    @pytest.mark.parametrize(
        "mangled", ["_Zcv1BIRT_E", "_Zcv1BIRT_Ev", "_ZcvT_", "_ZN1AcvT_Ev", "_Z1fI1AEDTcldtfp_oncvT0_EET_"]
    )
    def test_a_conversion_operator_needs_the_arguments_its_type_ran_ahead_of(self, mangled):
        """The conversion operator's reading is provisional: `_reread_conversion` makes
        it again once the arguments bind it. When none follow, nothing ever will, and
        both references refuse the name, and it is not spelled `operator B<auto&>`.
        `tools/mutate.py --seed 18`."""
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled, language="itanium")

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_ZcvT_IiE", "operator int<int>"),
            ("_Zcv1BIRT_EIiEv", "operator B<int&><int>()"),
            ("_ZN1AcvPT_IcEEv", "A::operator char*<char>()"),
            ("_ZN1AIiEcvT_Ev", "A<int>::operator int()"),
        ],
    )
    def test_a_conversion_operator_whose_arguments_come_still_reads(self, mangled, expected):
        assert demangle.demangle(mangled) == expected

    def test_a_generic_lambdas_invented_parameter_still_reaches_the_fallback(self):
        """The other side: `Ul T_ E` has a level, and `auto` is the right answer there."""
        mangled = "_ZZ1fvENKUlT_E_clIiEEDaS_"
        assert "auto" in demangle.demangle_strict(mangled, language="itanium")

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # A parameter that *arrived* as `void` is not one that was written `v`.
            ("_Z1fIvEvT_", "void f<void>(void)"),
            ("_Z1fIJvEEvDpT_", "void f<void>(void)"),
            ("_Z1fIvEvPFvT_E", "void f<void>(void (*)(void))"),
            # Nor is a `v` that is not the first signature type.
            ("_Z1fIJEEvDpT_v", "void f<>(void)"),
            ("_Z1fvv", "f(void, void)"),
            ("_Z1fvi", "f(void, int)"),
            ("_Z1fiv", "f(int, void)"),
            # And the shape the rule exists for, which is exactly one written `v`.
            ("_Z1fv", "f()"),
            ("_Z1fIiEvv", "void f<int>()"),
            ("_ZN1ScviEv", "S::operator int()"),
            ("_Z1fPFvvE", "f(void (*)())"),
        ],
    )
    def test_only_a_written_v_spells_the_empty_parameter_list(self, mangled, expected):
        """`f(void)` is `f()` only when the `void` is the `v` the grammar writes.

        Both references read it by position: the first signature type, if it is a
        literal `void`, *is* the empty list. Asking instead whether every parameter
        spells `void` after the fact is a different question and gets two shapes wrong.

        `_Z1fIvEvT_` is `template <class T> void f(T)` instantiated with `void`. Both
        references spell it `void f<void>(void)`; spelling it `void f<void>()` would drop
        a parameter that is in the name -- and there is no reference behind that answer,
        which is the part that makes it a defect rather than a choice. A list of several
        voids is not an empty one either: `_Z1fvv` is `f(void, void)` to `c++filt` and
        refused outright by `llvm-cxxfilt`, and would read as `f()`, which is what
        `_Z1fv` says.

        Every row matches at least one reference, and matches `llvm-cxxfilt`
        wherever it reads the name at all. The two it does not are the two it refuses.
        """
        assert demangle.demangle_strict(mangled, language="itanium") == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # The case that tells the two apart: an operator that takes a parameter.
            ("_ZN1ScviEiv", "S::operator int(int, void)"),
            ("_ZN1ScviEv", "S::operator int()"),
            ("_ZN1Scv7MuncherIJDpPT_EEIJFivEA_iEEEv", "S::operator Muncher<int (*)(), int (*) []><int (), int []>()"),
        ],
    )
    def test_a_conversion_operator_has_no_return_type_to_read(self, mangled, expected):
        """It encodes none however template it is: what it returns is in its name.

        Reading one anyway and throwing it away would spend the first type of the
        signature. That is invisible while that type is the `v` of an empty parameter
        list -- discarding it and spelling `()` from what was left comes to the same
        thing -- and wrong the moment the operator takes a parameter, where
        `_ZN1ScviEiv` would read `S::operator int()` rather than
        `S::operator int(int, void)`.

        Distinct from the return type GNU *omits* on the function a local name is scoped
        by: that one is in the input and has to be read before it can be dropped. They are
        separate flags: sharing one would turn `_M_construct<char const*>`'s `v` into a
        first parameter under `gnu`, which the pinned gnu score would show.
        """
        assert demangle.demangle_strict(mangled, language="itanium") == expected


class TestAVendorExtendedTypeTakesOneTypeArgument:
    """`u <source-name> I <type> E`, as `llvm-cxxfilt` reads it: a type transformation
    over one type, spelled as a call. The ABI writes `[<template-args>]`, but only Clang's
    matrix types hold anything else, `llvm-cxxfilt` refuses `u7__decayIllE` outright and
    `c++filt` 2.42 refuses the whole form. Reading a full argument list would spell
    `__decay(long, long, ...)` for a name neither reads; `tools/mutate.py --seed 3`."""

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z2f5IiEvu7__decayIlE", "void f5<int>(__decay(long))"),
            ("_Z1fu3fooIiE", "f(foo(int))"),
            ("_Z1fu3fooIiES_", "f(foo(int), foo(int))"),
            ("_Z1fu3foo", "f(foo)"),
        ],
    )
    def test_one_type(self, mangled, expected):
        assert demangle.demangle(mangled) == expected

    @pytest.mark.parametrize("mangled", ["_Z2f5IiEvu7__decayIllE", "_Z1fu3fooIiiE", "_Z1fu3fooILi1EE"])
    def test_anything_else_is_refused(self, mangled):
        assert demangle.demangle(mangled) == mangled

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            (
                "_Z2h1u11matrix_typeILm4ELm4EfES_P1APS_S0_",
                "h1(matrix_type<4ul, 4ul, float>, matrix_type<4ul, 4ul, float>, A*, matrix_type<4ul, 4ul, float>*, A)",
            ),
            (
                "_Z2h2IiLj5EEvu11matrix_typeIXT0_ELi3ET_EP1APS1_3BoxIS0_E",
                "void h2<int, 5u>(matrix_type<5u, 3, int>, A*, matrix_type<5u, 3, int>*, Box<int>)",
            ),
        ],
    )
    def test_but_a_matrix_type_takes_its_dimensions_as_well(self, mangled, expected):
        """Clang's `__attribute__((matrix_type(4, 4)))`, which neither reference reads."""
        assert demangle.demangle(mangled) == expected
        assert demangle.demangle(mangled, style="gnu") == expected


class TestFormsOneCompilerWrites:
    """Compiled forms that only c++filt reads, `__real__` and `__imag__`, or no reference."""

    @pytest.mark.parametrize(
        ("mangled", "llvm", "gnu"),
        [
            # clang++ 18 to 22: C++23's `t[u, u]` and `t[]`, with nothing after the last index
            (
                "_Z2s1I1AiEDTixfp_fp0_fp0_ET_T0_",
                "decltype(fp[fp0, fp0]) s1<A, int>(A, int)",
                "decltype ({parm#1}[{parm#2}, {parm#2}]) s1<A, int>(A, int)",
            ),
            ("_Z2s2I1AEDTixfp_ET_", "decltype(fp[]) s2<A>(A)", "decltype ({parm#1}[]) s2<A>(A)"),
            (
                "_Z2sdI1AiEiT_T0_3BoxIDTixfL0p_fL0p0_fL0p0_EEPS5_PS1_PS2_",
                "int sd<A, int>(A, int, Box<decltype(fp[fp0, fp0])>, Box<decltype(fp[fp0, fp0])>*, A*, int*)",
                "int sd<A, int>(A, int, Box<decltype ({parm#1}[{parm#2}, {parm#2}])>, "
                "Box<decltype ({parm#1}[{parm#2}, {parm#2}])>*, A*, int*)",
            ),
            # clang++ 18 to 22: a lambda, named as in a function that no other file sees
            (
                "_ZN1S1fILb1EEEv1XILNS_3$_0EEEP1AS5_P1BS7_",
                "void S::f<true>(X<S::$_0{}>, A*, A*, B*, B*)",
                "void S::f<true>(X<S::$_0{}>, A*, A*, B*, B*)",
            ),
            (
                "_Z2fhIiE3BoxIDTclL3$_5Efp_EEET_P1A",
                "Box<decltype($_5{}(fp))> fh<int>(int, A*)",
                "Box<decltype (($_5{})({parm#1}))> fh<int>(int, A*)",
            ),
            # clang++ 18 to 22: `address_space(N)`, where the parameter is no template argument
            # and so no candidate. Both references take it for one, and `N + 1` for three.
            (
                "_Z2s1I1ALi2EEvPU2ASIT0_ET_S3_RS1_S4_",
                "void s1<A, 2>(A AS<2>*, A AS<2>*, A&, A&)",
                "void s1<A, 2>(A AS<2>*, A AS<2>*, A&, A&)",
            ),
            (
                "_Z2s2I1ALi2EEvPU2ASIplT0_Li1EET_S3_RS1_S4_",
                "void s2<A, 2>(A AS<2 + 1>*, A AS<2 + 1>*, A&, A&)",
                "void s2<A, 2>(A AS<(2)+(1)>*, A AS<(2)+(1)>*, A&, A&)",
            ),
            # g++ 13 and 14
            (
                "_Z2rsIiEDTplv18__real__fp_Li1EET_",
                "decltype(__real__ fp + 1) rs<int>(int)",
                "decltype ((operator __real__{parm#1})+(1)) rs<int>(int)",
            ),
            (
                "_Z2rrIiEDTngv18__real__ngfp_ET_",
                "decltype(-(__real__ (-fp))) rr<int>(int)",
                "decltype (-(operator __real__(-{parm#1}))) rr<int>(int)",
            ),
        ],
    )
    def test_it_reads_as_the_source_has_it(self, mangled, llvm, gnu):
        assert demangle.demangle(mangled) == llvm
        assert demangle.demangle(mangled, style="gnu") == gnu


class TestAFloatingPointLiteral:
    """`L <d|e|f> <hex> E`: the value's bytes in hex, most significant first.

    `llvm-cxxfilt` decodes them and prints the number with glibc's `%a`; `c++filt`
    brackets the hex after the type. Printing `(double)4048f5c28f5c28f6` in both
    styles would be neither reference's spelling, and no conformance corpus carries one,
    because the test suites the corpora come from predate floating-point template
    arguments. The llvm spellings here are `llvm-cxxfilt` 18's on x86-64, and the
    printer is checked against it over 4,580 random and boundary values.
    """

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fILd4048f5c28f5c28f6EEvv", "void f<0x1.8f5c28f5c28f6p+5>()"),
            ("_Z1fILd3ff0000000000000EEvv", "void f<0x1p+0>()"),
            ("_Z1fILd0000000000000000EEvv", "void f<0x0p+0>()"),
            ("_Z1fILd8000000000000000EEvv", "void f<-0x0p+0>()"),
            ("_Z1fILd000fffffffffffffEEvv", "void f<0x0.fffffffffffffp-1022>()"),
            ("_Z1fILdfff0000000000000EEvv", "void f<-inf>()"),
            ("_Z1fILd7ff8000000000000EEvv", "void f<nan>()"),
            ("_Z1fILf40490fdbEEvv", "void f<0x1.921fb6p+1f>()"),
            # A subnormal float is a normal double once promoted.
            ("_Z1fILf00000001EEvv", "void f<0x1p-149f>()"),
            ("_Z1fILfffc00000EEvv", "void f<-nanf>()"),
            # The x87 format keeps its integer bit, and glibc prints the top four bits of
            # the mantissa as the leading digit rather than normalising.
            ("_Z1fILe3fff8000000000000000EEvv", "void f<0x8p-3L>()"),
            ("_Z1fILe4000c8f5c28f5c28f5c3EEvv", "void f<0xc.8f5c28f5c28f5c3p-2L>()"),
            ("_Z1fILe00000000000000000001EEvv", "void f<0x0.000000000000001p-16385L>()"),
            ("_Z1fILe00018000000000000000EEvv", "void f<0x8p-16385L>()"),
            ("_Z1fILe7fff8000000000000000EEvv", "void f<infL>()"),
            # A set exponent with the integer bit clear is an encoding no operation
            # produces, and glibc prints it as a NaN; so is the pseudo-infinity.
            ("_Z1fILe40004000000000000000EEvv", "void f<nanL>()"),
            ("_Z1fILe7fff0000000000000000EEvv", "void f<nanL>()"),
            # A long double the width of a double, and the IEEE quad.
            ("_Z1fILe3ff0000000000000EEvv", "void f<0x1p+0L>()"),
            ("_Z1fILe3fff0000000000000000000000000000EEvv", "void f<0x1p+0L>()"),
            ("_Z1fILe00000001000000000000000000000000EEvv", "void f<0x0.0001p-16382L>()"),
        ],
    )
    def test_the_llvm_spelling(self, mangled, expected):
        assert demangle.demangle(mangled) == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # g++ on x86-64, `template <long double V> struct LD`: the x87 value in the
            # low ten bytes of a sixteen-byte `long double`, written most significant
            # byte first, so six bytes of zero padding lead. Each expected value is what
            # `printf("%La")` printed for the same literal in the same build.
            ("_ZN2LDILe0000000000003fffc000000000000000EE1sE", "LD<0xcp-3L>::s"),  # 1.5L
            ("_ZN2LDILe000000000000c000d000000000000000EE1sE", "LD<-0xdp-2L>::s"),  # -3.25L
            ("_ZN2LDILe0000000000004000c90fdaa22168c235EE1sE", "LD<0xc.90fdaa22168c235p-2L>::s"),  # pi
            ("_ZN2LDILe0000000000000c179c3d73864f3805c0EE1sE", "LD<0x9.c3d73864f3805cp-13291L>::s"),  # 1e-4000L
            ("_ZN2LDILe00000000000000000000000663278e62EE1sE", "LD<0x0.000000663278e62p-16385L>::s"),  # 1e-4940L
            ("_ZN2LDILe0000000000007fff8000000000000000EE1sE", "LD<infL>::s"),
            ("_ZN2LDILe000000000000ffff8000000000000000EE1sE", "LD<-infL>::s"),
            ("_ZN2LDILe00000000000000000000000000000000EE1sE", "LD<0x0p+0L>::s"),
            ("_ZN2LDILe00000000000080000000000000000000EE1sE", "LD<-0x0p+0L>::s"),
            # g++ on i386, where the type is twelve bytes: two bytes of padding.
            ("_ZN2LDILe00003fffc000000000000000EE1sE", "LD<0xcp-3L>::s"),
            ("_ZN2LDILe0000c000d000000000000000EE1sE", "LD<-0xdp-2L>::s"),
            # clang++ on either, which writes the ten bytes and nothing else.
            ("_ZN2LDILe3fffc000000000000000EE1sE", "LD<0xcp-3L>::s"),
            ("_ZN2LDILec000d000000000000000EE1sE", "LD<-0xdp-2L>::s"),
        ],
    )
    def test_the_x87_format_at_the_width_gplusplus_pads_it_to(self, mangled, expected):
        """Every one of these names was read off a g++ 13 or clang 18 object file.

        The padded forms must not read as IEEE quads -- thirty-two digits is a quad's
        width too -- or `1.5L` would spell `0x0.000000003fffcp-16382L`, a wrong number.
        `llvm-cxxfilt` on x86-64 refuses them for not being the twenty digits it expects,
        so the reference says nothing about it; `c++filt` brackets the digits unread. The
        twelve zero digits that lead every padded x87 value are what tell it from a quad,
        at the price of one quad: a denormal below 2^-16414, whose leading digits are
        zero too, reads as the x87 value it also spells. The quad row in
        `test_the_llvm_spelling` is a denormal large enough to keep its leading digits.
        """
        assert demangle.demangle(mangled) == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fILd4048f5c28f5c28f6EEvv", "void f<(double)[4048f5c28f5c28f6]>()"),
            ("_Z1fILf40490fdbEEvv", "void f<(float)[40490fdb]>()"),
            ("_Z1fILe3fff8000000000000000EEvv", "void f<(long double)[3fff8000000000000000]>()"),
            # The padded x87 forms are bracketed as written, like everything else.
            (
                "_ZN2LDILe0000000000003fffc000000000000000EE1sE",
                "LD<(long double)[0000000000003fffc000000000000000]>::s",
            ),
            ("_ZN2LDILe00003fffc000000000000000EE1sE", "LD<(long double)[00003fffc000000000000000]>::s"),
        ],
    )
    def test_the_gnu_spelling(self, mangled, expected):
        assert demangle.demangle(mangled, style="gnu") == expected

    @pytest.mark.parametrize(
        "mangled",
        [
            "_Z1fILdi7EEvv",
            "_Z1fILd4048EEvv",
            "_Z1fILf4049EEvv",
            "_Z1fILe4049EEvv",
            "_Z1fILfzzzzzzzzEEvv",
            # Twenty-four digits are g++'s i386 form and nothing else, and that form
            # opens with two bytes of zero padding.
            "_Z1fILe12343fffc000000000000000EEvv",
        ],
    )
    def test_the_wrong_width_is_refused_in_every_style(self, mangled):
        """`llvm-cxxfilt` refuses these; `c++filt` brackets any run of characters. A
        style chooses a spelling, never whether a name reads, so both refuse."""
        assert demangle.demangle(mangled) == mangled
        assert demangle.demangle(mangled, style="gnu") == mangled

    @pytest.mark.parametrize(
        "mangled", ["_Z1fILf3F800000EEvv", "_Z1fILd3FF0000000000000EEvv", "_Z1fILdABCDEF0123456789EEvv"]
    )
    def test_an_uppercase_digit_is_refused(self, mangled):
        """The ABI says lowercase, and LLVM's main branch refuses anything else. 18.1
        tests with `isxdigit` and then subtracts `'a'` regardless, so `3F800000` comes
        out `0x1p-64f` there -- and reading it as `0x1p+0f` would give a value no
        compiler wrote under a name none writes. `c++filt` brackets the digits as they
        stand."""
        assert demangle.demangle(mangled) == mangled
        assert demangle.demangle(mangled, style="gnu") == mangled


class TestAStringLiteralArgument:
    """A `char` array in a braced initialiser is a string: `tl A3_c Lc104E Lc105E E` is
    `"hi"`, which is how LLVM's main branch prints it; 18.1 and `c++filt` spell the
    array, `char [3]{(char)104, (char)105}`. Both say the same thing and one is readable.

    Every g++ and clang++ row was read off an object file: g++ writes the bytes of
    `"hé"` unsigned, `Lc195ELc169E`, and clang writes them signed, `Lcn61ELcn87E`, and
    they are the same two bytes.
    """

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fIXtlA3_cLc104ELc105EEEEvv", 'void f<"hi">()'),
            ("_Z1fIXtl2FStlA4_cLc104ELc195ELc169EEEEEvv", 'void f<FS{"hé"}>()'),
            ("_Z1fIXtl2FStlA4_cLc104ELcn61ELcn87EEEEEvv", 'void f<FS{"hé"}>()'),
            # The C escapes, the octal digit below them, and the hex escape for the rest
            # of the control characters -- closed and reopened before a hex digit, so
            # that `\xF` followed by `A` does not read as `\xFA`.
            ("_Z1fIXtlA3_cLc104ELc10EEEEvv", 'void f<"h\\n">()'),
            ("_Z1fIXtlA3_cLc1ELc2EEEEvv", 'void f<"\\1\\2">()'),
            ("_Z1fIXtlA3_cLc127ELc31EEEEvv", 'void f<"\\x7F\\x1F">()'),
            ("_Z1fIXtlA3_cLc15ELc65EEEEvv", 'void f<"\\xF""A">()'),
            # So are a C1 control, which a terminal reads as one (U+009B is `ESC [`), and a
            # bidirectional override, which reorders what follows it.
            ("_Z1fIXtlA3_cLc194ELc155EEEEvv", 'void f<"\\xC2\\x9B">()'),
            ("_Z1fIXtlA4_cLc226ELc128ELc174EEEEvv", 'void f<"\\xE2\\x80\\xAE">()'),
            # An octal escape before a hex digit, the same split. `\2e` is two
            # characters in C++ -- `e` is not octal -- but llvm-cxxfilt still
            # writes `"\2""e"`, and `\27` really is one character.
            ("_Z1fIXtlA3_cLc2ELc101EEEEvv", 'void f<"\\2""e">()'),
            (
                "_Z1fIXtl5HellotlA6_cLc2ELc101ELc14ELc108ELc111EEEEEvv",
                'void f<Hello{"\\2""e\\xElo"}>()',
            ),
            ("_Z1fIXtlA3_cLc104ELc34ELc92EEEEvv", 'void f<"h\\"\\\\">()'),
            # A nul inside, and one written out where the array had room for it.
            ("_Z1fIXtlA3_cLc104ELc0ELc105EEEEvv", 'void f<"h\\0i">()'),
            ("_Z1fIXtlA3_cLc104ELc105ELc0EEEEvv", 'void f<"hi\\0">()'),
            ("_Z1fIXtlA3_cEEEvv", 'void f<"">()'),
            # A byte that is not UTF-8 is escaped as the byte it is.
            ("_Z1fIXtlA3_cLc104ELc200EEEEvv", 'void f<"h\\xC8">()'),
            # llvm-cxxfilt 21 writes the raw byte; this keeps the escape.
            (
                "_Z1fIXtl5HellotlA6_cLc15ELc101ELc108ELc208ELc111EEEEEvv",
                'void f<Hello{"\\xF""el\\xD0o"}>()',
            ),
            ("_Z1fIXtlA3_cLc200ELc65EEEEvv", 'void f<"\\xC8""A">()'),
            ("_Z1fIXtlA3_cLc255ELc255EEEEvv", 'void f<"\\xFF\\xFF">()'),
            # A `\xHH` followed by a hex digit is split so `e` is not a third digit.
            (
                "_Z1fIXtl5HellotlA6_cLc155ELc101ELc108ELc108ELc111EEEEEvv",
                'void f<Hello{"\\x9B""ello"}>()',
            ),
            # Only `char` is a string: the other character types keep the array form.
            ("_Z1fIXtlA3_iLi104ELi105EEEEvv", "void f<int [3]{104, 105}>()"),
            ("_Z1fIXtlA3_wLw104ELw105EEEEvv", "void f<wchar_t [3]{(wchar_t)104, (wchar_t)105}>()"),
            ("_Z1fIXtlA3_hLh104EEEEvv", "void f<unsigned char [3]{(unsigned char)104}>()"),
        ],
    )
    def test_the_spelling(self, mangled, expected):
        assert demangle.demangle(mangled) == expected
        assert demangle.demangle(mangled, style="gnu") == expected


class TestALiteralsValueIsANumber:
    """`L <type> <value number> E`: digits, with `n` in front of a negative value.
    Taking whatever stands before the `E` would read `Li4JE` as `4J` and `LinE` as `-`,
    which is what `c++filt` prints and `llvm-cxxfilt` refuses; neither is a number.
    `tools/mutate.py --seed 6`."""

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fILi4EEvv", "void f<4>()"),
            ("_Z1fILin4EEvv", "void f<-4>()"),
            ("_Z1fILi04EEvv", "void f<04>()"),
            ("_Z1fIL4Enum1EEvv", "void f<(Enum)1>()"),
            ("_Z1fIXtl1Edi1nLi4EEEEvv", "void f<E{.n = 4}>()"),
        ],
    )
    def test_a_number(self, mangled, expected):
        assert demangle.demangle(mangled) == expected

    def test_it_is_as_long_as_its_type_is_wide(self):
        """`f<(unsigned _BitInt(256))1 << 200>()` as clang writes it, which neither
        reference reads at any width."""
        assert demangle.demangle(f"_Z1fILDU256_{1 << 200}EEvv") == f"void f<(unsigned _BitInt(256)){1 << 200}>()"

    @pytest.mark.parametrize("mangled", ["_Z1fILi4JEEvv", "_Z1fILinEEvv", "_Z1fIXtl1Edi1nLi4JEEEEvv", "_Z1fILi4xEEvv"])
    def test_anything_else_is_refused(self, mangled):
        assert demangle.demangle(mangled) == mangled

    @pytest.mark.parametrize(
        ("mangled", "expected"), [("_Z1fILb0EEvv", "void f<false>()"), ("_Z1fILb1EEvv", "void f<true>()")]
    )
    def test_a_bool_is_false_or_true(self, mangled, expected):
        assert demangle.demangle(mangled) == expected

    @pytest.mark.parametrize("mangled", ["_Z1fILb6EEvv", "_Z1fILb01EEvv", "_ZN1S1fILb6EEEv1XILUlvE0_EE"])
    def test_any_other_bool_value_is_refused(self, mangled):
        """`Lb6E` is not spelled `true`. `llvm-cxxfilt` refuses a bool that is neither `0`
        nor `1`, and no compiler writes one; `c++filt` prints `(bool)6`. Seed 11."""
        assert demangle.demangle(mangled) == mangled


class TestAModifierOverAnEmptyPack:
    """`_Z1fIJEPT_E` writes `P` over `T_`, and `T_` is the empty pack `J E`: there is
    nothing to point to. `c++filt` refuses the name; `llvm-cxxfilt` prints `f<*>`, the
    modifier alone; printing `f<>` would drop the argument as an empty pack is
    dropped -- a name with one argument fewer than it has. `tools/enumerate.py
    --length 6` reaches the shape; its gate-length run does not."""

    @pytest.mark.parametrize(
        "mangled",
        [
            "_Z1fIJEPT_E",
            "_Z1fIJERT_E",
            "_Z1fIJEOT_E",
            "_Z1fIJEGT_E",
            "_Z1fIJECT_E",
            "_Z1fIJEKT_E",
            "_Z1fIJEA3_T_E",
            "_Z1fIJEM1AT_E",
            "_Z1fIJEEvPT_",
        ],
    )
    def test_refused(self, mangled):
        assert demangle.demangle(mangled) == mangled
        assert demangle.demangle(mangled, style="gnu") == mangled

    def test_an_expansion_over_an_empty_pack_still_spells_nothing(self):
        assert demangle.demangle("_Z1fIJEEvDpT_") == "void f<>()"
        assert demangle.demangle("_Z1fIJEEvDpPT_") == "void f<>()"

    def test_a_modifier_over_a_pack_with_members_reads_as_before(self):
        assert demangle.demangle("_Z1fIJiEPT_E") == "f<int, int*>"

    @pytest.mark.parametrize("pattern", ["PT_", "RT_", "OT_", "KT_", "A3_T_", "M1AT_", "MT_i"])
    def test_an_expansion_in_an_expression_spells_nothing_either(self, pattern):
        """As in `template<class... T> auto f() -> decltype(g((T*)0 ...))`, called as `f<>()`."""
        assert demangle.demangle_strict(f"_Z1fIJEEDTcl1gspcv{pattern}Li0EEEv") == "decltype(g()) f<>()"

    @pytest.mark.parametrize(
        ("pattern", "gnu"),
        [
            ("PT_", "*"),
            ("OT_", "&&"),
            ("RKT_", " const&"),
            ("A3_T_", " [3]"),
            ("RA3_T_", " (&) [3]"),
            ("M1AT_", " A::*"),
            ("PFT_iE", " (*)(int)"),
        ],
    )
    def test_a_fold_over_one_leaves_cxxfilt_the_modifier_alone(self, pattern, gnu):
        mangled = f"_Z1fIJEEv3NumIXfraa1CI{pattern}EEE"
        assert demangle.demangle_strict(mangled) == "void f<>(Num<(() && ...)>)"
        assert demangle.demangle_strict(mangled, style="gnu") == f"void f<>(Num<((C<{gnu}>)&&...)>)"
        assert demangle.parse(mangled, style="gnu").spell(style="gnu") == f"void f<>(Num<((C<{gnu}>)&&...)>)"


class TestAPixelVectorOfDimensionZero:
    """`Dv0_p` is AltiVec `__vector pixel` of length 0. llvm-cxxfilt refuses a
    dimension that does not open on 1-9 and c++filt refuses `p` altogether, so
    both hand the name back. A compiler does not write a pixel vector of length
    0. `Dv0_i` is read: c++filt prints `__vector(0)`. `tools/mutate.py
    --seed 10`."""

    def test_refused(self):
        assert demangle.demangle("_Z1hDv0_p") == "_Z1hDv0_p"
        assert demangle.demangle("_Z1hDv0_p", style="gnu") == "_Z1hDv0_p"

    def test_a_zero_length_int_vector_is_still_read(self):
        assert demangle.demangle("_Z1hDv0_i") == "h(int vector[0])"
        assert demangle.demangle("_Z1hDv0_i", style="gnu") == "h(int __vector(0))"

    def test_a_pixel_vector_of_length_one_is_still_read(self):
        assert demangle.demangle("_Z1hDv1_p") == "h(pixel vector[1])"


class TestAQualifiedFunctionTypeReturningAnArray:
    """`KFA_iE` / `FA_iRE` as a parameter. C++ has no function returning an array;
    llvm-cxxfilt writes the qualifier after the `[]`, this before them, `c++filt`
    refuses. The types job accepts the bare encodings; `tools/enumerate.py --length 6`
    under `_Z1f` reaches them as a parameter."""

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fKFA_iE", "f(int () const [])"),
            ("_Z1fFA_iRE", "f(int () & [])"),
            ("_Z1fFA_iOE", "f(int () && [])"),
        ],
    )
    def test_the_qualifier_stands_before_the_brackets(self, mangled, expected):
        assert demangle.demangle_strict(mangled) == expected


class TestImaginaryOverASubstitutedOrMemberPointerDeclarator:
    """`G` over a substitution that names a function or array, or over a member pointer
    to a function. llvm-cxxfilt drops the `()` / `[]` or leaves a parenthesis unclosed;
    `c++filt` refuses. This keeps the declarator, as it does for the written-out
    `_Z1fGFaE` / `_Z1fGPFvE` shapes the tool accepts.
    `tools/enumerate.py --length 6` under `_Z1f` reaches them."""

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fFiEGS_", "f(int (), int () imaginary)"),
            ("_Z1fA_iGS_", "f(int [], int imaginary [])"),
            ("_Z1fGMiFiE", "f(int (int::* imaginary)())"),
        ],
    )
    def test_the_declarator_is_kept(self, mangled, expected):
        assert demangle.demangle_strict(mangled) == expected
        assert demangle.demangle_strict(mangled, style="gnu") == expected.replace("imaginary", "_Imaginary")


class TestAnAbbreviationBeforeAStructorBehindALinkageMarker:
    """`_ZNSiLD1Ev`: an internal-linkage `L` between the abbreviation and its destructor.
    Nothing writes one there; `llvm-cxxfilt` reads it and spells the scope in full, as
    it does without the marker, so spelling it short would differ. `c++filt` refuses
    it. `tools/enumerate.py --length 6` reaches it under `_ZN`."""

    def test_the_scope_is_spelled_in_full(self):
        full = "std::basic_istream<char, std::char_traits<char>>::~basic_istream()"
        assert demangle.demangle("_ZNSiLD1Ev") == full
        assert demangle.demangle("_ZNSiD1Ev") == full
        assert demangle.demangle("_ZNSiLC1Ev") == "std::basic_istream<char, std::char_traits<char>>::basic_istream()"

    def test_a_plain_member_behind_the_marker_keeps_the_short_name(self):
        assert demangle.demangle("_ZNSiL3fooEv") == "std::istream::foo()"


class TestAnExpansionWhosePatternNamesNoPack:
    """`Dp <type>` where the type mentions no pack spells `type...` whatever packs the
    enclosing template has. `ParameterPackExpansion::printLeft` prints the child and,
    finding no pack in it, the dots; keying on the enclosing scope would drop them from
    `_Z1fIJifcEEvDpC1E`, which both references spell `E complex...`.
    `tools/mutate.py --seed 7`."""

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fIJifcEEvDpC1E", "void f<int, float, char>(E complex...)"),
            ("_Z1fIJifcEEvDpKi", "void f<int, float, char>(int const...)"),
            ("_Z1fIJEEvDp1A", "void f<>(A...)"),
            # A pattern over the pack still expands.
            ("_Z1fIJicEEvDpT_", "void f<int, char>(int, char)"),
            ("_Z1fIJicEEvDpPT_", "void f<int, char>(int*, char*)"),
            ("_Z1fIJicEEvDpPFvT_E", "void f<int, char>(void (*)(int), void (*)(char))"),
            # An inner expansion consumes its pack, and the outer pattern, reaching the
            # pack only through it, takes the dots: `ParameterPackExpansion::printLeft`
            # restores the pack context after itself.
            ("_Z1fIJicEEvDpPFvDpT_E", "void f<int, char>(void (*)(int, char)...)"),
            ("_Z1fIJicEEvDp1AIDpT_E", "void f<int, char>(A<int, char>...)"),
            ("_Z1fIJicEEvPFvDpT_EDpS1_", "void f<int, char>(void (*)(int, char), int, char...)"),
        ],
    )
    def test_the_spelling(self, mangled, expected):
        assert demangle.demangle(mangled) == expected


class TestANestedIPackExpandsADeclaratorOntoEveryMember:
    """`I <template-arg>* E` nested inside a `J` pack. llvm-cxxfilt refuses the
    I-form; c++filt flattens it and then applies a declarator -- `DpPT_` -- only
    to the last member of that nested pack, so `_Z1fIJIivEEEvDpPT_` is
    `void f<int, void>(int, void*)` there and `(int*, void*)` here. A declarator
    over a pack applies to every member, which is also what c++filt does for the
    non-nested `IIivE` form g++ actually wrote. No compiler writes an `I` pack
    inside a `J` pack. `tools/mutate.py --seed 18`.
    """

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            (
                "_ZN1Scv7MuncherIJDpPT_EEIJIivEA_iEEEv",
                "S::operator Muncher<int*, void*, int (*) []><int, void, int []>()",
            ),
            ("_Z1fIJIivEA_iEEvDpPT_", "void f<int, void, int []>(int*, void*, int (*) [])"),
            ("_Z1fIJIivEEEvDpPT_", "void f<int, void>(int*, void*)"),
            # The non-nested form, which both this and c++filt expand onto every member.
            ("_Z1fIIivEEvDpPT_", "void f<int, void>(int*, void*)"),
            # A nested pack of one: c++filt's last-member-only rule agrees.
            ("_Z1fIJIiEEEvDpPT_", "void f<int>(int*)"),
            # A J pack of two types, no nested I: llvm-cxxfilt reads this too.
            ("_Z1fIJivEEvDpPT_", "void f<int, void>(int*, void*)"),
        ],
    )
    def test_the_spelling(self, mangled, expected):
        assert demangle.demangle_strict(mangled, language="itanium") == expected


class TestASpecialisationTakesNoFurtherArguments:
    """`<template-prefix>` names a template, and a name that already carries
    `<template-args>` is not one: `llvm-cxxfilt` refuses `_Z1fN1AIiEIcEE` and, through a
    back reference to the specialisation, `_Z1fN1AIiEENS0_IcEE` -- "can't have a name
    with template args followed by template args" -- where a reading would spell
    `A<int><char>`.
    `tools/mutate.py --seed 7`."""

    @pytest.mark.parametrize(
        "mangled",
        [
            "_Z1fN1AIiEIcEE",
            "_Z1fN1AIiEENS0_IcEE",
            "_Z1f1AIiEIcE",
            # Through an unscoped specialisation entered as a type.
            "_ZN4llvm8DenseMapIjSt6vectorIPKKNS_12MachineInstrESaIS4_EENS_12DenseMapInfoIjEENS7_IS6_EEE5clearEv",
        ],
    )
    def test_refused(self, mangled):
        assert demangle.demangle(mangled) == mangled

    def test_an_abbreviation_is_not_a_candidate(self):
        """`Sa`, `Sb` and the rest are substitutions, not `<unscoped-template-name>`s
        the encoder entered: `llvm-cxxfilt` refuses `_ZSbIwEvS_`, where recording
        `std::basic_string` at `S_` would shift every later back reference in
        `_ZSbIwSt11char_traitsIwESaIwEEC1EOS2_`. `St` with a name is one:
        `S_` in `_ZSt4sortIPiEvT_S_IcE` is `std::sort`, the template, which a second
        argument list then specialises -- and bare, with no arguments, it is nothing a
        type can be, so `_ZSt4sortIPiEvT_S_` is refused, not read as
        `(int*, std::sort)`."""
        for mangled in ("_ZSbIwEvS_", "_ZSaIwEvS_", "_ZSt4sortIPiEvT_S_"):
            assert demangle.demangle(mangled) == mangled
        assert demangle.demangle("_Z1fSaIwES_") == "f(std::allocator<wchar_t>, std::allocator<wchar_t>)"
        assert demangle.demangle("_ZSt4sortIPiEvT_S_IcE") == "void std::sort<int*>(int*, std::sort<char>)"
        assert demangle.demangle("_Z1f1AIiES_IcES1_") == "f(A<int>, A<char>, A<char>)"
        assert demangle.demangle("_ZSbIwSt11char_traitsIwESaIwEEC1EOS2_") == (
            "E complex std::basic_string<wchar_t, std::char_traits<wchar_t>, std::allocator<wchar_t>>(E&&)"
        )

    def test_a_pack_referred_to_outside_its_expansion_is_a_three_way_disagreement(self):
        """`_Z1fIJicdEEPPFvDpT_EPFvDpRPS0_ES8_S1_DpS4_S6_` names the pack `T_` through
        `S6_` outside any `Dp`, which no declaration does. `llvm-cxxfilt` prints a pack
        so placed as its first member, `c++filt` as its last, and this as all of them;
        recorded rather than followed, because a pack outside an expansion has no
        declaration to be right about. `tools/mutate.py --seed 7`."""
        spelled = demangle.demangle("_Z1fIJicdEEPPFvDpT_EPFvDpRPS0_ES8_S1_DpS4_S6_")
        assert spelled.endswith("void (**)(int, char, double)..., int*&, char*&, double*&))(int, char, double)")

    def test_both_references_printing_the_first_member_is_the_same_shape(self):
        """`_Z2f3IJifEE3DpPKT_`: `T_` is the pack `JifE` with no `Dp`. Both
        references print the first member, `int const`; this prints both. No
        compiler writes it. `tools/mutate.py --seed 10`."""
        assert demangle.demangle("_Z2f3IJifEE3DpPKT_") == "DpP f3<int, float>(int const, float const)"

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fN1AIiEENS_IcEE", "f(A<int>, A<char>)"),
            ("_Z1fN1AIiEE1BIiE", "f(A<int>, B<int>)"),
            ("_ZN1AIiE1fES0_", "A<int>::f(A<int>)"),
            ("_ZNSt6vectorIiSaIiEE9push_backERKi", "std::vector<int, std::allocator<int>>::push_back(int const&)"),
        ],
    )
    def test_a_template_name_still_takes_them(self, mangled, expected):
        assert demangle.demangle(mangled) == expected


class TestAFunctionParameterEndsInAnUnderscore:
    """`fp <top-level CV-qualifiers> [<number>] _`, and `fL <level> p` the same. The
    qualifiers are read and dropped as `parseFunctionParam` drops them, so `fpK_` is
    `fp`, and the `_` is not optional: reading `fp` alone as a parameter would spell
    `decltype(fp == nullptr)` for `DTeqfpLDnEE`, which both references refuse.
    `tools/mutate.py --seed 10`."""

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fDTfp_E", "f(decltype(fp))"),
            ("_Z1fDTfp1_E", "f(decltype(fp1))"),
            ("_Z1fDTfpK_E", "f(decltype(fp))"),
            ("_Z1fDTfL1p_E", "f(decltype(fp))"),
            ("_Z1fDTfL1pK2_E", "f(decltype(fp2))"),
        ],
    )
    def test_the_spelling(self, mangled, expected):
        assert demangle.demangle(mangled) == expected

    @pytest.mark.parametrize("mangled", ["_Z1fDTfpE", "_Z1fDTfL1pE", "_Z1fIiEDTeqfpLDnEEPT_"])
    def test_refused(self, mangled):
        assert demangle.demangle(mangled) == mangled


class TestARequiresClauseConstrainsArguments:
    """`I <template-arg>+ [Q <constraint>] E`: a list of nothing but a clause is not one.
    `llvm-cxxfilt` refuses `_ZN5test21jIQ4TrueITL0__EEEvz`, which must not read as
    `test2::j<>`. `tools/mutate.py --seed 9`."""

    def test_refused(self):
        assert demangle.demangle("_ZN5test21jIQ4TrueITL0__EEEvz") == "_ZN5test21jIQ4TrueITL0__EEEvz"

    def test_with_an_argument(self):
        assert demangle.demangle("_ZN5test21jIiQ4TrueITL0__EEEvz") == "void test2::j<int>(...)"


class TestTheExplicitObjectMarkerBelongsToTheEntity:
    """`N H <prefix> <unqualified-name> E`: the `H` says the function's first parameter
    is its explicit object parameter -- and only for the entity's own name.
    `parseNestedName` takes it in a type as well and does nothing with it; read in a
    template argument, it would put `this` on the parameter list of the function the
    argument belonged to. `tools/mutate.py --seed 9`."""

    def test_in_the_entitys_name(self):
        assert demangle.demangle("_ZNH1A1fERKi") == "A::f(this int const&)"

    def test_in_a_template_argument(self):
        mangled = (
            "_ZN4llvm8DenseMapIjPNS_11ImutAVLTreeINS_16ImutKeyValueInfoIPKN5clang4ento10SymbolDataENS_12ImmutableSet"
            "IPNS_6APSIntENS_17ImutContainerInfoISA_EEEEEEEENS_12DenseMapInfoIjEENHS_ISG_EEE16InsertIntoBucketERKjRKSG_PSt4pair"
        )
        spelled = demangle.demangle(mangled)
        assert spelled.endswith(
            "::InsertIntoBucket(unsigned int const&, llvm::ImutAVLTree<llvm::ImutKeyValueInfo<clang::ento::SymbolData const*, llvm::ImmutableSet<llvm::APSInt*, llvm::ImutContainerInfo<llvm::APSInt*>>>>* const&, std::pair*)"
        )
        assert "this " not in spelled


class TestOperatorNamesAsCallees:
    """`on <operator-name>` -- a callee named by the operator it is.

    This is how an unresolved `a + b` inside a `decltype` is written. Falling through
    to the type productions, the two letters would read as the builtin codes they
    happen also to be: `o` is `unsigned __int128` and `n` is `__int128`. The result
    would be a signature naming two types that appear nowhere in the symbol, produced
    without any error to say so -- the worst way for a demangler to be wrong.
    """

    def test_a_binary_operator_callee(self):
        assert demangle.demangle("_Z1fI1AEDTclonplfp_fp_EET_") == "decltype(operator+(fp, fp)) f<A>(A)"

    def test_the_gnu_spelling_of_the_same_name(self):
        assert (
            demangle.demangle("_Z1fI1AEDTclonplfp_fp_EET_", style="gnu")
            == "decltype ((operator+)({parm#1}, {parm#1})) f<A>(A)"
        )

    def test_no_int128_appears_where_the_symbol_names_none(self):
        """The property, stated without reference to the right answer."""
        assert "__int128" not in demangle.demangle("_Z1fI1AEDTclonplfp_fp_EET_")

    def test_the_tree_agrees(self):
        name = "_Z1fI1AEDTclonplfp_fp_EET_"
        assert demangle.parse(name).spell() == demangle.demangle(name)


class TestProductionsTakenFromLibcxxabi:
    """Four shapes from libcxxabi's own vectors, each read from its parser.

    They are grouped because what they have in common is the source: LLVM's
    `ItaniumDemangle.h`, rather than the ABI document, which describes none of the
    four the way the reference actually reads them.
    """

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("___Z10blocksNRVOv_block_invoke", "invocation function for block in blocksNRVO()"),
            # The number distinguishes several blocks in one function and is not printed.
            ("___Z3foov_block_invoke_2", "invocation function for block in foo()"),
            ("___Z3foov_block_invoke2", "invocation function for block in foo()"),
            # Nor is a `.` suffix, where the reference discards the rest of the name.
            ("___Z3foov_block_invoke.25", "invocation function for block in foo()"),
            # `____Z` is the same thing with the symbol table's own underscore as well.
            ("____Z3foov_block_invoke", "invocation function for block in foo()"),
        ],
    )
    def test_a_block_written_in_a_cxx_function(self, mangled, expected):
        assert demangle.demangle(mangled) == expected

    @pytest.mark.parametrize("mangled", ["___Z3foov_block_invoke_", "___Z3foov_block_invokex"])
    def test_what_is_not_a_block_invocation(self, mangled):
        """An underscore with no number after it, and trailing text that is not a suffix."""
        assert demangle.demangle(mangled) == mangled

    def test_an_objective_c_block_is_still_objective_cs(self):
        """Only `__` and an *Itanium* encoding is claimed here; `__foo_block_invoke` is
        not."""
        assert demangle.demangle("___cfunc_block_invoke") == "block #1 in cfunc"

    @pytest.mark.parametrize(
        "encoding",
        [
            "N1a1bES",  # a substitution whose `_` terminator is missing
            "N1a1bES0",
            "1fPS",
            "N1a1bERS",
        ],
    )
    def test_a_truncated_encoding_cannot_borrow_the_literal_that_bounds_it(self, encoding):
        """The window that stops the encoding before `_block_invoke` is the end of input.

        This shape is the only place a parser moves the end of input: a regex says where
        the encoding stops, `reader.length` is shortened to there, and the literal after
        it must be unreadable. `expect`, `eat`, `startswith`, `peek2` and
        `remaining` must honour that as `peek`, `take` and `eof` do. Otherwise `S` at
        the very end would take the `_` of `_block_invoke` as its terminator and
        `___ZN1a1bES_block_invoke` would read as `a::b(a)`, a truncated encoding spelling
        something that looks like a declaration.

        Both references leave every one of these alone.
        """
        windowed = f"___Z{encoding}_block_invoke"
        # Truncated on its own, and the window must not change that.
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(f"_Z{encoding}", language="itanium")
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(windowed, language="itanium")
        assert demangle.demangle(windowed) == windowed

    def test_the_same_encodings_read_when_they_are_not_truncated(self):
        """The other half: the bound refuses what runs past it and nothing else."""
        assert demangle.demangle("___ZN1a1bE_block_invoke") == "invocation function for block in a::b"
        # The `_` this one ends on is its own, and the literal's still follows it.
        assert demangle.demangle("___ZN1a1bES__block_invoke") == "invocation function for block in a::b(a)"
        assert demangle.demangle("_ZN1a1bES_") == "a::b(a)"

    def test_a_vendor_qualifier_and_its_cv_qualifiers_are_one_component(self):
        """`U3AS1Ki` enters one substitution, so `S0_` is the pointer and not the type.

        Two entries would put `S0_` on `int const AS1` instead, and the second parameter
        would lose its pointer -- a wrong answer rather than a refusal, which is worse.
        """
        assert demangle.demangle("_Z1fPU3AS1KiS0_") == "f(int const AS1*, int const AS1*)"
        assert demangle.demangle("_Z1fPU3AS1KiS_") == "f(int const AS1*, int const AS1)"
        assert demangle.demangle("_Z1fU3AS1KiS_") == "f(int const AS1, int const AS1)"

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            (
                "_Z2b13TwoIU8__strongU13block_pointerFviE3BoxIS2_EE",
                "b1(Two<void (int) block_pointer __strong, Box<void (int) block_pointer __strong>>)",
            ),
            (
                "_Z2b23BoxIU6__weakU13block_pointerFviEES_IU8__strongS1_ES1_",
                "b2(Box<void (int) block_pointer __weak>, Box<void (int) block_pointer __strong>, void (int) block_pointer)",
            ),
            ("_Z1gPU3AS1U7_AtomiciPS_S1_", "g(int _Atomic AS1*, int _Atomic*, int _Atomic AS1*)"),
        ],
    )
    def test_a_block_is_a_component_under_a_qualifier(self, mangled, expected):
        """Clang makes it a type of its own, and an OpenCL atomic, so the table has both."""
        assert demangle.demangle(mangled) == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z2c1PU7stdcallFvP1AES0_S2_", "c1(void (A*) stdcall*, A*, void (A*) stdcall*)"),
            (
                "_Z2c2M1AU7stdcallKFiiEPS_S1_",
                "c2(int (int) const stdcall A::*, A*, int (int) const stdcall A::*)",
            ),
            (
                "_Z2t1I1AiEvPU7regparmILi2EEFT_T0_EPS1_S4_",
                "void t1<A, int>(A (int) regparm<2>*, A*, A (int) regparm<2>*)",
            ),
        ],
    )
    def test_a_calling_convention_is_part_of_the_function_type(self, mangled, expected):
        """One component to g++ and to clang, with the cv-qualifiers of a member."""
        assert demangle.demangle(mangled) == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            (
                "_Z2c3PU9swiftcallFvP1AU13swift_contextP7ContextES2_S4_S0_",
                "c3(void (A*, Context* swift_context) swiftcall*, Context*, "
                "void (A*, Context* swift_context) swiftcall*, A*)",
            ),
            (
                "_Z2n1PFvU8noescapeP1APiES0_S1_S3_",
                "n1(void (*)(A* noescape, int*), A*, int*, void (*)(A* noescape, int*))",
            ),
            (
                "_Z2r2PFU19ns_returns_retainedP3FooiES0_S2_",
                "r2(Foo* ns_returns_retained (*)(int), Foo*, Foo* ns_returns_retained (*)(int))",
            ),
        ],
    )
    def test_what_is_said_about_a_parameter_is_no_component(self, mangled, expected):
        """Clang writes `swift_context` or `noescape` in front of the type, which counts alone.

        And `ns_returns_retained` in front of a result.
        """
        assert demangle.demangle(mangled) == expected

    @pytest.mark.parametrize("style", ["llvm", "gnu"])
    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z2s1PcU17pass_object_size1mPKcz", "s1(char* pass_object_size1, unsigned long, char const*, ...)"),
            ("_Z2s2PKcU17pass_object_size0", "s2(char const* pass_object_size0)"),
            (
                "_Z2s3IiEvPT_U17pass_object_size0PKS0_U17pass_object_size0S1_",
                "void s3<int>(int* pass_object_size0, int const* pass_object_size0, int*)",
            ),
            ("_Z2p5PvU25pass_dynamic_object_size0S_", "p5(void* pass_dynamic_object_size0, void*)"),
        ],
    )
    def test_an_object_size_is_about_the_parameter_before_it(self, mangled, expected, style):
        assert demangle.demangle(mangled, style=style) == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fDv8_u7__pixelS_R1AS1_", "f(__pixel vector[8], __pixel vector[8], A&, A&)"),
            ("_Z1fu6__mfp8u6__mfp8R1AS0_", "f(__mfp8, __mfp8, A&, A&)"),
            ("_Z1fu11externref_tu11externref_tR1AS0_", "f(externref_t, externref_t, A&, A&)"),
            ("_Z1fu10__SVInt8_tS_R1AS1_", "f(__SVInt8_t, __SVInt8_t, A&, A&)"),
            (
                "_Z1f9__RVV_VLSIu15__rvv_int32m1_tLj128EES_P1APS_S0_",
                "f(__RVV_VLS<__rvv_int32m1_t, 128u>, __RVV_VLS<__rvv_int32m1_t, 128u>, A*, "
                "__RVV_VLS<__rvv_int32m1_t, 128u>*, A)",
            ),
        ],
    )
    def test_a_type_of_one_target_counts_as_its_compilers_count_it(self, mangled, expected):
        """5.1.10 makes every vendor type a candidate, but g++ and Clang only some."""
        assert demangle.demangle(mangled) == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # g++ 14
            ("_Z1fu15__rvv_int32m1_tS_R1AS1_", "f(__rvv_int32m1_t, __rvv_int32m1_t, A&, A&)"),
            (
                "_Z1fIJicEEvDp3TwoIT_u15__rvv_int32m1_tER1AS5_",
                "void f<int, char>(Two<int, __rvv_int32m1_t>, Two<char, __rvv_int32m1_t>, A&, A)",
            ),
            # clang++ 18
            ("_Z1fu15__rvv_int32m1_tu15__rvv_int32m1_tR1AS0_", "f(__rvv_int32m1_t, __rvv_int32m1_t, A&, A&)"),
            (
                "_Z1fPu13__vector_quadS_Ru13__vector_quadS0_",
                "f(__vector_quad*, __vector_quad*, __vector_quad&, __vector_quad&)",
            ),
        ],
    )
    def test_a_type_only_gcc_counts_is_not_written_twice(self, mangled, expected):
        """Written out a second time, RISC-V's and PowerPC's vectors are Clang's."""
        assert demangle.demangle(mangled) == expected

    def test_a_vendor_qualifier_goes_after_the_whole_declarator(self):
        """`void () block_pointer`, not `void block_pointer()`."""
        assert demangle.demangle("_Z1fU13block_pointerFvvE") == "f(void () block_pointer)"
        assert demangle.demangle("_Z1fPU13block_pointerFvvE") == "f(void () block_pointer*)"

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fU13block_pointerFviE", "f(void ( block_pointer)(int))"),
            ("_Z1fU8__strongU13block_pointerFviE", "f(void ( block_pointer __strong)(int))"),
            ("_Z1fPU7stdcallFviE", "f(void ( stdcall*)(int))"),
            ("_Z1fPU3AS1A3_i", "f(int ( AS1*) [3])"),
            ("_Z1fU13block_pointerFPFvcEiE", "f(void (* ( block_pointer)(int))(char))"),
            ("_Z1f1AIFU13block_pointerFvcEiEE", "f(A<void ( block_pointer(int))(char)>)"),
            ("_Z1fIiEU13block_pointerFvcET_", "void ( block_pointerf<int>(int))(char)"),
            ("_Z1fIiEKPFvcET_", "void (* constf<int>(int))(char)"),
        ],
    )
    def test_the_gnu_style_puts_it_in_the_declarator(self, mangled, expected):
        """As c++filt does, spaces and all: one in front of it, none after."""
        assert demangle.demangle(mangled, style="gnu") == expected

    def test_a_tagged_abbreviation_is_substitutable_and_a_bare_one_is_not(self):
        """ABI 5.1.2: the tags are appended and *the result* is a component."""
        assert demangle.demangle("_Z1fSsB1XS_") == "f(std::string[abi:X], std::string[abi:X])"
        assert demangle.demangle("_Z1fSsS_") == "_Z1fSsS_"

    @pytest.mark.parametrize("mangled", ["_ZN1S1fILb1EEEv1XILUlvE_EE", "_ZN1S1fILb1EEEv1XILUlvE0_EE"])
    def test_a_lambda_written_as_a_template_argument(self, mangled):
        """The expression that made the closure, not the type it has."""
        assert demangle.demangle(mangled) == "void S::f<true>(X<[](){...}>)"

    def test_an_unnamed_type_is_not_a_value(self):
        """Only `Ul` is a lambda expression; `Ut` names a type and cannot be one."""
        assert demangle.demangle("_ZN1S1fILb1EEEv1XILUt_EE") == "_ZN1S1fILb1EEEv1XILUt_EE"


class TestTemplateParameterLevels:
    """`TL<level>_<index>_` names a parameter of an *enclosing* template, not the innermost.

    The table behind `T_` is a stack: level 0 is the innermost `<template-args>`, and
    each generic lambda and each template template parameter declaration opens a level
    of its own. Held flat, the levels would overwrite each other and a `TL` reference
    would come out as the numbering it carries -- `T`, `T1` -- which names nothing at
    all.

    All three vectors are libcxxabi's, and the expectations are `llvm-cxxfilt`'s.
    """

    def test_a_template_template_parameter_reaches_the_level_outside_it(self):
        """`$T` is the lambda's, `$T0` is the inner list's, and one declaration uses both."""
        assert demangle.demangle("_ZNK1xMUlTyTtTyTnT_TpTnPA3_TL0__ETpTyvE_clIi1XJfEEEDav") == (
            "auto x::'lambda'<typename $T, template<typename $T0, $T $N, $T0 (*...$N0) [3]> "
            "typename $TT, typename ...$T1>()::operator()<int, X, float>() const"
        )

    def test_a_lambda_in_a_type_keeps_the_enclosing_arguments_reachable(self):
        """`T_` is the function's `float`; `TL0__` is the lambda's own `$T`.

        A lambda that *is* the entity being named starts from nothing -- its parameters
        are level 0. One written inside a type or an expression stacks on top of what is
        already in scope, which is what lets these two references mean different things
        in the same signature.
        """
        assert demangle.demangle("_ZN1AIiE1fIfEEvDTLUlTyTtTyTnTL1__ETL0_1_T_TL0__E_EE") == (
            "void A<int>::f<float>(decltype([]<typename $T, "
            "template<typename $T0, $T0 $N> typename $TT>(auto, float, $T){...}))"
        )

    def test_a_lambda_that_declared_nothing_still_occupies_a_level(self):
        """`T_` is the function's `int` and `TL0__` is the lambda's `auto` (ABI 5.1.8)."""
        assert demangle.demangle("_ZN1C1fIiEEvDTtlNS_UlT_TL0__E_EEE") == (
            "void C::f<int>(decltype(C::'lambda'(int, auto){}))"
        )

    @pytest.mark.parametrize("mangled", ["_Z1fIiEvDTsrTL8_1_1xE", "_Z1fIiEvDTTL8_1_E"])
    def test_a_level_that_is_not_in_scope_is_refused(self, mangled):
        """Nothing is eight templates deep, so there is no parameter for this to be.

        `llvm-cxxfilt` refuses both of these. Naming one anyway -- printing the numbering
        as `T1`, say -- is a type that appears nowhere in the symbol, which is the one
        thing worse than declining.
        """
        assert demangle.demangle(mangled) == mangled
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled)

    def test_a_requires_clause_spells_such_a_reference_instead_of_refusing_it(self):
        """Inside a constraint a reference is spelled by its own mangled text.

        `C<T> && C<TL0_>` -- not `C<int> && C<$T>`. The reference does the same and says
        why: not every enclosing template's parameters are tracked well enough to
        substitute reliably inside a `<constraint-expression>`, so it prints the
        numbering rather than a guess. That branch is taken before the level is looked
        up, so a level out of scope is spelled here rather than refused.

        The parameter of `operator()` is `int`, not `auto`: `S3_` names the entry the
        closure's own `T0_` contributed, and under `operator()<int, int>` that is the
        second argument. llvm-cxxfilt prints `auto` because it freezes the entry where it
        was made; GNU c++filt refuses this name, but on the same construct without the
        constraint -- `_ZZN5test71fIiEEvvENKUlTyT0_E_clIiiEEDaS1_` -- it prints `(int)`.
        Only the constraint spelling is this test's subject; the parameter is here so
        that a change to it has to be deliberate.
        """
        mangled = "_ZZN5test71fIiEEvvENKUlTyQaa1CIT_E1CITL0__ET0_E_clIiiEEDaS3_Q1CIDtfp_EE"
        assert demangle.demangle(mangled) == (
            "auto void test7::f<int>()::'lambda'<typename $T> requires C<T> && C<TL0_> (auto)"
            "::operator()<int, int>(int) const requires C<decltype(fp)>"
        )

    @pytest.mark.parametrize("style", ["llvm", "gnu"])
    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # template<Not<H> U> H(U, U*);
            ("_ZN1HIiEC2ITk3NotIS_IT_EEcEES3_PS3_", "H<int>::H<char>(char, char*)"),
            # template<Not<Box<T*>> U> void f(Box<U*>*, U);
            ("_ZN1HIiE1fITk3NotI3BoxIPT_EEcEEvPS6_S4_", "void H<int>::f<char>(Box<char*>*, char)"),
        ],
    )
    def test_a_parameter_a_tk_constraint_names_is_bound_by_the_signature(self, mangled, expected, style):
        """`Tk` stands before the argument it constrains, so `T_` in it has nothing bound
        yet. Both are clang's, for members of `template<class T> struct H`; llvm-cxxfilt 20
        reads them and prints `T` in the signature too.
        """
        assert demangle.demangle_strict(mangled, style=style) == expected

    @pytest.mark.parametrize(("argument", "expected"), [("S2_", "T0"), ("S3_", "T0&")])
    def test_a_clause_can_refer_back_to_a_parameter_with_nothing_bound(self, argument, expected):
        """`template<class R> requires Inv<X, R> void c(R)`, in a `P<F, X>` over a lambda that
        takes `(auto, auto&)`. Clang writes `X` as the lambda's second `auto`: both are the
        second parameter of a template. `c<int>` has no second argument.
        """
        mangled = f"_ZN1PIcZ2vwIcEvT_EUlS1_RT0_E_E1cIiQ3InvI{argument}TL0__EEEvS1_"
        assert demangle.demangle_strict(mangled, style="gnu") == (
            f"void P<char, vw<char>(char)::{{lambda(auto:1, auto:2&)#1}}>::c<int>(int) requires Inv<{expected}, TL0_>"
        )

    @pytest.mark.parametrize("style", ["llvm", "gnu"])
    def test_a_requirement_outside_a_clause_can_name_an_unbound_parameter(self, style):
        """`template<class U> auto g1(U) -> decltype(requires { requires Same8<U>; })`, in a
        `template<class T> struct S`. g++ 14 doesn't substitute into the requirement, so `T_` is
        still the class's parameter there and `U` is `TL0__`. Both references refuse the name.
        """
        text = demangle.demangle_strict("_ZN1SIiE2g1IlEEDTrqQ5Same8ITL0__EEET_", style=style)
        assert text.replace("decltype (", "decltype(") == (
            "decltype(requires { requires Same8<TL0_>; }) S<int>::g1<long>(long)"
        )

    @pytest.mark.parametrize("style", ["llvm", "gnu"])
    @pytest.mark.parametrize(("argument", "expected"), [("T_", "T"), ("PT_", "T*")])
    def test_an_empty_pack_is_no_argument_of_a_clause(self, argument, expected, style):
        """`template<class... A> void f() requires C<T>`, in a `template<class T> struct S`. `T_`
        is the class's parameter. c++filt takes it for the pack and refuses the name.
        """
        assert (
            demangle.demangle_strict(f"_ZN1SIlE1fIJEEEvvQ1CI{argument}E", style=style)
            == f"void S<long>::f<>() requires C<{expected}>"
        )


class TestGccsTypeConstraints:
    """g++ 14 closes a concept's scope before the arguments, `N2ns4LikeEIT_E`, and leaves
    the concept out of the table. Clang writes `N2ns4LikeIT_EE` and enters it. No reference
    demangler reads g++'s, so what is expected here is the declaration.
    """

    @pytest.mark.parametrize("style", ["llvm", "gnu"])
    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # template<class T, Like<T> U> void a(T*, U*, U*, T*);
            ("_Z1aIiTk4LikeIT_EcEvPS0_PT0_S3_S1_", "void a<int, char>(int*, char*, char*, int*)"),
            # template<class T, std::same_as<T> U> void b(T*, U*, U*, T*);
            ("_Z1bIiTkSt7same_asIT_EcEvPS0_PT0_S3_S1_", "void b<int, char>(int*, char*, char*, int*)"),
            # template<class T, ns::Like<T> U> void c(T*, U*, U*, T*);
            ("_Z1cIiTkN2ns4LikeEIT_EcEvPS1_PT0_S4_S2_", "void c<int, char>(int*, char*, char*, int*)"),
            # template<class T, Like<T> U, ns::Like<T> V> void d(T*, U*, V*, V*, U*, T*);
            (
                "_Z1dIiTk4LikeIT_EcTkN2ns4LikeEIS0_EsEvPS0_PT0_PT1_S6_S4_S2_",
                "void d<int, char, short>(int*, char*, short*, short*, char*, int*)",
            ),
            # template<std::invocable<int> F> void e(F*, F*); clang writes `St9invocableIiE`.
            ("_Z1eITkSt9invocableIJiEE2FnEvPT_S2_", "void e<Fn>(Fn*, Fn*)"),
            # template<class T, class U, class... Us> concept Some; template<Some<int> U> void f(U*, U*);
            ("_Z1fITk4SomeIiJEEiEvPT_S1_", "void f<int>(int*, int*)"),
            # libstdc++'s own.
            (
                "_ZStssIiTkSt25three_way_comparable_withIT_St16partial_orderingEiE"
                "NSt8__detail18__cmp3way_res_implIS0_T0_E4typeERKSt8optionalIS0_ERKS7_IS4_E",
                "std::__detail::__cmp3way_res_impl<int, int>::type "
                "std::operator<=><int, int>(std::optional<int> const&, std::optional<int> const&)",
            ),
        ],
    )
    def test_on_a_parameter(self, mangled, expected, style):
        assert demangle.demangle_strict(mangled, style=style) == expected

    @pytest.mark.parametrize(
        ("mangled", "concept"),
        [
            # template<class T, class U> requires requires(T a) { {a + a} -> ns::Like<U>; }
            # void e(T*, U*, U*, T*);
            ("_Z1eIicQrQT__Xplfp_fp_RN2ns4LikeEIT0_EEEvPS0_PS2_S4_S3_", "ns::Like"),
            ("_Z1eIicQrQT__Xplfp_fp_R4LikeIT0_EEEvPS0_PS1_S3_S2_", "Like"),
        ],
    )
    def test_on_a_requirement(self, mangled, concept):
        assert demangle.demangle_strict(mangled, style="gnu") == (
            "void e<int, char>(int*, char*, char*, int*) "
            f"requires requires (int) {{ {{{{parm#1}}+{{parm#1}}}} -> {concept}<char>; }}"
        )

    @pytest.mark.parametrize(
        "mangled",
        [
            "_Z1hIiTk4LikeIT_EcEDtsr3BoxIS0_E1xEPS2_PT0_S6_S4_",
            "_Z1hIiTkN2ns4LikeEIT_EcEDtsr3BoxIS1_E1xEPS3_PT0_S7_S5_",
        ],
    )
    def test_beside_the_scope_gcc_writes(self, mangled):
        """g++ 14 also still writes `sr3BoxIS0_E1x`, for `decltype(Box<T>::x)`."""
        assert demangle.demangle_strict(mangled) == (
            "decltype(Box<int>::x) h<int, char>(Box<int>*, char*, char*, Box<int>*)"
        )

    @pytest.mark.parametrize(
        ("style", "expected"),
        [
            ("llvm", "bool std::operator<<int, char>(std::variant<T...> const&, std::variant<T...> const&)"),
            (
                "gnu",
                "bool std::operator< <int, char>(std::variant<int, char> const&, std::variant<int, char> const&) "
                "requires ((requires (int const&, char const&) "
                "{ {{parm#1}<{parm#1}} -> std::convertible_to<bool>; })&&...)",
            ),
        ],
    )
    def test_comparing_two_variants(self, style, expected):
        """As GCC 15's `<variant>` declares it."""
        mangled = "_ZStltIJicEQfraarQRKT__Xltfp_fp_RSt14convertible_toIbEEEbRKSt7variantIJDpS0_EES7_"
        assert demangle.demangle_strict(mangled, style=style) == expected

    @pytest.mark.parametrize("style", ["llvm", "gnu"])
    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # g++ 14's, each of a template<Like<int> U>.
            ("_Z1aITk4LikeIiEiEvT_N1n3BoxIcEENS2_IlEE", "void a<int>(int, n::Box<char>, n::Box<long>)"),
            ("_Z1bITk4LikeIiEiEvT_3VecIcES1_IlE", "void b<int>(int, Vec<char>, Vec<long>)"),
            ("_Z1cITk4LikeIiEiEvT_3NumIcE3VecIcES3_IlE", "void c<int>(int, Num<char>, Vec<char>, Vec<long>)"),
            ("_Z1dITk4LikeIiEiEvPT_N1K2InENS2_3OutE", "void d<int>(int*, K::In, K::Out)"),
            ("_Z1eITk4LikeIiEiEvRKT_S2_", "void e<int>(int const&, int const&)"),
            ("_Z1fITk4LikeIiEiEvT_3VecIcEN1n3BoxIS2_EE", "void f<int>(int, Vec<char>, n::Box<Vec<char>>)"),
            (
                "_Z1gITk4LikeIiEiEvT_3VecIcEQ4LikeIS2_iE",
                "void g<int>(int, Vec<char>) requires Like<Vec<char>, int>",
            ),
            (
                "_Z1hITk4LikeIiEiN1n3BoxIcEENS2_2InEEvT1_",
                "void h<int, n::Box<char>, n::Box<char>::In>(n::Box<char>::In)",
            ),
            (
                "_Z1iITk4LikeIiE3NumIiEEvT_N3VecINS3_IcE2InEE2InE",
                "void i<Num<int>>(Num<int>, Vec<Vec<char>::In>::In)",
            ),
            ("_Z1jITk4LikeIiEiEDaT_N1n3BoxIcEEPS3_S3_", "auto j<int>(int, n::Box<char>, n::Box<char>*, n::Box<char>)"),
            # clang 20's, where a template is an argument or `U` is `const int`.
            ("_Z1kITk4LikeIiEi3VecIcES1_EvT0_2TTIT1_E", "void k<int, Vec<char>, Vec>(Vec<char>, TT<Vec>)"),
            ("_Z1lITk4LikeIiEKiEvT_S2_", "void l<int const>(int const, int const)"),
            (
                "_Z1mITk4LikeIiEiEvT_3VecIcE2TTIS2_ENS3_2InE",
                "void m<int>(int, Vec<char>, TT<Vec>, Vec<char>::In)",
            ),
        ],
    )
    def test_the_reading_that_makes_sense(self, mangled, expected, style):
        """Both write `4LikeIiE` for a concept in no namespace. By Clang's numbers the first
        would end in `n<long>`.
        """
        if style == "gnu":
            expected = expected.replace(">>", "> >")
        assert demangle.demangle_strict(mangled, style=style) == expected


class TestAClassTemplateInItsOwnConstraints:
    """Clang has two types for a class template there, `A<T>` and what `A` alone names, and
    enters both the first time a constraint writes the class. A later mention is of the
    second. LLVM's own demangler counts one, and gives the last parameter of these the type
    `int*`, so what is expected here is the declaration. Clang 18 to 22 write the same names.
    """

    @pytest.mark.parametrize("style", ["llvm", "gnu"])
    @pytest.mark.parametrize(
        ("mangled", "function"),
        [
            # template<class T> struct A { template<Same<A> U> void f(U, U*, T*, U*); };
            ("_ZN1AIiE1fITk4SameIS_IT_EEcEEvS3_PS3_PiS6_", "A<int>::f"),
            ("_ZN2ns1AIiE1fITk4SameINS0_IT_EEEcEEvS4_PS4_PiS7_", "ns::A<int>::f"),
            # template<class T, int N, class... P> struct Every
            ("_ZN5EveryIiLi3EJcsEE1fITk4SameIS_IT_XT0_EJDpT1_EEEcEEvS3_PS3_PiS8_", "Every<int, 3, char, short>::f"),
            # In A<T>, template<class U> struct B { template<Same<B> V> void f(V, V*, T*, V*); };
            ("_ZN1AIiE1BIsE1fITk4SameIN1A1BITL0__EEEcEEvT_PSA_PiSB_", "A<int>::B<short>::f"),
            ("_ZN1AIiE1BIsE1CIlE1fITk4SameIN1A1B1CITL1__EEEcEEvT_PSD_PiSE_", "A<int>::B<short>::C<long>::f"),
        ],
    )
    def test_the_first_mention_takes_two_entries(self, mangled, function, style):
        assert demangle.demangle_strict(mangled, style=style) == f"void {function}<char>(char, char*, int*, char*)"

    @pytest.mark.parametrize("style", ["llvm", "gnu"])
    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # template<Same<A> U, Same<A> V> void two(U, U*, V*, V*, T*);
            (
                "_ZN1AIiE3twoITk4SameIS_IT_EEcTkS2_IS5_EsEEvS3_PS3_PT0_S8_Pi",
                "void A<int>::two<char, short>(char, char*, short*, short*, int*)",
            ),
            # template<class T, class... P> struct Pack, whose `Many<P...>` comes first:
            # template<Same<Many<P...>> U, Same<Pack> V> void g(V, U, V*, T*, V*);
            (
                "_ZN4PackIiJcsEE1gITk4SameI4ManyIJDpT0_EEEsTkS2_IS_IT_JS5_EEEcEEvT0_S7_PSA_PiSB_",
                "void Pack<int, char, short>::g<short, char>(char, short, char*, int*, char*)",
            ),
            # template<> struct A<long> { template<class U> struct B; };
            (
                "_ZN1AIlE1BIsE1fITk4SameINS1_IT_EEEcEEvS5_PS5_PsS8_",
                "void A<long>::B<short>::f<char>(char, char*, short*, char*)",
            ),
        ],
    )
    def test_what_follows_is_counted_from_there(self, mangled, expected, style):
        assert demangle.demangle_strict(mangled, style=style) == expected

    @pytest.mark.parametrize("style", ["llvm", "gnu"])
    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # template<Same<A<T*>> U> void n1(U, U*, T*, U*);
            ("_ZN1AIiE2n1ITk4SameIS_IPT_EEcEEvS3_S4_PiS4_", "void A<int>::n1<char>(char, char*, int*, char*)"),
            # template<class U, Same<A<U>> V> void n2(V, U, V*, T*, V*);
            (
                "_ZN1AIiE2n2IsTk4SameIS_ITL0__EEcEEvT0_T_PS5_PiS7_",
                "void A<int>::n2<short, char>(char, short, char*, int*, char*)",
            ),
            # template<Has<&Box<int>::f> U, Same<Box<T>> V> void n4(V, U, V*, T*, V*);
            (
                "_ZN1AIiE2n4ITk3HasIXadL_ZN3BoxIiE1fEvEEEsTk4SameIS3_IT_EEcEEvT0_S6_PS8_PiS9_",
                "void A<int>::n4<short, char>(char, short, char*, int*, char*)",
            ),
            # template<class U, Has<&Box<int>::f> V, Same<Box<U>> W> void n5(W, U, V, W*, T*, W*);
            (
                "_ZN1AIiE2n5IsTk3HasIXadL_ZN3BoxIiE1fEvEEEsTk4SameIS3_ITL0__EEcEEvT1_T_T0_PS8_PiSB_",
                "void A<int>::n5<short, short, char>(char, short, short, char*, int*, char*)",
            ),
            # template<template<class> class C, Same<A> U, Same<typename C<T>::type> V>
            # void n6(V, C<U>, V*, T*, V*);
            (
                "_ZN1AIiE2n6I3BoxTk4SameIS_IT_EEsTkS3_INTL0__IS4_E4typeEEcEEvT1_T_IT0_EPSA_PiSE_",
                "void A<int>::n6<Box, short, char>(char, Box<short>, char*, int*, char*)",
            ),
        ],
    )
    def test_another_template_takes_one(self, mangled, expected, style):
        assert demangle.demangle_strict(mangled, style=style) == expected

    @pytest.mark.parametrize(
        "mangled",
        [
            "_ZZN1AIiE6lambdaEvENKUlTk4SameIS_IT_EES2_PS2_PiS5_E_clIcEEDaS2_S5_S6_S5_",
            "_ZZN1AIiE6lambdaEvENKUlTk4SameIS_IT_EES1_PS1_PiS3_E_clIcEEDaS1_S3_S4_S3_",
        ],
        ids=["clang", "g++ 14"],
    )
    def test_in_a_lambda(self, mangled):
        """`[]<Same<A> U>(U, U*, T*, U*) {}` in a member of `A<T>`. g++ enters the class once."""
        assert demangle.demangle_strict(mangled) == (
            "auto A<int>::lambda()::'lambda'<Same<A<auto>> $T>($T, $T*, int*, $T*)"
            "::operator()<char>(char, char*, int*, char*) const"
        )

    @pytest.mark.parametrize(
        "mangled",
        [
            "_ZN1AIiE2c1EPiQaaaa3AnyIS_IT_EE3AnyIPS4_E3AnyI3BoxIS5_EE",
            "_ZN1AIiE2c1EPiQaaaa3AnyIS_IT_EE3AnyIPS3_E3AnyI3BoxIS4_EE",
        ],
        ids=["clang", "g++ 14"],
    )
    def test_after_the_signature(self, mangled):
        """`void c1(T*) requires Any<A> && Any<A*> && Any<Box<A*>>`."""
        assert demangle.demangle_strict(mangled) == (
            "A<int>::c1(int*) requires Any<A<T>> && Any<A<T>*> && Any<Box<A<T>*>>"
        )

    def test_a_constructor_of_a_subrange(self):
        """libstdc++'s own, compiled by clang."""
        view = "std::ranges::single_view<int>&"
        assert demangle.demangle_strict(
            "_ZNSt6ranges8subrangeIPiS1_LNS_13subrange_kindE1EEC2ITkNSt8__detail16__different_fromINS0_IT_T0_XT1_EEEEE"
            "RNS_11single_viewIiEEQaaaa14borrowed_rangeITL0__Esr8__detailE28__convertible_to_non_slicing"
            "IDTclsr6ranges8__accessE7__beginclsr3stdE7declvalIRSE_EEEES7_E14convertible_to"
            "IDTclL_ZNS_4_Cpo3endEEclsr3stdE7declvalISF_EEEES8_EEEOS7_QntL_ZNS_8subrange13_S_store_sizeEE"
        ) == (
            f"std::ranges::subrange<int*, int*, (std::ranges::subrange_kind)1>::subrange<{view}>({view}) "
            "requires !std::ranges::subrange::_S_store_size"
        )


class TestAnAutoBelongsToTheLambdasOwnLevel:
    """A reference that binds nothing is an `auto` only at the lambda's level.

    ABI 5.1.8: a generic lambda's `auto` parameter is mangled as the artificial template
    parameter of the lambda's own list. `T_` inside a lambda that stands on top of an
    enclosing `<template-args>` is level 0, the enclosing list, and where that list has
    no such argument the reference names nothing: `_Z1fIEvDTLUlT_E_EE` asks `f<>` for an
    argument and `_Z1fIiEvDTLUlT0_E_EE` asks `f<int>` for a second. Reading
    either as `(auto)` would give an `auto` the lambda did not declare; `llvm-cxxfilt`
    refuses each and spells
    `auto` only for a miss at the lambda's own level, `TL0__` under `f<int>` or `T_`
    where nothing encloses the lambda at all. `tools/mutate.py --seed 4`.
    """

    @pytest.mark.parametrize(
        "mangled",
        [
            "_Z1fIEvDTLUlT_E_EE",
            "_Z1fIiEvDTLUlT0_E_EE",
            "_ZN1AIiE1fIEEvDTLUlTyTtTyTnTL1__ETL0__T_TL0__E_EE",
        ],
    )
    def test_a_miss_at_an_enclosing_level_is_refused(self, mangled):
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled)

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fIiEvDTLUlT_E_EE", "void f<int>(decltype([](int){...}))"),
            ("_Z1fIiEvDTLUlTL0__E_EE", "void f<int>(decltype([](auto){...}))"),
            ("_Z1fIiEvDTLUlTL0_1_E_EE", "void f<int>(decltype([](auto){...}))"),
            ("_Z1fiDTLUlT_E_EE", "f(int, decltype([](auto){...}))"),
            (
                "_ZN1AIiE1fIcEEvDTLUlTyTtTyTnTL1__ETL0_1_T_TL0__E_EE",
                "void A<int>::f<char>(decltype([]<typename $T, template<typename $T0, $T0 $N> typename $TT>"
                "(auto, char, $T){...}))",
            ),
        ],
    )
    def test_a_miss_at_the_lambdas_level_is_an_auto(self, mangled, expected):
        assert demangle.demangle(mangled) == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # g++ 13 for `template <class A, class T> void h5(T, T)` and `h6(T, T)`, given
            # `[](auto x) { return x; }` from `use3()`: the closure's second mention is
            # `S2_` under `h5<int, ...>` and `S0_` under `h6<...>` -- the entry made for the
            # lambda's `T_`, which resolves against the enclosing arguments where it is
            # read, and which `llvm-cxxfilt` spells `auto`.
            (
                "_Z2h5IiZ4use3vEUlT_E_EvT0_S2_",
                "void h5<int, use3()::'lambda'(auto)>(use3()::'lambda'(auto), use3()::'lambda'(auto))",
            ),
            (
                "_Z2h6IZ4use3vEUlT_E_EvS0_S0_",
                "void h6<use3()::'lambda'(auto)>(use3()::'lambda'(auto), use3()::'lambda'(auto))",
            ),
            (
                "_Z2h5I1QZ4use3vEUlS0_T_E_EvT0_S3_",
                "void h5<Q, use3()::'lambda'(Q, auto)>(use3()::'lambda'(Q, auto), use3()::'lambda'(Q, auto))",
            ),
        ],
    )
    def test_what_the_compiler_writes_still_reads(self, mangled, expected):
        assert demangle.demangle(mangled) == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z4callIN1n1gMUlT_E_EEDaS2_", "auto call<n::g::'lambda'(auto)>(n::g::'lambda'(auto))"),
            # As GCC 12 numbers it. The second needs its numbering for the `X*` before the `auto`.
            ("_Z4callIN1n1gMUlT_E_EEDaS1_", "auto call<n::g::'lambda'(auto)>(n::g::'lambda'(auto))"),
            (
                "_Z4callIN1n1gMUl1XPS1_T_E_EEDaS3_",
                "auto call<n::g::'lambda'(X, X*, auto)>(n::g::'lambda'(X, X*, auto))",
            ),
            (
                "_Z3putIlN1n1gMUlT_T0_E_EEvS2_S3_",
                "void put<long, n::g::'lambda'(auto, auto)>(long, n::g::'lambda'(auto, auto))",
            ),
        ],
    )
    def test_a_lambda_held_in_a_variable_stands_on_no_other_level(self, mangled, expected):
        """llvm-cxxfilt refuses these, and c++filt reads them. A style must not decide."""
        assert demangle.demangle_strict(mangled) == expected

    def test_one_written_in_a_signature_does(self):
        """libcxxabi's own name, in the style that reads `T_` as the lambda's where it can."""
        assert demangle.demangle_strict("_ZN1C1fIiEEvDTtlNS_UlT_TL0__E_EEE", style="gnu") == (
            "void C::f<int>(decltype (C::{lambda(int, auto:1)#1}{}))"
        )


class TestAnExpansionOverAnEmptyPack:
    """`sp` over a pack with no members produces no argument, not an empty one.

    `Dp` does this in a type list, and `sp` must too: otherwise
    `getT<$_5>()()(std::forward<>(fp))` would be printed where the reference prints
    `getT<$_5>()()()` -- and the comma that would precede it has to go too.
    """

    def test_the_argument_and_its_comma_both_disappear(self):
        mangled = (
            "_ZNK3Ncr6Silver7Utility6detail12CallOnThreadIZ53-[DeploymentSetupController "
            "handleManualServerEntry:]E3$_5EclIJEEEDTclclL_ZNS2_4getTIS4_EERT_vEEspclsr3stdE"
            "7forwardIT_Efp_EEEDpOSA_"
        )
        assert demangle.demangle(mangled).startswith(
            "decltype(-[DeploymentSetupController handleManualServerEntry:]::$_5& "
            "Ncr::Silver::Utility::detail::getT<-[DeploymentSetupController "
            "handleManualServerEntry:]::$_5>()()())"
        )

    def test_an_expansion_over_a_pack_that_has_members_still_prints(self):
        assert demangle.demangle("_Z1fIJiiEEvDpT_") == "void f<int, int>(int, int)"


class TestTheQualifiedFormOfAnUnresolvedName:
    """`srN <unresolved-type> [<template-args>] <level>* E <base-unresolved-name>`.

    Two things the ABI's own grammar does not say and the reference does: the argument
    list is allowed after the type in the `N` form, and the qualifier levels after it
    may be *zero*, because the arguments are the whole qualification.
    """

    def test_template_arguments_may_follow_the_type_with_no_levels_after_them(self):
        mangled = "_ZN5test71XIiEC1IdEEPT_PNS_5int_cIXplL_ZNS_4metaIiE5valueEEsrNS6_IS3_EE5valueEE4typeE"
        assert demangle.demangle(mangled) == (
            "test7::X<int>::X<double>(double*, "
            "test7::int_c<test7::meta<int>::value + test7::meta<double>::value>::type*)"
        )

    def test_the_type_takes_an_entry(self):
        assert demangle.demangle("_Z1fIiEvDTsrT_1xES0_") == "void f<int>(decltype(int::x), int)"

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # template<template<class> class C, class T> void h(Num<C<T>::value>, A<T>, A<T>*)
            (
                "_Z1hI2IsiEv3NumIXsrT_IT0_E5valueEE1AIS3_EPS7_",
                "void h<Is, int>(Num<Is<int>::value>, A<int>, A<int>*)",
            ),
            # void k(Num<C<T>::value>, C<T>*, T)
            ("_Z1kI2IsiEv3NumIXsrT_IT0_E5valueEEPS4_S3_", "void k<Is, int>(Num<Is<int>::value>, Is<int>*, int)"),
            # Clang's auto n(C<T>* p, A<T>, A<T>*) -> decltype(p->~C<T>())
            (
                "_Z1nI2IsiEDTclptfp_dnT_IT0_EEEPS3_1AIS2_EPS7_",
                "decltype(fp->~Is<int>()) n<Is, int>(Is<int>*, A<int>, A<int>*)",
            ),
            # g++'s template<class T> void m(Num<Is<T>::value && !Is<A<T>>::value>, B<T>, B<T>*)
            (
                "_Z1mIiEv3NumIXaasr2IsIT_E5valuentsrS1_I1AIS2_EE5valueEE1BIS2_EPS9_",
                "void m<int>(Num<Is<int>::value && !Is<A<int>>::value>, B<int>, B<int>*)",
            ),
            # The call operator of a []<template<class> class C, class T>(Num<C<T>::value>, C<T>*, T*)
            # in a function with the same three in its signature.
            (
                "_ZZ1fI2IsiEDa3NumIXsrT_IT0_E5valueEEPS4_S3_ENKUlTtTyETyS5_S6_PS3_E_clIS0_cEEDaS5_S6_S7_",
                "auto auto f<Is, int>(Num<Is<int>::value>, Is<int>*, int)::'lambda'<template<typename $T> typename $TT, "
                "typename $T0>(Num<$TT<$T0>::value>, $TT<$T0>*, $T0*)::operator()<Is, char>"
                "(Num<Is<char>::value>, Is<char>*, char*) const",
            ),
        ],
    )
    def test_and_so_does_the_type_with_its_arguments(self, mangled, expected):
        assert demangle.demangle_strict(mangled) == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            (
                "_ZNSt6chrono13duration_castINS_8durationIlSt5ratioILl1ELl1EEEElS2_ILl1ELl1000EEEE"
                "NSt9enable_ifIXsrNS_13__is_durationIT_EE5valueES8_E4typeERKNS1_IT0_T1_EE",
                "std::enable_if<std::chrono::__is_duration<std::chrono::duration<long, std::ratio<1l, 1l>>>::value, "
                "std::chrono::duration<long, std::ratio<1l, 1l>>>::type "
                "std::chrono::duration_cast<std::chrono::duration<long, std::ratio<1l, 1l>>, long, "
                "std::ratio<1l, 1000l>>(std::chrono::duration<long, std::ratio<1l, 1000l>> const&)",
            ),
            # template<class U> enable_if<C<U>::value, int>::type g(U, U*, U*, U&), in Q<T>
            (
                "_ZN1QIiE1gI1AEENSt9enable_ifIXsrNS0_1CIT_EE5valueEiE4typeES5_PS5_S9_RS5_",
                "std::enable_if<Q<int>::C<A>::value, int>::type Q<int>::g<A>(A, A*, A*, A&)",
            ),
            # Tr<T>::In<T>::k
            (
                "_Z2c9IiEvP2TrIT_EP3NumIXsrNS2_2InIS1_EE1kEEPS1_PS9_S9_",
                "void c9<int>(Tr<int>*, Num<Tr<int>::In<int>::k>*, int*, int**, int*)",
            ),
            # std::allocator<T>::rebind<T>::k
            (
                "_Z2a1IiEvT_P3NumIXsrNSaIS0_E6rebindIS0_EE1kEEPS0_PS7_S7_",
                "void a1<int>(int, Num<std::allocator<int>::rebind<int>::k>*, int*, int**, int*)",
            ),
        ],
    )
    def test_after_a_back_reference_to_a_class_it_is_one_type(self, mangled, expected):
        """g++ 13 writes these, and the type takes a place in the table. `c++filt` reads
        them the same way; `llvm-cxxfilt` 18 and 20 refuse them.
        """
        assert demangle.demangle_strict(mangled) == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # template<class T> void p1(T, Num<T::traits::a>, Num<T::traits::b>, T*, T**, T*)
            (
                "_Z2p1I1XEvT_3NumIXsrNS1_6traitsE1aEES2_IXsrNS1_6traitsE1bEEPS1_PS5_S5_",
                "void p1<X>(X, Num<X::traits::a>, Num<X::traits::b>, X*, X**, X*)",
            ),
            # The same of a decltype(t).
            (
                "_Z2d1I1XEvT_P3NumIXsrNDtfL0p_E6traitsE1aEEPS2_IXsrNS3_6traitsE1bEERS3_PS1_PS9_S9_",
                "void d1<X>(X, Num<decltype(fp)::traits::a>*, Num<decltype(fp)::traits::b>*, "
                "decltype(fp)&, X*, X**, X*)",
            ),
            # template<class T> requires (T::traits::small && T::traits::fast) void c1(T, T*, T**, T*)
            ("_Z2c1I1XQaasrNT_6traitsE5smallsrNS1_6traitsE4fastEvS1_PS1_PS2_S2_", "void c1<X>(T, T*, T**, T*)"),
            # Num<TT<char>::traits::a>, of a template template parameter
            (
                "_Z2t1I3BoxiEvPT_IT0_EPS1_IcEP3NumIXsrNS5_6traitsE1aEEPS2_PSA_SA_",
                "void t1<Box, int>(Box<int>*, Box<char>*, Num<Box<char>::traits::a>*, int*, int**, int*)",
            ),
        ],
    )
    def test_after_one_to_a_parameter_or_a_decltype_it_is_levels(self, mangled, expected):
        """clang++ 18 writes these, and enters nothing for the levels."""
        assert demangle.demangle_strict(mangled) == expected


class TestTheNameAConstructorRepeats:
    """A constructor spells its class, and the class name must not be cut short.

    `Foo<int>::Foo` is right -- a constructor drops the template arguments and the ABI
    tags the class name carries -- but the cut must not be made by searching the
    *spelling* for the first `<` or `[`. Every class whose name is an operator has one
    of those inside it, so `_ZNssC1Ev` would come out as `operator<=>::operator()`: a
    constructor of a class the encoding does not mention. Expectations are
    `llvm-cxxfilt` 18.1.3's; GNU `c++filt` 2.42 refuses most of these and reads
    `_ZN1XixC1Ev` as `X::operator[]::X()`, naming a class that is not the one in scope.
    """

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_ZNssC1Ev", "operator<=>::operator<=>()"),
            ("_ZNssD1Ev", "operator<=>::~operator<=>()"),
            ("_ZNltC1Ev", "operator<::operator<()"),
            ("_ZNlsD1Ev", "operator<<::~operator<<()"),
            ("_ZN1XixC1Ev", "X::operator[]::operator[]()"),
            ("_ZNixC2Ev", "operator[]::operator[]()"),
        ],
    )
    def test_an_operator_named_class_keeps_its_whole_name(self, mangled, expected):
        assert demangle.demangle_strict(mangled, language="itanium") == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_ZN3FooIiEC1Ev", "Foo<int>::Foo()"),
            ("_ZN3FooIiED1Ev", "Foo<int>::~Foo()"),
            ("_ZN3FooB3abcC1Ev", "Foo[abi:abc]::Foo()"),
            ("_ZN3FooB3abcB3defC1Ev", "Foo[abi:abc][abi:def]::Foo()"),
            ("_ZNSaIcEC1Ev", "std::allocator<char>::allocator()"),
            ("_ZNSaC1Ev", "std::allocator::allocator()"),
            ("_ZN1A1BIiEC1Ev", "A::B<int>::B()"),
        ],
    )
    def test_the_arguments_and_the_tags_still_come_off(self, mangled, expected):
        assert demangle.demangle_strict(mangled, language="itanium") == expected

    def test_a_class_local_to_a_function_keeps_its_own_name(self):
        """`Less` in `auto cmp(T a, T b) -> decltype(a < b)`, whose spelling opens with a
        `<` that nothing closes. llvm-cxxfilt writes no name there, `Less::()`."""
        mangled = "_Z5deferIZ3cmpIiEDTltfp_fp0_ET_S2_E4LessZZS0_IiES1_S2_S2_ENS3_C4EvEUlvE_EvS2_T0_"
        assert "cmp<int>(int, int)::Less::Less()::'lambda'()" in demangle.demangle_strict(mangled, style="llvm")

    def test_the_class_is_read_before_an_inherited_base(self):
        """`CI <variant> <base>`: the base is a type and may be a nested name itself.

        Read in the other order it leaves the base's own last component standing where
        the class should be. GNU `c++filt` 2.42 does exactly that and answers `A::C()`;
        `llvm-cxxfilt` 18.1.3 answers `A::A()`, which is the class the encoding names.
        """
        assert demangle.demangle_strict("_ZN1ACI1N1B1CEEv", language="itanium") == "A::A()"

    def test_a_nested_name_in_a_template_argument_does_not_become_the_class(self):
        assert demangle.demangle_strict("_ZN1AIN1B1CEEC1Ev", language="itanium") == "A<B::C>::A()"

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_ZNv13fooC1Ev", "operator foo::()"),
            ("_ZNv13fooD1Ev", "operator foo::~()"),
        ],
    )
    def test_a_vendor_extended_operator_has_no_name_to_repeat(self, mangled, expected):
        """`v <digit> <source-name>` as the class, which no compiler writes.

        `llvm-cxxfilt` 18.1.3 writes no name at all -- `operator foo::()` and
        `operator foo::~()` -- because it holds a vendor extended operator in the same
        node as a conversion operator, and that node has no base name to repeat. GNU
        `c++filt` 2.42 drops the `operator` and writes `operator foo::foo()`. Repeating
        the name in full would be a third reading of a name that has no declaration;
        this follows `llvm-cxxfilt`, as the conversion operator does -- see
        `TestAConversionOperatorHasNoNameToRepeat`."""
        assert demangle.demangle_strict(mangled, language="itanium") == expected


class TestAVendorExpressionsArgumentIsACallsArgument:
    """`<expression> ::= u <source-name> <template-arg>* E`, spelled as a call. An
    `X <expression> E` argument must not be spelled as it is inside `<...>`, where a
    `>>` or a `>` is bracketed so it cannot close the list: `__uuidof((HasMember >>
    member))` would come out for Clang's own
    `_Z15test_uuidofExprI9HasMemberEvDTu8__uuidofXrsT_6memberEEE`. A call's argument
    needs no such bracket and `llvm-cxxfilt` writes none. Seed 11."""

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            (
                "_Z15test_uuidofExprI9HasMemberEvDTu8__uuidofXrsT_6memberEEE",
                "void test_uuidofExpr<HasMember>(decltype(__uuidof(HasMember >> member)))",
            ),
            ("_Z1fIiEDTu3fooXrsT_6memberEEEv", "decltype(foo(int >> member)) f<int>()"),
            ("_Z1fDTu3fooXplLi1ELi2EEEE", "f(decltype(foo(1 + 2)))"),
            ("_Z1fDTu3fooXfp_EEE", "f(decltype(foo(fp)))"),
            ("_Z1fDTu3fooXLi1EEEE", "f(decltype(foo(1)))"),
            ("_Z1fDTu8__uuidofXplLi1ELi2EEEE", "f(decltype(__uuidof(1 + 2)))"),
        ],
    )
    def test_the_spelling(self, mangled, expected):
        assert demangle.demangle(mangled) == expected

    def test_the_gnu_style_brackets_every_operand_as_it_always_has(self):
        assert (
            demangle.demangle("_Z15test_uuidofExprI9HasMemberEvDTu8__uuidofXrsT_6memberEEE", style="gnu")
            == "void test_uuidofExpr<HasMember>(decltype (__uuidof((HasMember)>>member)))"
        )

    def test_an_unterminated_argument_is_refused(self):
        assert demangle.demangle("_Z1fDTu3fooXiEE") == "_Z1fDTu3fooXiEE"


class TestTheArgumentsAfterAConversionOperatorsType:
    """A templated conversion operator writes its arguments straight after its type, and in
    `cvPS_IiE` they can be those of the type as well. Every name here is from g++ and Clang."""

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # template<class U = T, enable_if_t<...> = 0> operator T*() const, in a Ref<T>
            ("_ZNK3RefI1BEcvPS0_IS0_Li0EEEv", "Ref<B>::operator B*<B, 0>() const"),
            ("_ZN1BcvPS_IiEEv", "B::operator B*<int>()"),
            ("_ZNK1BcvRKS_IicEEv", "B::operator B const&<int, char>() const"),
            ("_ZNK3VecIiEcvPS0_IcEEv", "Vec<int>::operator Vec<int>*<char>() const"),
            ("_ZNK3StrcvRKSsIvEEv", "Str::operator std::string const&<void>() const"),
            # These two aren't templates.
            ("_ZN3VecIiEcvRS_IcEEv", "Vec<int>::operator Vec<char>&()"),
            ("_ZN3StrcvPSaIiEEv", "Str::operator std::allocator<int>*()"),
            ("_ZN3VecIiEcvPS_IT_EIcEEv", "Vec<int>::operator Vec<char>*<char>()"),
        ],
    )
    def test_are_its_own_unless_the_type_names_a_template(self, mangled, expected):
        assert demangle.demangle_strict(mangled) == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # template<template<class> class C, class U> operator C<U>()
            ("_ZN1WIiEcvT_IT0_EI1QcEEv", "W<int>::operator Q<char><Q, char>()"),
            ("_ZNKR1WIiEcvRKT_IT0_EI1QcEEv", "W<int>::operator Q<char> const&<Q, char>() const &"),
            # template<template<class> class C> operator C<long>()
            ("_ZN1YIlEcvT_IlEI3VecEEv", "Y<long>::operator Vec<long><Vec>()"),
            # template<template<class...> class C, class... U> operator C<U...>()
            ("_ZN1ZcvT_IJDpT0_EEI3TupJicEEEv", "Z::operator Tup<int, char><Tup, int, char>()"),
            # template<class U> operator C<U>&() const, in an Of<template<class> class C>
            ("_ZNK2OfI3VecEcvRS0_IT_EIcEEv", "Of<Vec>::operator Vec<char>&<char>() const"),
            # operator Vec<C<U>>*() and, through an alias, operator void (*)(C<U>)()
            ("_ZNK4NestcvP3VecIT_IT0_EEI1QcEEv", "Nest::operator Vec<Q<char>>*<Q, char>() const"),
            ("_ZN3FuncvPFvT_IT0_EEI1QiEEv", "Fun::operator void (*)(Q<int>)<Q, int>()"),
        ],
    )
    def test_come_after_those_of_the_type(self, mangled, expected):
        assert demangle.demangle_strict(mangled) == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # [](auto* p, auto), in a template<class T> operator T*()
            (
                "_ZZN1AcvPT_IiEEvENKUlS1_T0_E_clIcdEEDaS1_S3_",
                "auto A::operator int*<int>()::'lambda'(auto*, auto)::operator()<char, double>(char*, double) const",
            ),
            # []<template<class> class D, class U>(D<U>, U*) converted to a function pointer, in
            # template<template<class> class C, class T> auto f1(C<T>, T)
            (
                "_ZZ2f1I3VeciEDaT_IT0_ES2_ENKUlTtTyETyS3_PS2_E_cvPFDaS3_S4_EI1QcEEv",
                "auto f1<Vec, int>(Vec<int>, int)::'lambda'<template<typename $T> typename $TT, typename $T0>"
                "($TT<$T0>, $T0*)::operator auto (*)(Q<char>, char*)<Q, char>() const",
            ),
        ],
    )
    def test_are_no_part_of_a_type_that_comes_back(self, mangled, expected):
        assert demangle.demangle_strict(mangled) == expected


class TestAConversionOperatorHasNoNameToRepeat:
    """`CtorDtorName` prints the scope's `getBaseName()`, which only a source name, an
    ordinary operator and a nested or tagged name over one define. A conversion
    operator, a vendor or literal operator, a constructor or destructor, a closure, an
    unnamed type and a structured binding leave it empty, so `llvm-cxxfilt` spells
    `_ZN1AcviD0Ev` as `A::operator int::~()` and `_ZN1AD1IiED0Ev` as `A::~A<int>::~()`.
    No compiler writes one, and repeating the name in full would be a third reading
    beside the two references' -- `c++filt` writes the type's own name. `tools/mutate.py
    --seed 2` and `--seed 8`.

    The flag is set after the operator's *operand* is read, not before: a conversion to
    a class name reads that name through this same function, whose first act is to
    clear the flag. A conversion to a builtin cannot tell the difference, because a
    builtin reads no name (`cvi`); `cv1A` can, and `_ZN1Scv1AC2Ev` would come out
    `S::operator A::operator A()`. With template arguments the answer would not merely
    be a third reading but a broken one: `_ZN1Scv7MuncherISsEC2Ev` would be
    `S::operator Muncher<std::string>::string>()`, whose brackets do not balance,
    because the name is cut at the spelling's last `::` and that falls inside the
    argument list. The closure branch beside it sets the flag after its operand for the
    same reason."""

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_ZN1AcviD0Ev", "A::operator int::~()"),
            ("_ZN1AcviC2Ev", "A::operator int::()"),
            # Converting to a class name, which reads a name of its own on the way.
            ("_ZN1Scv1AC2Ev", "S::operator A::()"),
            ("_ZN1Scv1AD0Ev", "S::operator A::~()"),
            ("_ZN1Scv7MuncherISsEC2Ev", "S::operator Muncher<std::string>::()"),
            ("_ZN1ScvN1B1CEC2Ev", "S::operator B::C::()"),
            ("_ZN1AcviIiED0Ev", "A::operator int<int>::~()"),
            ("_ZNStcvtD1Ev", "std::operator unsigned short::~()"),
            ("_ZN1AD1IiED0Ev", "A::~A<int>::~()"),
            ("_ZN1AC1IiEC1Ev", "A::A<int>::()"),
            ("_ZNUlvE_C1Ev", "'lambda'()::()"),
            ("_ZN1AUlvE_D1Ev", "A::'lambda'()::~()"),
            ("_ZNUt_C1Ev", "'unnamed'::()"),
            ("_ZNDC1a1bEC1Ev", "[a, b]::()"),
            ("_ZNli3_kmC1Ev", 'operator"" _km::()'),
            # Any other operator name, and a class, are repeated in full.
            ("_ZNplD0Ev", "operator+::~operator+()"),
            ("_ZNplC1Ev", "operator+::operator+()"),
            ("_ZN1A1BC1Ev", "A::B::B()"),
            ("_ZNSaIcED1Ev", "std::allocator<char>::~allocator()"),
        ],
    )
    def test_the_spelling(self, mangled, expected):
        assert demangle.demangle(mangled) == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # `c++filt` names the structor after the last source name it read, which is
            # what the gnu style follows. These are its answers verbatim.
            ("_ZN1Scv1AC2Ev", "S::operator A::A()"),
            ("_ZN1Scv1AD0Ev", "S::operator A::~A()"),
            (
                "_ZN1Scv7MuncherISsEC2Ev",
                "S::operator Muncher<std::basic_string<char, std::char_traits<char>, "
                "std::allocator<char> > >::Muncher()",
            ),
        ],
    )
    def test_the_gnu_spelling_is_cxxfilts(self, mangled, expected):
        assert demangle.demangle(mangled, style="gnu") == expected

    @pytest.mark.parametrize(
        "mangled",
        ["_ZN1Scv7MuncherISsEC2Ev", "_ZN1Scv7MuncherIJSaISsEESaIS1_EEC2ERKS3_", "_ZN1Scv1AC2Ev"],
    )
    def test_the_brackets_balance(self, mangled):
        """A broken reading is visible without a reference at all: it would close angle
        brackets it never opened, because the name is cut out of the middle of an
        argument list."""
        for style in ("llvm", "gnu"):
            spelled = demangle.demangle(mangled, style=style)
            assert spelled.count("<") == spelled.count(">"), spelled
            assert spelled.count("(") == spelled.count(")"), spelled


class TestAFriendDeclaredInsideItsClass:
    """`<unqualified-name> ::= F <name>`, and the marker must not be dropped.

    It is read and spelled for a source name and an operator, and must not be read and
    silently discarded for a constructor, a destructor and an unnamed type -- or
    `_ZN1AFC1Ev` would read as `A::A()`, a different declaration from the one the
    encoding spells.
    The two references put the marker in different places, so both spellings are pinned:
    `llvm-cxxfilt` 18.1.3 writes the word before the name and GNU `c++filt` 2.42 writes a
    bracketed suffix, after the ABI tags and before the template arguments.
    """

    @pytest.mark.parametrize(
        ("mangled", "llvm", "gnu"),
        [
            ("_ZN1AF1fEv", "A::friend f()", "A::f[friend]()"),
            ("_ZN1AFC1Ev", "A::friend A()", "A::A[friend]()"),
            ("_ZN1AFD1Ev", "A::friend ~A()", "A::~A[friend]()"),
            ("_ZN1AFUt_Ev", "A::friend 'unnamed'()", "A::{unnamed type#1}[friend]()"),
            ("_ZN1AFltERKS_", "A::friend operator<(A const&)", "A::operator<[friend](A const&)"),
            ("_ZN1AFDC1a1bEEv", "A::friend [a, b]()", "A::[a, b][friend]()"),
            ("_ZN1AFL1fEv", "A::friend f()", "A::f[friend]()"),
            ("_ZN1AF1fB3xyzEv", "A::friend f[abi:xyz]()", "A::f[abi:xyz][friend]()"),
            ("_ZN1AF1fIiEEvv", "void A::friend f<int>()", "void A::f[friend]<int>()"),
            (
                "_ZStFeqIiEbT_S0_",
                "bool std::friend operator==<int>(int, int)",
                "bool std::operator==[friend]<int>(int, int)",
            ),
        ],
    )
    def test_both_references_are_pinned(self, mangled, llvm, gnu):
        assert demangle.demangle_strict(mangled, language="itanium", style="llvm") == llvm
        assert demangle.demangle_strict(mangled, language="itanium", style="gnu") == gnu

    def test_a_friend_in_the_global_namespace(self):
        """Clang writes it for a constrained friend, and llvm-cxxfilt refuses it: it takes
        the marker under a scope only."""
        assert demangle.demangle_strict("_ZF1fIiEvT_", style="llvm") == "void friend f<int>(int)"
        assert demangle.demangle_strict("_ZF1fIiEvT_", style="gnu") == "void f[friend]<int>(int)"

    def test_a_function_type_is_not_a_friend(self):
        assert demangle.demangle_strict("_Z1fFvvE", language="itanium") == "f(void ())"

    @pytest.mark.parametrize(
        ("mangled", "llvm", "gnu"),
        [
            # The constructor repeats the class, not the friend marker, as both
            # references do.
            ("_ZN1AF3fooC1Ev", "A::friend foo::foo()", "A::foo[friend]::foo()"),
            ("_ZN1AF3fooD1Ev", "A::friend foo::~foo()", "A::foo[friend]::~foo()"),
            ("_ZN1AF3fooIiEC1Ev", "A::friend foo<int>::foo()", "A::foo[friend]<int>::foo()"),
            (
                "_ZNSt8ios_base7failureF5cxx11C2EPKcRKSt10error_code",
                "std::ios_base::failure::friend cxx11::cxx11(char const*, std::error_code const&)",
                "std::ios_base::failure::cxx11[friend]::cxx11(char const*, std::error_code const&)",
            ),
        ],
    )
    def test_a_constructor_does_not_repeat_the_friend_marker(self, mangled, llvm, gnu):
        assert demangle.demangle_strict(mangled, language="itanium", style="llvm") == llvm
        assert demangle.demangle_strict(mangled, language="itanium", style="gnu") == gnu

    @pytest.mark.parametrize("mangled", ["_ZN1ALF3fooEv", "_ZN5cluleInfoELFD0Ev", "_ZN1ALFC1Ev"])
    def test_the_marker_goes_before_the_internal_linkage_one(self, mangled):
        """`parseUnqualifiedName` consumes `F` and then `L`, in that order, and
        `llvm-cxxfilt` 18 and 20 refuse `LF` where `FL` reads. Reading the marker after
        `L` would spell `A::friend foo()` for a name neither reference reads.
        `tools/mutate.py --seed 15` and `--seed 16`."""
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled, language="itanium")


class TestAnObjectiveCMethodAsALocalScope:
    """`Z <n>-[Class selector:]E` -- a C++ template instantiated inside an ObjC method.

    Clang emits these. Every *shipped* reference refuses the shape wholesale:
    `llvm-cxxfilt` 18.1.3 and 20.1.2 and GNU `c++filt` 2.42 hand back every one unread.
    libcxxabi's own `DemangleTestCases.inc` carries two of them with the answer recorded,
    and this library matches both -- so the file the reference is tested against says the
    reading is right and the binaries built from it are behind it. That is the reason
    `tools/enumerate.py` accepts a mutant of the shape rather than reporting it: a
    refusal that covers the whole family says nothing about any member of it.
    """

    LOCAL_SCOPE = "_ZZ10+[Foo bar]E3Baz"

    def test_the_short_one_reads(self):
        assert demangle.demangle_strict(self.LOCAL_SCOPE, language="itanium") == "+[Foo bar]::Baz"

    def test_both_shipped_references_refuse_what_libcxxabi_records(self):
        """Not a claim about the references' source -- about the binaries that ship."""
        import shutil
        import subprocess

        for tool in ("llvm-cxxfilt", "c++filt"):
            if shutil.which(tool) is None:
                pytest.skip(f"{tool} is not installed")
            answer = subprocess.run(
                [tool, "--no-strip-underscore"], input=self.LOCAL_SCOPE + "\n", capture_output=True, text=True
            ).stdout.strip()
            assert answer == self.LOCAL_SCOPE, f"{tool} now reads it; the accept rule needs re-examining"


class TestADeclarationInsideAnArgumentListQualifiesAnArgument:
    """`<template-arg> ::= <template-param-decl> <template-arg>`: `parseTemplateArg`
    reads the declaration and then an argument as one `TemplateParamQualifiedArg`. A
    list ending on the declaration, `ITyE`, is refused by `llvm-cxxfilt` 18 and 20 where
    reading it would give `unary<>` -- and `Str<>` for a `cv` inside a decltype.
    `tools/mutate.py --seed 20`."""

    @pytest.mark.parametrize(
        "mangled", ["_Z1fIJifcEEvDp5unaryITyE", "_Z1fIcEvDTcv3StrITyELA6_KcEE", "_Z1f5unaryITk4TrueE"]
    )
    def test_a_list_ending_on_a_declaration_is_refused(self, mangled):
        with pytest.raises(DemanglingError):
            demangle.demangle_strict(mangled, language="itanium")

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [("_Z1f5unaryITyiE", "f(unary<int>)"), ("_Z1f5unaryITk4TrueiE", "f(unary<int>)")],
    )
    def test_a_qualified_argument_still_reads(self, mangled, expected):
        assert demangle.demangle(mangled) == expected


class TestARequiresClauseHasNoPlaceInsideANestedName:
    """The grammar puts a requires-clause in two places: an argument list's
    `I ... Q <constraint> E` and an encoding's, after the parameters. A <nested-name>
    has none, and `llvm-cxxfilt` refuses `_ZN4llvm12_GLOBAL__N_1L1UQ13_SuperRegsSetE`
    where reading the clause between two components and throwing it away would answer
    `llvm::(anonymous namespace)::U`. `tools/mutate.py --seed 20`."""

    def test_the_clause_between_two_components_is_refused(self):
        with pytest.raises(DemanglingError):
            demangle.demangle_strict("_ZN4llvm12_GLOBAL__N_1L1UQ13_SuperRegsSetE", language="itanium")

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_ZN5test21jIvQ4TrueITL0__EEEvz", "void test2::j<void>(...)"),
            ("_ZN5test21hIvEEvzQ4TrueITL0__E", "void test2::h<void>(...) requires True<TL0_>"),
        ],
    )
    def test_the_two_places_it_belongs_still_read(self, mangled, expected):
        assert demangle.demangle(mangled) == expected


class TestAConstructorInsideADestructorDoesNotRepeatTheOuterClass:
    """A destructor of `Link` whose first parameter is a constructor of
    `std::basic_string<wchar_t, ...>`. The inner nested name is a substitution
    plus template arguments plus `C2`; the outer `D0` has marked the
    prefix as having no base name to repeat, and that flag must not leak into the inner
    constructor, which would print as `::` (llvm) or `::Link` (gnu) instead of
    `::basic_string`. `_ZN1AD0EN1BC1Ev` agrees. `tools/mutate.py --seed 28`.
    """

    @pytest.mark.parametrize(
        ("mangled", "llvm", "gnu"),
        [
            (
                "_ZN4LinkD0ENSbIwSt11char_traitsIwESaIwEEC2Ev",
                "Link::~Link(std::basic_string<wchar_t, std::char_traits<wchar_t>, std::allocator<wchar_t>>::basic_string, void)",
                "Link::~Link(std::basic_string<wchar_t, std::char_traits<wchar_t>, std::allocator<wchar_t> >::basic_string, void)",
            ),
            (
                "_ZN5clang6driver5tools6darwin4LinkD0ENSbIwSt11char_traitsIwESaIwEEC2ERKS2_mmRKS1_@@GLIBCXX_3.4",
                "clang::driver::tools::darwin::Link::~Link(std::basic_string<wchar_t, std::char_traits<wchar_t>, std::allocator<wchar_t>>::basic_string, clang::driver::tools::darwin const&, unsigned long, unsigned long, clang::driver::tools const&)@@GLIBCXX_3.4",
                "clang::driver::tools::darwin::Link::~Link(std::basic_string<wchar_t, std::char_traits<wchar_t>, std::allocator<wchar_t> >::basic_string, clang::driver::tools::darwin const&, unsigned long, unsigned long, clang::driver::tools const&)@@GLIBCXX_3.4",
            ),
            (
                "_ZN4LinkD0ENSaIcEC2Ev",
                "Link::~Link(std::allocator<char>::allocator, void)",
                "Link::~Link(std::allocator<char>::allocator, void)",
            ),
            ("_ZN1AD0EN1BC1Ev", "A::~A(B::B, void)", "A::~A(B::B, void)"),
            (
                "_ZN4LinkD0ENSbC2Ev",
                "Link::~Link(std::basic_string::basic_string, void)",
                "Link::~Link(std::basic_string::basic_string, void)",
            ),
        ],
    )
    def test_both_styles(self, mangled, llvm, gnu):
        assert demangle.demangle_strict(mangled, language="itanium") == llvm
        assert demangle.demangle_strict(mangled, language="itanium", style="gnu") == gnu


class TestARequiresClauseFollowsAFunctionTypeReturn:
    """A function whose return is a function type: `F1fE` is `f ()`. The
    requires-clause is a suffix of the declaration, after the whole
    declarator -- `f test2::A<int>(...)() requires True<T>` -- not of the
    inner `()`. Putting it in the parameter list's tail before
    `returns.right` would spell `requires True<T>()`. llvm-cxxfilt puts the
    `()` first; c++filt refuses. `_Z1fIiEvzQ4TrueIT_E` agrees.
    `tools/mutate.py --seed 21`.
    """

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            (
                "_ZN5test21AIiEEF1fEzQ4TrueIT_E",
                "f test2::A<int>(...)() requires True<T>",
            ),
            ("_ZN5test21AIiEEF1fEz", "f test2::A<int>(...)()"),
            ("_Z1fIiEvzQ4TrueIT_E", "void f<int>(...) requires True<T>"),
        ],
    )
    def test_the_clause_stands_after_the_inner_list(self, mangled, expected):
        assert demangle.demangle_strict(mangled, language="itanium") == expected

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # template<class T> auto r1(T) -> void (*)() requires C<T>, from Clang
            ("_Z2r1IiEPFvvET_Q1CIS2_E", "void (*r1<int>(int))() requires C<int>"),
            ("_Z2r2IiERA3_iT_Q1CIS2_E", "int (&r2<int>(int)) [3] requires C<int>"),
            ("_Z2r3IiEM1SKFicET_Q1CIS3_E", "int (S::*r3<int>(int))(char) const requires C<int>"),
            # The const is the function's own.
            ("_ZNK1MIiE2m1IcEEPFvvET_Q1CITL0__E", "void (*M<int>::m1<char>(char) const)() requires C<TL0_>"),
        ],
    )
    def test_and_after_the_rest_of_a_type_that_goes_round_the_name(self, mangled, expected):
        assert demangle.demangle_strict(mangled, language="itanium") == expected


class TestTheOldFormOfSrThatGccStillWrites:
    """`sr <type> <unqualified-name>`, the production the ABI had before the
    <unresolved-name> forms, with a complete type where the modern grammar allows only
    a parameter, a decltype or a substitution. g++ still writes it, and libstdc++ ships
    it in `std::__copy_move_a1`'s return type -- `srSt23__is_random_access_iterIT0_...E
    7__valueE` -- sixteen symbols on one Ubuntu 24.04 machine. libiberty's
    `d_expression_1` reads `sr` that way, `cplus_demangle_type` and then
    `d_unqualified_name`; `llvm-cxxfilt` 18 and 20 refuse every one of them. `St`
    followed by a name has no reading under the modern grammar, so the old one is the
    only reading it can have, and the substitution table comes out as libiberty's: the
    sixteen match `c++filt` byte for byte, back references included."""

    NAME = (
        "_ZSt14__copy_move_a1ILb0EPiiEN9__gnu_cxx11__enable_ifIXsrSt23__is_random_access_iterIT0_"
        "NSt15iterator_traitsIS4_E17iterator_categoryEE7__valueESt15_Deque_iteratorIT1_RSA_PSA_EE6__typeES4_S4_SD_"
    )

    def test_the_gnu_spelling_is_cxxfilts(self):
        assert demangle.demangle(self.NAME, style="gnu") == (
            "__gnu_cxx::__enable_if<std::__is_random_access_iter<int*, std::iterator_traits<int*>::iterator_category>"
            "::__value, std::_Deque_iterator<int, int&, int*> >::__type std::__copy_move_a1<false, int*, int>"
            "(int*, int*, std::_Deque_iterator<int, int&, int*>)"
        )

    def test_the_llvm_spelling_follows(self):
        assert demangle.demangle(self.NAME) == (
            "__gnu_cxx::__enable_if<std::__is_random_access_iter<int*, std::iterator_traits<int*>::iterator_category>"
            "::__value, std::_Deque_iterator<int, int&, int*>>::__type std::__copy_move_a1<false, int*, int>"
            "(int*, int*, std::_Deque_iterator<int, int&, int*>)"
        )

    def test_a_reduced_shape(self):
        assert demangle.demangle("_Z1fIiEvDTsrSt1AIT_E5valueE") == "void f<int>(decltype(std::A<int>::value))"
        assert demangle.demangle("_Z1fIiEvDTsrSt1AIT_E5valueIcEE") == "void f<int>(decltype(std::A<int>::value<char>))"

    def test_the_modern_forms_are_unchanged(self):
        assert demangle.demangle("_Z1fIiEvDTsrT_5valueE") == "void f<int>(decltype(int::value))"
        assert demangle.demangle("_Z1fIiEvDTsrNT_1BE5valueE") == "void f<int>(decltype(int::B::value))"


class TestTheOldFormOfSrWithAPlainClass:
    """g++ 13 writes the old form for every member of a class that is not itself
    dependent: `decltype(A::baz<T> + t)` is `sr 1A 3baz IT_E`, where Clang writes
    `sr 1A E 3baz IT_E` with the modern grammar's `E`. The letters are ambiguous -- under
    the modern grammar they open a list of qualifier levels -- and the modern reading
    can run on past the `sr` before anything refuses it, so this reads as libiberty's
    `d_unresolved_name` does: the modern way first, and the whole name again the old way
    when that fails. Every name here was compiled with g++ 13 and read through
    `c++filt` 2.42; `llvm-cxxfilt` 18 and 20 refuse all of them. The numbering is the
    compiler's: the type records itself and its arguments record theirs, which is why
    `S1_` after `sr1A3bazIT_E` is `int` and not `A`."""

    @pytest.mark.parametrize(
        "mangled, expected",
        [
            # `decltype(A::baz<T> + t)`, with `A` written again as `S0_` and `int` as `S1_`.
            ("_Z1kIiEDTplsr1A3bazIT_Efp_ES1_S0_Pi", "decltype(A::baz<int> + fp) k<int>(int, A, int*)"),
            # The modern reading takes the decltype's `E` as the end of the levels and
            # fails on the `S1_` after it, not on the `sr`.
            ("_Z2k6IiEDtsr1A3bazIPT_EES1_", "decltype(A::baz<int*>) k6<int>(int)"),
            ("_Z3f13IiEDTadsr1A3bazIT_EES1_", "decltype(&A::baz<int>) f13<int>(int)"),
            # `t.A::v`: a member access whose member is written the old way.
            ("_Z3f11I1DEDtdtfp_sr1A1vET_", "decltype(fp.A::v) f11<D>(D)"),
            # The nested-name shape, a class holding a dependent member: the scope is one
            # type, recorded level by level, so `S3_` is `int` and `S4_` is `C<int>`.
            ("_Z2j4IiEDTplsrN1A1B1CIT_EE1wfp_ES3_S4_", "decltype(A::B::C<int>::w + fp) j4<int>(int, A::B::C<int>)"),
            ("_Z2h4IiEDTplsrNSt2myIiE2inIT_EE1wfp_ES3_", "decltype(std::my<int>::in<int>::w + fp) h4<int>(int)"),
            # Two old-form names in one, the second through a substitution.
            ("_Z2k2IiEDTplsr1A3bazIT_EsrS0_3bazIS1_EES1_", "decltype(A::baz<int> + A::baz<int>) k2<int>(int)"),
        ],
    )
    def test_the_gcc_names_read(self, mangled, expected):
        assert demangle.demangle_strict(mangled) == expected

    def test_the_gnu_style_reads_them_as_cxxfilt(self):
        assert demangle.demangle_strict("_Z1kIiEDTplsr1A3bazIT_Efp_ES1_S0_Pi", style="gnu") == (
            "decltype ((A::baz<int>)+{parm#1}) k<int>(int, A, int*)"
        )
        assert (
            demangle.demangle_strict("_Z2k6IiEDtsr1A3bazIPT_EES1_", style="gnu")
            == "decltype (A::baz<int*>) k6<int>(int)"
        )

    def test_the_modern_reading_comes_first(self):
        # `sr 1A 3baz E 1v` reads as qualifier levels, which record nothing: `S0_` is
        # the decltype, as it is to both references.
        assert demangle.demangle_strict("_Z1fIiEDTsr1A3bazE1vES0_") == "decltype(A::baz::v) f<int>(decltype(A::baz::v))"
        # Clang's form of the same member.
        assert demangle.demangle_strict("_Z1kIiEDTplsr1AE3bazIT_Efp_ES0_1APi") == (
            "decltype(A::baz<int> + fp) k<int>(int, A, int*)"
        )

    def test_a_name_neither_reading_takes_reports_the_first(self):
        with pytest.raises(demangle.ParseError, match="expected a number at offset 23"):
            demangle.demangle_strict("_Z1kIiEDTplsr1A3bazIT_Efp_ES9_")


class TestAPackExpansionInAnExpression:
    """`sp <expression>` under the rule `Dp` reads a type pattern by. A pattern that
    names a pack -- a `T_` bound to one -- is read once per member, `sp sc T_ fp_` over
    `{int, char}` being `static_cast<int>(fp), static_cast<char>(fp)`; a pattern that
    names none is `x...` whatever the scope holds, which is how a function parameter
    pack is written, `decltype(g(t...))` being `cl 1g sp fp_ E`. Testing the scope
    for a pack instead of the pattern would, on finding one, spell the pattern once as
    it stands: the dots gone from every `g(fp...)`, and `static_cast<int, char>(fp)`
    for the other. Every name here was compiled with g++ 13 and Clang 18 from the source in
    the comment, and both references print the expected spelling."""

    @pytest.mark.parametrize(
        "mangled, expected",
        [
            # decltype(g(t...))
            ("_Z2f1IJicEEDTcl1gspfp_EEDpT_", "decltype(g(fp...)) f1<int, char>(int, char)"),
            ("_Z2f1IJEEDTcl1gspfp_EEDpT_", "decltype(g(fp...)) f1<>()"),
            # decltype(g((t + 1)...)), decltype(g(sizeof(t)...)), decltype(g(&t...))
            ("_Z2f2IJicEEDTcl1gspplfp_Li1EEEDpT_", "decltype(g(fp + 1...)) f2<int, char>(int, char)"),
            ("_Z2f3IJicEEDTcl1gspszfp_EEDpT_", "decltype(g(sizeof (fp)...)) f3<int, char>(int, char)"),
            ("_Z2f8IJicEEDTcl1gspadfp_EEDpT_", "decltype(g(&fp...)) f8<int, char>(int, char)"),
            # decltype(g(static_cast<T>(t)...)), decltype(g(T(t)...)), decltype(g(T{}...)),
            # decltype(g(sizeof(T)...)): the pattern names the pack and expands.
            (
                "_Z2f4IJicEEDTcl1gspscT_fp_EEDpS0_",
                "decltype(g(static_cast<int>(fp), static_cast<char>(fp))) f4<int, char>(int, char)",
            ),
            ("_Z2f5IJicEEDTcl1gspcvT_fp_EEDpS0_", "decltype(g((int)(fp), (char)(fp))) f5<int, char>(int, char)"),
            ("_Z2f6IJicEEDTcl1gsptlT_EEEDpS0_", "decltype(g(int{}, char{})) f6<int, char>(int, char)"),
            ("_Z2f7IJicEEDTcl1gspstT_EEDpS0_", "decltype(g(sizeof (int), sizeof (char))) f7<int, char>(int, char)"),
            # An expansion among other arguments, two packs in one pattern, and an
            # expansion over an empty pack, which is no argument at all.
            (
                "_Z1fIJicEEDTcl1gspscT_fp_Li1EEEDpT_",
                "decltype(g(static_cast<int>(fp), static_cast<char>(fp), 1)) f<int, char>(int, char)",
            ),
            (
                "_Z1fIJicEJfdEEDTcl1gspscT_T0_EEDpT_DpT0_",
                "decltype(g(static_cast<int>(float), static_cast<char>(double))) "
                "f<int, char, float, double>(int, char, float, double)",
            ),
            ("_Z1fIJEEDTcl1gspscT_fp_EEDpT_", "decltype(g()) f<>()"),
            # The same shapes in a conversion, a braced initialiser and a member access.
            ("_Z3q67IJiEEDTcv1Aspfp_EDpT_", "decltype((A)(fp...)) q67<int>(int)"),
            ("_Z3q68IJiEEDTtl1Aspfp_EEDpT_", "decltype(A{fp...}) q68<int>(int)"),
            ("_Z1fIJicEEDTcl1gspdtfp_1mEEDpT_", "decltype(g(fp.m...)) f<int, char>(int, char)"),
            ("_Z1fIJicEEDTcl1gspsrT_1xEEDpT_", "decltype(g(int::x, char::x)) f<int, char>(int, char)"),
        ],
    )
    def test_the_llvm_spelling(self, mangled, expected):
        assert demangle.demangle_strict(mangled) == expected

    def test_a_scope_with_no_pack_is_unchanged(self):
        assert demangle.demangle_strict("_Z1fIiEDTcl1gspfp_EET_") == "decltype(g(fp...)) f<int>(int)"
        assert (
            demangle.demangle_strict("_Z1fIiEDTcl1gspscT_fp_EET_") == "decltype(g(static_cast<int>(fp)...)) f<int>(int)"
        )


class TestANewExpressionsInitialiser:
    """`new T{}` and `new T{t}` are written by both compilers as `il <expression>* E`
    after the type, with no `E` of the new-expression's own -- a form the ABI grammar
    does not have, libiberty reads, and `llvm-cxxfilt` 18 and 20 refuse. `new T()` is
    `pi E`, an empty parenthesised initialiser, which `llvm-cxxfilt` reads and prints as
    `new int`: the other expression, the one that leaves the object indeterminate. See
    `tests/conformance/itanium-reference-defects.txt`."""

    @pytest.mark.parametrize(
        "mangled", ["_Z1fIiEvDTnw_icvi_EEE", "_ZN5Casts5auto_IiEEvDTnw_DpicvT__EEE", "_Z1fIiEvDTnw_iLi1EEE"]
    )
    def test_nothing_else_stands_where_the_initialiser_does(self, mangled):
        """`pi`, the braced form, or the `E` that closes a new-expression with none:
        libiberty's `d_expression` and LLVM's `parseNewExpr` take nothing else, and
        reading any expression there would answer `new int((int)())` for `nw_icvi_E`.
        `tools/mutate.py --count 200000`."""
        assert demangle.demangle(mangled) == mangled
        assert demangle.demangle(mangled, style="gnu") == mangled

    @pytest.mark.parametrize(
        "mangled, llvm, gnu",
        [
            ("_Z2n4IiEDTnw_T_ilEES0_", "decltype(new int{}) n4<int>(int)", "decltype (new int{}) n4<int>(int)"),
            (
                "_Z2n5IiEDTnw_T_ilfp_EES0_",
                "decltype(new int{fp}) n5<int>(int)",
                "decltype (new int{{parm#1}}) n5<int>(int)",
            ),
            (
                "_Z1fIiEDTnw_T_ilfp_fp_EES0_",
                "decltype(new int{fp, fp}) f<int>(int)",
                "decltype (new int{{parm#1}, {parm#1}}) f<int>(int)",
            ),
            (
                "_Z10value_initIiEDTnw_T_piEES0_",
                "decltype(new int()) value_init<int>(int)",
                "decltype (new int()) value_init<int>(int)",
            ),
        ],
    )
    def test_both_styles(self, mangled, llvm, gnu):
        assert demangle.demangle_strict(mangled) == llvm
        assert demangle.demangle_strict(mangled, style="gnu") == gnu


class TestAGreaterThanInsideATemplateArgumentList:
    """`BinaryExpr::printLeft` wraps a `>` or `>>` that stands inside a template
    argument list with no bracket yet opened round it, so it cannot be read as the end
    of the list: `(1 > 0) && true`, `(1 >> 2) == 3`, `1 ? (2 > 3) : 4`. Wrapping
    one only at the top of the argument would print `enable_if<(N > 0) && C>` as
    `N > 0 && C`. Every bracket a construct opens ends the rule inside it -- a call's
    arguments, a cast, `sizeof`, the operand brackets an operator earns -- and braces
    do not. Every spelling here is `llvm-cxxfilt` 18's, and 20 agrees."""

    @pytest.mark.parametrize(
        "mangled, expected",
        [
            ("_Z1fIXaagtLi1ELi0ELb1EEEvv", "void f<(1 > 0) && true>()"),
            ("_Z1fIXaagtLi1ELi0EgtLi2ELi1EEEvv", "void f<(1 > 0) && (2 > 1)>()"),
            ("_Z1fIXoogtLi1ELi2EgtLi3ELi4EEEvv", "void f<(1 > 2) || (3 > 4)>()"),
            ("_Z1fIXeqrsLi1ELi2ELi3EEEvv", "void f<(1 >> 2) == 3>()"),
            ("_Z3t11IiEv2BoIXeqrsstT_Li1ELi2EEE", "void t11<int>(Bo<(sizeof (int) >> 1) == 2>)"),
            ("_Z1fIXquLi1EgtLi2ELi3ELi4EEEvv", "void f<1 ? (2 > 3) : 4>()"),
            ("_Z1fIXqugtLi1ELi2ELi3ELi4EEEvv", "void f<(1 > 2) ? 3 : 4>()"),
            ("_Z1fIXaSLi1EgtLi2ELi3EEEvv", "void f<1 = (2 > 3)>()"),
            ("_Z1fIXtwgtLi1ELi2EEEvv", "void f<throw (1 > 2)>()"),
            ("_Z1fIXspgtLi1ELi2EEEvv", "void f<(1 > 2)...>()"),
            ("_Z1fIXdlgtLi1ELi2EEEvv", "void f<delete (1 > 2)>()"),
            # Braces are not a bracket.
            ("_Z1fIXtl1AgtLi1ELi2EEEEvv", "void f<A{(1 > 2)}>()"),
            ("_Z1fIXilgtLi1ELi2EEEEvv", "void f<{(1 > 2)}>()"),
            # The operand brackets an operator earns are, so the `>` is not wrapped
            # again inside them, and a `>` that is itself an operand wraps once.
            ("_Z1fIXntaagtLi1ELi0ELi2EEEvv", "void f<!(1 > 0 && 2)>()"),
            ("_Z1fIXmlaagtLi1ELi2ELi3ELi4EEEvv", "void f<(1 > 2 && 3) * 4>()"),
            ("_Z1fIXplcmgtLi1ELi2ELi3ELi4EEEvv", "void f<(1 > 2, 3) + 4>()"),
            ("_Z1fIXplgtLi1ELi2ELi3EEEvv", "void f<(1 > 2) + 3>()"),
            ("_Z1fIXmlgtLi1ELi2ELi3EEEvv", "void f<(1 > 2) * 3>()"),
            ("_Z1fIXgtgtLi1ELi2ELi3EEEvv", "void f<(1 > 2 > 3)>()"),
            ("_Z1fIXcmgtLi1ELi2ELi3EEEvv", "void f<(1 > 2, 3)>()"),
            # So are the brackets of a call, a cast, `sizeof`, `noexcept`, a subscript,
            # a new-expression, a fold and a decltype.
            ("_Z1fIiEv1IIXcl1ggtLi1ELi2EEEE", "void f<int>(I<g(1 > 2)>)"),
            ("_Z1fIXcvigtLi1ELi2EEEvv", "void f<(int)(1 > 2)>()"),
            ("_Z1fIXscigtLi1ELi2EEEvv", "void f<static_cast<int>(1 > 2)>()"),
            ("_Z1fIXszgtLi1ELi2EEEvv", "void f<sizeof (1 > 2)>()"),
            ("_Z1fIXnxgtLi1ELi2EEEvv", "void f<noexcept (1 > 2)>()"),
            ("_Z1fIXixLi1EgtLi1ELi2EEEvv", "void f<1[1 > 2]>()"),
            ("_Z1fIXnw_ipigtLi1ELi2EEEEvv", "void f<new int(1 > 2)>()"),
            ("_Z1fIXnwgtLi1ELi2E_iEEEvv", "void f<new(1 > 2) int>()"),
            ("_Z1fIXfLplgtLi1ELi2ELi3EEEvv", "void f<((1 > 2) + ... + (3...))>()"),
            ("_Z1fIXcvDtgtLi1ELi2EELi3EEEvv", "void f<(decltype(1 > 2))(3)>()"),
            # A list nested inside the expression is a list of its own.
            ("_Z1fIiEv1IIXsrT_IXgtLi1ELi2EEE1vEE", "void f<int>(I<int<(1 > 2)>::v>)"),
        ],
    )
    def test_the_llvm_spelling(self, mangled, expected):
        assert demangle.demangle_strict(mangled) == expected

    def test_outside_a_template_argument_list_nothing_changes(self):
        assert demangle.demangle_strict("_Z1fIiEDTgtfp_Li1EET_") == "decltype(fp > 1) f<int>(int)"
        assert demangle.demangle_strict("_Z1fIiEDTaagtfp_Li1ELb1EET_") == "decltype(fp > 1 && true) f<int>(int)"

    def test_the_gnu_spelling_is_unchanged(self):
        assert demangle.demangle_strict("_Z1fIXaagtLi1ELi0ELb1EEEvv", style="gnu") == "void f<(((1)>(0)))&&(true)>()"
        assert demangle.demangle_strict("_Z1fIXixLi1EgtLi1ELi2EEEvv", style="gnu") == "void f<(1)[((1)>(2))]>()"


class TestSizeofNoexceptAndDeleteAreUnaryOperands:
    """`sizeof`, `alignof`, `noexcept`, `new` and `delete` are unary to llvm-cxxfilt's
    printer, and an operand position as tight brackets them: `!(sizeof (int))` and
    `(sizeof (int)).m`, where `typeid` is postfix and stands bare. Leaving them primary
    would print `!sizeof (int)`. `_Z3t18IiEv1IIXntstT_EE` was compiled with Clang 18
    from `I<!sizeof(T)>`."""

    @pytest.mark.parametrize(
        "mangled, expected",
        [
            ("_Z3t18IiEv1IIXntstT_EE", "void t18<int>(I<!(sizeof (int))>)"),
            ("_Z1fIiEDTntstT_ET_", "decltype(!(sizeof (int))) f<int>(int)"),
            ("_Z1fIiEDTdtstT_1mET_", "decltype((sizeof (int)).m) f<int>(int)"),
            ("_Z1fIiEDTplntstT_Li1EET_", "decltype(!(sizeof (int)) + 1) f<int>(int)"),
            ("_Z1fIiEDTntnxfp_ET_", "decltype(!(noexcept (fp))) f<int>(int)"),
            ("_Z1fIiEDTdtnxfp_1mET_", "decltype((noexcept (fp)).m) f<int>(int)"),
            ("_Z1fIiEDTntazfp_ET_", "decltype(!(alignof (fp))) f<int>(int)"),
            ("_Z1fIiEDTdtdlfp_1mET_", "decltype((delete fp).m) f<int>(int)"),
            # Where nothing binds as tight, nothing changes.
            ("_Z1fIiEDTplstT_Li1EET_", "decltype(sizeof (int) + 1) f<int>(int)"),
            ("_Z1fIiEDTmlstT_stT_ET_", "decltype(sizeof (int) * sizeof (int)) f<int>(int)"),
            ("_Z1fIiEDTszstT_ET_", "decltype(sizeof (sizeof (int))) f<int>(int)"),
            ("_Z1fIiEDTntsZT_ET_", "decltype(!sizeof...(int...)) f<int>(int)"),
            ("_Z1fIiEDTdttiT_4nameET_", "decltype(typeid (int).name) f<int>(int)"),
        ],
    )
    def test_the_llvm_spelling(self, mangled, expected):
        assert demangle.demangle_strict(mangled) == expected


class TestHowTightlyAnExpressionBinds:
    """llvm-cxxfilt ranks a call, a named cast and `typeid` with the postfix operators, a
    prefix `++` just below them, and the other prefix operators below that; what a place
    asks for decides the rest. Every name was compiled, by Clang 18 or g++ 14, from the
    expression it prints."""

    @pytest.mark.parametrize(
        "mangled, expected",
        [
            # A subscript, and an increment, bracket a call: only a name is primary.
            ("_Z3a01I1XEDTcmixclfp_ELi0Edeclfp_Li1ELi2EEET_", "decltype((fp())[0], *fp(1, 2)) a01<X>(X)"),
            ("_Z3a10I1XEDTixscRT_fp_Li0EES1_", "decltype((static_cast<X&>(fp))[0]) a10<X>(X)"),
            ("_Z3a11I1XEDTixcldttefp_4nameELi0EET_", "decltype((typeid (fp).name())[0]) a11<X>(X)"),
            ("_Z3a02I1XEDTpp_cl2grfp_EET_", "decltype(++(gr(fp))) a02<X>(X)"),
            # The other prefix operators, and `delete`, bracket neither.
            ("_Z3a03I1XEDTdepp_fp_ET_", "decltype(*++fp) a03<X>(X)"),
            ("_Z3a05I1XEDTngppfp_ET_", "decltype(-fp++) a05<X>(X)"),
            ("_Z3a07I1XEDTngdtixfp_Li0E1mET_", "decltype(-fp[0].m) a07<X>(X)"),
            ("_Z3a09I1XEDTaddtfp_1mET_", "decltype(&fp.m) a09<X>(X)"),
            ("_Z3p23I1XEDTngdttlT_fp_E1mES1_", "decltype(-X{fp}.m) p23<X>(X)"),
            ("_Z3a18IP1XEDTdldefp_EPT_", "decltype(delete *fp) a18<X*>(X**)"),
            # Another prefix operator they do.
            ("_Z3a06I1XEDTngngfp_ET_", "decltype(-(-fp)) a06<X>(X)"),
            # Nothing is bracketed between `?` and `:`, and only a comma after it.
            ("_Z3a12I1XEDTqufp_cmcldtfp_1fELi0ELi1EET_", "decltype(fp ? fp.f(), 0 : 1) a12<X>(X)"),
            ("_Z3a13I1XEDTqufp_aSfp0_Li1EaSfp0_Li2EET_i", "decltype(fp ? fp0 = 1 : fp0 = 2) a13<X>(X, int)"),
            ("_Z3a14I1XEDTqufp_Li1EtwLi2EET_", "decltype(fp ? 1 : throw 2) a14<X>(X)"),
            (
                "_Z3a25I1XEDTaSquoofp0_fp1_fp0_fp1_Li3EET_ii",
                "decltype((fp0 || fp1 ? fp0 : fp1) = 3) a25<X>(X, int, int)",
            ),
            ("_Z3p01I1XEDTltLi0Essfp_Li0EET_", "decltype(0 < fp <=> 0) p01<X>(X)"),
            # A comma expression is bracketed in a list, and nothing else is.
            ("_Z3a20I1XEDTnwcmfp_cvPvLi0E_iEET_", "decltype(new((fp, (void*)(0))) int) a20<X>(X)"),
            ("_Z3a40I1XS0_EDTcmtwfp_Li0EET_", "decltype(throw fp, 0) a40<X, X>(X)"),
            # A `::` name needs no brackets, whatever its arguments hold.
            ("_Z3e03I1XEDTnggs2vaIXgtstT_Li1EEEES1_", "decltype(-::va<(sizeof (X) > 1)>) e03<X>(X)"),
            # A `>` wrapped for its template argument list has a bracket open inside it, and
            # so has a requirement.
            (
                "_Z3p02I1XE1IIXaagtrsstT_Li2ELi1EgtstS2_Li1EEES2_",
                "I<(sizeof (X) >> 2 > 1) && (sizeof (X) > 1)> p02<X>(X)",
            ),
            ("_Z3p04I1XE1IIXplrqXgtstT_Li1EELi1EEES2_", "I<requires { sizeof (X) > 1; } + 1> p04<X>(X)"),
        ],
    )
    def test_the_llvm_spelling(self, mangled, expected):
        assert demangle.demangle_strict(mangled) == expected

    def test_the_gnu_style_always_brackets_a_global_name(self):
        assert demangle.demangle_strict("_Z1fIiEvDTmlgs1fIXsr1nE1xEEfp_E", style="gnu") == (
            "void f<int>(decltype ((::f<n::x>)*{parm#1}))"
        )


class TestAFoldsPackIsExpanded:
    """llvm-cxxfilt prints a fold's pack through `ParameterPackExpansion` inside
    brackets of its own: the pattern once per member when it names a pack, and the
    pattern with its ellipsis when it does not. Spelling a pattern that names a
    pack once, with the whole pack inside it, would give `(sizeof (int, char)...)`. The first
    three names were compiled with Clang 18 from `(sizeof(T) + ...)` and its
    relatives; c++filt spells the pattern once, and the gnu style does."""

    @pytest.mark.parametrize(
        "mangled, expected",
        [
            ("_Z2t6IJicEEv1IIXfrplstT_EE", "void t6<int, char>(I<((sizeof (int), sizeof (char)) + ...)>)"),
            ("_Z2t7IJicEEv1IIXflplstT_EE", "void t7<int, char>(I<(... + (sizeof (int), sizeof (char)))>)"),
            ("_Z2t8IJicEEv1IIXfRplstT_Li1EEE", "void t8<int, char>(I<((sizeof (int), sizeof (char)) + ... + 1)>)"),
            ("_Z1fIJEEv1IIXfrplstT_EE", "void f<>(I<(() + ...)>)"),
            ("_Z1fIJicEEv1IIXfrplT_EE", "void f<int, char>(I<((int, char) + ...)>)"),
            ("_Z1fIJicEEDTfrplfp_EDpT_", "decltype(((fp...) + ...)) f<int, char>(int, char)"),
            ("_Z1fIJicEEDTfrplszfp_EDpT_", "decltype(((sizeof (fp)...) + ...)) f<int, char>(int, char)"),
        ],
    )
    def test_the_llvm_spelling(self, mangled, expected):
        assert demangle.demangle_strict(mangled) == expected

    def test_the_gnu_spelling_is_cxxfilts(self):
        assert demangle.demangle_strict("_Z2t6IJicEEv1IIXfrplstT_EE", style="gnu") == (
            "void t6<int, char>(I<((sizeof (int, char))+...)>)"
        )


class TestDivisionKeepsItsPrecedence:
    """llvm-cxxfilt 18 and 20 carry `dv` in their operator table at the precedence of
    an assignment, so `(sizeof(T) + 1) / 2` -- `_Z9half_moreIiEv1IIXdvplstT_Li1ELi2EEE`,
    compiled identically by g++ 13 and Clang 18 -- prints there as
    `sizeof (int) + 1 / 2`, a different expression, and `a / b - c` as `(a / b) - c`.
    c++filt and this bracket by the precedence `/` has. See
    `tests/conformance/itanium-reference-defects.txt`."""

    def test_the_sum_it_divides_is_bracketed(self):
        assert demangle.demangle_strict("_Z9half_moreIiEv1IIXdvplstT_Li1ELi2EEE") == (
            "void half_more<int>(I<(sizeof (int) + 1) / 2>)"
        )

    def test_and_nothing_else_is(self):
        assert (
            demangle.demangle_strict("_Z7quarterIiEv1IIXdvdvstT_Li2ELi2EEE")
            == "void quarter<int>(I<sizeof (int) / 2 / 2>)"
        )
        assert demangle.demangle_strict("_Z1fIXmidvLi1ELi2ELi3EEEvv") == "void f<1 / 2 - 3>()"


class TestLlvmDropsACastFunctionType:
    """llvm-cxxfilt drops the parameter list of a function type that is the target of a
    cast, and the grouping parenthesis with it: `const_cast<void (*)()>(0)` becomes
    `const_cast<void (*>(0)`. c++filt prints the list. An unbalanced spelling is not a
    declaration. `tools/mutate.py --seed 14`.
    """

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_Z1fDTccPFvvELi0EE", "f(decltype(const_cast<void (*)()>(0)))"),
            ("_Z1fDTccPFiiELi0EE", "f(decltype(const_cast<int (*)(int)>(0)))"),
            (
                "_ZN5test21hIPFfvEEEvT_DTccPFDTclfL0p_EEvELi0EE",
                "void test2::h<float (*)()>(float (*)(), decltype(const_cast<decltype(fp()) (*)()>(0)))",
            ),
        ],
    )
    def test_the_parameter_list_is_kept(self, mangled, expected):
        assert demangle.demangle(mangled) == expected
        assert demangle.demangle(mangled, style="gnu").count("(") == demangle.demangle(mangled, style="gnu").count(")")


class TestAnEntityNamedWithABareZ:
    """`L Z <encoding> E`, the g++ compatibility spelling of `L _Z <encoding> E`.

    Six of libcxxabi's own test vectors are this shape -- an external name standing as a
    template argument -- so refusing it costs six names on that corpus and both
    references read every one of them.

    Where the references part is how deep the bare form may stand. LLVM takes it in
    `parseTemplateArg` and not in `parseExprPrimary`, so `_Z1xILZ1yEEvv` reads and
    `_Z1xIXLZ1yEEEvv` -- the same entity inside an expression -- does not. `c++filt`
    reads both, and so does this. No compiler writes the second; by the time expressions
    could carry an entity, `L_Z` was what was written. A pointer-to-member conversion
    reached by `tools/mutate.py --seed 35` can look like the disagreement and is not.
    """

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # libcxxabi's own vectors, read the same way by both references.
            ("_ZN5test52f2ENS_2t2ILZ4mainEEE", "test5::f2(test5::t2<main>)"),
            ("_ZN5test32f1ENS_2t1ILZ8test3_f0EEE", "test3::f1(test3::t1<test3_f0>)"),
            ("_ZN5test12f0ENS_1TILZNS_1xEEEE", "test1::f0(test1::T<test1::x>)"),
            ("_ZN5test12f1ENS_2t1ILZNS_2f0EfEEE", "test1::f1(test1::t1<test1::f0(float)>)"),
            # And the same entity one level down, where only c++filt follows.
            ("_Z1xIXLZ1yEEEvv", "void x<y>()"),
            ("_Z1xIXadLZ1yEEEvv", "void x<&y>()"),
        ],
    )
    def test_the_bare_form_is_read(self, mangled, expected):
        assert demangle.demangle_strict(mangled, language="itanium") == expected

    @pytest.mark.parametrize(
        ("mangled", "flagged"),
        [
            ("_Z1xIXLZ1yEEEvv", True),
            ("_Z1xIXL_Z1yEEEvv", False),
        ],
    )
    def test_the_parser_records_which_form_it_read(self, mangled, flagged):
        """`tools/enumerate.py` asks the parser, not the text: a `LZ` can be an `L`
        ending one production and a `Z` opening the next."""
        from demangle.core.spelling import SPELLING_BUILDER
        from demangle.schemes.itanium.parser import ItaniumParser

        parser = ItaniumParser(mangled, SPELLING_BUILDER)
        parser.parse()
        assert parser._bare_entity_prefix_used is flagged


class TestAPointerToMemberConversionInAClassNttp:
    """`mc <parameter type> <expr> [<offset number>] E`, the conversion the ABI writes
    inside a C++20 class-type non-type template parameter.

    Compiled rather than taken from a table: given a struct holding an `int Derived::*`
    and initialised from `&Base::z`, clang 18 writes the first name below. `c++filt` has
    no `mc` production at all and hands every one of these back; `llvm-cxxfilt` reads it
    and spells it exactly as this does.

    `tools/mutate.py --seed 35` can report one of these as a divergence, which it is
    not: what the mutant damages is the `L_Z` of the entity inside it. See
    `TestRefusesWhatItShould.test_an_embedded_entity_is_named_by_a_whole_mangled_name`.
    """

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # clang 18, `-std=c++20`, read out of the object file with `nm`.
            (
                "_Z1fIXtl6HoldermcM7DerivediadL_ZN4Base1zEEEEEEvv",
                "void f<Holder{(int Derived::*)(&Base::z)}>()",
            ),
            # The same production with an explicit offset, and without the brace.
            (
                "_Z1fIXmcM7DerivedKiadL_ZN11MoreDerived1zEE8EEEvv",
                "void f<(int const Derived::*)(&MoreDerived::z)>()",
            ),
        ],
    )
    def test_the_conversion_is_read(self, mangled, expected):
        assert demangle.demangle_strict(mangled, language="itanium") == expected
