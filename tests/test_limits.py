"""Resource bounds, and the cache that must not outlive what it was keyed on.

`SECURITY.md` promises that recursion depth, output length, substitution count and
input length are all bounded, and that a caller can tighten any of them per call. A
bound checked after the work it was meant to prevent is a report, not a bound: an MSVC
name of a hundred thousand characters under `max_input=32` must be refused at the
input, not read and then rejected on output length a fifth of a second later, and a
Rust one must not be answered.

The tests here are written per *plugin* rather than per scheme name, so a scheme added
later has to keep the promise too rather than quietly not being covered.
"""

import contextlib
import sys
import time
from dataclasses import replace

import pytest

import demangle
from demangle.core.limits import Limits
from demangle.core.registry import available
from demangle.core.spelling import LEGACY_SPELLING_BUILDER, SPELLING_BUILDER
from demangle.core.style import Style
from demangle.schemes.itanium.options import GNU_OPTIONS
from demangle.schemes.itanium.parser import parse as parse_itanium

from .conftest import load_corpus

#: One real name per scheme, so the bound is tested on a name the parser reads deeply.
CORPUS_FOR = {
    "itanium": "itanium-real-world.txt",
    "msvc": "msvc-llvm-corpus.txt",
    "rust": "rust-real-world.txt",
    "swift": "swift-real-world.txt",
    "d": "d-real-world.txt",
    "go": "go-real-world.txt",
    "nim": "nim-real-world.txt",
    "pascal": "pascal-real-world.txt",
    "objc": "objc-real-world.txt",
    "delphi": "delphi-real-world.txt",
    "jni": "jni-real-world.txt",
    "gnuv2": "gnuv2-libiberty.txt",
    "codewarrior": "codewarrior-cwdemangle.txt",
    "ada": "ada-libiberty.txt",
}


def _longest(name):
    """The longest name in a scheme's corpus, which is the one a tight bound will bite.

    Read by the first column alone, which is the mangled name in every corpus here --
    the pre-Itanium one carries its style and two spellings in the columns after it.
    """
    corpus = load_corpus(CORPUS_FOR[name])
    return max((mangled for mangled, _ in corpus), key=len, default="")


@pytest.mark.parametrize("plugin", [p.name for p in available()])
class TestEveryPluginHonoursTheInputBound:
    def test_a_name_longer_than_max_input_is_refused(self, plugin):
        """And refused as `LimitExceeded`, not as "this is not a name I can read"."""
        longest = _longest(plugin)
        assert longest, f"no corpus for {plugin}"
        tight = Limits(max_input=len(longest) - 1)
        with pytest.raises(demangle.LimitExceeded):
            demangle.demangle_strict(longest, language=plugin, limits=tight)

    def test_the_same_name_is_read_when_the_bound_allows_it(self, plugin):
        """The bound has to be the thing refusing it, not the name being unreadable."""
        longest = _longest(plugin)
        roomy = Limits(max_input=len(longest))
        demangle.demangle_strict(longest, language=plugin, limits=roomy)


def _doubled_itanium_types():
    """Parameters `B<int, int>`, `B<that, that>`, ... up to one of 49K, and its `S<n>_`."""
    types, last = "1BIiiE", "S0_"
    for level in range(12):
        types += f"1BI{last}{last}E"
        last = f"S{'0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'[2 * level + 2]}_"
    return types, last


_DOUBLED, _LAST = _doubled_itanium_types()


def _respelled_d_parameters():
    """A D tuple type doubled twelve times, then 2,000 parameters that each refer back to it."""

    def back(distance):
        digits = chr(97 + distance % 26)
        distance //= 26
        while distance:
            digits = chr(65 + distance % 26) + digits
            distance //= 26
        return "Q" + digits

    name = "_D1a1fFC5abcde"
    previous = 7
    for _ in range(12):
        start = len(name)
        name += "B2"
        name += back(len(name) - previous)
        name += back(len(name) - previous)
        previous = start
    for _ in range(2000):
        name += back(len(name) - previous)
    return name + "Zv"


