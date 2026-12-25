"""The browser playground archive and its one-parse Python bridge."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

import demangle

from .conftest import load_script

ROOT = Path(__file__).parent.parent
PLAYGROUND_HTML = ROOT / "playground" / "index.html"
PLAYGROUND_MD = ROOT / "docs" / "playground.md"
PRESET_SOURCE = PLAYGROUND_HTML if PLAYGROUND_HTML.is_file() else PLAYGROUND_MD
PRESETS = (
    re.findall(
        r'<button\b[^>]*\bdata-symbol="([^"]+)"[^>]*\bdata-scheme="([^"]+)"',
        PRESET_SOURCE.read_text(encoding="utf-8"),
    )
    if PRESET_SOURCE.exists()
    else []
)


def _load_module(name: str, path: Path):
    """Load a docs-only module, or skip cleanly in a wheel-only checkout."""
    return load_script(path, name, skip="the playground is not part of this distribution")


@pytest.fixture
def bridge():
    return _load_module("playground_bridge_for_tests", ROOT / "playground" / "playground_bridge.py")


@pytest.fixture
def build():
    return _load_module("docs_build_for_tests", ROOT / "docs/build.py")


@pytest.mark.parametrize(("symbol", "language"), PRESETS or [(None, None)])
def test_every_preset_is_accepted(bridge, symbol, language):
    if symbol is None:
        pytest.skip("playground is not part of this distribution")
    result = json.loads(bridge.playground_demangle(symbol, language))
    assert result["success"], f"{language} preset {symbol!r}: {result['error']}"
    assert result["language"] == language
    assert result["ast"] is not None
    assert result["demangled"] == demangle.demangle(symbol, language=language)
    assert result["output_variants"]["full"] == result["demangled"]
    assert result["output_variants"]["both"] == f"{symbol} ==> {result['demangled']}"
    parts = demangle.signature(symbol, language=language)
    assert result["output_variants"]["base-name"] == parts.base_name


def test_output_variants_match_cli_for_both_styles(bridge):
    """The browser's four display modes match the command for varied name shapes."""
    cases = [
        ("_ZTVN10__cxxabiv117__class_type_infoE", "itanium"),  # special
        ("_ZNSt6vectorIiSaIiEE9push_backERKi@@GLIBCXX_3.4", "itanium"),  # decorated
        ("_ZNSt6vectorIiSaIiEE9push_backERKi", "itanium"),  # function/template spacing
    ]
    script = r"""
import contextlib, io, json, sys
from demangle.cli import main
cases = json.loads(sys.argv[1])
rows = []
for symbol, language in cases:
    for style in ("llvm", "gnu"):
        for label, mode in (("full", []), ("both", ["--both"]),
                            ("base-name", ["--base-name"]), ("no-params", ["--no-params"])):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = main(["--language", language, "--style", style, *mode, symbol])
            rows.append([symbol, language, style, label, status, output.getvalue().rstrip("\n")])
print(json.dumps(rows))
"""
    cli = subprocess.run(
        [sys.executable, "-c", script, json.dumps(cases)],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        capture_output=True,
        text=True,
        check=True,
    )
    actual = json.loads(cli.stdout)
    for symbol, language, style, label, status, output in actual:
        assert status == 0
        expected = json.loads(bridge.playground_demangle(symbol, language, style))["output_variants"][label]
        assert output == expected, (symbol, style, label)


def test_malformed_symbol_returns_error_and_identity_output(bridge):
    result = json.loads(bridge.playground_demangle("not-a-mangled-symbol"))
    assert not result["success"]
    assert result["error"]
    assert result["ast"] is None
    assert result["output_variants"]["full"] == "not-a-mangled-symbol"


def test_empty_input_returns_empty_result(bridge):
    result = json.loads(bridge.playground_demangle("  "))
    assert result["empty"]
    assert result["output_variants"] == {"full": "", "both": "", "base-name": "", "no-params": ""}


def test_success_path_reads_tree_once(bridge, monkeypatch):
    original = bridge._read
    calls = 0

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(bridge, "_read", counted)
    result = json.loads(bridge.playground_demangle("_ZN3foo3barEv"))
    assert result["success"]
    assert calls == 1


@pytest.mark.parametrize(
    ("symbol", "language", "state"),
    [
        ("memcpy", None, "unrecognized"),
        ("_Z", None, "invalid"),
        ("symbol", "unsupported-scheme", "unsupported"),
        ("+[NSString stringWithFormat:]", None, "unchanged"),
    ],
)
def test_result_states_distinguish_plain_invalid_unsupported_and_unchanged(bridge, symbol, language, state):
    result = json.loads(bridge.playground_demangle(symbol, language))
    assert result["state"] == state
    assert result["success"] == (state == "unchanged")


