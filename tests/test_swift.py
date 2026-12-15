"""Swift mangled names.

Scored against `swift-demangle` built from swiftlang/swift `main`
(`tools/swift-demangle-reference/`), over the `$s` symbols in the 5.10.1 runtime and
Foundation and the cases in the compiler's own `test/Demangle/Inputs/manglings.txt` --
both the current mangling and Swift 3's. Nothing refused, nothing mis-spelled.

The corpus below is a stratified sample of the runtime's symbols -- up to four per
distinct set of demangling-tree node kinds, so each construct that occurs is
represented -- with the compiler's own cases added whole, since those are what exercise
the parts a shipped binary does not: SIL function types, function-signature
specialisations, key-path thunks, autodiff, macro expansions.

What each test below pins is a rule that has to be *measured*: the reference is 8,000
lines of C++ whose behaviour is not all obvious from reading it.
"""

import contextlib
import pathlib

import pytest

import demangle
from demangle.core.errors import DemanglingError
from demangle.schemes.swift import SwiftOptions, detect
from demangle.schemes.swift._demangler import Demangler, demangle_symbol
from demangle.schemes.swift._printer import print_root

from . import test_conformance as pins
from .conftest import load_corpus

ROWS = load_corpus("swift-real-world.txt")

#: Swift's own vectors.
UPSTREAM = load_corpus("swift-upstream.txt")


def spell(mangled):
    return print_root(demangle_symbol(mangled))


class TestConformance:
    def test_the_corpus_covers_the_constructs(self):
        assert len(ROWS) > 8000

    def test_every_recorded_name_still_spells_the_same(self, subtests):
        for mangled, expected in ROWS:
            with subtests.test(name=mangled):
                assert spell(mangled) == expected


