"""`<local-name>`: an entity declared inside another entity.

`Z <function encoding> E <entity>` covers a function-local static, a lambda written in a
function body, a string literal. The third form -- `Z <encoding> Ed [<number>] _ <entity>`
-- covers one written in a *default argument*, and it is where the two references part
company: GNU c++filt names the scope and llvm-cxxfilt does not.

The expected columns are what each reference printed on this machine:

    llvm-cxxfilt   Ubuntu LLVM version 18.1.3
    c++filt        GNU Binutils for Ubuntu 2.42
"""

import pytest

import demangle

#: (mangled, llvm-style, gnu-style). The number is a compact one -- absent is zero --
#: and GNU counts the arguments from one, so `d_` is `#1` and `d0_` is `#2`.
DEFAULT_ARGUMENTS = [
    ("_ZZ1fidEd_1x", "f(int, double)::x", "f(int, double)::{default arg#1}::x"),
    ("_ZZ1fidEd0_1x", "f(int, double)::x", "f(int, double)::{default arg#2}::x"),
    ("_ZZ1fidEd1_1x", "f(int, double)::x", "f(int, double)::{default arg#3}::x"),
]


@pytest.mark.parametrize(("mangled", "llvm", "gnu"), DEFAULT_ARGUMENTS)
def test_each_style_spells_the_scope_the_way_its_reference_does(mangled, llvm, gnu):
    assert demangle.demangle_strict(mangled, style="llvm") == llvm
    assert demangle.demangle_strict(mangled, style="gnu") == gnu


@pytest.mark.parametrize("mangled", [row[0] for row in DEFAULT_ARGUMENTS])
@pytest.mark.parametrize("style", ["llvm", "gnu"])
def test_the_tree_renders_what_the_text_path_spells(mangled, style):
    assert demangle.parse(mangled, style=style).spell(style=style) == demangle.demangle(mangled, style=style)


def test_a_lambda_in_a_default_argument_of_a_shipped_library():
    """From libclang-cpp 18. Both columns are the references' own output.

    Worth pinning because the scope is the only thing separating this lambda from one
    written in `printJson`'s body: without it the two entities demangle to one name.
    """
    mangled = "_ZTSZNK5clang15LocationContext9printJsonERN4llvm11raw_ostreamEPKcjbSt8functionIFvPKS0_EEEd_UlS8_E_"
    signature = (
        "clang::LocationContext::printJson(llvm::raw_ostream&, char const*, unsigned int, bool, "
        "std::function<void (clang::LocationContext const*)>) const"
    )
    assert demangle.demangle_strict(mangled, style="llvm") == (
        f"typeinfo name for {signature}::'lambda'(clang::LocationContext const*)"
    )
    assert demangle.demangle_strict(mangled, style="gnu") == (
        f"typeinfo name for {signature}::{{default arg#1}}::{{lambda(clang::LocationContext const*)#1}}"
    )


def test_the_option_is_what_selects_it():
    mangled = "_ZZ1fidEd_1x"
    off = demangle.style("gnu", itanium={"gnu_default_argument_scope": False})
    assert demangle.demangle_strict(mangled, style=off) == "f(int, double)::x"
    on = demangle.style("llvm", itanium={"gnu_default_argument_scope": True})
    assert demangle.demangle_strict(mangled, style=on) == "f(int, double)::{default arg#1}::x"


def test_the_other_two_forms_are_unchanged():
    assert demangle.demangle_strict("_ZZ1fvE1x") == "f()::x"
    assert demangle.demangle_strict("_ZZ1fvEs") == "f()::string literal"


class TestALambdaSignatureIsNotEmpty:
    """`<lambda-sig> ::= <template-param-decl>* [Q <constraint>] <parameter type>+`: a
    lambda taking nothing is written with `v`, and `UlE_` is not a closure. Both
    references refuse it; spelling `()` from the empty list would read a closure into names
    neither reads. `tools/mutate.py --seed 2` and `--seed 3` reach it."""

    @pytest.mark.parametrize(
        "mangled",
        ["_ZNKUlE_clEv", "_ZNKUlE0_clEv", "_ZN1S1fILb1EEEv1XILUlE_EE", "_ZNKUlTyQ1CIT_EE_clEv"],
    )
    def test_no_parameter_types_is_refused(self, mangled):
        assert demangle.demangle(mangled) == mangled

    def test_the_void_form_still_reads(self):
        assert demangle.demangle("_ZNKUlvE_clEv") == "'lambda'()::operator()() const"
        assert demangle.demangle("_ZN1S1fILb1EEEv1XILUlvE_EE") == "void S::f<true>(X<[](){...}>)"


