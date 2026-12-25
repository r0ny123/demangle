"""Discovery of mangling schemes.

Built-in languages are imported lazily, and not only when named: the registry knows
each one's detection order and first characters without importing it, so a scheme's
module is imported only once a name reaches its `detect` -- a name starting `?` never
costs the Swift parser. Third-party languages are found through the
`demangle.languages` entry-point group, so a separate distribution can add a language
without a patch here -- but only once a caller asks, with `load_plugins()`. Nothing is
discovered on its own: an installed distribution cannot replace a built-in scheme
unnoticed, and two installs read a name alike.

The registry is process-global and populated once. Registration is idempotent, so
importing a plugin module twice is harmless.
"""

import sys
import threading
from collections.abc import Callable
from importlib import import_module

from .plugin import LanguagePlugin

__all__ = [
    "ENTRY_POINT_GROUP",
    "aliases",
    "available",
    "candidates",
    "canonical",
    "get",
    "load_plugins",
    "names",
    "notify_on_change",
    "register",
]

#: Nim's and Free Pascal's first characters: their names are identifiers, so never open
#: with MSVC's `?` or Swift's `$`. See each scheme's `FIRST_CHARACTERS`.
_IDENTIFIER_START = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_"

#: Built-in schemes, imported on first use. Each entry carries its name and import path
#: and what detection needs -- priority, first characters, symbol-table decorations and
#: aliases, as the scheme's `PLUGIN` declares them, and its `DETECT_SCREEN` (see
#: `_screened`) -- so the scheme stays unimported until a name reaches it.
#: `tests/test_core.py` checks those fields against every scheme.
_BUILTIN_MODULES = (
    (
        "rust",
        "demangle.schemes.rust",
        50,
        "_Z",
        False,
        ("rs",),
        ((), ("_ZN", "__ZN", "ZN", "_R", "__R", "__imp__ZN", "__imp___ZN", "__imp__R", "__imp___R")),
    ),
    ("itanium", "demangle.schemes.itanium", 200, "_", True, ("gnu", "gcc", "clang", "cxx", "c++"), None),
    ("msvc", "demangle.schemes.msvc", 100, "?.", False, ("microsoft", "ms", "vc"), None),
    (
        "swift",
        "demangle.schemes.swift",
        45,
        "$_@a",
        False,
        (),
        (
            (),
            (
                "$S",
                "$s",
                "$e",
                "@__swiftmacro_",
                "async_Main",
                "_T",
                "_$S",
                "_$s",
                "_$e",
                "_async_Main",
                "__T",
                "__$S",
                "__$s",
                "__$e",
                "__async_Main",
            ),
        ),
    ),
    ("d", "demangle.schemes.d", 40, "_", False, ("dlang",), ((), ("_D", "__D"))),
    ("go", "demangle.schemes.go", 10, "", False, ("golang",), (("/", "(*"), ("go:", "type:", "go.", "type."))),
    ("pascal", "demangle.schemes.pascal", 20, _IDENTIFIER_START, False, ("fpc", "freepascal"), (("$",), ())),
    ("delphi", "demangle.schemes.delphi", 35, "@", False, ("borland", "bcc", "c++builder", "embarcadero"), None),
    ("nim", "demangle.schemes.nim", 10, _IDENTIFIER_START, False, (), (("__",), ("NTI", "Marker_", "TM_", "ty"))),
    (
        "objc",
        "demangle.schemes.objc",
        30,
        "-+_.lL",
        False,
        ("objective-c", "objectivec"),
        (
            ("objc", "OBJC", "_block_invoke", "block_literal", "block_descriptor"),
            (
                "-",
                "+",
                "_i_",
                "_c_",
                "._i_",
                "._c_",
                "__i_",
                "__c_",
                "l__i_",
                "l__c_",
                "L__i_",
                "L__c_",
                ".__i_",
                ".__c_",
            ),
        ),
    ),
    ("jni", "demangle.schemes.jni", 15, "J", False, ("java",), None),
    ("codewarrior", "demangle.schemes.codewarrior", 300, "", True, ("cw", "metrowerks", "mwcc"), (("__",), ())),
    (
        "gnuv2",
        "demangle.schemes.gnuv2",
        290,
        "",
        True,
        ("gnu-v2", "cfront", "cplus-dem"),
        (("__",), (("_", ("$", ".")),)),
    ),
    ("ada", "demangle.schemes.ada", 280, "", True, ("gnat",), (("__",), ("_ada_",))),
)