class TestVectorsTranscribedFromTheReference:
    """Eight vectors, each transcribed from the reference rather than guessed.

    A grammar fitted to a few examples starts having wrong spellings, so every rule
    here comes from swiftlang/swift's own `Demangler.cpp` and `NodePrinter.cpp`: what
    the mangling means, and what the reference prints for it.
    """

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            # `E` is `c` for a closure that escapes, and `C<n>` says the closure is the
            # same one an earlier argument carried.
            (
                "$s3foo7closureSSTf1cC0_n",
                "function signature specialization <Arg[0] = [Closure Propagated : closure, "
                "Argument Types : [Swift.String], Arg[1] = [Same As Argument 0]> of foo",
            ),
            (
                "$s3foo7closureSSTf1EC0_n",
                "function signature specialization <Arg[0] = [Escaping Closure Propagated : closure, "
                "Argument Types : [Swift.String], Arg[1] = [Same As Argument 0]> of foo",
            ),
            # `a` is a `@differentiable` function value: the original, its JVP and its
            # VJP, each a name and a type.
            (
                "$s3src13test3EvaluateyS2d_S2dYjrXEtF18$s3src6squareyS2dFS2dIgyd_0dE8FTJfSpSr"
                "S4dIegyd_Igydo_0de4FTJrgH0S4dIegyd_Igydo_Tf1na_n",
                "function signature specialization <Arg[1] = [Differentiable Function Propagated, "
                "Components : [$s3src6squareyS2dF : @callee_guaranteed (@unowned Swift.Double) -> "
                "(@unowned Swift.Double), $s3src6squareyS2dFTJfSpSr : @callee_guaranteed (@unowned "
                "Swift.Double) -> (@unowned Swift.Double, @owned @escaping @callee_guaranteed "
                "(@unowned Swift.Double) -> (@unowned Swift.Double)), $s3src6squareyS2dFTJrSpSr : "
                "@callee_guaranteed (@unowned Swift.Double) -> (@unowned Swift.Double, @owned "
                "@escaping @callee_guaranteed (@unowned Swift.Double) -> (@unowned Swift.Double))]]> "
                "of src.test3Evaluate(Swift.Double, @differentiable(reverse) (Swift.Double) -> "
                "Swift.Double) -> Swift.Double",
            ),
            # `p` is a *run*: one argument, five propagated constants.
            (
                "$s3foo4main1SVs5Int32VSbTf3npSSi3Si0_n",
                "function signature specialization <Arg[1] = [Constant Propagated Struct : main.S]"
                "[Constant Propagated Struct : Swift.Int32][Constant Propagated Integer : 3]"
                "[Constant Propagated Struct : Swift.Bool][Constant Propagated Integer : 0]> of foo",
            ),
        ],
    )
    def test_function_signature_specialization_kinds(self, mangled, expected):
        assert demangle.demangle(mangled, language="swift") == expected

    def test_a_differentiable_function_needs_all_three_components(self):
        """`a` pops exactly three (name, type) pairs; with only two on the stack the
        reference refuses the name, and so does this library."""
        name = "$s3src13test3EvaluateyS2d_S2dYjrXEtF18$s3src6squareyS2dFS2dIgyd_0dE8FTJfSpSrS4dIegyd_Igydo_Tf1na_n"
        assert demangle.demangle(name, language="swift") == name

    def test_arguments_the_optimiser_dropped(self):
        """`Ttt1g5`: a `t` per dropped argument, then the specialisation's own letter.

        The reference does not print them -- it says they carry nothing a reader wants --
        so what this has to get right is consuming them.
        """
        name = "$s4test7genFuncyyx_q_tr0_lFSi_SbTtt1g5"
        expected = "generic specialization <Swift.Int, Swift.Bool> of test.genFunc<A, B>(A, B) -> ()"
        assert demangle.demangle(name, language="swift") == expected

    def test_representation_changed_has_no_argument_list(self):
        """`Tfr` says only how the function is represented, so there are no parameters."""
        name = "$s4test4BaseCyxGAA1PA2aEP3fooyyFTWTfr9"
        expected = (
            "representation changed of protocol witness for test.P.foo() -> () "
            "in conformance test.Base<A> : test.P in test"
        )
        assert demangle.demangle(name, language="swift") == expected

    def test_the_embedded_swift_prefix(self):
        """`$e` names an Embedded Swift symbol and is read exactly as `$s` is."""
        embedded = "$e4test4BaseCyxGAA1PA2aEP3fooyyFTW"
        current = "$s4test4BaseCyxGAA1PA2aEP3fooyyFTW"
        assert demangle.demangle(embedded, language="swift") == demangle.demangle(current, language="swift")
        assert demangle.demangle(embedded, language="swift").startswith("protocol witness for")

    def test_a_macro_expansions_source_location(self):
        """`MX436_4_` is line 437 column 5: both are indices, so both read one less."""
        name = "$s9MacroUser0023macro_expandswift_elFCffMX436_4_23bitwidthNumberedStructsfMf_"
        expected = (
            "freestanding macro expansion #1 of bitwidthNumberedStructs "
            "in module MacroUser file macro_expand.swift line 437 column 5"
        )
        assert demangle.demangle(name, language="swift") == expected

    def test_a_pack_protocol_conformance(self):
        """`HX` is one conformance per pack element, and `HC` writes the conditional
        requirements the reference prints after `with conditional requirements:`."""
        name = "$s23variadic_generic_opaque2G2VyAA2S1V_AA2S2VQPGAA1PHPAeA1QHPyHC_AgaJHPyHCHX_HC"
        spelled = demangle.demangle(name, language="swift")
        assert spelled.startswith("concrete protocol conformance variadic_generic_opaque.G2<Pack{")
        assert " to protocol conformance ref (type's module) variadic_generic_opaque.P" in spelled
        assert " with conditional requirements: (pack protocol conformance (" in spelled

    def test_an_opaque_result_types_conformance(self):
        name = "$s3use1xAA3OfPVy3lib1GVyAA1fQryFQOyQo_GAjE1PAAxAeKHD1_AIHO_HCg_Gvp"
        expected = "use.x : use.OfP<lib.G<<<opaque return type of use.f() -> some>>.0>>"
        assert demangle.demangle(name, language="swift") == expected

    def test_the_retired_m_attribute_is_read(self):
        """`m` is not in the current grammar, and the shipped runtime still holds symbols
        with it."""
        name = "$sSUss17FixedWidthIntegerRzrlEyxqd__cSzRd__lufCSu_SiTgm5"
        assert demangle.demangle(name, language="swift").startswith("generic specialization <Swift.UInt, Swift.Int>")

    def test_a_subset_parameters_thunk_with_nothing_to_thunk_is_refused(self):
        """The trailing children are the kind and three or four index subsets; at least
        one ahead of them names the thing being thunked. Without it the walk back through the
        children would run off the front and leave the "from" clause empty -- a thunk for
        nothing, which is a reading no name has. The reference guards the same count, and
        5.10.1, which did not, takes its printer down with `std::bad_alloc` on this."""
        assert demangle.demangle("$sTJSdSSSpSrSUSP", language="swift") == "$sTJSdSSSpSrSUSP"
        assert demangle.demangle("$sTJSdSSSpSrSUSPSR", language="swift") == "$sTJSdSSSpSrSUSPSR"

    def test_a_subset_parameters_thunk_may_leave_out_the_results_it_thunks_to(self):
        """Upstream added the fourth index subset, `SR`, and refuses a thunk without it;
        every released compiler writes the thunk that way."""
        name = "$s13TangentVector16_Differentiation14DifferentiablePQzAaDQy_SdAFIegnnnr_TJSdSSSpSrSUSP"
        assert demangle.demangle(name, language="swift").endswith(
            " with respect to parameters {0, 1, 2} and results {0} to parameters {0, 2}"
        )

    def test_a_dependent_root_conformance_says_what_conforms_to_what(self):
        """The two children are the conforming type and the protocol, with " to " between
        them. Without it `#0 A to lib.P` runs together as `#0 Alib.P`, which reads as one
        name."""
        name = "$s3use1xAA3OfPVy3lib1GVyAA1fQryFQOyQo_GAjE1PAAxAeKHD1_AIHO_HC"
        assert " dependent root protocol conformance #0 A to lib.P of " in demangle.demangle(name, language="swift")

    def test_a_lowered_parameters_markers_follow_the_references_child_count(self):
        """`isolated` and `sil_implicit_leading_param` are spelled at three children and
        at four, and at five or more the reference spells none of them. Following the
        count rather than deciding per marker is what makes all three of these agree."""
        # Four children: differentiability, `isolated`, and the type. Spelled.
        assert "(@guaranteed isolated Builtin.ImplicitActor) -> () to " in spell("$sBAIeNghHgI_BAytIeNghHgILr_TR")
        # Four children with the implicit leading parameter instead. Also spelled.
        assert "(@guaranteed sil_implicit_leading_param Builtin.ImplicitActor)" in spell("$sIeg_BAIegHgL_TR")
        # Five: both markers, and neither is spelled.
        assert spell("$sBAIgHgIL_BAIegHgIL_TR") == (
            "reabstraction thunk helper from "
            "@callee_guaranteed @async (@guaranteed Builtin.ImplicitActor) -> () to "
            "@escaping @callee_guaranteed @async (@guaranteed Builtin.ImplicitActor) -> ()"
        )

    def test_an_extended_existential_shape_spells_its_type(self):
        """Where the reference spells `<null node pointer>`: it reads the node one child
        too high. See tests/conformance/swift-reference-defects.txt."""
        assert demangle.demangle("$sSiXg", language="swift") == "existential shape for any Swift.Int"

    def test_the_identity_thunk(self):
        """`TT` is the namespace for thunks that come from a thunk instruction: `TTI` and
        the value conversion thunk `TTv`. `T` is in none of the other tables, so it needs
        a table of its own."""
        assert spell("$s4main1fyyFTTI") == "identity thunk of main.f() -> ()"
        assert demangle.demangle("$s4main1fyyFTTX", language="swift") == "$s4main1fyyFTTX"

    def test_a_value_conversion_thunk_needs_both_types(self):
        """The reference prints `<null node pointer>` for a missing one."""
        assert spell("$sSiSSTTv") == "value conversion thunk from Swift.Int to Swift.String"
        assert demangle.demangle("$sSiTTv", language="swift") == "$sSiTTv"
        assert demangle.demangle("$s4main1fyyFTTv", language="swift") == "$s4main1fyyFTTv"

    @pytest.mark.parametrize(
        "mangled,expected",
        [
            ("$sSiWOg", "outlined enum get tag of Swift.Int"),
            ("$sSiWOi0_", "outlined enum tag store of Swift.Int"),
            ("$sSiWOj0_", "outlined enum project data for load of Swift.Int"),
        ],
    )
    def test_the_outlined_enum_payload_operations(self, mangled, expected):
        """`WOi` and `WOj` carry the enum case index after the marker, and all three may
        carry a generic signature. The reference reads both and spells neither, so the
        operand is the whole of the spelling -- but reading them is what makes the cursor
        end where it should."""
        assert spell(mangled) == expected

    def test_an_outlined_enum_operation_without_its_case_index_is_refused(self):
        assert demangle.demangle("$sSiWOi", language="swift") == "$sSiWOi"

    def test_the_inline_array_sugar_puts_the_count_first(self):
        """`XSA` -- what the debugger shows for `[3 of Int]`."""
        assert spell("$s$3_SiXSAD") == "[4 of Swift.Int]"

    def test_the_key_path_method_thunk_helpers(self):
        """`mu` and `MA` after the `K`/`k` name a method thunk rather than an accessor
        one, and which of the two letters was written stops mattering once they do."""
        assert spell("$s4main1fyySiFSiTkmuSi_").startswith("key path unapplied method main.f(Swift.Int) -> ()")
        assert spell("$s4main1fyyFSiTKMASi_").startswith("key path applied method main.f() -> ()")
        assert spell("$s4main1fyySiFSiTKmuSi_").startswith("key path unapplied method ")

    def test_the_checked_objc_completion_handler(self):
        """`TZ`. The reference calls this one *checked*."""
        assert spell("$sSiSSTZ0_").startswith("checked @objc completion handler block implementation")
        assert spell("$sSiSSTz0_").startswith("@objc completion handler block implementation")

    def test_the_two_macro_roles_added_after_this_scheme_was_written(self):
        assert spell("$s4main1a1bfMb_") == "body macro @b expansion #1 of a in main"
        assert spell("$s4main1a1bfMq_") == "preamble macro @b expansion #1 of a in main"

    def test_a_macro_role_is_spelled_as_the_compiler_names_it(self):
        """`memberAttribute`, not `member attribute`: the words in these spellings are the
        role names from `swift/Basic/MacroRoles.def` verbatim."""
        assert spell("$s4main1a1bfMr_") == "memberAttribute macro @b expansion #1 of a in main"

    def test_a_value_generic_parameter(self):
        """`RV` -- `let N: Int`, the parameter a fixed-size array is generic over.

        The reference reads the parameter *and* its type out of the marker's first child,
        which is the `Type` wrapping the parameter alone, so the type is a child that is
        not there and it prints `let A` with nothing after it. Reading past the end is
        null there and an IndexError here, so the walk answers null as well rather than
        refusing the whole name."""
        assert spell("$s4main1fyyxRVzlF") == "main.f<let A>() -> ()"
        assert spell("$s4main1fyySixRVzlF") == "main.f<let A>(Swift.Int) -> ()"
        # The pack marker beside it, which shares the walk.
        assert spell("$s4main1fyyxRvzlF") == "main.f<each A>(A) -> ()"

    def test_a_type_that_needs_no_brackets_under_a_suffix(self):
        """`isSimpleType`. An integer, a `Builtin.FixedArray` and a `Builtin.Borrow` each
        spell themselves with nothing a `?` could bind to, so `$_Sg` is `0?`, not `(0)?`;
        every one is bracketed under sugar otherwise."""
        assert spell("$sSi$3_SgD").endswith("4?")
        assert spell("$s$n3_SSBVSgD") == "Builtin.FixedArray<-4, Swift.String>?"
        assert spell("$sSiBWSgD") == "Builtin.Borrow<Swift.Int>?"

    def test_the_task_executor_protocol(self):
        """`Sch`, added to `StandardTypesMangling.def` with Swift 6.0's task executors.
        Nothing the 5.10 runtime shipped carries it; the 6.1.2 runtime's
        `globalConcurrentExecutor` does, so the table needs the letter."""
        assert spell("$sSchD") == "Swift.TaskExecutor"
        assert (
            demangle.demangle("$ss24globalConcurrentExecutorSch_pvg", language="swift")
            == "Swift.globalConcurrentExecutor.getter : Swift.TaskExecutor"
        )

    def test_a_bare_underscore_names_the_twenty_seventh_substitution(self):
        """`A_` is `demangleMultiSubstitutions` with its repeat count still `-1`: index
        `-1 + 27`, the first past the single letters, written with no digits at all. The
        digits are therefore optional: requiring them would refuse every name with
        twenty-seven substitutions in play, which a closure three deep in a function
        with eight labelled parameters reaches. Twenty-seven struct parameters get there
        too; the expected column is the reference's."""
        prefix = "$s4main1fyyAA1AV_" + "".join(f"AA1{letter}V" for letter in "BCDEFGHIJKLMNOPQRSTUVWXYZa")
        listed = ", ".join(f"main.{letter}" for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        assert demangle.demangle(prefix + "A_tF", language="swift") == f"main.f({listed}, M: main.a) -> ()"
        assert (
            demangle.demangle(prefix + "AA1bVA0_tF", language="swift")
            == f"main.f({listed}, main.a, main.b, main.M) -> ()"
        )

    def test_a_propagated_functions_types_are_not_sugared(self):
        """`printNextParamChildNode` demangles a propagated function's name again through
        `demangleSymbolAsString(text)` -- the struct's own defaults, where
        `SynthesizeSugarOnTypes` is off -- so its `Optional` is spelled in full inside a
        name whose own types are sugared. Eighty-six names in the 6.1.2 runtime carry
        one."""
        name = "$sSPys4Int8VGSpyABGSgs5Error_pIgydzo_AcEsAF_pIegyrzo_TR017$sSo6strdupySpys4A13VGSgSPyACGFTOTf3nnpf_n"
        assert demangle.demangle(name, language="swift") == (
            "function signature specialization <Arg[2] = [Constant Propagated Function : @nonobjc "
            "__C.strdup(Swift.UnsafePointer<Swift.Int8>) -> Swift.Optional<Swift.UnsafeMutablePointer<Swift.Int8>>]>"
            " of reabstraction thunk helper from @callee_guaranteed (@unowned Swift.UnsafePointer<Swift.Int8>)"
            " -> (@unowned Swift.UnsafeMutablePointer<Swift.Int8>?, @error @owned Swift.Error) to @escaping"
            " @callee_guaranteed (@unowned Swift.UnsafePointer<Swift.Int8>)"
            " -> (@out Swift.UnsafeMutablePointer<Swift.Int8>?, @error @owned Swift.Error)"
        )


class TestAgainstSwiftsOwnCorpus:
    """`test/Demangle/Inputs/manglings.txt` from the swiftlang/swift repository.

    The vectors the reference demangler is developed against, rather than symbols
    scraped from a shipped toolchain: they cover constructs no released runtime emits
    yet, which is exactly what a record of the gaps is for.

    Pinned in both directions. The score can only go up, and it cannot quietly stop
    being accurate -- a name that starts failing is caught by the lower bound, and a
    batch of names that starts passing is caught by the upper one, which is what forces
    this number to be re-read rather than left to rot.
    """

    #: Shared with tests/test_conformance.py, where tests/test_readme.py reads it.
    EXPECTED_EXACT = pins.SWIFT_UPSTREAM_EXACT

    def _score(self):
        return sum(1 for mangled, expected in UPSTREAM if demangle.demangle(mangled) == expected)

    def test_the_corpus_is_the_whole_upstream_file(self):
        assert len(UPSTREAM) == pins.SWIFT_UPSTREAM_TOTAL

    def test_and_the_pinned_number_is_still_accurate(self):
        assert self._score() == self.EXPECTED_EXACT

    def test_nothing_is_answered_with_a_different_spelling(self):
        """A refusal is a gap; a wrong answer is a defect. There are none of the latter."""
        wrong = [
            (mangled, expected, demangle.demangle(mangled))
            for mangled, expected in UPSTREAM
            if demangle.demangle(mangled) not in (expected, mangled)
        ]
        assert wrong == []


class TestTheSwiftThreeMangling:
    """`_T` followed by anything but `0`. A different grammar with its own demangler in
    the compiler, and still what the ObjC runtime holds for a Swift class."""

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("_TtC3foo3bar", "foo.bar"),
            ("_TtGSaSi_", "[Swift.Int]"),
            ("_TF3foog3barSi", "foo.bar.getter : Swift.Int"),
            ("_TFC3foo3bar3basfT3zimCS_3zim_T_", "foo.bar.bas(zim: foo.zim) -> ()"),
            ("_TFC3foo3barCfT_S0_", "foo.bar.__allocating_init() -> foo.bar"),
            ("_TFC3foo3barD", "foo.bar.__deallocating_deinit"),
            ("_TMPC3foo3bar", "generic type metadata pattern for foo.bar"),
            ("_Tv3foo3barSi", "foo.bar : Swift.Int"),
            ("_TF3foooi1pFTCS_3barVS_3bas_OS_3zim", "foo.+ infix(foo.bar, foo.bas) -> foo.zim"),
        ],
    )
    def test_reading(self, mangled, expected):
        assert spell(mangled) == expected

    def test_a_specialisation_payload_is_a_swift_3_name_too(self):
        """The payload of a function-signature specialisation is itself a mangled name.
        It is read with the current demangler; left as raw text, it is the one thing that
        would keep this corpus from matching exactly."""
        assert spell("_TTSf1cl35_TFF7specgen6callerFSiT_U_FTSiSi_T_Si___TF7specgen12take_closureFFTSiSi_T_T_") == (
            "function signature specialization <Arg[0] = [Closure Propagated : closure #1 "
            "(Swift.Int, Swift.Int) -> () in specgen.caller(Swift.Int) -> (), Argument Types : "
            "[Swift.Int]> of specgen.take_closure((Swift.Int, Swift.Int) -> ()) -> ()"
        )

    def test_an_accessor_wraps_its_variable_the_other_way_round(self):
        """Swift 3 mangled the accessor outside and the variable inside; the current one
        is the reverse, and the printer expects the current shape."""
        assert spell("_TF3foos3barSi") == "foo.bar.setter : Swift.Int"

    def test_nesting_past_the_stack_is_unreadable(self):
        """Each level of the Swift 3 reader takes several frames, so its depth bound,
        the reference's 1024, is never reached before the interpreter's."""
        from demangle.schemes.swift import demangle_old_symbol

        mangled = "_Tt" + "MP" * 600 + "Si"
        assert demangle_symbol(mangled) is None
        assert demangle_old_symbol(mangled) is None
        # PyPy's stack gives out somewhere else, so only the kind of error is common.
        with pytest.raises(demangle.DemanglingError):
            demangle.demangle_strict(mangled)