#: Labelled so the label is the test id: `PYTEST_CURRENT_TEST` carries the id in the
#: environment, and Windows refuses values past 32,767 characters.
HOSTILE_NAMES = [
    # A GNU-runtime Objective-C method: readings search over pairs of underscores.
    ("objc method readings", "_i_" + "a_" * 800),
    # Detection does not know the caller's bound, and each reading scans the rest of the name.
    ("objc method past max_input", "_c" + "_" * 1000000 + "a" + "1__" * 64 + "b_"),
    ("jni method past max_input", "Java_C_" + "a__" * 4000000),
    ("nim routine past max_input", "eq" + "\u00e9" * 2000000 + "eq___mod_1"),
    # Free Pascal detection is the whole parse too.
    ("pascal name past max_input", "U_$$_F" + "$a" * 2000000),
    ("objc apple method past max_input", "-[A " + ":" * 10000000 + "]"),
    # Rust v0 bound lifetimes: the count is a base-62 field, so each further
    # character multiplies the printer's work sixty-two-fold.
    ("rust bound lifetimes", "_RMC0FGZZZZZZ_Eu"),
    ("msvc long name", "?f@@YAX" + "H" * 60000 + "@Z"),
    # A Rust back-reference to a const reads its digits again each time.
    ("rust const back-references", "_RINvC5crate1fKj" + "0" * 30000 + "1_" + "KBc_" * 8000 + "E"),
    # Each `for<>` level is a new memo key for the same target, which skips a 50K impl path.
    (
        "rust back references under binders",
        "_RINvC1a1fMINvC1a1g" + "b" * 50000 + "Eb" + "FG_B7_" * 230 + "Eu" * 230 + "E",
    ),
    # A `dyn` bound names its trait by back-reference, here to an impl path whose long
    # prefix is skipped and spelled as `<()>`.
    ("rust dyn trait back references", "_RIC1fMIC1aT" + "u" * 8000 + "EEu" + "DB3_EL_" * 3000 + "E"),
    # Every `__` may be the signature separator, and detection sees a name of any length.
    ("jni separator candidates", "Java_a_0dc00" + "__I" * 400000),
    # Each D qualifier wrapped the whole spelling so far in a new string.
    ("d qualifier run", "_D3foo1x" + "O" * 60000 + "i"),
    # A D function type may be a scope's or a parameter's, and each reading tried both
    # again under it: 2**135 readings here, each scanning the whole run of digits.
    ("d scope or parameter", "_D8demangle" + "4testFS" * 135 + "1" * 52975 + "structZ"),
    # A back-reference distance is base 26 with upper-case digits, so this is a number
    # of 85,000 digits, built a digit at a time.
    ("d back-reference digits", "_D1aQ" + "B" * 60000 + "a"),
    ("d respelled back references", _respelled_d_parameters()),
    # Five bytes name an identifier of any length again, and the path was joined first.
    (
        "d identifier back references",
        "_D24500"
        + "a" * 24500
        + "".join(
            f"Q{chr(65 + d // 17576)}{chr(65 + d // 676 % 26)}{chr(65 + d // 26 % 26)}{chr(97 + d % 26)}"
            for d in range(24505, 65455, 5)
        )
        + "i",
    ),
    # Each split of a symbol argument's digits was tried by reading all of them.
    ("d symbol argument lengths", "_D1a__T1x" + ("S4282" + "0" * 4280 + "1a") * 15 + "Z1xi"),
    # `S<n>_` is a type of any size again, and a list is only measured once joined.
    ("itanium repeated parameter", "_Z1f" + _DOUBLED + _LAST * 4000),
    ("itanium repeated scope", "_Z1f30000" + "a" * 30000 + "NS_1aE" * 5000),
    ("itanium repeated template scope", "_Z1fI30000" + "a" * 30000 + "Ev" + "NT_1xE" * 5000),
    ("itanium repeated initialiser", "_Z1g" + _DOUBLED + "DTil" + f"cv{_LAST}_E" * 4000 + "EE"),
    # A Delphi `t` copies an earlier argument, here one of a few thousand qualifiers.
    ("delphi repeated argument", "@f$q" + "w" * 6000 + "i" + "t1" * 25000),
    # And each qualifier of a run was appended by copying everything before it.
    ("delphi qualifier run", "@f$q" + "w" * 65000 + "i"),
    # An MSVC digit is an earlier name or parameter again, whatever its length.
    ("msvc repeated scope", "?f@" + "A" * 30000 + "@" + "1" * 30000 + "@YAXXZ"),
    ("msvc repeated parameter", "?f@@YAXV" + "A" * 30000 + "@@" + "0" * 30000 + "@Z"),
    ("msvc repeated vftable base", "??_7" + "A" * 30000 + "@@6B" + "0@" * 16000 + "@"),
    # Each function type nested in another's parameters spelled a back-referenced
    # parameter again to measure it.
    (
        "msvc nested back-referenced parameters",
        "?f@"
        + "a" * 1500
        + "@@YAX"
        + "PA" * 40
        + "H"
        + "".join(f"P6AX{k}{k}{k}@Z" for k in range(6))
        + "P6AX" * 250
        + "6"
        + "@Z" * 251,
    ),
    # A Swift substitution repeated two hundred times, eight levels deep: a tree of a
    # few dozen nodes that spells out to 200**8 arrays.
    (
        "swift repeated substitutions",
        "$s4main1x" + "Say" * 9 + "SiG" + "".join(f"_A199{chr(67 + k)}tG" for k in range(8)) + "vp",
    ),
    # The same sharing under an opaque return type, which is looked for before printing.
    (
        "swift opaque return type",
        "$s4main3foo1a1b1c1d1eQrSaySiG_" + "".join(f"SayA2048{chr(72 + k)}G" for k in range(4)) + "tF",
    ),
    # And each declaration after the first opaque type walked the type it shares again.
    ("swift opaque return type shared", "$s4main3fooSayQr_" + "Si" * 3000 + "tGyF" + "AAACyF" * 3000),
    # A repeat count is bounded, but not how many of them a name may hold.
    ("swift repeat counts", "$s" + "S2048i" * 10000),
    # Each generic parameter looked for its pack marker among all of them.
    ("swift generic parameter markers", "$s1a1fyy" + "Rvz" * 21000 + "r" + "126_" * 100 + "lF"),
    # A constant-propagated payload is a whole mangled name, spelled wherever its node is.
    ("swift repeated payload", "$s3foo1fyyF55016$s3foo1fyyFTf3" + "n" * 55000 + "_nA400CTf3" + "pf" * 400 + "_n"),
    # A letter copies a word of an earlier identifier, however long the word is.
    ("swift word table", "$s" + "20000" + "a" * 20000 + "0" + "a" * 19999 + "A1xvp"),
    # g++ 2.x's `N<count>_<index>` repeats an earlier argument: a hundred million times here.
    ("gnuv2 repeated argument", "f__FiN99999999_0"),
    # And `n<count>_` the next one, under every `__` the reader tries as the separator.
    ("gnuv2 repeats under every separator", "__cdcln9867" * 80),
    # A template that claims a thousand million arguments, which were allocated up front.
    ("gnuv2 template argument count", "__ls__H999999999_1ZUl_R7ostreamRCt6smanip1ZX01_R7ostream"),
    # Nine `B`s per qualified name, each naming the qualified name before it.
    ("gnuv2 squangled names", "f__FQ2_1a1b" + "".join(f"Q9_{f'B{k}' * 9}" for k in (0, *range(3, 12)))),
    # A `T` inside a remembered type re-reads it, so each level reads the one below twice.
    ("gnuv2 remembered types", "f__Fi" + "".join(f"t1A2ZT{k}{'_' * (k > 9)}ZT{k}{'_' * (k > 9)}" for k in range(30))),
    # And `N` repeats an argument as long as the name allows.
    ("gnuv2 repeated long argument", "f__F30000" + "a" * 30000 + "N9999_0"),
    # `n<count>_` repeats the argument before it, and that copy was not charged for.
    ("gnuv2 squangled repeat", "f__F300" + "a" * 300 + "n16000_"),
    # Sixteen characters can spell a hundred, and the repeat was charged for the sixteen.
    ("gnuv2 repeated long spelling", "f__FCVPCVPCVPCVPCVJrN16380_0"),
    # Each dynamic initialiser probes the rest of the name to see whether it names data,
    # and is then read: unremembered, a hundred of them is 2**100 readings.
    ("msvc nested dynamic initialisers", "?" + "dtor$0@?0???__Eclog@nowide@" * 100),
    # A recorded type built over `T_` is read again for each argument after it, and empty
    # packs make it long to read and short to spell.
    ("itanium deferred re-reads", "_Z1fIi1AIT_" + "JE" * 2000 + "E" + "S2_" * 1000 + "E"),
    # Itanium substitution reuse, which can double the output every few bytes.
    ("itanium pointers", "_Z1f" + "P" * 40000 + "i"),
    # A pack expansion's pattern is read once per member of the pack, so nested
    # expansions cost the product of their arities: eight members and a pattern
    # seven expansions deep is eight million readings of sixty bytes of input.
    (
        "itanium nested pack expansions",
        "_Z1fIJ" + "i" * 8 + "EEv" + "Dp1AI" * 12 + "T_" + "E" * 12,
    ),
    # The same shape wide rather than deep.
    ("itanium wide pack expansion", "_Z1fIJ" + "i" * 2000 + "EEvDp1AIDp1AIT_EE"),
    # Two packs in one member pointer were spelled as every pair before the expansion
    # threw all but the diagonal away.
    ("itanium member pointer over two packs", "_Z1fIJ" + "i" * 2000 + "EEvDpMT_T_"),
    # An expansion was only measured once every member had been spelled.
    ("itanium wide expression expansion", "_Z1fIJ" + "i" * 5000 + "EEvDTcl1gspcv30000" + "a" * 30000 + "IT_Efp_EE"),
    # The tags of a constructor's class were looked for from every bracket in its name.
    ("itanium tagged class", "_Z1fIJ" + "i" * 100 + "EEvDpN24001" + "[abi:]" * 4000 + "xIT_EC1E"),
]