class TestALambdaInNoScope:
    """`template<class T, auto Tag = []{}> struct Id` outside any namespace: g++ 14 and
    clang++ 18 write the closure as a type with nothing around it. Of the references only
    GNU c++filt 2.46 reads one, and the gnu spellings are its."""

    @pytest.mark.parametrize(
        ("mangled", "llvm", "gnu"),
        [
            (
                "_ZN2IdIiXtlUlvE_EEE1mEiS1_",
                "Id<int, 'lambda'(){}>::m(int, Id<int, 'lambda'(){}>)",
                "Id<int, {lambda()#1}{}>::m(int, Id<int, {lambda()#1}{}>)",
            ),
            (
                "_Z2a2IiUlvE4_UliE_EvT_T0_T1_S3_3BoxIS3_ES5_IS4_E",
                "void a2<int, 'lambda4'(), 'lambda'(int)>"
                "(int, 'lambda4'(), 'lambda'(int), 'lambda4'(), Box<'lambda4'()>, Box<'lambda'(int)>)",
                "void a2<int, {lambda()#6}, {lambda(int)#1}>"
                "(int, {lambda()#6}, {lambda(int)#1}, {lambda()#6}, Box<{lambda()#6}>, Box<{lambda(int)#1}>)",
            ),
            (
                "_Z2a6I1XEDTcltlUlT_E_Efp_EES1_",
                "decltype('lambda'(X){}(fp)) a6<X>(X)",
                "decltype ({lambda(auto:1)#1}{}({parm#1})) a6<X>(X)",
            ),
        ],
    )
    def test_it_is_a_type_like_any_other(self, mangled, llvm, gnu):
        assert demangle.demangle(mangled) == llvm
        assert demangle.demangle(mangled, style="gnu") == gnu


class TestAClosuresOwnParameterWrittenAsTheEnclosingTemplatesEntry:
    """`_ZZN1S1gIiEEvT_ENKUlS1_E_clIiEEDaS1_` is what g++ 13.3.0 and clang++ 18.1.3 both
    emit for `[](auto x)` inside `S::g<T>`: the closure's `auto` is written as `S1_`, the
    `T_` entry `g`'s own signature contributed, because both compilers canonicalise a
    template type parameter by level and index. Read under the closure, the entry is the
    closure's `auto`, and `operator()<int>` takes `int`. `llvm-cxxfilt` 18 spells the
    closure `'lambda'(int)` -- what the entry was bound to where it was made -- and
    `tools/mutate.py --seed 12` reaches that reading through a mutant. Following it
    would turn the two shipped instances (`sortBindings`'s
    `[](const auto&, const auto&)` in lld, `runDataflowAnalysis`'s `[](auto&)` in
    clang) into the wrong declaration, and compiling the reduced source settles it: the
    sources are `tools/corpus_sources/reference_defects/member_template_lambda.cpp`, and
    `tests/conformance/itanium-reference-defects.txt` pins all four shapes."""

    @pytest.mark.parametrize(
        ("mangled", "expected"),
        [
            (
                "_ZZN1S1gIiEEvT_ENKUlS1_E_clIiEEDaS1_",
                "auto void S::g<int>(int)::'lambda'(auto)::operator()<int>(int) const",
            ),
            (
                "_ZZN1S1gIiEEvT_ENKUliS1_E_clIiEEDaiS1_",
                "auto void S::g<int>(int)::'lambda'(int, auto)::operator()<int>(int, int) const",
            ),
            (
                "_ZZN1S1gIiEEvT_ENKUlRKS1_E_clIiEEDaS3_",
                "auto void S::g<int>(int)::'lambda'(auto const&)::operator()<int>(int const&) const",
            ),
            (
                "_ZZ1fIiEvOT_ENKUlS1_DpT0_E_clIiJEEEDaS1_S3_",
                "auto void f<int>(int&&)::'lambda'(auto&&, auto...)::operator()<int>(int&&) const",
            ),
            (
                "_ZN1XIZ1fIiEvOT_EUlS2_DpT0_E_EclIJEEEvDpT_",
                "void X<void f<int>(int&&)::'lambda'(auto&&, auto...)>::operator()<>()",
            ),
        ],
    )
    def test_the_closure_takes_auto(self, mangled, expected):
        assert demangle.demangle(mangled) == expected

    def test_the_gnu_style_numbers_them_as_gnu_does(self):
        assert (
            demangle.demangle("_ZZN1S1gIiEEvT_ENKUliS1_E_clIiEEDaiS1_", style="gnu")
            == "auto S::g<int>(int)::{lambda(int, auto:1)#1}::operator()<int>(int, int) const"
        )