class TestGrammarFacts:
    """Rules the reference states only by doing."""

    def test_the_swift_4_2_prefixes_are_not_old_function_type_mangling(self):
        """`isOldFunctionTypeMangling` is `_T`, not "any prefix that looks old".

        `$S` and `_$S` are Swift 4.2. Treating them as Swift 3 makes
        `pop_function_param_labels` look for labels inside the argument tuple, and the
        labels then come out attached to the wrong things: `foo.barbas.zim(foo.zim)`
        instead of `foo.bar.bas(zim: foo.zim)`.
        """
        assert spell("_$S3foo3barC3bas3zimyAaEC_tFTo") == "@objc foo.bar.bas(zim: foo.zim) -> ()"
        assert spell("$s3foo3barC3bas3zimyAaEC_tFTo") == "@objc foo.bar.bas(zim: foo.zim) -> ()"

    def test_a_node_that_writes_nothing_is_not_output(self):
        """`printEntity` decides whether to write a `.` by whether the context produced
        text -- measured in *characters*. A `LabelList` prints nothing at all, and
        counting calls rather than characters puts a second dot in every initialiser:
        `Foundation.FileHandle..init(...)`.
        """
        assert spell("$s10Foundation10NSIndexSetC5coderACSgAA7NSCoderC_tcfc") == (
            "Foundation.NSIndexSet.init(coder: Foundation.NSCoder) -> Foundation.NSIndexSet?"
        )

    def test_a_module_is_a_substitution_candidate(self):
        """Not only nominal types. Both `AA` references here are the `Foundation` module,
        once to qualify `DataProtocol` and once for the trailing `in Foundation`."""
        assert spell("$s10Foundation4DataVAA0B8ProtocolAAWP") == (
            "protocol witness table for Foundation.Data : Foundation.DataProtocol in Foundation"
        )

    def test_an_identifier_may_be_built_from_words_of_earlier_ones(self):
        """Swift's word substitutions, which no other mangling here has: a digit run
        inside a length prefix names a *word* of an identifier already seen.

        `0c6ToHostD0` is `PluginToHostMessage` assembled out of words of the module name
        in front of it, and none of those words appears in the symbol at that point.
        """
        assert spell("$s013CompilerSwiftA21PluginMessageHandling0c6ToHostD0OMn") == (
            "nominal type descriptor for CompilerSwiftCompilerPluginMessageHandling.PluginToHostMessage"
        )

    def test_the_standard_type_table_is_the_compilers(self):
        """`SB` is `BinaryFloatingPoint`, not `UnsafeRawBufferPointer`, and `SJ` is
        `Character`, not `AnyKeyPath`; a table written from memory gives plausible, wrong
        output for both."""
        assert spell("$sSBD") == "Swift.BinaryFloatingPoint"
        assert spell("$sSJD") == "Swift.Character"
        assert spell("$sSWD") == "Swift.UnsafeRawBufferPointer"

    def test_sugar_is_on_by_default(self):
        """`swift-demangle` sets `SynthesizeSugarOnTypes` unless `--disable-sugar` is
        given, which the struct's own default does not -- so reading the default off
        `DemangleOptions` gives `Swift.Array<Swift.Int>` where the tool gives
        `[Swift.Int]`."""
        assert spell("$sSaySiGD") == "[Swift.Int]"
        assert spell("$sSDySSSiGD") == "[Swift.String : Swift.Int]"
        assert spell("$sSiSgD") == "Swift.Int?"

    def test_and_the_structs_default_is_still_reachable(self):
        """What the reference's library entry point prints, for a caller who wants it,
        and what the printer itself uses for a specialisation's propagated function."""
        plain = SwiftOptions(synthesize_sugar_on_types=False)
        assert print_root(demangle_symbol("$sSaySiGD"), plain) == "Swift.Array<Swift.Int>"
        assert print_root(demangle_symbol("$sSDySSSiGD"), plain) == "Swift.Dictionary<Swift.String, Swift.Int>"
        assert print_root(demangle_symbol("$sSiSgD"), plain) == "Swift.Optional<Swift.Int>"
        # A class is never sugared, and the explicit sugar nodes -- `XSq` -- always are.
        assert print_root(demangle_symbol("$sSiXSqD"), plain) == "Swift.Int?"

    def test_a_symbol_may_name_several_things(self):
        text = spell("$s10Foundation10CocoaErrorV4CodeVSQAAMc")
        assert text == (
            "protocol conformance descriptor for Foundation.CocoaError.Code : Swift.Equatable in Foundation"
        )

    def test_outlined_copy_may_carry_a_generic_signature(self):
        """Alone among the outlined value operations, `WOy` and `WOe` take an optional
        second child. Printing only the first drops it silently."""
        assert spell("_T0SqWOy.17") == 'outlined copy of Swift.Optional with unmangled suffix ".17"'

    def test_a_generic_signature_names_its_parameters_by_position(self):
        assert spell("$s4main1fyyxlF") == "main.f<A>(A) -> ()"

    def test_a_back_deployed_copy_of_a_type_metadata_accessor(self):
        """`Twa` after a metadata accessor (`Ma`) marks the copy a back-deployed module
        carries of it; upstream added the three vectors below to `manglings.txt` after the
        pinned reference commit."""
        assert spell("$s5MyKit5PointVMaTwa") == "back deployment copy of type metadata accessor for MyKit.Point"
        assert spell("$s5MyKit3BoxVMaTwa") == "back deployment copy of type metadata accessor for MyKit.Box"
        assert spell("$s5MyKit5OuterV5InnerVMaTwa") == (
            "back deployment copy of type metadata accessor for MyKit.Outer.Inner"
        )

    def test_metadata_cache_variables_have_a_lowercase_spelling(self):
        """Upstream's mangler writes the demangling cache variable as `Md` now, and `MD`,
        which older compilers wrote, still reads. `MR` came in with the same change."""
        assert spell("$s4main5KlassCACYTcMd") == (
            "demangling cache variable for type metadata for (main.Klass) -> sending main.Klass"
        )
        assert spell("$sSiMD") == "demangling cache variable for type metadata for Swift.Int"
        assert spell("$sSiMR") == "mangled name ref for type metadata for Swift.Int"

    def test_called_once_comes_in_two_strengths(self):
        """`XO` is `@once` and `XOo` `@callable(once)`, and a lowered
        function type carries them as `O` and `Oo`. The marker is the first child of a
        plain function type, so `printEntity` writes it without a colon, as it writes one
        without the marker, and it can follow `XE`, `XA` and `XK` too."""
        assert spell("$syyXOD") == "@once () -> ()"
        assert spell("$syyXOoD") == "@callable(once) () -> ()"
        assert spell("$sSiIeOogd_D") == "@escaping @callable(once) @callee_guaranteed () -> (@unowned Swift.Int)"
        assert spell("$s4main14makeAtMostOnceyyXOoyFyyXOofU_") == (
            "closure #1 @callable(once) () -> () in main.makeAtMostOnce() -> @callable(once) () -> ()"
        )
        # Its parameter labels are read, and no space separates it from a generic
        # signature; both as for a plain function type.
        assert spell("$s1a1bySi_SitXOoD") == "@callable(once) (a: Swift.Int, b: Swift.Int) -> ()"
        assert spell("$s4main1x1a1bySi_SitXOovp") == "main.x : @callable(once) (a: Swift.Int, b: Swift.Int) -> ()"
        assert spell("$syxXOoluD") == "<A>@callable(once) (A) -> ()"
        assert spell("$s1a1bySi_SitXEOoD") == "@callable(once) (a: Swift.Int, b: Swift.Int) -> ()"

    def test_a_com_method_is_a_function_convention(self):
        """`V`, beside `M` for `method`; like the others it follows the callee convention."""
        assert spell("$sSiIetVd_D") == "@escaping @convention(thin) @convention(com_method) () -> (@unowned Swift.Int)"
        assert demangle.demangle("$sSiIeVd_D", language="swift") == "$sSiIeVd_D"

    def test_a_coroutines_yields_are_printed_in_place_of_its_parameters(self):
        """`Xy` wraps the yielded types, and `popFunctionType` takes them after the
        parameters -- which puts them where `printFunctionType` expects the parameters,
        two from the end. So the reference prints the yields as the parameter list and
        never prints the parameters. Nothing in `manglings.txt` covers it yet; these are
        what the reference prints."""
        assert spell("$sSiSSXySbcD") == "(Swift.String) -> Swift.Int"
        assert spell("$sSiyXySbcD") == "() -> Swift.Int"
        assert spell("$s1f1gyS2iSSXySbcF") == "f.g((Swift.String) -> Swift.Int) -> Swift.Int"
        # The node is not a type, so it is nothing on its own.
        assert demangle.demangle("$sSiSSXyD", language="swift") == "$sSiSSXyD"

    def test_swift_6_inverted_protocol_constraints(self):
        """Inverted protocol constraints: bit 0 (~Copyable), bit 1 (~Escapable),
        bit 2 (~Deinitable), fallback bits (e.g. ~<bit 3>), and module prefix suppression.
        """
        sym_copyable = "$sSRyxG15Synchronization19AtomicRepresentableABRi_zrlMc"
        sym_escapable = "$sSRyxG15Synchronization19AtomicRepresentableABRi0_zrlMc"
        sym_deinitable = "$sSRyxG15Synchronization19AtomicRepresentableABRi1_zrlMc"
        sym_bit3 = "$sSRyxG15Synchronization19AtomicRepresentableABRi2_zrlMc"

        assert demangle.demangle(sym_copyable) == (
            "protocol conformance descriptor for < where A: ~Swift.Copyable> Swift.UnsafeBufferPointer<A> : Synchronization.AtomicRepresentable in Synchronization"
        )
        assert demangle.demangle(sym_escapable) == (
            "protocol conformance descriptor for < where A: ~Swift.Escapable> Swift.UnsafeBufferPointer<A> : Synchronization.AtomicRepresentable in Synchronization"
        )
        assert demangle.demangle(sym_deinitable) == (
            "protocol conformance descriptor for < where A: ~Swift.Deinitable> Swift.UnsafeBufferPointer<A> : Synchronization.AtomicRepresentable in Synchronization"
        )
        assert demangle.demangle(sym_bit3) == (
            "protocol conformance descriptor for < where A: ~Swift.<bit 3>> Swift.UnsafeBufferPointer<A> : Synchronization.AtomicRepresentable in Synchronization"
        )

        no_modules = demangle.style("llvm", swift={"display_module_names": False})
        assert demangle.demangle(sym_copyable, style=no_modules) == (
            "protocol conformance descriptor for < where A: ~Copyable> UnsafeBufferPointer<A> : AtomicRepresentable in "
        )
        assert demangle.demangle(sym_escapable, style=no_modules) == (
            "protocol conformance descriptor for < where A: ~Escapable> UnsafeBufferPointer<A> : AtomicRepresentable in "
        )
        assert demangle.demangle(sym_deinitable, style=no_modules) == (
            "protocol conformance descriptor for < where A: ~Deinitable> UnsafeBufferPointer<A> : AtomicRepresentable in "
        )
        assert demangle.demangle(sym_bit3, style=no_modules) == (
            "protocol conformance descriptor for < where A: ~<bit 3>> UnsafeBufferPointer<A> : AtomicRepresentable in "
        )

        tree = demangle.parse(sym_deinitable, language="swift")
        assert "Deinitable" in tree.spell()