#: The ones whose cost was memory, measured as well as timed.
MEMORY_HUNGRY = {
    "d identifier back references",
    "d respelled back references",
    "itanium repeated parameter",
    "itanium repeated initialiser",
    "itanium member pointer over two packs",
    "itanium wide expression expansion",
    "itanium repeated scope",
    "itanium repeated template scope",
    "msvc repeated scope",
    "msvc repeated parameter",
    "gnuv2 squangled names",
    "msvc repeated vftable base",
    "objc apple method past max_input",
    "pascal name past max_input",
    "swift repeated substitutions",
    "swift word table",
}


@pytest.mark.parametrize(
    "bound",
    [{"max_depth": -1}, {"max_input": "64"}, {"max_output": None}, {"max_substitutions": 1.5}, {"max_depth": True}],
)
def test_a_bound_that_is_not_a_count_is_refused(bound):
    """It failed inside every parse instead, so `demangle()` handed every name back."""
    with pytest.raises(ValueError, match=f"{next(iter(bound))} must be a non-negative int"):
        Limits(**bound)


DECORATED_NAMES = ["_Z1fv@@GLIBCXX_3.4", "_Z1fv.cold", "_RNvC1a1b@@VERS_1.0", "f__Fi@@VERS_1.0"]


@pytest.mark.parametrize("mangled", DECORATED_NAMES)
@pytest.mark.parametrize("bound", ["max_input", "max_output"])
def test_a_suffix_counts_towards_the_bounds(mangled, bound):
    """The version suffix is cut off before the parser runs, and was then never counted."""
    limits = Limits(**{bound: 8})
    assert demangle.demangle(mangled, limits=limits) == mangled
    for strict in (demangle.demangle_strict, demangle.parse):
        with pytest.raises(demangle.LimitExceeded, match=bound[4:]):
            strict(mangled, limits=limits)


@pytest.mark.parametrize(
    "mangled",
    [
        "_Z1fv@\x1b[31m",
        "_Z1fv.\x1b[2J",
        "_ZN3fooE.cold\x7f",
        "_RNvC1a1b@\x1b[1m",
        "_Z3f\x1boov",
        "f__Fi@\n",
        # Written as escapes, and control characters only once decoded.
        "go:main.f%1b%5b31mX",
        "Java_a_b_0001b",
        "Java_a_b_00007",
        "$s4main004JbJbyyF",
        # C1, which a terminal reads as control too: `\x9b` is `ESC [`.
        "_RNvCu5_a_uba1f",
        "Java_a_b_0009bc",
        "foo__t2T11c155",
        "example.com/pkg%2e%c2%80.F",
        "XC2X80___mod_1",
        "$s4demo001_ayyF",
        "_TtC4demoX1a",
        # A bidirectional override, which reorders whatever is displayed after it.
        "example.com/pkg%2e%e2%80%ae.F",
        "Java_pkg_C_m_0202e",
        "XE2X80XAE___mod_1",
        "_RCu3zvg",
        "$s4demo003_zvgyyF",
        "_TtC4demoX3zvg",
    ],
)
def test_a_control_character_does_not_reach_the_output(mangled):
    """An identifier or a suffix is spelled as written, escape sequence and all."""
    assert demangle.demangle(mangled) == mangled
    for strict in (demangle.demangle_strict, demangle.parse):
        with pytest.raises(demangle.ParseError, match="control character"):
            strict(mangled)
    with pytest.raises(demangle.ParseError, match="control character"):
        demangle.demangle_type("004JbJb", language="swift")
    # Read all the same when nothing of the character is spelled.
    assert demangle.demangle("___block_descriptor_32_e5_v8\x01?0l") == "block descriptor"


def test_a_c1_byte_that_is_not_utf8_does_not_reach_the_output():
    """The bytes calls carry it as a lone surrogate, which then encodes back to the byte."""
    mangled = b"_Z1fv@\x9b[31m"
    assert demangle.demangleb(mangled) == mangled
    for strict in (demangle.demangleb_strict, demangle.parseb):
        with pytest.raises(demangle.ParseError, match="control character"):
            strict(mangled)
    assert demangle.demangleb(b"_Z1fv@\xe9t\xff") == b"f()@\xe9t\xff"


@pytest.mark.parametrize(
    ("scheme", "reader", "mangled"),
    [
        ("ada", "demangle_ada", "a__" * 30000 + "aP"),
        ("codewarrior", "demangle_codewarrior", "f__F" + "i" * 70000),
        ("d", "parse_d_symbol", "_D1aF" + "i" * 70000 + "Zv"),
        ("gnuv2", "demangle_gnuv2", "_vt." + "3foo." * 15000),
        ("go", "parse_go_symbol", "go:" + '"' * 70000),
        ("go", "unescape_path", "%41" * 30000),
        ("jni", "parse_jni_symbol", "Java_x" + "_" * 70000 + "a__I"),
        ("nim", "parse_nim_symbol", "ab_" * 30000 + "__mod_1"),
        ("pascal", "parse_pascal_symbol", "U_$$_F" + "$a" * 40000),
        ("swift", "demangle_old_symbol", "_TF1a1fT" + "Si" * 40000 + "_T_"),
        ("swift", "demangle_symbol", "$s" + "Si" * 40000 + "D"),
        ("swift", "demangle_type", "Si" * 40000),
    ],
)
def test_a_schemes_own_reader_keeps_to_max_input(scheme, reader, mangled):
    """These are exported, and were bounded only when the plugin called them."""
    import importlib

    read = getattr(importlib.import_module(f"demangle.schemes.{scheme}"), reader)
    with pytest.raises(demangle.LimitExceeded, match="input length"):
        read(mangled)


def test_a_schemes_own_reader_is_given_the_callers_max_input():
    """A caller who raises the bound raises it for the reader behind the plugin too."""
    raised = Limits(max_input=1 << 20, max_output=1 << 20)
    for language, mangled in {
        "codewarrior": "f__F" + "i" * 70000,
        "d": "_D1aF" + "i" * 70000 + "Zv",
        "gnuv2": "_vt." + "3foo." * 15000,
        "nim": "ab" * 40000 + "__mod_1",
        "swift": "$s" + "Si" * 40000 + "D",
    }.items():
        with pytest.raises(demangle.LimitExceeded, match="input length"):
            demangle.demangle_strict(mangled, language=language)
        assert demangle.demangle_strict(mangled, language=language, limits=raised)


def test_a_symbolic_name_past_max_input_is_not_read():
    from demangle.schemes.swift import demangle_symbolic

    assert demangle_symbolic(b"Si" * 40000) is None


def test_codewarrior_reads_a_long_list_without_copying_it_over_and_over():
    """PyPy copies a string each time it grows, where CPython adds to it in place."""
    for parameters in ("V" * 65000 + "i", "PC" * 32000 + "i"):
        started = time.perf_counter()
        with pytest.raises(demangle.LimitExceeded, match="output length"):
            demangle.demangle_strict("f__F" + parameters, language="codewarrior")
        assert time.perf_counter() - started < 2.0