_BUILTIN_NAMES = frozenset(entry[0] for entry in _BUILTIN_MODULES)

#: The entry-point group third-party packages advertise plugins under.
ENTRY_POINT_GROUP = "demangle.languages"

_lock = threading.RLock()

#: Called when the set of plugins changes; see `style._on_change`.
_on_change = []
_plugins = {}
_aliases = {}
_ordered = None
#: First character -> `candidates`' answers for names starting with it; rebuilt on demand
#: after any change. See `_bucket`.
_by_first = None
#: Set only once loading has *finished*. Re-entrancy (a plugin module calling `register()`
#: during import) has its own marker, so another thread never sees a half-loaded registry.
_loaded = False
_loading_thread = None
#: Set when `load_plugins()` starts, so a second call -- or a plugin module calling it
#: while it is imported -- finds nothing left to do.
_plugins_loaded = False
#: Name -> the stand-in holding a lazy built-in's place until its module is imported.
_stand_ins = {}
#: Built-ins whose module has made its own `register(PLUGIN)` call.
_self_registered = set()


def notify_on_change(callback: Callable[[], object]) -> None:
    """Call `callback` whenever a plugin is registered."""
    _on_change.append(callback)


def register(plugin: LanguagePlugin) -> LanguagePlugin:
    """Add a plugin to the registry, replacing any earlier one of the same name."""
    global _by_first, _ordered
    if not isinstance(plugin, LanguagePlugin):
        raise TypeError(f"expected a LanguagePlugin, got {type(plugin).__name__}")
    with _lock:
        builtin = _registers_itself(plugin)
        if builtin:
            # A built-in's module registering its own `PLUGIN` as it is imported, which
            # can happen at any time -- a style's options import it mid-parse -- so it
            # never displaces a plugin a caller registered under its name, whether that
            # came before or after the registry loaded.
            current = _plugins.get(plugin.name)
            if current is not None:
                if current is _stand_ins.get(plugin.name):
                    # The languages on offer are unchanged, so no callback.
                    _plugins[plugin.name] = plugin
                    _ordered = None
                    _by_first = None
                return plugin
        else:
            # Check every alias before recording any, so a rejected plugin leaves no
            # trace. A built-in's name counts before the registry has loaded it too.
            for alias in plugin.aliases:
                if (alias in _plugins or alias in _BUILTIN_NAMES) and alias != plugin.name:
                    raise ValueError(f"alias {alias!r} collides with a registered language name")
        _plugins[plugin.name] = plugin
        if builtin:
            _offer_builtin_aliases(plugin.name, plugin.aliases)
        else:
            for alias in plugin.aliases:
                _aliases[alias] = plugin.name
        # A re-registered name wins back over any alias that had shadowed it.
        _aliases.pop(plugin.name, None)
        _ordered = None
        _by_first = None
    for callback in _on_change:
        callback()
    return plugin


def _registers_itself(plugin):
    """Whether this is a built-in's module registering its own `PLUGIN`, once.

    Only the first such call is the module's own; a later one is a caller putting the
    built-in back, and replaces like any registration.
    """
    if plugin.name in _self_registered:
        return False
    for entry in _BUILTIN_MODULES:
        if entry[0] == plugin.name:
            module = sys.modules.get(entry[1])
            if module is not None and getattr(module, "PLUGIN", None) is plugin:
                _self_registered.add(plugin.name)
                return True
    return False


def _stand_in(name, module_path, priority, first_characters, decorations, aliases):
    """A plugin that imports its scheme on first use and forwards to it."""

    def detect(mangled):
        return _materialise(name, module_path).detect(mangled)

    def parse(mangled, builder, *rest):
        return _materialise(name, module_path).parse(mangled, builder, *rest)

    return LanguagePlugin(
        name=name,
        detect=detect,
        parse=parse,
        priority=priority,
        first_characters=first_characters,
        symbol_table_decorations=decorations,
        aliases=aliases,
    )