_ALL_KINDS = frozenset(
    [
        "Allocator",
        "AnonymousContext",
        "AnyProtocolConformanceList",
        "ArgumentTuple",
        "AssociatedType",
        "AssociatedTypeRef",
        "AssociatedTypeMetadataAccessor",
        "DefaultAssociatedTypeMetadataAccessor",
        "AccessorAttachedMacroExpansion",
        "AssociatedTypeWitnessTableAccessor",
        "BaseWitnessTableAccessor",
        "AutoClosureType",
        "BoundGenericClass",
        "BoundGenericEnum",
        "BoundGenericStructure",
        "BoundGenericProtocol",
        "BoundGenericOtherNominalType",
        "BoundGenericTypeAlias",
        "BoundGenericFunction",
        "BuiltinTypeName",
        "BuiltinTupleType",
        "CFunctionPointer",
        "ClangType",
        "Class",
        "ClassMetadataBaseOffset",
        "ConcreteProtocolConformance",
        "ConformanceAttachedMacroExpansion",
        "Constructor",
        "CoroutineContinuationPrototype",
        "Deallocator",
        "DeclContext",
        "DefaultArgumentInitializer",
        "DependentAssociatedConformance",
        "DependentAssociatedTypeRef",
        "DependentGenericConformanceRequirement",
        "DependentGenericParamCount",
        "DependentGenericParamType",
        "DependentGenericSameTypeRequirement",
        "DependentGenericSameShapeRequirement",
        "DependentGenericLayoutRequirement",
        "DependentGenericParamPackMarker",
        "DependentGenericParamValueMarker",
        "DependentGenericSignature",
        "DependentGenericType",
        "DependentMemberType",
        "DependentPseudogenericSignature",
        "DependentProtocolConformanceRoot",
        "DependentProtocolConformanceInherited",
        "DependentProtocolConformanceAssociated",
        "DependentProtocolConformanceOpaque",
        "PackProtocolConformance",
        "AsyncRemoved",
        "RepresentationChanged",
        "DroppedArgument",
        "MacroExpansionLoc",
        "Destructor",
        "DidSet",
        "Directness",
        "DistributedThunk",
        "DistributedAccessor",
        "DynamicAttribute",
        "DirectMethodReferenceAttribute",
        "DynamicSelf",
        "DynamicallyReplaceableFunctionImpl",
        "DynamicallyReplaceableFunctionKey",
        "DynamicallyReplaceableFunctionVar",
        "Enum",
        "EnumCase",
        "ErrorType",
        "EscapingAutoClosureType",
        "NoEscapeFunctionType",
        "ConcurrentFunctionType",
        "GlobalActorFunctionType",
        "DifferentiableFunctionType",
        "ExistentialMetatype",
        "ExplicitClosure",
        "Extension",
        "ExtensionAttachedMacroExpansion",
        "PreambleAttachedMacroExpansion",
        "BodyAttachedMacroExpansion",
        "FieldOffset",
        "FreestandingMacroExpansion",
        "FullTypeMetadata",
        "Function",
        "FunctionSignatureSpecialization",
        "FunctionSignatureSpecializationParam",
        "FunctionSignatureSpecializationReturn",
        "FunctionSignatureSpecializationParamKind",
        "FunctionSignatureSpecializationParamPayload",
        "FunctionType",
        "ConstrainedExistential",
        "ConstrainedExistentialRequirementList",
        "ConstrainedExistentialSelf",
        "GenericPartialSpecialization",
        "GenericPartialSpecializationNotReAbstracted",
        "GenericProtocolWitnessTable",
        "GenericProtocolWitnessTableInstantiationFunction",
        "ResilientProtocolWitnessTable",
        "GenericSpecialization",
        "GenericSpecializationNotReAbstracted",
        "GenericSpecializationInResilienceDomain",
        "GenericSpecializationParam",
        "GenericSpecializationPrespecialized",
        "InlinedGenericFunction",
        "GenericTypeMetadataPattern",
        "Getter",
        "Global",
        "GlobalGetter",
        "Identifier",
        "Index",
        "IVarInitializer",
        "IVarDestroyer",
        "ImplEscaping",
        "ImplConvention",
        "ImplDifferentiabilityKind",
        "ImplParameterResultDifferentiability",
        "ImplFunctionAttribute",
        "ImplFunctionConvention",
        "ImplFunctionConventionName",
        "ImplFunctionType",
        "ImplInvocationSubstitutions",
        "ImplicitClosure",
        "ImplParameter",
        "ImplPatternSubstitutions",
        "ImplResult",
        "ImplYield",
        "ImplErrorResult",
        "InOut",
        "InfixOperator",
        "Initializer",
        "InitAccessor",
        "Isolated",
        "KeyPathGetterThunkHelper",
        "KeyPathSetterThunkHelper",
        "KeyPathUnappliedMethodThunkHelper",
        "KeyPathAppliedMethodThunkHelper",
        "KeyPathEqualsThunkHelper",
        "KeyPathHashThunkHelper",
        "LazyProtocolWitnessTableAccessor",
        "LazyProtocolWitnessTableCacheVariable",
        "LocalDeclName",
        "Macro",
        "MacroExpansionUniqueName",
        "MaterializeForSet",
        "MemberAttachedMacroExpansion",
        "MemberAttributeAttachedMacroExpansion",
        "MergedFunction",
        "Metatype",
        "MetatypeRepresentation",
        "Metaclass",
        "MethodLookupFunction",
        "ObjCMetadataUpdateFunction",
        "ObjCResilientClassStub",
        "FullObjCResilientClassStub",
        "ModifyAccessor",
        "Module",
        "NativeOwningAddressor",
        "NativeOwningMutableAddressor",
        "NativePinningAddressor",
        "NativePinningMutableAddressor",
        "NominalTypeDescriptor",
        "NominalTypeDescriptorRecord",
        "NonObjCAttribute",
        "Number",
        "ObjCAsyncCompletionHandlerImpl",
        "CheckedObjCAsyncCompletionHandlerImpl",
        "ObjCAttribute",
        "ObjCBlock",
        "EscapingObjCBlock",
        "OtherNominalType",
        "OwningAddressor",
        "OwningMutableAddressor",
        "PartialApplyForwarder",
        "PartialApplyObjCForwarder",
        "PeerAttachedMacroExpansion",
        "PostfixOperator",
        "PrefixOperator",
        "PrivateDeclName",
        "PropertyDescriptor",
        "PropertyWrapperBackingInitializer",
        "PropertyWrapperInitFromProjectedValue",
        "Protocol",
        "ProtocolSymbolicReference",
        "ProtocolConformance",
        "ProtocolConformanceRefInTypeModule",
        "ProtocolConformanceRefInProtocolModule",
        "ProtocolConformanceRefInOtherModule",
        "ProtocolDescriptor",
        "ProtocolDescriptorRecord",
        "ProtocolConformanceDescriptor",
        "ProtocolConformanceDescriptorRecord",
        "ProtocolList",
        "ProtocolListWithClass",
        "ProtocolListWithAnyObject",
        "ProtocolSelfConformanceDescriptor",
        "ProtocolSelfConformanceWitness",
        "ProtocolSelfConformanceWitnessTable",
        "ProtocolWitness",
        "ProtocolWitnessTable",
        "ProtocolWitnessTableAccessor",
        "ProtocolWitnessTablePattern",
        "ReabstractionThunk",
        "ReabstractionThunkHelper",
        "ReabstractionThunkHelperWithSelf",
        "ReabstractionThunkHelperWithGlobalActor",
        "ValueConversionThunk",
        "ReadAccessor",
        "RelatedEntityDeclName",
        "RetroactiveConformance",
        "ReturnType",
        "Shared",
        "Owned",
        "SILBoxType",
        "SILBoxTypeWithLayout",
        "SILBoxLayout",
        "SILBoxMutableField",
        "SILBoxImmutableField",
        "Setter",
        "SpecializationPassID",
        "IsSerialized",
        "Static",
        "Structure",
        "Subscript",
        "Suffix",
        "Integer",
        "NegativeInteger",
        "IsolatedDeallocator",
        "ImplErasedIsolation",
        "ImplNonisolatedNonsendingIsolation",
        "ImplCalledOnceFunction",
        "ImplCoroutineKind",
        "ImplSendingResult",
        "ImplParameterSending",
        "ImplParameterIsolated",
        "ImplParameterImplicitLeading",
        "CalledOnceFunctionType",
        "CalledAtMostOnceFunctionType",
        "ImplCalledAtMostOnceFunction",
        "YieldTypes",
        "CoroFunctionPointer",
        "DefaultOverride",
        "PropertyWrappedFieldInitAccessor",
        "YieldingBorrowAccessor",
        "YieldingMutateAccessor",
        "BorrowAccessor",
        "MutateAccessor",
        "BuiltinBorrow",
        "BuiltinFixedArray",
        "DependentGenericInverseConformanceRequirement",
        "OutlinedInitializeWithTakeNoValueWitness",
        "OutlinedInitializeWithCopyNoValueWitness",
        "OutlinedAssignWithTakeNoValueWitness",
        "OutlinedAssignWithCopyNoValueWitness",
        "OutlinedDestroyNoValueWitness",
        "Sending",
        "SendingResultFunctionType",
        "ConstValue",
        "IsolatedAnyFunctionType",
        "NonIsolatedCallerFunctionType",
        "TypedThrowsAnnotation",
        "ThinFunctionType",
        "Tuple",
        "TupleElement",
        "TupleElementName",
        "Pack",
        "SILPackDirect",
        "SILPackIndirect",
        "PackExpansion",
        "PackElement",
        "PackElementLevel",
        "Type",
        "TypeSymbolicReference",
        "TypeAlias",
        "TypeList",
        "TypeMangling",
        "TypeMetadata",
        "TypeMetadataAccessFunction",
        "TypeMetadataCompletionFunction",
        "TypeMetadataInstantiationCache",
        "TypeMetadataInstantiationFunction",
        "TypeMetadataSingletonInitializationCache",
        "TypeMetadataDemanglingCache",
        "TypeMetadataMangledNameRef",
        "TypeMetadataLazyCache",
        "UncurriedFunctionType",
        "UnknownIndex",
        "UnsafeAddressor",
        "UnsafeMutableAddressor",
        "ValueWitness",
        "ValueWitnessTable",
        "Variable",
        "VTableThunk",
        "VTableAttribute",
        "WillSet",
        "ReflectionMetadataBuiltinDescriptor",
        "ReflectionMetadataFieldDescriptor",
        "ReflectionMetadataAssocTypeDescriptor",
        "ReflectionMetadataSuperclassDescriptor",
        "GenericTypeParamDecl",
        "CurryThunk",
        "SILThunkIdentity",
        "DispatchThunk",
        "MethodDescriptor",
        "ProtocolRequirementsBaseDescriptor",
        "AssociatedConformanceDescriptor",
        "DefaultAssociatedConformanceAccessor",
        "BaseConformanceDescriptor",
        "AssociatedTypeDescriptor",
        "AsyncAnnotation",
        "ThrowsAnnotation",
        "EmptyList",
        "FirstElementMarker",
        "VariadicMarker",
        "OutlinedBridgedMethod",
        "OutlinedCopy",
        "OutlinedConsume",
        "OutlinedRetain",
        "OutlinedRelease",
        "OutlinedInitializeWithTake",
        "OutlinedInitializeWithCopy",
        "OutlinedAssignWithTake",
        "OutlinedAssignWithCopy",
        "OutlinedDestroy",
        "OutlinedEnumGetTag",
        "OutlinedEnumTagStore",
        "OutlinedEnumProjectDataForLoad",
        "OutlinedVariable",
        "OutlinedReadOnlyObject",
        "AssocTypePath",
        "LabelList",
        "ModuleDescriptor",
        "ExtensionDescriptor",
        "AnonymousDescriptor",
        "AssociatedTypeGenericParamRef",
        "SugaredOptional",
        "SugaredArray",
        "SugaredInlineArray",
        "SugaredDictionary",
        "SugaredParen",
        "AccessorFunctionReference",
        "OpaqueType",
        "OpaqueTypeDescriptorSymbolicReference",
        "OpaqueTypeDescriptor",
        "OpaqueTypeDescriptorRecord",
        "OpaqueTypeDescriptorAccessor",
        "OpaqueTypeDescriptorAccessorImpl",
        "OpaqueTypeDescriptorAccessorKey",
        "OpaqueTypeDescriptorAccessorVar",
        "OpaqueReturnType",
        "OpaqueReturnTypeOf",
        "CanonicalSpecializedGenericMetaclass",
        "CanonicalSpecializedGenericTypeMetadataAccessFunction",
        "MetadataInstantiationCache",
        "NoncanonicalSpecializedGenericTypeMetadata",
        "NoncanonicalSpecializedGenericTypeMetadataCache",
        "GlobalVariableOnceFunction",
        "GlobalVariableOnceToken",
        "GlobalVariableOnceDeclList",
        "CanonicalPrespecializedGenericTypeCachingOnceToken",
        "AsyncFunctionPointer",
        "AsyncMainEntryPoint",
        "AutoDiffFunction",
        "AutoDiffFunctionKind",
        "AutoDiffSelfReorderingReabstractionThunk",
        "AutoDiffSubsetParametersThunk",
        "AutoDiffDerivativeVTableThunk",
        "DifferentiabilityWitness",
        "NoDerivative",
        "IndexSubset",
        "AsyncAwaitResumePartialFunction",
        "AsyncSuspendResumePartialFunction",
        "AccessibleFunctionRecord",
        "CompileTimeLiteral",
        "BackDeploymentThunk",
        "BackDeploymentFallback",
        "BackDeploymentTypeMetadataAccessor",
        "ExtendedExistentialTypeShape",
        "Uniquable",
        "UniqueExtendedExistentialTypeShapeSymbolicReference",
        "NonUniqueExtendedExistentialTypeShapeSymbolicReference",
        "SymbolicExtendedExistentialType",
        # Built only by the runtime's resolver; listed because this set mirrors
        # `DemangleNodes.def`.
        "ObjectiveCProtocolSymbolicReference",
        # Via `REF_STORAGE` over `swift/AST/ReferenceStorage.def`.
        "Weak",
        "Unowned",
        "Unmanaged",
        # Removed upstream after 5.10.1, still in the shipped runtime's symbols. See
        # tools/swift-demangle-reference/README.md.
        "MetatypeParamsRemoved",
        "HasSymbolQuery",
        "OpaqueReturnTypeIndex",
        "OpaqueReturnTypeParent",
    ]
)