def test_batch_preserves_order_blank_lines_and_failures_without_building_graphs(bridge, monkeypatch):
    original = bridge._read
    calls = []

    def counted(*args, **kwargs):
        calls.append(args[0])
        plugin, tree = original(*args, **kwargs)

        def no_graph(*args, **kwargs):
            pytest.fail("batch processing must not serialize ASTs")

        monkeypatch.setattr(type(tree), "to_dict", no_graph)
        return plugin, tree

    monkeypatch.setattr(bridge, "_read", counted)
    text = "_ZN3foo3barEi\r\n\nmemcpy\n_Z\n_ZN3foo3barEi\n"
    result = json.loads(bridge.playground_batch(text))
    assert result["batch"]
    rows = result["rows"]
    assert [row["state"] for row in rows] == ["valid", "empty", "unrecognized", "invalid", "valid", "empty"]
    assert [row["output_variants"]["full"] for row in rows] == [
        "foo::bar(int)",
        "",
        "memcpy",
        "_Z",
        "foo::bar(int)",
        "",
    ]
    assert calls.count("_ZN3foo3barEi") == 1
    assert all("ast" not in row for row in rows)


@pytest.mark.parametrize(
    "text",
    ["\n" * 500, "x" * (256 * 1024 + 1), "é" * (128 * 1024 + 1)],
    ids=["too-many-lines", "too-many-bytes", "too-many-utf8-bytes"],
)
def test_batch_limits_reject_input_before_parsing(bridge, monkeypatch, text):
    def no_parse(*args, **kwargs):
        pytest.fail("oversized batches must not parse")

    monkeypatch.setattr(bridge, "_read", no_parse)
    with pytest.raises(ValueError, match="500 lines and 256 KiB"):
        bridge.playground_batch(text)


def test_batch_limit_boundary_and_style_variants(bridge):
    text = "_ZNSt6vectorIiSaIiEE9push_backERKi\n" * 499 + "_ZNSt6vectorIiSaIiEE9push_backERKi"
    result = json.loads(bridge.playground_batch(text, "itanium", "gnu"))
    assert len(result["rows"]) == 500
    expected = json.loads(bridge.playground_demangle(text.split("\n")[0], "itanium", "gnu"))
    assert all(row["output_variants"] == expected["output_variants"] for row in result["rows"])


def test_batch_output_budget_preserves_remaining_lines_without_parsing(bridge, monkeypatch):
    monkeypatch.setattr(bridge, "MAX_BATCH_OUTPUT_BYTES", 1)
    original = bridge._read
    calls = []

    def counted(*args, **kwargs):
        calls.append(args[0])
        return original(*args, **kwargs)

    monkeypatch.setattr(bridge, "_read", counted)
    result = json.loads(bridge.playground_batch("_ZN3foo3barEi\n\n_ZN3foo3bazEv"))
    rows = result["rows"]
    assert [row["state"] for row in rows] == ["valid", "empty", "limit"]
    assert rows[2]["output_variants"]["full"] == "_ZN3foo3bazEv"
    assert "4 MiB" in rows[2]["error"]
    assert calls == ["_ZN3foo3barEi"]


def test_batch_encoded_row_cache_preserves_json_and_exact_output_budget(bridge, monkeypatch):
    symbol = "λ"
    first = json.loads(bridge.playground_batch(symbol))["rows"][0]
    encoded_row = json.dumps(first)
    assert len(encoded_row) == len(encoded_row.encode("utf-8"))

    monkeypatch.setattr(bridge, "MAX_BATCH_OUTPUT_BYTES", 2 * len(encoded_row))
    result_text = bridge.playground_batch("\n".join([symbol] * 3))
    result = json.loads(result_text)
    assert [row["state"] for row in result["rows"]] == ["unrecognized", "unrecognized", "limit"]
    assert result_text == json.dumps({"batch": True, "rows": result["rows"]})


