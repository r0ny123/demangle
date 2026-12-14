"""Borland/Embarcadero Delphi and C++Builder symbol names.

Delphi packages (BPLs) and C++Builder objects use the same mangling: `@Unit@Class@Method`
then `$` and a type encoding. Free Pascal's `$`-delimited scheme is a different one and
is not read here.

There is no Delphi compiler on the platforms this package is developed on, so the grammar
is a transcription of Embarcadero's own unmangler -- `unmangle.c` in the C++Builder RTL,
the same code `tdump -um` runs -- via the comments and control flow preserved in that
file. Spelling is what that unmangler prints, including the C++ `::` qualifier, because
that is the output a Delphi-built PE's exports are compared against by the toolchain.

`tests/conformance/delphi-tdump.txt` is a dump of the real `tdump.exe -q -um` over the
export tables of real BPLs and C++Builder DLLs; its expected column is what that
unmangler printed, and every readable entry is replayed. `delphi-real-world.txt` is a
per-kind sample of the same dump. Independently, a reading must consume the whole symbol
-- a parse that cannot account for the bytes is refused.
"""

from ...core.errors import NotMangledError
from ...core.limits import DEFAULT_LIMITS
from ...core.plugin import LanguagePlugin, check_input, finish
from ...core.registry import register
from . import nodes
from ._parser import _READING, DelphiSymbol, DemangleFailure, detect, parse_delphi_symbol


def parse(mangled, builder, limits=DEFAULT_LIMITS, options=None):
    """Parse a Delphi/C++Builder symbol into `builder`."""
    check_input(mangled, limits)

    # `detect` reads under the default limits, so only a parse under the same ones reuses it.
    symbol = _READING.take(mangled) if limits is DEFAULT_LIMITS else None
    if symbol is None:
        try:
            symbol = parse_delphi_symbol(mangled, limits)
        except DemangleFailure as error:
            raise NotMangledError(mangled, str(error)) from error

    return finish(mangled, symbol, builder, limits, nodes.build)


PLUGIN = LanguagePlugin(
    name="delphi",
    node_kinds=("name", "parameters", "symbol"),
    detect=detect,
    parse=parse,
    description="Borland/Embarcadero Delphi and C++Builder symbol mangling",
    aliases=("borland", "bcc", "c++builder", "embarcadero"),
    # `detect` refuses MSVC 32-bit `__fastcall` `@name@N` rather than truncating it.
    first_characters="@",
    # Lower is offered first: before Swift, whose `@__swiftmacro_` prefix Delphi names fail.
    priority=35,
)
"""The scheme as the registry holds it, registered when this package is imported."""

register(PLUGIN)

__all__ = ["PLUGIN", "DelphiSymbol", "detect", "parse", "parse_delphi_symbol"]