class TestTheNodeKindRegistry:
    """Every node kind the demangler builds, over the corpus and the shapes below, is
    listed in `_ALL_KINDS`, the registry that mirrors the compiler's `DemangleNodes.def`.
    """

    def test_every_kind_the_demangler_builds_is_registered(self, subtests):
        seen = set()

        def walk(node):
            seen.add(node.kind)
            for child in node.children:
                walk(child)

        for mangled, _ in ROWS:
            root = demangle_symbol(mangled)
            if root is not None:
                walk(root)
        # Plus the shapes the corpus does not carry, from the tests above.
        for mangled in (
            "$s4main1fyyFTTI",
            "$sSiSSTTv",
            "$sSiWOg",
            "$sSiWOi0_",
            "$sSiWOj0_",
            "$s4main1a1bfMb_",
            "$s4main1a1bfMq_",
            "$s4main1fyyxRVzlF",
            "$s$3_SiXSAD",
            "$sSiSSTZ0_",
            "$s4main1fyySiFSiTkmuSi_",
            "$s4main1fyyFSiTKMASi_",
            "$sSiYtD",
        ):
            root = demangle_symbol(mangled)
            assert root is not None, mangled
            walk(root)
        assert seen, "nothing walked"
        for kind in sorted(seen - _ALL_KINDS):
            with subtests.test(kind=kind):
                pytest.fail(f"{kind} is built but not in _ALL_KINDS")