def _materialise(name, module_path):
    """The plugin now registered under a lazy built-in's name, importing it if need be.

    The import runs outside the lock: the module's own `register()` takes it, and a
    thread importing the module directly would otherwise deadlock against one holding
    the lock while waiting for that import.
    """
    global _by_first, _ordered
    module = import_module(module_path)
    with _lock:
        current = _plugins.get(name)
        if current is None or current is _stand_ins.get(name):
            # Its own `register()` did not replace the stand-in (it ran once, earlier).
            current = _plugins[name] = module.PLUGIN
            _self_registered.add(name)
            _ordered = None
            _by_first = None
        return current


def _load():
    global _loaded, _loading_thread
    if _loaded:
        return
    if _loading_thread == threading.get_ident():
        # Re-entered from a plugin module's own import; the outer call completes the rest.
        return
    with _lock:
        if _loaded:
            return
        _loading_thread = threading.get_ident()
        try:
            installed = False
            for entry in _BUILTIN_MODULES:
                if entry[0] not in _plugins:
                    _install_stand_in(_stand_in(*entry[:6]))
                    installed = True
                else:
                    # A caller's plugin already holds the name: it answers to the
                    # built-in's aliases too, as it would had it been registered later.
                    _offer_builtin_aliases(entry[0], entry[5])
            _loaded = True
        finally:
            _loading_thread = None
    if installed:
        for callback in _on_change:
            callback()


def _install_stand_in(stand_in):
    global _by_first, _ordered
    _stand_ins[stand_in.name] = stand_in
    _plugins[stand_in.name] = stand_in
    _offer_builtin_aliases(stand_in.name, stand_in.aliases)
    _ordered = None
    _by_first = None


def _offer_builtin_aliases(name, aliases):
    """Point a built-in's aliases at `name`, except those a caller's plugin has taken.

    A caller's registration claims its aliases whether it came before or after the
    built-in took its place, so a built-in never takes one back.
    """
    for alias in aliases:
        if alias not in _plugins:
            _aliases.setdefault(alias, name)


def load_plugins() -> None:
    """Register the plugins installed distributions advertise, once.

    Third-party languages are opt-in: a distribution advertising the `demangle.languages`
    entry-point group is not read until this is called, because a plugin may carry the
    name of a built-in and `register` lets it replace that scheme. Calling it is the
    caller's decision to accept that. Explicit `register` calls are not affected.

    Safe to call from any thread and as often as you like; only the first call looks.
    A plugin that fails to load is skipped with a `RuntimeWarning`.
    """
    global _plugins_loaded
    _load()
    with _lock:
        if _plugins_loaded:
            return
        _plugins_loaded = True
        _load_entry_points()


def _load_entry_points():
    """Discover third-party plugins.

    A broken plugin from another distribution must not take down the whole library, so
    a failing entry point is skipped with a warning rather than raised.
    """
    if not _may_advertise_plugins():
        return

    import warnings
    from importlib.metadata import entry_points

    try:
        found = entry_points(group=ENTRY_POINT_GROUP)
    except Exception:  # pragma: no cover - depends on installed metadata
        return
    for entry in found:
        try:
            plugin = entry.load()
            register(plugin() if callable(plugin) and not isinstance(plugin, LanguagePlugin) else plugin)
        except Exception as exc:  # pragma: no cover - defensive
            warnings.warn(f"failed to load demangle plugin {entry.name!r}: {exc}", RuntimeWarning, stacklevel=3)


def _may_advertise_plugins():
    """Whether any distribution `importlib.metadata` can see might declare the group.

    Importing `importlib.metadata` costs more than every built-in scheme's detection
    put together, and most environments hold no plugin at all. So the metadata
    directories it would read are searched for the group's name first, the same way it
    finds them; anything this cannot read the same way -- a zip on `sys.path`, an
    import hook that finds distributions of its own -- answers True and is left to it.
    """
    import os
    from importlib.machinery import PathFinder

    for finder in sys.meta_path:
        if finder is not PathFinder and getattr(finder, "find_distributions", None) is not None:
            return True
    try:
        for entry in sys.path:
            root = os.fspath(entry) or "."
            if not os.path.isdir(root):
                if os.path.exists(root):
                    return True
                continue
            if root.lower().endswith(".egg"):
                return True
            with os.scandir(root) as children:
                for child in children:
                    if not child.name.lower().endswith((".dist-info", ".egg-info")):
                        continue
                    try:
                        with open(os.path.join(child.path, "entry_points.txt"), "rb") as file:
                            if ENTRY_POINT_GROUP.encode() in file.read():
                                return True
                    except OSError:
                        continue
    except (OSError, TypeError, ValueError):
        return True
    return False