def test_gnuv2_reads_a_long_count_in_linear_time():
    """A multi-digit count ends in `_`, and its value was built up a digit at a time over
    the whole run, quadratic in its length."""
    started = time.perf_counter()
    with pytest.raises(demangle.DemanglingError):
        demangle.demangle_strict("foo__FiN" + "1" * 200000, language="gnuv2", limits=demangle.RELAXED_LIMITS)
    assert time.perf_counter() - started < 2.0


def test_d_keeps_the_callers_bounds():
    """`_Dmain` returned before either length was looked at, and only the substitution
    bound was handed to the parser."""
    for bound in ("max_input", "max_output"):
        with pytest.raises(demangle.LimitExceeded, match=bound[4:]):
            demangle.demangle_strict("_Dmain", limits=Limits(**{bound: 2}))
    # The Mach-O underscore is part of the name the bound is about.
    with pytest.raises(demangle.LimitExceeded, match="input length"):
        demangle.demangle_strict("__Dmain", limits=Limits(max_input=6))
    deep = "_D3foo1fF" + "P" * 200 + "iZv"
    assert demangle.demangle_strict(deep).startswith("foo.f(int*")
    with pytest.raises(demangle.LimitExceeded, match="recursion depth limit of 8"):
        demangle.demangle_strict(deep, limits=Limits(max_depth=8))
    with pytest.raises(demangle.LimitExceeded, match="output length limit of 12"):
        demangle.demangle_strict("_D3foo1fFAAAAiZv", limits=Limits(max_output=12))


def test_ds_own_reader_bounds_the_text_it_returns():
    from demangle.core.errors import ReadError
    from demangle.schemes.d import parse_d_symbol

    assert parse_d_symbol("_D1aF" + "i" * 20 + "Zv", max_output=102).text == "a(" + ", ".join(["int"] * 20) + ")"
    with pytest.raises(ReadError):
        parse_d_symbol("_D1aF" + "i" * 21 + "Zv", max_output=102)


@pytest.mark.parametrize(
    "deep",
    ["_Z" + "Z" * 20 + "1fv" + "E1gv" * 20, "_Z" + "Z1fvE" * 20 + "1gv"],
    ids=["enclosing-function", "entity"],
)
def test_itanium_local_names_count_toward_max_depth(deep):
    """Types and scopes did, and a name local to a name local to a name did not."""
    assert demangle.demangle_strict(deep).endswith("::g()")
    with pytest.raises(demangle.LimitExceeded, match="recursion depth limit of 8"):
        demangle.demangle_strict(deep, limits=Limits(max_depth=8))


@pytest.mark.parametrize(
    "deep",
    [
        "_Z1f" + "U1a" * 20 + "i",
        "_Z1fI" + "J" * 20 + "i" + "E" * 20 + "Evv",
        "_Z1f" + "Ua9enable_ifIL_Z1f" * 20 + "v" + "EEv" * 20,
    ],
    ids=["vendor-qualifiers", "packs", "enable-if"],
)
def test_itanium_nesting_outside_a_type_counts_toward_max_depth(deep):
    """A qualifier on a qualifier, a pack in a pack, and a function a condition names."""
    demangle.demangle_strict(deep)
    with pytest.raises(demangle.LimitExceeded, match="recursion depth limit of 8"):
        demangle.demangle_strict(deep, limits=Limits(max_depth=8))


@pytest.mark.parametrize(
    ("mangled", "max_output"),
    [
        ("_Z1fIJ" + "i" * 100 + "EEvDp" + "R" * 70 + "T_", 1200),
        ("_Z1f100" + "a" * 100 + "P" * 200 + "S_", 1000),
        ("_Z1f100" + "a" * 100 + "DTsr" * 60 + "S_" + "1aE" * 60, 1000),
        ("_ZW100" + "a" * 100 + "W1b" * 200 + "1fv", 1000),
        ("_Z1fI1AIJEE" + "i" * 300 + "Ev" + "NcviIiEE" * 30, 2200),
        ("??$f@V" + "a" * 200 + "@@" + "$MPBV1@00" * 200 + "@@YAXXZ", 1000),
    ],
    ids=[
        "itanium-modifiers-over-a-pack",
        "itanium-pointers-to-a-back-reference",
        "itanium-decltypes-over-a-back-reference",
        "itanium-module-prefixes",
        "itanium-conversion-operators",
        "msvc-auto-argument-types",
    ],
)
def test_work_that_leaves_no_text_is_charged(mangled, max_output):
    """The name is short and so is what it prints, which was all that was measured."""
    with pytest.raises(demangle.LimitExceeded, match="output length"):
        demangle.demangle_strict(mangled, limits=Limits(max_output=max_output))
    assert len(demangle.demangle_strict(mangled)) <= max_output


class _CountingBuilder:
    """The text builder, counting how often the parser turns to it."""

    def __init__(self):
        self.calls = 0

    def __getattr__(self, name):
        self.calls += 1
        return getattr(SPELLING_BUILDER, name)


@pytest.mark.parametrize("rest", ["Dp1BIT_E" * 300, "i" * 60000], ids=["expansions", "text"])
def test_every_reading_of_a_name_shares_its_budget(rest):
    """One that can't be read is tried again under each numbering rule that could fit it,
    and each try could spend as much as the first: seven times the work here."""

    def work(constraint, parameters):
        builder = _CountingBuilder()
        with pytest.raises(demangle.DemanglingError, match="refers past"):
            parse_itanium(f"_Z1fIJ{'1a' * 100}E{constraint}Ev{parameters}{rest}SZZZZ_", builder)
        return builder.calls

    assert work("Tk1CIiEi", "2DaN1a1bMUlvE_E1BIXadL_ZN1BCI21AEiEEE") < 4 * work("", "")


@pytest.mark.parametrize(
    "deep",
    ["_D" + "__T" * 20 + "1a" + "Z" * 20 + "v", "_D__T1fVAi" + "A1" * 20 + "i1Z1av"],
    ids=["template-instance", "array-literal"],
)
def test_d_nesting_outside_a_type_counts_toward_max_depth(deep):
    """Only types counted, so a template instance or a literal nested in a name read as
    deep as the stack let it, whatever `max_depth` said."""
    assert demangle.demangle_strict(deep, language="d")
    with pytest.raises(demangle.LimitExceeded, match="recursion depth limit of 8"):
        demangle.demangle_strict(deep, language="d", limits=Limits(max_depth=8))


def test_d_types_nest_as_deep_as_max_depth_allows():
    """A private ceiling of 200 refused deeper types as unreadable, whatever bound the
    caller set."""
    deep = "_D3foo1fF" + "P" * 230 + "iZv"
    assert demangle.demangle_strict(deep).startswith("foo.f(int" + "*" * 230)
    with pytest.raises(demangle.LimitExceeded, match="recursion depth limit of 200"):
        demangle.demangle_strict(deep, limits=Limits(max_depth=200))


