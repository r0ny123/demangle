"""Lazy package and CLI import regressions.

Each check runs in a fresh Python subprocess so modules already imported by pytest or
other test files cannot mask an eager import in `demangle` or `demangle.cli`.
"""

import os
import pathlib
import subprocess
import sys

import pytest

SOURCE = pathlib.Path(__file__).resolve().parent.parent / "src"


def _loaded_modules(code: str) -> set[str]:
    script = f"{code}\nimport sys\nfor name in sorted(sys.modules):\n    print(name)\n"
    output = subprocess.check_output(
        [sys.executable, "-c", script],
        env={**os.environ, "PYTHONPATH": str(SOURCE)},
        text=True,
    )
    return set(output.splitlines())


class TestLazyPackageImports:
    def test_import_demangle_defers_optional_submodules_and_stdlib(self):
        loaded = _loaded_modules("import demangle")
        forbidden = {
            "demangle._signature",
            "demangle.filter",
            "demangle.core.ast",
            "inspect",
            "re",
        }
        assert forbidden.isdisjoint(loaded), f"unexpected eager imports: {sorted(forbidden & loaded)}"

    def test_import_demangle_cli_defers_optional_stdlib_and_submodules(self):
        loaded = _loaded_modules("import demangle.cli")
        forbidden = {
            "json",
            "base64",
            "difflib",
            "textwrap",
            "signal",
            "argparse",
            "dataclasses",
            "demangle._signature",
        }
        assert forbidden.isdisjoint(loaded), f"unexpected eager imports: {sorted(forbidden & loaded)}"

    def test_demangle_itanium_call_does_not_load_ast_signature_or_filter(self):
        loaded = _loaded_modules(
            'import demangle; assert demangle.demangle("_ZN3foo3barEv", language="itanium") == "foo::bar()"'
        )
        forbidden = {
            "demangle._signature",
            "demangle.filter",
            "demangle.core.ast",
        }
        assert forbidden.isdisjoint(loaded), f"unexpected imports during demangle(): {sorted(forbidden & loaded)}"

    def test_has_control_character_defers_regex_compilation_until_non_ascii(self):
        script_ascii = (
            "from demangle.core import limits; "
            'assert not limits.has_control_character("foo::bar()"); '
            'assert limits.has_control_character("foo\\x1bbar"); '
            "assert limits._CONTROL_CHARACTER is None"
        )
        _loaded_modules(script_ascii)

        script_unicode = (
            "from demangle.core import limits; "
            'assert not limits.has_control_character("café"); '
            'assert limits.has_control_character("a\\u202eb"); '
            "assert limits._CONTROL_CHARACTER is not None"
        )
        _loaded_modules(script_unicode)

    def test_pep_562_exports_dir_and_attribute_error(self):
        import demangle
        from demangle import cli

        assert set(demangle.__all__) <= set(dir(demangle))
        for name in demangle.__all__:
            assert getattr(demangle, name) is not None
        for module, missing in ((demangle, "nonexistent_public_export"), (cli, "nonexistent_cli_attr")):
            with pytest.raises(AttributeError):
                getattr(module, missing)