REFUSALS = [
    line
    for line in (pathlib.Path(__file__).parent / "conformance" / "swift-refusals.txt")
    .read_text(encoding="utf-8")
    .splitlines()
    if line and not line.startswith("#")
]


class TestRefusesRatherThanGuesses:
    @pytest.mark.parametrize(
        "mangled",
        ["$s", "_T", "notaswiftsymbol"],
    )
    def test_it_refuses(self, mangled):
        assert demangle.demangle(mangled) == mangled

    def test_detection_covers_both_manglings(self):
        assert detect("_TtC3foo3bar")
        assert detect("$s10Foundation6NSDataCfd")
        assert not detect("_Z1fv")

    def test_it_refuses_exactly_what_the_reference_refuses(self, subtests):
        """The reference echoes back a name it cannot read; so does this."""
        for mangled in REFUSALS:
            with subtests.test(name=mangled):
                assert demangle.demangle(mangled) == mangled

    @pytest.mark.parametrize("mangled", ["$sS", "$s1a1bS", "$sSayxSicigS"])
    def test_a_bare_s_at_the_end_of_the_name_is_not_a_string(self, mangled):
        """The reference answers `Swift.String` for `$sS`, and it is a defect in the
        reference: `demangleStandardSubstitution` calls `nextChar`, which returns 0 at
        the end without moving, and then `pushBack`, which moves back regardless -- so
        the `S` that opened the substitution is read a second time, as the type. This is
        refused, as `$sSS` is the string."""
        assert demangle.demangle(mangled, language="swift") == mangled
        assert demangle.demangle("$sSS", language="swift") == "Swift.String"