@pytest.mark.parametrize("language", ["gnuv2", "codewarrior"])
def test_unmarked_schemes_keep_the_callers_max_depth(language):
    """Both had a private ceiling of 200 instead, refused as unreadable."""
    deep = "f__F" + "PF" * 20 + "i" + "_v" * 20
    assert demangle.demangle_strict(deep, language=language).startswith("f(void (*)(")
    assert demangle.detect(deep) == "gnuv2"
    with pytest.raises(demangle.LimitExceeded, match="recursion depth limit of 8"):
        demangle.demangle_strict(deep, language=language, limits=Limits(max_depth=8))


def test_a_name_detection_read_is_held_to_a_tighter_max_depth():
    """`detect` reads under the defaults and hands its reading on; a caller with a lower
    bound gets the name read again under it."""
    deep = "f__F" + "PF" * 20 + "i" + "_v" * 20
    with pytest.raises(demangle.LimitExceeded, match="recursion depth limit of 8"):
        demangle.demangle_strict(deep, limits=Limits(max_depth=8))


def test_a_swift_name_is_held_to_max_depth():
    """The demangler never recursed, so `max_depth` bound nothing short of the stack."""
    deep = "$s1a1fyySi" + "Sg" * 40 + "F"
    assert demangle.demangle_strict(deep) == "a.f(Swift.Int" + "?" * 40 + ") -> ()"
    tight = Limits(max_depth=16)
    with pytest.raises(demangle.LimitExceeded, match="recursion depth limit of 16"):
        demangle.demangle_strict(deep, limits=tight)
    with pytest.raises(demangle.LimitExceeded, match="recursion depth limit of 16"):
        demangle.parse(deep, limits=tight)
    assert demangle.demangle(deep, limits=tight) == deep


@pytest.mark.skipif(sys.implementation.name != "cpython", reason="PyPy's stack check is not the recursion limit")
def test_a_swift_name_too_deep_to_spell_reports_the_depth():
    """The printer recurses where the demangler does not, and running out of stack
    there came back as "not a name this reads"."""
    deep = "$s1a1fyySi" + "Sg" * 400 + "F"
    unbounded = Limits(max_depth=1 << 20)
    previous = sys.getrecursionlimit()
    sys.setrecursionlimit(300)
    try:
        with pytest.raises(demangle.LimitExceeded, match="recursion depth"):
            demangle.demangle_strict(deep, limits=unbounded)
        with pytest.raises(demangle.LimitExceeded, match="recursion depth"):
            demangle.parse(deep, limits=unbounded)
        assert demangle.demangle(deep, limits=unbounded) == deep
    finally:
        sys.setrecursionlimit(previous)


class TestBoundsAreEnforcedWhileWorking:
    """A bound stops the work rather than describing it afterwards.

    Each case is a denial-of-service shape and must be answered within the limit. The
    numbers are wide on purpose -- this is a test of asymptotics, not of one machine's
    speed.
    """

    @pytest.mark.parametrize(("name", "mangled"), HOSTILE_NAMES, ids=[label for label, _ in HOSTILE_NAMES])
    def test_a_hostile_name_is_answered_promptly(self, name, mangled):
        started = time.perf_counter()
        result = demangle.demangle(mangled)
        elapsed = time.perf_counter() - started
        assert elapsed < 2.0, f"{name} took {elapsed:.1f}s"
        assert isinstance(result, str)

    @pytest.mark.skipif(sys.implementation.name != "cpython", reason="tracemalloc is CPython's")
    @pytest.mark.parametrize("name", sorted(MEMORY_HUNGRY))
    def test_a_hostile_name_is_answered_in_little_memory(self, name):
        """Refusing a name after building what it asks for is no bound on memory."""
        import tracemalloc

        mangled = dict(HOSTILE_NAMES)[name]
        demangle.cache_clear()
        tracemalloc.start()
        try:
            demangle.demangle(mangled)
            with contextlib.suppress(demangle.DemanglingError):
                demangle.parse(mangled)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        assert peak < 64 << 20, f"{name} peaked at {peak >> 20} MB"

    def test_a_block_invocation_is_held_to_the_output_bound(self):
        """It returned before the check every other Itanium name passes."""
        mangled = "____Z1fN30000" + "a" * 30000 + "1bE" + "S0_" * 5 + "_block_invoke"
        with pytest.raises(demangle.LimitExceeded):
            demangle.demangle_strict(mangled)

    def test_a_rust_tree_reads_back_references_promptly(self):
        """Building a tree keeps no memo, so each `B` reads its target again: here an impl
        path of 25K that prints as three characters, read 13K times."""
        mangled = "_RINvC1a1fTMs_IC1a" + "h" * 25000 + "Eh" + "B8_" * 13000 + "EE"
        started = time.perf_counter()
        with pytest.raises(demangle.LimitExceeded):
            demangle.parse(mangled)
        assert time.perf_counter() - started < 2.0

    def test_an_itanium_tree_binds_a_pack_promptly(self):
        """Each member of an expansion bound the pack again, which spelled all of it to see
        whether it was empty: free as text, a walk of every member as a tree."""
        mangled = "_ZSt12construct_atIcJRKc" + "c" * 8000 + "EEDTgsnwcvPvLi0E_T_pispcl7declvalIT0_EEEEPS3_DpOS4_"
        started = time.perf_counter()
        with contextlib.suppress(demangle.DemanglingError):
            demangle.parse(mangled)
        assert time.perf_counter() - started < 2.0

    def test_a_deeply_nested_msvc_name_reports_the_bound_it_hit(self):
        """It says which bound was hit, not that the name is unreadable."""
        with pytest.raises(demangle.LimitExceeded):
            demangle.demangle_strict("?f@@YAX" + "PA" * 5000 + "H@Z")

    def test_an_msvc_symbol_nested_in_a_template_argument_keeps_the_callers_bound(self):
        """A parser spun up for a nested symbol must run with the caller's limits, or a
        tight `max_depth` could be dodged by putting the deep part in a template argument."""
        nested = "?g@@YAXPAPAPAPAPAPAH@Z"
        tight = Limits(max_depth=5)
        with pytest.raises(demangle.LimitExceeded):
            demangle.demangle_strict(nested, language="msvc", limits=tight)
        with pytest.raises(demangle.LimitExceeded):
            demangle.demangle_strict(f"??$f@H$1{nested}@@YAXXZ", language="msvc", limits=tight)
        assert demangle.demangle_strict(f"??$f@H$1{nested}@@YAXXZ", language="msvc").startswith("void __cdecl f<")

    def test_an_msvc_md5_name_is_held_to_max_output(self):
        """Every path goes through the length check, the hashed one included."""
        with pytest.raises(demangle.LimitExceeded):
            demangle.demangle_strict("??@" + "A" * 1000 + "@", language="msvc", limits=Limits(max_output=10))

    def test_an_msvc_array_with_a_thousand_extents_reports_the_bound_it_hit(self):
        """`DOI@` is a count of 1000, and each extent nests, so it needs a depth check:
        without one it is a `RecursionError`, swallowed into a `ParseError` that calls
        the name unreadable."""
        with pytest.raises(demangle.LimitExceeded):
            demangle.demangle_strict("?arr@@3QAYDOI@" + "1" * 1000 + "HB", language="msvc")

    def test_nested_itanium_packs_parse_promptly(self):
        """Each level of g++'s `I` argument pack was spelled to see whether it was empty,
        and summed its spliced members again, so a tree cost the depth times the width."""
        started = time.perf_counter()
        with pytest.raises(demangle.LimitExceeded):
            demangle.parse("_Z1fI" + "I" * 250 + "i" * 60000 + "E" * 251 + "vv")
        assert time.perf_counter() - started < 2.0

    def test_a_long_gnuv2_virtual_table_reads_promptly(self):
        """Only asked for by name: nothing detects `_vt$` as g++ 2.x."""
        started = time.perf_counter()
        spelled = demangle.demangle_strict("_vt$" + "1a" * 30000, language="gnuv2")
        assert time.perf_counter() - started < 2.0
        assert spelled == "a" * 30000 + " virtual table"

    def test_a_long_delphi_closure_run_reads_promptly(self):
        """Each `__closure` was appended by copying the spelling so far, and a non-ASCII
        name makes each copy four times the work."""
        mangled = "@\U0001f600$q" + "yf" * 32700 + "i"
        started = time.perf_counter()
        with pytest.raises(demangle.LimitExceeded):
            demangle.demangle_strict(mangled, language="delphi")
        assert time.perf_counter() - started < 2.0

    def test_a_long_delphi_length_prefix_reads_promptly(self):
        """It was summed digit by digit into an integer as long as the run."""
        mangled = "@f$q" + "1" * 1_000_000
        started = time.perf_counter()
        with pytest.raises(demangle.NotMangledError, match="truncated class name"):
            demangle.demangle_strict(mangled, language="delphi", limits=demangle.RELAXED_LIMITS)
        assert time.perf_counter() - started < 2.0

    def test_a_long_gnuv2_qualifier_run_reads_promptly(self):
        """Each qualifier was prepended to the declarator on its own."""
        mangled = "f__F" + "CV" * 64000 + "i"
        started = time.perf_counter()
        spelled = demangle.demangle_strict(mangled, language="gnuv2", limits=demangle.RELAXED_LIMITS)
        assert time.perf_counter() - started < 2.0
        assert spelled == "f(int " + "volatile const " * 63999 + "volatile const)"

    def test_a_long_gnuv2_argument_list_reads_promptly(self):
        """Each argument was appended to the declaration on its own."""
        mangled = "f__F" + "CVUx" * 16000
        started = time.perf_counter()
        spelled = demangle.demangle_strict(mangled, language="gnuv2", limits=demangle.RELAXED_LIMITS)
        assert time.perf_counter() - started < 2.0
        assert spelled == "f(" + ", ".join(["unsigned long long volatile const"] * 16000) + ")"

    def test_a_long_gnuv2_sign_run_reads_promptly(self):
        """So was each `unsigned`, `signed` or `__complex` of a run."""
        mangled = "f__F" + "JSU" * 20000 + "i"
        started = time.perf_counter()
        spelled = demangle.demangle_strict(mangled, language="gnuv2", limits=demangle.RELAXED_LIMITS)
        assert time.perf_counter() - started < 2.0
        assert spelled == "f(" + "__complex signed unsigned " * 20000 + "int)"

    @pytest.mark.skipif(sys.implementation.name != "cpython", reason="tracemalloc is CPython's")
    def test_a_long_gnuv2_qualified_name_reads_in_little_memory(self):
        """Each component remembered a copy of the qualified name so far."""
        import tracemalloc

        mangled = "f__FQ_20000_" + "1a" * 20000
        tracemalloc.start()
        try:
            assert demangle.demangle(mangled, language="gnuv2") == mangled
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        assert peak < 64 << 20, f"peaked at {peak >> 20} MB"

    @pytest.mark.skipif(sys.implementation.name != "cpython", reason="tracemalloc is CPython's")
    def test_a_long_word_that_is_not_ascii_is_scanned_in_little_memory(self):
        """The scan kept a place to return to at each character."""
        import tracemalloc

        text = "é_" * 500_000
        tracemalloc.start()
        try:
            assert demangle.demangle_text(text) == text
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        assert peak < 16 << 20, f"peaked at {peak >> 20} MB"