def test_a_clone_suffix_may_follow_the_entity_directly():
    """`_ZZ1fvE1x.0`: a local static the optimiser copied, with nothing between the
    entity's name and the dot. The dot is where `parse` picks the suffix up, and the
    local name must not take a character that is not `E`, `_` or the end for the start
    of the entity's signature: reading `.0` as one would refuse the name. With a
    discriminator ahead of it -- `_ZZ1fvE1x_0.0` -- that never arises. llvm-cxxfilt
    reads both; c++filt refuses both, so the gnu column is this library's own clone
    spelling."""
    assert demangle.demangle_strict("_ZZ1fvE1x.0", style="llvm") == "f()::x (.0)"
    assert demangle.demangle_strict("_ZZ1fvE1x.0", style="gnu") == "f()::x [clone .0]"
    assert demangle.demangle_strict("_ZZ1fvE1x_0.0", style="llvm") == "f()::x (.0)"
    # Seven of these in the Swift 6.1.2 toolchain's `swift-frontend`, all clang's.
    mangled = "_ZZN5clang6driver13getDriverModeEN4llvm9StringRefENS1_8ArrayRefIPKcEEE7OptName.1"
    assert demangle.demangle_strict(mangled, style="llvm") == (
        "clang::driver::getDriverMode(llvm::StringRef, llvm::ArrayRef<char const*>)::OptName (.1)"
    )


def test_a_discriminator_is_one_digit():
    """The digit after it belongs to what comes next: a parameter's length, a template
    argument's, a reference temporary's number. c++filt takes both, as g++ 6 wrote them,
    so it refuses the first two and counts the third as `#0`."""
    assert demangle.demangle_strict("_ZZ1kvENK1A1gE_01B", style="gnu") == "k()::A::g(B) const"
    assert demangle.demangle_strict("_Z1hIZ1fvE1A_01BEvT_T0_", style="gnu") == "void h<f()::A, B>(f()::A, B)"
    assert demangle.demangle_strict("_ZGRZ1fvE1x_10_", style="gnu") == "reference temporary #1 for f()::x"


def test_an_embedded_encoding_keeps_its_own_return_type_under_gnu():
    """`L_Z <encoding> E` inside the enclosing function's template arguments is a whole
    name of its own, and c++filt spells it as one: `f<int h<int>()>()` drops `f`'s
    return type, as it does for every function a local name is scoped by, and keeps
    `h`'s. The decision `local_name` makes for `f` must not be spent on `h` instead,
    which would leave `h` without its type and `f` with one.
    `_Iter_comp_iter<...reversePathSortedFilenames<...>...>` in the Swift 6.1.2
    toolchain's `swift-frontend` is eight names of this shape."""
    mangled = "_Z1gIZL1fIL_Z1hIiEivEEivEUlvE_EvT_"
    assert demangle.demangle_strict(mangled, style="gnu") == (
        "void g<f<int h<int>()>()::{lambda()#1}>(f<int h<int>()>()::{lambda()#1})"
    )
    assert demangle.demangle_strict(mangled, style="llvm") == (
        "void g<int f<int h<int>()>()::'lambda'()>(int f<int h<int>()>()::'lambda'())"
    )
    assert demangle.demangle_strict("_ZZ1fIL_Z1hIiEivEEivE1x", style="gnu") == "f<int h<int>()>()::x"
    # An address-of over the embedded name goes the same way.
    assert demangle.demangle_strict("_Z1gIZ1fIXadL_Z1hIiEivEEEivEUlvE_EvT_", style="gnu") == (
        "void g<f<&(int h<int>())>()::{lambda()#1}>(f<&(int h<int>())>()::{lambda()#1})"
    )