class TestEveryContextNodeIsAContext:
    """`CONTEXT_KINDS` is the reference's `CONTEXT_NODE` list.

    It includes the four borrow and mutate accessors, the isolated deallocator and the
    property-wrapped field init accessor: a descriptor or a thunk over one of them pops
    its context, where omitting them would pop nothing and refuse the name.
    `$s4main1xSivy` is `main.x.yielding_borrow` and `...vyTq`, its method descriptor,
    reads too. Every expectation below is `swift-demangle`'s own.
    """

    def test_the_set_is_the_references_fifty_two(self):
        from demangle.schemes.swift._node import CONTEXT_KINDS

        assert len(CONTEXT_KINDS - {"BuiltinTupleType"}) == 52
        assert {
            "BorrowAccessor",
            "MutateAccessor",
            "YieldingBorrowAccessor",
            "YieldingMutateAccessor",
            "IsolatedDeallocator",
            "PropertyWrappedFieldInitAccessor",
        } <= CONTEXT_KINDS

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("$s4main1xSivyTq", "method descriptor for main.x.yielding_borrow : Swift.Int"),
            ("$s4main1xSivbTq", "method descriptor for main.x.borrow : Swift.Int"),
            ("$s4main1xSivxTq", "method descriptor for main.x.yielding_mutate : Swift.Int"),
            ("$s4main1xSivzTq", "method descriptor for main.x.mutate : Swift.Int"),
            ("$s4main1xSivyMV", "property descriptor for main.x.yielding_borrow : Swift.Int"),
            ("$s4main1xSivyTwc", "coro function pointer to main.x.yielding_borrow : Swift.Int"),
            (
                "$s10Foundation5TimerC5_fireyyACcvbTq",
                "method descriptor for Foundation.Timer._fire.borrow : (Foundation.Timer) -> ()",
            ),
            ("$s4main1CCfZTq", "method descriptor for main.C.__isolated_deallocating_deinit"),
            ("$s4main1CCfZTj", "dispatch thunk of main.C.__isolated_deallocating_deinit"),
            (
                "$s4main1SV1xSivpfFTq",
                "method descriptor for property wrapped field init accessor of main.S.x : Swift.Int",
            ),
        ],
    )
    def test_a_descriptor_or_thunk_over_each_of_them_reads(self, mangled, expected):
        assert demangle.demangle_strict(mangled, language="swift") == expected
        assert demangle.parse(mangled, language="swift").spell() == expected

    def test_the_init_accessor_declares_no_generic_parameters(self):
        """The reference's `nodeConsumesGenericArgs` lists it beside the backing
        initialiser and the init-from-projected-value: a bound generic declared inside
        one hands its outer argument list on to the enclosing type. The accessor must
        not take the list itself, being nothing a bound generic can be made of.
        """
        for letter in "FWP":
            mangled = f"$s4main1SV1xSivpf{letter}5InnerL_VySS_SiGD"
            assert demangle.demangle_strict(mangled, language="swift").endswith(
                "of main.S<Swift.String>.x : Swift.Int<Swift.Int>"
            )


class TestNumbersAsTheReferenceReadsThem:
    """A run of digits is read into the reference's own number type, and what does not
    fit it is what the reference does with it -- not `int()`'s 4,300-digit cap, which
    would raise a `ValueError` out of `demangle_strict`, nor `str()`'s, which would
    raise one out of the printer.
    """

    def test_a_number_the_new_mangling_cannot_hold_refuses_the_name(self):
        """`demangleNatural` answers "no number" the moment the next digit would overflow
        an `int`, leaving that digit unread, and no production takes a digit. So eleven
        ones is refused, and so is a run past `int()`'s own cap: `$sS<4301 ones>i` is
        not `Swift.Int` with the digits taken for an absent repeat count.
        """
        from demangle.core.errors import ParseError

        for digits in (10, 11, 4301):
            with pytest.raises(ParseError):
                demangle.demangle_strict("$sS" + "1" * digits + "i", language="swift")
        with pytest.raises(ParseError):
            demangle.demangle_strict("$s" + "9" * 5000, language="swift")
        assert demangle.demangle_strict("$sS1i", language="swift") == "Swift.Int"

    def test_an_index_one_past_the_largest_int_is_refused(self):
        """`demangleIndex` reads `<n>_` as n + 1 and refuses an n of `INT_MAX`, whose
        successor an `int` cannot hold."""
        from demangle.core.errors import ParseError

        assert (
            demangle.demangle_strict("$s4main1fyyF1xL2147483646_Sivp", language="swift")
            == "x #2147483648 : Swift.Int in main.f() -> ()"
        )
        with pytest.raises(ParseError):
            demangle.demangle_strict("$s4main1fyyF1xL2147483647_Sivp", language="swift")

    def test_the_old_mangling_wraps_at_sixty_four_bits_as_the_reference_does(self):
        """Pinned by the reference's own suite: `_Ttu4222222222222222222222222_rW_2T_2TJ_`
        reads as the signature its low 64 bits count out. A closure's number is then
        printed through `(int)`, and a negative one not at all.
        """
        read = lambda name: demangle.demangle_strict(name, language="swift")  # noqa: E731
        assert read("_TF3fooU" + "9" * 25 + "_Si") == "closure #1241513985 : Swift.Int in foo"
        assert read("_TF3fooU" + "9" * 5000 + "_Si") == "closure #1 : Swift.Int in foo"
        assert read("_TF3fooU2147483646_Si") == "closure # : Swift.Int in foo"
        assert read("_TF3fooU1_Si") == "closure #3 : Swift.Int in foo"