class TestNothingEverAnswersWithNothing:
    """`demangle()` returns the spelling or the name. The empty string is neither.

    `_RCCC` must not return `""`, which would have a tool label a function with a blank.
    """

    @pytest.mark.parametrize(
        "mangled",
        ["_RCCC", "_RCCCC", "_RC", "_RCC", "_R", "_Z", "?", "$s", "_D", "@", "-[", "_i_"],
    )
    def test_a_short_ill_formed_name_comes_back_whole(self, mangled):
        assert demangle.demangle(mangled) == mangled

    def test_no_corpus_name_demangles_to_nothing(self):
        for corpus in CORPUS_FOR.values():
            for mangled, _ in load_corpus(corpus)[:500]:
                if mangled:
                    assert demangle.demangle(mangled) != ""


class TestTheCacheIsKeyedOnWhatChangesTheAnswer:
    """A cache that serves one caller another caller's spelling is worse than none."""

    NAME = "_ZNSt6vectorIiSaIiEE9push_backERKi"

    def test_two_styles_with_the_same_name_do_not_collide(self):
        """The key is not `style.name` alone, because a caller may pass a `Style` object."""
        llvm_ish = Style(name="house", spelling_builder=SPELLING_BUILDER)
        gnu_ish = Style(
            name="house",
            spelling_builder=LEGACY_SPELLING_BUILDER,
            language_options={"itanium": GNU_OPTIONS},
        )
        assert demangle.demangle(self.NAME, style=llvm_ish) != demangle.demangle(self.NAME, style=gnu_ish)

    def test_registering_a_style_invalidates_what_was_cached_under_it(self):
        """Replacing `llvm` must not leave every name demangled beforehand answering the
        old way."""
        before = demangle.demangle(self.NAME)
        replacement = Style(
            name="cache-probe",
            spelling_builder=SPELLING_BUILDER,
        )
        demangle.register_style(replacement)
        try:
            first = demangle.demangle(self.NAME, style="cache-probe")
            demangle.register_style(
                Style(
                    name="cache-probe",
                    spelling_builder=LEGACY_SPELLING_BUILDER,
                    language_options={"itanium": GNU_OPTIONS},
                )
            )
            assert demangle.demangle(self.NAME, style="cache-probe") != first
            assert demangle.demangle(self.NAME) == before
        finally:
            # Taken back out, or `--list-styles` in a later test file sees it.
            from demangle.core.style import _STYLES

            if _STYLES is not None:
                _STYLES.pop("cache-probe", None)
            demangle.cache_clear()

    def test_limits_are_part_of_the_key(self):
        """Tight limits from one caller must not poison the entry for the next."""
        tight = Limits(max_output=8)
        assert demangle.demangle(self.NAME, limits=tight) == self.NAME
        assert demangle.demangle(self.NAME) != self.NAME