def get(name: str) -> LanguagePlugin:
    """Look up a plugin by name or alias. Raises KeyError if unknown."""
    _load()
    try:
        with _lock:
            plugin = _plugins[name] if name in _plugins else _plugins[_aliases[name]]
    except TypeError:
        raise KeyError(name) from None
    if plugin is _stand_ins.get(plugin.name):
        return _materialise(plugin.name, _module_of(plugin.name))
    return plugin


def canonical(name: str) -> str:
    """The name a plugin is registered under, given that name or an alias of it.

    `get` without the import: naming a scheme is not using it, so a built-in stays
    unimported until a name reaches its `detect`. Raises KeyError if unknown.
    """
    _load()
    try:
        with _lock:
            return name if name in _plugins else _aliases[name]
    except TypeError:
        raise KeyError(name) from None


def _module_of(name):
    return next(entry[1] for entry in _BUILTIN_MODULES if entry[0] == name)


def available() -> tuple[LanguagePlugin, ...]:
    """Every registered plugin, in detection order."""
    _load()
    with _lock:
        waiting = [name for name, stand_in in _stand_ins.items() if _plugins.get(name) is stand_in]
    for name in waiting:
        _materialise(name, _module_of(name))
    return _order()


def _order():
    """`available()`'s order, lazy built-ins still standing in where not yet imported."""
    global _ordered
    with _lock:
        if _ordered is None:
            _ordered = tuple(sorted(_plugins.values(), key=lambda p: (p.priority, p.name)))
        return _ordered


def candidates(mangled: str) -> tuple[LanguagePlugin, ...]:
    """The plugins worth offering `mangled` to, in detection order.

    A caller labelling a symbol table offers this every symbol in it -- the great
    majority of which are not mangled at all -- so it narrows the list twice before
    anything calls into a scheme, both times on evidence the scheme has declared.

    First on the name's first character: most schemes start their names with one of a
    handful, and a name starting with anything else is not offered to them.

    Then on what the name contains or begins with. Built-in schemes declare their
    `DETECT_SCREEN` of substring markers and prefix openings, and each shared marker is
    scanned at most once per symbol within a first-character bucket. Only the screened
    schemes whose own markers or openings match are returned, merged with every unscreened
    plugin in `available()` order. One pass over the name replaces a call into each
    scheme, and each marker is a single C-level scan.

    The order is `available()`'s, filtered; a scheme that declares neither first
    characters nor a screen is always offered, so adding one changes nothing for a scheme
    that does not opt in.

    The cache is read without taking the lock, because this runs once for every symbol a
    caller offers the library, and the locked path would take two acquisitions -- one
    here and one inside `available` -- to reach a single dictionary lookup. It is safe
    to read unlocked because the values are finished tuples that are never edited
    afterwards, keys are only ever added, and `register` discards the whole dictionary
    rather than changing it. A reader therefore sees a complete answer or none at all,
    and none at all falls through to the locked path.

    A reader can still return a tuple built before a concurrent `register` -- it read the
    dictionary before that call replaced it -- which is a valid answer for a call that
    began first. Every call starting after `register` returns finds `_by_first` empty and
    rebuilds.
    """
    if not mangled:
        _load()
        return _order()
    cached = _by_first
    found = None if cached is None else cached.get(mangled[0])
    if found is None:
        found = _bucket(mangled[0])
    offered, base_mask, marker_masks, openings_by_second, mask_cache = found
    if mask_cache is None:
        return offered
    mask = base_mask
    if openings_by_second and len(mangled) > 1:
        sub = openings_by_second.get(mangled[1])
        if sub is not None:
            for prefix, bits in sub:
                if mangled.startswith(prefix):
                    mask |= bits
    for marker, bits in marker_masks:
        if marker in mangled:
            mask |= bits
    result = mask_cache.get(mask)
    if result is None:
        result = tuple(plugin for index, plugin in enumerate(offered) if mask & (1 << index))
        mask_cache[mask] = result
    return result