class TestTheCursorNeverGoesBackwardsOverACharacterItDidNotRead:
    """`push_back` has to be the exact inverse of `next_char`, including at the end.

    `next_char` returns `""` past the end *without* moving, so `push_back` must not move
    either: a caller that reached the end, got nothing, and put it back would land on
    the last character of the name and read it again. In a loop that never advances:
    `demangle_func_spec_param` reads a run of propagated constants and puts back the
    letter that ends the run, so a name ending in `p` would grow one specialisation
    parameter per iteration until the process runs out of memory.

    That is the failure mode this package is least able to absorb -- `demangle()` is
    documented never to raise for a string, and a runaway loop takes the process with
    it.
    """

    def test_reading_past_the_end_and_putting_it_back_stays_at_the_end(self):
        reader = Demangler("$s2ab")
        reader.pos = reader.end
        assert reader.next_char() == ""
        reader.push_back()
        assert reader.pos == reader.end
        reader.pos = reader.end - 1
        assert reader.next_char() == "b"
        reader.push_back()
        assert reader.pos == reader.end - 1
        assert reader.next_char() == "b"

    def test_a_specialisation_that_ends_where_a_constant_run_begins(self):
        """A name ending in a run of propagated constants, and the shapes either side."""
        for mangled in ("_T03foo4_123ABTf3psbp", "_T03foo4_123ABTf3psb", "_T03foo4_123ABTf3psbpi"):
            assert demangle.demangle(mangled) == mangled

    @pytest.mark.parametrize(
        "full",
        [
            "_T0SS3fooySSSgFTf3npk_n",
            "_T03foo4_123ABTf3psbpSSi3Si0",
            "_T03fooABTf4g_n",
            "$s3foo3barSSyFTf4x_n",
        ],
    )
    def test_every_prefix_of_a_specialisation_is_answered(self, full):
        """Cut short at every offset. A specialisation is the production that loops."""
        for cut in range(len(full) + 1):
            name = full[:cut]
            assert isinstance(demangle.demangle(name), str)
            with contextlib.suppress(DemanglingError):
                demangle.demangle_strict(name)


class TestTree:
    def test_the_tree_spells_what_demangle_spells(self):
        for mangled, expected in ROWS[:500]:
            assert demangle.parse(mangled).spell() == expected

    def test_the_tree_carries_the_structure(self):
        tree = demangle.parse("$s10Foundation4DataV5countSivg")
        assert [(node.kind, node.text) for node in tree.children()] == [
            ("type", "Foundation.Data"),
            ("name", "count"),
            ("type", "Swift.Int"),
        ]

    def test_find_name_works_as_it_does_for_the_other_schemes(self):
        tree = demangle.parse("$s10Foundation4DataV5countSivg")
        assert [node.text for node in tree.find("name")] == ["Data", "count", "Int"]

    def test_a_module_is_reachable(self):
        tree = demangle.parse("$s10Foundation4DataV5countSivg")
        assert [node.text for node in tree.find("module")] == ["Foundation", "Swift"]

    def test_parse_and_demangle_refuse_together(self):
        with pytest.raises(demangle.DemanglingError):
            demangle.demangle_strict("$sTk")
        with pytest.raises(demangle.DemanglingError):
            demangle.parse("$sTk")


class TestRegisteredAsALanguage:
    def test_demangle_reaches_it_without_being_told(self):
        assert demangle.demangle("$s10Foundation6NSDataCfd") == "Foundation.NSData.deinit"

    def test_naming_the_language_works(self):
        assert demangle.demangle("$s10Foundation6NSDataCfd", language="swift") == ("Foundation.NSData.deinit")

    def test_it_does_not_claim_another_scheme_s_names(self):
        assert demangle.demangle("_Z1fv") == "f()"
        assert demangle.demangle("_ZN4core3fmt9Formatter3pad17h9b2b3a0e5b4d1b31E") == ("core::fmt::Formatter::pad")


class TestTheMachOUnderscore:
    """A Mach-O symbol table carries one more leading underscore than the compiler
    wrote. `swift-demangle` strips exactly one from a name that opens with two before
    reading it, so a Swift 4 `_T0` symbol comes off a macOS binary as `__T0...` and
    still reads, whichever prefix follows the extra underscore. Every expected value
    below is `swift-demangle`'s.
    """

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("__T04demo5PointVMn", "nominal type descriptor for demo.Point"),
            ("__$s4demo5PointVMn", "nominal type descriptor for demo.Point"),
            ("__$S4demo5PointVMn", "nominal type descriptor for demo.Point"),
            ("__TtC4demo5Point", "demo.Point"),
            # The single-underscore forms are the compiler's own.
            ("_T04demo5PointVMn", "nominal type descriptor for demo.Point"),
            ("_$s4demo5PointVMn", "nominal type descriptor for demo.Point"),
        ],
    )
    def test_one_underscore_comes_off(self, mangled, expected):
        assert detect(mangled)
        assert demangle.demangle(mangled) == expected
        assert demangle.demangle_strict(mangled, language="swift") == expected

    def test_only_one_comes_off(self):
        """`___T0` is not a name: two underscores more than the compiler wrote."""
        assert not detect("___T04demo5PointVMn")
        assert demangle.demangle("___T04demo5PointVMn") == "___T04demo5PointVMn"


class TestTheAsyncMainEntryPoint:
    """`async_Main` is the entry point of an `async` `@main`, and the one Swift symbol
    with no mangling prefix: the name is the whole of it. What makes it a demangler's
    business is the funclets split off it, which carry the ordinary suffixes --
    `async_MainTY1_` is a suspend-resume partial function *for* the entry point -- so
    swiftlang/swift's `Demangler.cpp` stands a node in for the name and reads what
    follows as it reads any symbol. Every expected value is a row of `test/Demangle/
    Inputs/manglings.txt`, and of `swift-upstream.txt` with it.
    """

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            ("async_Main", "async main entry point"),
            ("async_MainTY1_", "(2) suspend resume partial function for async main entry point"),
            ("async_MainTQ0_", "(1) await resume partial function for async main entry point"),
            ("async_MainTu", "async function pointer to async main entry point"),
            # A Mach-O symbol table's underscore, which the reference takes off here as
            # it does for `_$s`.
            ("_async_MainTY1_", "(2) suspend resume partial function for async main entry point"),
        ],
    )
    def test_the_entry_point_and_its_funclets(self, mangled, expected):
        assert detect(mangled)
        assert demangle.detect(mangled) == "swift"
        assert demangle.demangle(mangled) == expected
        assert demangle.parse(mangled, language="swift").spell() == expected

    @pytest.mark.parametrize("mangled", ["async_MainLoop", "async_main", "Async_Main"])
    def test_a_name_that_merely_opens_that_way_is_not_read(self, mangled):
        """The reference claims every `async_Main`-prefixed name and then refuses one
        whose remainder does not read as a suffix, and so does this: a C function
        called `async_MainLoop` comes back as itself. The name is case-sensitive."""
        assert demangle.demangle(mangled) == mangled


@pytest.mark.parametrize(
    ("mangled", "expected"),
    [
        ("$s2é3fooyyF", "é.foo() -> ()"),
        ("$s4demo2éyyF", "demo.é() -> ()"),
        ("$s2é2πV", "é.π"),
        ("_TtC2é3Foo", "é.Foo"),
        ("$s4😀3fooyyF", "😀.foo() -> ()"),
        ("$s4demo005gbaFcyyF", "demo.Ã©() -> ()"),
    ],
)
def test_plain_identifiers_count_utf8_bytes_without_recoding_punycode(mangled, expected):
    assert demangle.demangle_strict(mangled, language="swift") == expected
    assert demangle.parse(mangled, language="swift").spell() == expected


@pytest.mark.parametrize("mangled", ["$s1é3fooyyF", "$s4demo1éyyF", "_TtC1é3Foo", "$s3😀3fooyyF"])
def test_identifier_length_cannot_end_inside_utf8(mangled):
    with pytest.raises(DemanglingError):
        demangle.demangle_strict(mangled, language="swift")
