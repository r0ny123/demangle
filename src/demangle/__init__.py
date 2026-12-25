"""demangle -- read mangled symbol names, in pure Python.

    >>> import demangle
    >>> demangle.demangle("_ZNSt6vectorIiSaIiEE9push_backERKi")
    'std::vector<int, std::allocator<int>>::push_back(int const&)'
    >>> demangle.demangle("?f@@YAXH@Z")
    'void __cdecl f(int)'
    >>> demangle.detect("_RNvC6_123foo3bar")
    'rust'

No dependencies, no native code, no compiler required. Reads Itanium C++ (GCC/Clang),
MSVC, Rust, Swift, Objective-C, Go, D, Nim, Free Pascal, Delphi, Ada/GNAT, JNI, and the
pre-Itanium C++ families (g++ 2.x, cfront/ARM, Lucid, HP aCC, CodeWarrior).

`demangle()` never raises over a name: one it cannot read comes back unchanged. Use
`demangle_strict()` or `parse()` when you need to know the difference, and
`signature()` when you want the parts rather than the spelling:

    >>> demangle.signature("_ZNSt6vectorIiSaIiEE9push_backERKi").namespace
    'std::vector<int, std::allocator<int>>'
"""

TYPE_CHECKING = False

if TYPE_CHECKING:
    from ._signature import Signature, signature, signatureb
    from .api import (
        cache_clear,
        cache_stats,
        demangle,
        demangle_all,
        demangle_strict,
        demangle_type,
        demangleb,
        demangleb_strict,
        demangleb_type,
        detect,
        detectb,
        languages,
        load_plugins,
        node_kinds,
        parse,
        parse_type,
        parseb,
        parseb_type,
        preload,
        style,
        styles,
    )
    from .core.ast import Decorated, Node
    from .core.cache import CacheStats
    from .core.errors import (
        DemanglingError,
        LimitExceeded,
        NotMangledError,
        ParseError,
        TruncatedError,
    )
    from .core.limits import DEFAULT_LIMITS, RELAXED_LIMITS, Limits
    from .core.plugin import LanguagePlugin
    from .core.registry import register as register_language
    from .core.style import Style, register_style
    from .filter import Found, demangle_stream, demangle_text, find_symbols

__version__ = "0.9.9"

__all__ = [
    "DEFAULT_LIMITS",
    "RELAXED_LIMITS",
    "CacheStats",
    "Decorated",
    "DemanglingError",
    "Found",
    "LanguagePlugin",
    "LimitExceeded",
    "Limits",
    "Node",
    "NotMangledError",
    "ParseError",
    "Signature",
    "Style",
    "TruncatedError",
    "__version__",
    "cache_clear",
    "cache_stats",
    "demangle",
    "demangle_all",
    "demangle_stream",
    "demangle_strict",
    "demangle_text",
    "demangle_type",
    "demangleb",
    "demangleb_strict",
    "demangleb_type",
    "detect",
    "detectb",
    "find_symbols",
    "languages",
    "load_plugins",
    "node_kinds",
    "parse",
    "parse_type",
    "parseb",
    "parseb_type",
    "preload",
    "register_language",
    "register_style",
    "signature",
    "signatureb",
    "style",
    "styles",
]

_EXPORTS: dict[str, tuple[str, str]] = {
    "Signature": ("_signature", "Signature"),
    "signature": ("_signature", "signature"),
    "signatureb": ("_signature", "signatureb"),
    "cache_clear": ("api", "cache_clear"),
    "cache_stats": ("api", "cache_stats"),
    "demangle": ("api", "demangle"),
    "demangle_all": ("api", "demangle_all"),
    "demangle_strict": ("api", "demangle_strict"),
    "demangle_type": ("api", "demangle_type"),
    "demangleb": ("api", "demangleb"),
    "demangleb_strict": ("api", "demangleb_strict"),
    "demangleb_type": ("api", "demangleb_type"),
    "detect": ("api", "detect"),
    "detectb": ("api", "detectb"),
    "languages": ("api", "languages"),
    "load_plugins": ("api", "load_plugins"),
    "node_kinds": ("api", "node_kinds"),
    "parse": ("api", "parse"),
    "parse_type": ("api", "parse_type"),
    "parseb": ("api", "parseb"),
    "parseb_type": ("api", "parseb_type"),
    "preload": ("api", "preload"),
    "style": ("api", "style"),
    "styles": ("api", "styles"),
    "Decorated": ("core.ast", "Decorated"),
    "Node": ("core.ast", "Node"),
    "CacheStats": ("core.cache", "CacheStats"),
    "DemanglingError": ("core.errors", "DemanglingError"),
    "LimitExceeded": ("core.errors", "LimitExceeded"),
    "NotMangledError": ("core.errors", "NotMangledError"),
    "ParseError": ("core.errors", "ParseError"),
    "TruncatedError": ("core.errors", "TruncatedError"),
    "DEFAULT_LIMITS": ("core.limits", "DEFAULT_LIMITS"),
    "RELAXED_LIMITS": ("core.limits", "RELAXED_LIMITS"),
    "Limits": ("core.limits", "Limits"),
    "LanguagePlugin": ("core.plugin", "LanguagePlugin"),
    "register_language": ("core.registry", "register"),
    "Style": ("core.style", "Style"),
    "register_style": ("core.style", "register_style"),
    "Found": ("filter", "Found"),
    "demangle_stream": ("filter", "demangle_stream"),
    "demangle_text": ("filter", "demangle_text"),
    "find_symbols": ("filter", "find_symbols"),
}


def __getattr__(name: str):
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr = target
    module = __import__(f"{__name__}.{module_name}", fromlist=(attr,))
    value = getattr(module, attr)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