def _bucket(first):
    """Build and record `candidates`' answers for names starting with `first`.

    Five fields: every plugin whose first characters admit `first`; the bitmask of those
    always offered (unscreened plugins plus screened ones with an unconditional opening of
    `first`); deduplicated `(marker, bitmask)` pairs for per-scheme marker evaluation;
    multi-character openings starting with `first` grouped by their second character; and
    a per-bucket cache from resulting bitmask to the filtered plugin tuple (`None` when
    every plugin in `offered` is always included).

    The order is read inside the lock, not before it. Read outside, a `register`
    landing in the window between the two would be invisible: the screen would be built
    from the older order and then cached, and the `register` that should have thrown the
    cache away has already run. The entry would never be invalidated again.
    """
    global _by_first
    _load()
    with _lock:
        ordered = _order()
        cache = _by_first
        if cache is None:
            cache = _by_first = {}
        found = cache.get(first)
        if found is None:
            offered = tuple(
                plugin for plugin in ordered if not plugin.first_characters or first in plugin.first_characters
            )
            base_mask = 0
            marker_bits: dict[str, int] = {}
            opening_bits: dict[str, int] = {}
            for index, plugin in enumerate(offered):
                bit = 1 << index
                screen = _screened(plugin)
                if screen is None:
                    base_mask |= bit
                    continue
                if any(isinstance(opening, str) and opening == first for opening in screen[1]):
                    base_mask |= bit
                    continue
                for marker in screen[0]:
                    marker_bits[marker] = marker_bits.get(marker, 0) | bit
                for opening in screen[1]:
                    prefix, needs = (opening, ()) if isinstance(opening, str) else opening
                    if prefix[0] != first:
                        continue
                    if needs and prefix == first:
                        # Every name here starts with it, so only the markers are left.
                        for need in needs:
                            marker_bits[need] = marker_bits.get(need, 0) | bit
                    else:
                        # A longer prefix's own markers are left to `detect`.
                        opening_bits[prefix] = opening_bits.get(prefix, 0) | bit
            all_mask = (1 << len(offered)) - 1
            if base_mask == all_mask:
                found = (offered, base_mask, (), {}, None)
            else:
                by_second: dict[str, list[tuple[str, int]]] = {}
                for prefix, bits in opening_bits.items():
                    by_second.setdefault(prefix[1], []).append((prefix, bits))
                openings_by_second = {ch: tuple(items) for ch, items in by_second.items()}
                unscreened = tuple(plugin for index, plugin in enumerate(offered) if base_mask & (1 << index))
                found = (offered, base_mask, tuple(marker_bits.items()), openings_by_second, {base_mask: unscreened})
            cache[first] = found
        return found


def _screened(plugin):
    """The screen `plugin`'s `detect` passes names through first, or None.

    A pair, `(markers, openings)`: `detect` answers False for every name that contains
    none of the `markers` and starts with none of the `openings`. An opening is a string,
    or a `(prefix, markers)` pair for one that counts only with one of its own markers
    somewhere in the name as well. Built-in schemes declare it as `DETECT_SCREEN`, and
    `_BUILTIN_MODULES` carries a copy so a scheme need not be imported to be skipped.

    It holds for a name's undecorated form as well, which is the other thing a scheme
    with symbol-table decorations is asked about: that is a prefix of the name, so a
    marker in it is a marker in the name and an opening it begins with the name begins
    with too. Only the built-in plugin is screened -- a replacement registered under the
    same name declares nothing, and is offered everything.
    """
    for entry in _BUILTIN_MODULES:
        if entry[0] == plugin.name:
            if plugin is _stand_ins.get(plugin.name):
                return entry[6]
            module = sys.modules.get(entry[1])
            if module is not None and getattr(module, "PLUGIN", None) is plugin:
                return entry[6]
    return None


def names() -> list[str]:
    """Registered language names, sorted."""
    _load()
    with _lock:
        return sorted(_plugins)


def aliases() -> dict[str, str]:
    """Every alias, mapped to the plugin name it resolves to."""
    _load()
    with _lock:
        return dict(_aliases)