@pytest.mark.parametrize(
    "bytecode",
    [
        pytest.param(
            True,
            marks=pytest.mark.skipif(sys.implementation.name != "cpython", reason="Pyodide runs CPython bytecode"),
        ),
        False,
    ],
    ids=["bytecode", "source"],
)
def test_source_archive_is_deterministic_and_importable(tmp_path, build, monkeypatch, bytecode):
    runtime_python = sys.version_info[:2] if bytecode else (2, 7)
    monkeypatch.setattr(build, "PYODIDE_PYTHON", runtime_python)
    package = tmp_path / "src" / "demangle"
    package.parent.mkdir()
    shutil.copytree(ROOT / "src" / "demangle", package)
    for name in ("LICENSE", "NOTICE"):
        shutil.copyfile(ROOT / name, tmp_path / name)
    # The builder must exclude caches even when they exist in the source tree.
    cache = package / "__pycache__"
    cache.mkdir(exist_ok=True)
    (cache / "stale.pyc").write_bytes(b"stale bytecode")

    archive_path = build.build_assets(tmp_path)
    first_bytes = archive_path.read_bytes()
    (package / "__init__.py").touch()
    assert build.build_assets(tmp_path).read_bytes() == first_bytes

    suffix = ".pyc" if bytecode else ".py"
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        assert "demangle/__init__" + suffix in names
        assert "demangle/_signature" + suffix in names
        for name in ("LICENSE", "NOTICE"):
            assert archive.read(name) == (ROOT / name).read_bytes()
        assert "__pycache__" not in "".join(names)
        modules = [name for name in names if name.endswith((".py", ".pyc"))]
        assert all(name.endswith(suffix) for name in modules)
        if not bytecode:
            assert archive.read("demangle/__init__.py") == (package / "__init__.py").read_bytes()

    script = "import demangle; print(demangle.__version__, demangle.demangle('_ZN3foo3barEi'))"
    env = {**os.environ, "PYTHONPATH": str(archive_path)}
    imported = subprocess.run(
        [sys.executable, "-S", "-c", script],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert imported.stdout.strip() == f"{demangle.__version__} foo::bar(int)"


def test_the_docs_build_catches_text_a_browser_would_swallow_as_a_tag(build):
    page = "<p>reads an <encoding>, not a <code>&lt;name&gt;</code></p>"
    assert build.stray_tags(page) == ["encoding"]


def test_the_docs_build_catches_empty_table_headers(build):
    valid = (
        "<table><thead><tr>"
        "<th>Metric</th>"
        "<th><code>demangle</code></th>"
        '<th aria-label="Status"></th>'
        '<th><img alt="Icon" src="icon.png"></th>'
        "</tr></thead></table>"
    )
    assert build.empty_table_headers(valid) == 0

    invalid = (
        "<table><thead><tr><th></th><th>Tree</th><th>   </th><th>&nbsp;</th><th><span></span></th></tr></thead></table>"
    )
    assert build.empty_table_headers(invalid) == 4


def test_the_docs_build_catches_skipped_heading_levels(build):
    valid = "<h1>Title</h1><h2>Section</h2><h3>Subsection</h3><h2>Next</h2><h3>Sub</h3><h4>Detail</h4>"
    assert build.heading_order_skips(valid) == []

    invalid = "<h1>Title</h1><h2>Section</h2><h4>Skipped</h4><h6>Skipped again</h6><h3>Reset</h3><h5>Skip</h5>"
    assert build.heading_order_skips(invalid) == [(2, 4), (4, 6), (3, 5)]


def test_check_pages_enforces_semantic_lint_scoped_to_article(tmp_path, build):
    # Decorative or chrome markup outside <article> is ignored.
    clean = tmp_path / "clean" / "index.html"
    clean.parent.mkdir(parents=True)
    clean.write_text(
        "<html><body>"
        "<nav><table><tr><th></th></tr></table><h2>Nav</h2><h4>Skip</h4></nav>"
        "<article><h1>Page</h1><h2>Table</h2><table><thead><tr><th>Metric</th></tr></thead></table></article>"
        "</body></html>",
        encoding="utf-8",
    )
    assert build.check_pages(tmp_path) == []

    bad_table = tmp_path / "bad-table" / "index.html"
    bad_table.parent.mkdir(parents=True)
    bad_table.write_text(
        "<html><body><article><h1>Page</h1><table><thead><tr><th></th><th>Tree</th></tr></thead></table></article></body></html>",
        encoding="utf-8",
    )

    bad_headings = tmp_path / "bad-headings" / "index.html"
    bad_headings.parent.mkdir(parents=True)
    bad_headings.write_text(
        "<html><body><article><h1>Page</h1><h2>Scheme</h2><h4>Skipped</h4></article></body></html>",
        encoding="utf-8",
    )

    assert build.check_pages(tmp_path) == [
        "bad-headings/index.html: skipped heading level (<h2> -> <h4>)",
        "bad-table/index.html: 1 empty table header (<th>)",
    ]


def test_the_site_is_built_on_the_runtimes_python_so_it_ships_bytecode(build):
    workflows = ROOT / ".github" / "workflows"
    if not workflows.is_dir():
        pytest.skip("the workflows are not part of this distribution")
    version = "{}.{}".format(*build.PYODIDE_PYTHON)
    for workflow in ("docs.yml", "ci.yml"):
        text = (workflows / workflow).read_text(encoding="utf-8")
        assert f'python-version: "{version}"' in text, workflow
    lock = ROOT / "playground" / "assets" / "pyodide" / "pyodide-lock.json"
    if not lock.is_file() or hashlib.sha256(lock.read_bytes()).hexdigest() != build.PYODIDE_FILES[lock.name]:
        pytest.skip("the pinned runtime has not been fetched")
    assert json.loads(lock.read_text())["info"]["python"].startswith(version + ".")


class TestPyodideRuntime:
    """The runtime is served by the site, and only as the files whose digests are pinned."""

    def test_the_worker_loads_the_runtime_from_the_site_and_nothing_from_another_host(self):
        worker = (ROOT / "playground" / "playground-worker.js").read_text(encoding="utf-8")
        assert 'from "./assets/pyodide/pyodide.mjs";' in worker
        for name in ("playground-worker.js", "playground.js", "theme.js", "index.html", "playground_bridge.py"):
            text = (ROOT / "playground" / name).read_text(encoding="utf-8")
            loaded = re.findall(
                r"""(?:src|href)=["'](https?://[^"']+)|(?:(?:importScripts|fetch|import)\(\s*|\bfrom\s+)[`"'](https?://[^`"']+)""",
                text,
            )
            links = [a or b for a, b in loaded if not (a or b).startswith("https://github.com/r0ny123/demangle")]
            assert links == [], name

    def test_the_build_pins_every_file_the_worker_starts_python_with(self, build):
        assert f"https://cdn.jsdelivr.net/pyodide/v{build.PYODIDE_VERSION}/full/" == build.PYODIDE_SOURCE
        assert all(re.fullmatch(r"[0-9a-f]{64}", digest) for digest in build.PYODIDE_FILES.values())
        assert {"pyodide.mjs", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip"} <= set(build.PYODIDE_FILES)

    def test_a_file_is_fetched_once_and_kept_while_its_digest_holds(self, tmp_path, build, monkeypatch):
        files = {"a.js": b"first", "b.wasm": b"second"}
        monkeypatch.setattr(build, "PYODIDE_FILES", {n: hashlib.sha256(c).hexdigest() for n, c in files.items()})
        asked = []

        def download(url):
            asked.append(url)
            return files[url.rsplit("/", 1)[1]]

        runtime = build.fetch_pyodide(tmp_path, download)
        assert runtime == tmp_path / "playground" / "assets" / "pyodide"
        assert {path.name: path.read_bytes() for path in runtime.iterdir()} == files
        assert asked == [build.PYODIDE_SOURCE + name for name in files]
        build.fetch_pyodide(tmp_path, download)
        assert len(asked) == 2, "nothing is fetched again"
        (runtime / "a.js").write_bytes(b"changed on disk")
        build.fetch_pyodide(tmp_path, download)
        assert asked[2:] == [build.PYODIDE_SOURCE + "a.js"]
        assert (runtime / "a.js").read_bytes() == b"first"

    def test_a_file_the_pin_does_not_name_is_removed(self, tmp_path, build, monkeypatch):
        monkeypatch.setattr(build, "PYODIDE_FILES", {"a.js": hashlib.sha256(b"pinned").hexdigest()})
        runtime = tmp_path / "playground" / "assets" / "pyodide"
        runtime.mkdir(parents=True)
        (runtime / "pyodide.js").write_bytes(b"left by an older release")
        build.fetch_pyodide(tmp_path, lambda url: b"pinned")
        assert [path.name for path in runtime.iterdir()] == ["a.js"]

    def test_a_download_with_another_digest_fails_the_build_and_is_never_written(self, tmp_path, build, monkeypatch):
        monkeypatch.setattr(build, "PYODIDE_FILES", {"a.js": hashlib.sha256(b"reviewed").hexdigest()})
        with pytest.raises(ValueError, match="not the pinned"):
            build.fetch_pyodide(tmp_path, lambda url: b"served instead")
        assert list((tmp_path / "playground" / "assets" / "pyodide").iterdir()) == []