def _on_a_deep_stack(work):
    """Run `work` where the interpreter's stack is not the binding bound.

    A level of nesting costs several frames, so at CPython's default recursion limit
    the stack may give out before `max_depth` does, and by how much depends on how deep
    the caller already was. Raising it makes `max_depth` the bound a test observes.
    """
    import sys
    import threading

    seen = []
    previous_limit = sys.getrecursionlimit()
    previous_size = threading.stack_size(128 << 20)
    try:
        sys.setrecursionlimit(100_000)
        thread = threading.Thread(target=lambda: seen.append(work()))
        thread.start()
        thread.join()
    finally:
        threading.stack_size(previous_size)
        sys.setrecursionlimit(previous_limit)
    assert len(seen) == 1, "the work raised"
    return seen[0]


def _ran_the_stack_out(error):
    """Whether a `RecursionError` is anywhere in what led to `error`."""
    while error is not None:
        if isinstance(error, RecursionError):
            return True
        error = error.__cause__ or error.__context__
    return False


class TestMsvcNestingFollowsMaxDepth:
    """MSVC reads as deep as `max_depth` says, as Itanium does.

    A private ceiling of 64 under the caller's bound would stop `RELAXED_LIMITS` reading
    a name one level deeper than `DEFAULT_LIMITS`, and a caller who raised the bound
    would be told a figure it had not set. When the interpreter's stack gives out first
    the name is refused the same way, as the bound in force.
    """

    DEFAULT = demangle.DEFAULT_LIMITS.max_depth

    @staticmethod
    def pointers(levels):
        return "?f@@YAX" + "PA" * levels + "H@Z"

    def _bound_reported(self, mangled, limits):
        with pytest.raises(demangle.LimitExceeded) as caught:
            demangle.demangle_strict(mangled, language="msvc", limits=limits)
        return caught.value.limit_value

    def test_nesting_just_under_the_default_is_read(self):
        # `f` and the pointee take the level the last pointer would need.
        spelled = _on_a_deep_stack(lambda: demangle.demangle_strict(self.pointers(self.DEFAULT - 1)))
        assert spelled.endswith("int " + "*" * (self.DEFAULT - 1) + ")")

    def test_nesting_just_over_the_default_is_refused_as_the_default(self):
        assert _on_a_deep_stack(lambda: self._bound_reported(self.pointers(self.DEFAULT), demangle.DEFAULT_LIMITS)) == (
            self.DEFAULT
        )
        assert demangle.demangle(self.pointers(self.DEFAULT)) == self.pointers(self.DEFAULT)

    def test_a_name_past_the_default_reads_under_relaxed_limits(self):
        deep = self.pointers(300)

        def both():
            return (
                self._bound_reported(deep, demangle.DEFAULT_LIMITS),
                demangle.demangle_strict(deep, limits=demangle.RELAXED_LIMITS),
            )

        refused, spelled = _on_a_deep_stack(both)
        assert refused == self.DEFAULT
        assert spelled.endswith("int " + "*" * 300 + ")")

    @pytest.mark.parametrize("asked", [8, 16, 64, 2048])
    def test_a_caller_is_told_its_own_figure(self, asked):
        mangled = self.pointers(asked + 10)
        limits = replace(demangle.RELAXED_LIMITS, max_depth=asked)
        assert _on_a_deep_stack(lambda: self._bound_reported(mangled, limits)) == asked

    @pytest.mark.parametrize(
        "mangled",
        [
            "?f@@YAX" + "PA" * 4000 + "H@Z",
            "?f@@YAX" + "P6AX" * 4000 + "H" + "@Z" * 4000 + "@Z",
            "?f@@YAX" + "V?$A@" * 4000 + "H" + "@@" * 4000 + "@Z",
            # nested symbols and local scopes recurse through names, never through a type
            "??$f@$1" * 4000 + "?x@@3HA" + "@@YAXXZ" * 4000,
            "?g@?1?" * 4000 + "?f@@YAXXZ" + "@YAXXZ" * 4000,
        ],
        ids=["pointer", "function-pointer", "template", "address-argument", "local-scope"],
    )
    def test_nesting_past_the_interpreters_stack_is_refused_cleanly(self, mangled):
        """At the default recursion limit these outrun the stack well before 2048 levels."""
        with pytest.raises(demangle.LimitExceeded) as caught:
            demangle.demangle_strict(mangled, language="msvc", limits=demangle.RELAXED_LIMITS)
        assert caught.value.limit_name == "recursion depth"
        with pytest.raises(demangle.LimitExceeded):
            demangle.parse(mangled, language="msvc", limits=demangle.RELAXED_LIMITS)
        assert demangle.demangle(mangled, limits=demangle.RELAXED_LIMITS) == mangled

    def test_a_type_past_the_interpreters_stack_is_refused_cleanly(self):
        encoding = "PA" * 4000 + "H"
        for mangled, call in ((encoding, demangle.demangle_type), ("." + encoding, demangle.demangle_strict)):
            with pytest.raises(demangle.LimitExceeded):
                call(mangled, language="msvc", limits=demangle.RELAXED_LIMITS)

    @pytest.mark.parametrize(
        "mangled",
        ["?f@@YAX" + "PA" * 4000 + "H@Z", "??$f@$1" * 4000 + "?x@@3HA" + "@@YAXXZ" * 4000],
        ids=["through-a-type", "through-a-name"],
    )
    def test_a_stack_nearly_out_is_refused_as_the_bound(self, monkeypatch, mangled):
        """Where the interpreter says its stack is nearly out, the parse stops there.

        PyPy says so, and is the interpreter that needs it: out of stack while a nested
        name copies the rest of itself, it can abort the process rather than raise. The
        check is made at each new depth, and is reported as the bound in force.
        """
        from demangle.schemes.msvc import _parser

        asked = []

        def nearly_out():
            asked.append(1)
            return len(asked) > 20

        monkeypatch.setattr(_parser, "_stack_almost_full", nearly_out)
        demangle.cache_clear()
        with pytest.raises(demangle.LimitExceeded) as caught:
            demangle.demangle_strict(mangled, language="msvc", limits=demangle.RELAXED_LIMITS)
        assert caught.value.limit_name == "recursion depth"
        assert caught.value.limit_value == demangle.RELAXED_LIMITS.max_depth
        assert not _ran_the_stack_out(caught.value)
        assert len(asked) == 21

    @pytest.mark.skipif(sys.implementation.name != "pypy", reason="the stack check is PyPy's")
    @pytest.mark.parametrize(
        "mangled",
        [
            "?f@@YAX" + "PA" * 4000 + "H@Z",
            "?f@@YAX" + "V?$A@" * 4000 + "H" + "@@" * 4000 + "@Z",
            "??$f@$1" * 4000 + "?x@@3HA" + "@@YAXXZ" * 4000,
            "?g@?1?" * 4000 + "?f@@YAXXZ" + "@YAXXZ" * 4000,
        ],
        ids=["pointer", "template", "address-argument", "local-scope"],
    )
    def test_on_pypy_the_stack_is_never_run_out(self, mangled):
        with pytest.raises(demangle.LimitExceeded) as caught:
            demangle.demangle_strict(mangled, language="msvc", limits=demangle.RELAXED_LIMITS)
        assert not _ran_the_stack_out(caught.value)


class TestDepthExhaustionIsReportedAsABound:
    """Two ceilings govern nesting, and both mean the same thing about the name.

    `max_depth` is one. The interpreter's own recursion limit is the other. At
    `DEFAULT_LIMITS` `max_depth` binds first: an Itanium name of nested templates is
    refused at 128 levels, each costing two of the 256. The interpreter's limit binds
    only when `max_depth` is raised past what the stack can hold -- a production costs
    several Python frames, so at CPython's default recursion limit the same name gives
    out around 141 levels under `RELAXED_LIMITS`, whose `max_depth` of 2048 would allow
    1024. Which binds depends on the shape of the name and on how deep the caller's
    stack already was.

    Both arrive as `LimitExceeded`, not one of them as
    `ParseError: itanium parser failed: RecursionError(...)`, which reads as a defect in
    the parser rather than a bound doing its job.

    The nesting below is deeper than the *limit in force*, and that matters rather than
    being belt and braces. A name 400 deep is under `RELAXED_LIMITS`' `max_depth` of
    2048, so on CPython the only thing stopping it would be the interpreter's stack --
    and on PyPy, whose stack is far deeper, nothing would stop it at all and the name
    would parse. Deriving the count from `max_depth` tests the bound this asserts the
    existence of, on any interpreter, and cannot drift if the limit is retuned.
    """

    #: Each of these repeats costs more than one level, so repeating a production
    #: `max_depth` times is comfortably past the ceiling on every scheme here.
    DEEPER_THAN_THE_LIMIT = demangle.RELAXED_LIMITS.max_depth

    @pytest.mark.parametrize(
        "mangled",
        [
            "_Z1f" + "1XI" * DEEPER_THAN_THE_LIMIT + "i" + "E" * DEEPER_THAN_THE_LIMIT,
            # `-(-(-fp))`: nested expressions both references read (unlike nested `DT`).
            "_Z1fDT" + "ng" * DEEPER_THAN_THE_LIMIT + "fp_" + "Ev",
            "_Z1f" + "PF" * DEEPER_THAN_THE_LIMIT + "i" + "E" * DEEPER_THAN_THE_LIMIT,
            "?f@@YAX" + "PA" * DEEPER_THAN_THE_LIMIT + "H@Z",
        ],
    )
    def test_a_name_too_deep_to_follow_says_so(self, mangled):
        with pytest.raises(demangle.LimitExceeded):
            demangle.demangle_strict(mangled, limits=demangle.RELAXED_LIMITS)

    def test_and_demangle_still_answers(self):
        # 400 is past the *default* `max_depth` of 256; the bound must come back as the
        # name unchanged, not as an exception.
        deep = "_Z1f" + "1XI" * 400 + "i" + "E" * 400
        assert demangle.demangle(deep) == deep


class TestALimitRefusesRatherThanTruncates:
    """A bound must end the reading, not hand the name to a laxer scheme.

    `demangle()` tries the schemes that claim a name in priority order and moves on when
    one fails. A `LimitExceeded` is not one of those failures, and it is a different
    statement: the scheme *did* claim the name and then ran out of the budget the caller
    set. Offering the same text on is how an Itanium name that spends more substitutions
    than a tightened budget allows would come back as a declaration built by the
    pre-Itanium scheme out of the mangling itself.

    Nine corpus names would do this: tighten each bound in turn over the libstdc++ and
    libiberty pre-Itanium corpora and ask which come back *different* rather than
    refused. A caller who lowers a limit is defending against hostile input, which is
    the last place to start guessing.
    """

    #: An Itanium name whose trailing `__i` the pre-Itanium schemes will read as a
    #: parameter list once Itanium gives up on it.
    OVERSPENT = "_ZN11Expressions2f2ILi1EEEvPApsT__i"

    #: An MSVC RTTI type descriptor, which reaches the scheme by a branch of its own.
    DESCRIPTOR = ".?AV?$vector@HV?$allocator@H@std@@@std@@"

    def test_the_name_comes_back_whole_rather_than_read_by_another_scheme(self):
        tight = replace(demangle.RELAXED_LIMITS, max_substitutions=2)
        assert demangle.demangle(self.OVERSPENT, limits=tight) == self.OVERSPENT
        # The pre-Itanium misreading, which must never become the answer.
        assert demangle.demangle(self.OVERSPENT, language="gnuv2") == "_ZN11Expressions2f2ILi1EEEvPApsT(int)"

    @pytest.mark.parametrize("entry", ["demangle_strict", "parse"])
    def test_the_strict_paths_report_the_bound(self, entry):
        tight = replace(demangle.RELAXED_LIMITS, max_substitutions=2)
        with pytest.raises(demangle.LimitExceeded):
            getattr(demangle, entry)(self.OVERSPENT, limits=tight)

    def test_a_relaxed_budget_still_reads_it(self):
        assert demangle.demangle(self.OVERSPENT, limits=demangle.RELAXED_LIMITS) == (
            "void Expressions::f2<1>(int (*) [+1])"
        )

    @pytest.mark.parametrize(("field", "value"), [("max_depth", 4), ("max_output", 8)])
    def test_a_type_descriptor_reports_the_bound_as_one(self, field, value):
        """The descriptor branch must not leak `_LimitHit`.

        Wrapped by `api` in the arm meant for a plugin with a defect, it would tell a
        caller who lowered a bound `msvc parser failed: _LimitHit('recursion depth')` --
        the wrong type, and a message accusing this library of a bug for doing what was
        asked.
        """
        limits = replace(demangle.RELAXED_LIMITS, **{field: value})
        with pytest.raises(demangle.LimitExceeded):
            demangle.demangle_strict(self.DESCRIPTOR, limits=limits)
        assert demangle.demangle_strict(self.DESCRIPTOR) == (
            "class std::vector<int, class std::allocator<int>> `RTTI Type Descriptor Name'"
        )

    @pytest.mark.sweep
    def test_no_corpus_name_answers_differently_under_a_tighter_bound(self, subtests):
        """The property that finds them, over the libstdc++ and pre-Itanium corpora."""
        names = [
            mangled for corpus in ("itanium-libstdcxx.txt", "gnuv2-libiberty.txt") for mangled, _ in load_corpus(corpus)
        ]
        for field, value in (("max_depth", 8), ("max_output", 32), ("max_substitutions", 4)):
            with subtests.test(field=field):
                changed = []
                for name in names:
                    try:
                        want = demangle.demangle_strict(name, limits=demangle.RELAXED_LIMITS)
                    except demangle.DemanglingError:
                        continue
                    try:
                        got = demangle.demangle_strict(name, limits=replace(demangle.RELAXED_LIMITS, **{field: value}))
                    except demangle.LimitExceeded:
                        continue
                    except demangle.DemanglingError:
                        continue
                    if got != want:
                        changed.append(name)
                assert changed == []
