"""Opt-in browser regressions for the built playground site.

Run `python docs/build.py` first, then set DEMANGLE_BROWSER_TESTS=1. The normal suite
stays independent of Chromium and the Pyodide runtime; the real-runtime smoke is separately
opt-in through DEMANGLE_PYODIDE_SMOKE=1.
"""

from __future__ import annotations

import json
import os
import re
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

if os.environ.get("DEMANGLE_BROWSER_TESTS") != "1":
    pytest.skip("set DEMANGLE_BROWSER_TESTS=1 to run browser tests", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
PLAYGROUND = "/playground/"
PYODIDE_VERSION = re.findall(r'^PYODIDE_VERSION = "(.+)"$', (ROOT / "docs" / "build.py").read_text(), re.M)[0]
pytestmark = pytest.mark.browser

FAKE_WORKER = r"""
"use strict";
const channel = new BroadcastChannel("demangle-playground-browser-test");
function astFor(symbol) {
    if (symbol === "graph") return {
        kind: "root", id: 1,
        alias: { $ref: 2 },
        children: [{ kind: "shared", id: 2, text: "shared target" }]
    };
    if (symbol === "large-graph") return {
        kind: "root", items: Array.from({length: 1800}, (_, i) => ({kind: "entry", text: `entry-${i}`}))
    };
    return { kind: "function", name: { kind: "name", text: symbol }, parameters: [] };
}
function resultFor(request) {
    if (request.batch) return {batch: true, rows: request.symbol.split("\n").map(line => line.trim() ? resultFor({...request, batch: false, symbol: line.trim()}) : {symbol: "", state: "empty", success: true, empty: true, output_variants: {full: "", both: "", "base-name": "", "no-params": ""}})};
    const symbol = request.symbol;
    const invalid = symbol === "invalid";
    const demangled = invalid ? symbol : `demangled(${symbol})`;
    return {
        success: !invalid, empty: false, state: invalid ? "invalid" : "valid", symbol,
        error: invalid ? "Injected parse failure" : null,
        language: request.language === "auto" ? "itanium" : request.language,
        detected_language: request.language === "auto" ? "itanium" : request.language,
        demangled,
        output_variants: {
            full: demangled,
            both: `${symbol} ==> ${demangled}`,
            "base-name": invalid ? symbol : `base(${symbol})`,
            "no-params": invalid ? symbol : `no-params(${symbol})`
        },
        qualified_name: `qualified(${symbol})`, base_name: `base(${symbol})`,
        namespace: "demo", parameters: [], return_type: "void",
        calling_convention: "cdecl", qualifiers: [], special: null,
        ast: invalid ? null : astFor(symbol)
    };
}
setTimeout(() => self.postMessage({type: "ready", version: "test", runtimeVersion: "test"}), 400);
self.onmessage = ({data}) => {
    if (data.type !== "demangle") return;
    channel.postMessage({type: "request", symbol: data.symbol, language: data.language, style: data.style, id: data.id});
    const delay = data.symbol === "slow" ? 240 : 15;
    setTimeout(() => self.postMessage({type: "result", id: data.id, result: resultFor(data)}), delay);
};
"""


@pytest.fixture(scope="session")
def site_server():
    if not (SITE / "playground" / "index.html").is_file():
        pytest.fail("built site missing; run `python docs/build.py` first")

    class QuietHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(SITE), **kwargs)

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    thread.join(timeout=3)
    server.server_close()


@pytest.fixture(scope="session")
def browser():
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    with sync_playwright() as playwright:
        executable = os.environ.get("DEMANGLE_CHROMIUM_PATH")
        instance = playwright.chromium.launch(
            executable_path=executable,
            headless=True,
            args=["--no-sandbox"],
        )
        yield instance
        instance.close()


def _new_context(browser, *, enforce_csp: bool):
    # Playwright evaluates some string predicates with eval(), which the page's policy
    # forbids, so only the tests that check the policy run under it.
    context = browser.new_context(viewport={"width": 1280, "height": 1100}, bypass_csp=not enforce_csp)
    context.add_init_script(
        """window.__cspViolations = [];
        document.addEventListener('securitypolicyviolation', event =>
          window.__cspViolations.push(`${event.effectiveDirective} ${event.blockedURI}`));
        window.__demangleWorkerEvents = [];
        const channel = new BroadcastChannel("demangle-playground-browser-test");
        channel.onmessage = event => window.__demangleWorkerEvents.push(event.data);
        window.__clipboardWrites = [];
        Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {
          writeText: async text => window.__clipboardWrites.push(text)
        }});"""
    )
    return context


@pytest.fixture
def context(browser):
    context = _new_context(browser, enforce_csp=False)
    yield context
    context.close()


@pytest.fixture
def strict_context(browser):
    context = _new_context(browser, enforce_csp=True)
    yield context
    context.close()


def open_playground(context, base_url: str, *, worker_script: str = FAKE_WORKER):
    page = context.new_page()
    page.route(
        "**/playground-worker.js",
        lambda route: route.fulfill(body=worker_script, content_type="application/javascript"),
    )
    page.goto(base_url + PLAYGROUND, wait_until="domcontentloaded")
    return page


def requests(page):
    return page.evaluate("window.__demangleWorkerEvents.filter(event => event.type === 'request')")


def wait_ready(page):
    page.wait_for_function("document.querySelector('#playground-status-badge').classList.contains('status-ready')")


def test_startup_preserves_input_until_worker_is_ready_and_clear_resets_results(context, site_server):
    page = open_playground(context, site_server)
    field = page.locator("#playground-input-symbol")
    field.fill("startup-symbol")
    page.locator("#playground-select-scheme").select_option("swift")
    page.locator('label:has(input[name="pg-style"][value="gnu"])').click()
    wait_ready(page)
    page.get_by_text("demangled(startup-symbol)", exact=True).wait_for()
    sent = requests(page)
    assert [item["symbol"] for item in sent] == ["startup-symbol"]
    assert sent[0]["language"] == "swift"
    assert sent[0]["style"] == "gnu"

    page.locator("#btn-clear-input").click()
    assert field.input_value() == ""
    page.locator(".output-placeholder").wait_for()
    assert len(requests(page)) == 1


def test_shared_link_round_trips_symbol_scheme_style_and_view(context, site_server):
    page = open_playground(context, site_server)
    wait_ready(page)
    symbol = '_Z3a&b?"value"'
    page.locator("#playground-input-symbol").fill(symbol)
    page.locator("#playground-select-scheme").select_option("itanium")
    page.locator('label:has(input[name="pg-style"][value="gnu"])').click()
    page.locator('label:has(input[name="pg-format"][value="both"])').click()
    page.get_by_text(f"{symbol} ==> demangled({symbol})", exact=True).wait_for()
    page.locator("#btn-share").click()
    page.wait_for_function("window.__clipboardWrites.length === 1")
    shared_url = page.evaluate("window.__clipboardWrites[0]")
    assert page.evaluate("new URL(location.href).hash")

    restored = context.new_page()
    restored.route(
        "**/playground-worker.js",
        lambda route: route.fulfill(body=FAKE_WORKER, content_type="application/javascript"),
    )
    restored.goto(shared_url, wait_until="domcontentloaded")
    wait_ready(restored)
    assert restored.locator("#playground-input-symbol").input_value() == symbol
    assert restored.locator("#playground-select-scheme").input_value() == "itanium"
    assert restored.locator('input[name="pg-style"][value="gnu"]').is_checked()
    assert restored.locator('input[name="pg-format"][value="both"]').is_checked()
    restored.get_by_text(f"{symbol} ==> demangled({symbol})", exact=True).wait_for()


def test_latest_request_coalesces_queued_inputs_and_ignores_stale_result(context, site_server):
    page = open_playground(context, site_server)
    wait_ready(page)
    field = page.locator("#playground-input-symbol")
    field.fill("slow")
    page.wait_for_function("window.__demangleWorkerEvents.some(event => event.symbol === 'slow')")
    field.fill("middle")
    field.fill("latest")
    page.wait_for_function("window.__demangleWorkerEvents.filter(event => event.type === 'request').length === 2")
    page.get_by_text("demangled(latest)", exact=True).wait_for()
    assert [item["symbol"] for item in requests(page)] == ["slow", "latest"]
    assert page.locator("#output-display").inner_text() == "demangled(latest)"


def test_format_views_update_cached_output_without_another_worker_request(context, site_server):
    page = open_playground(context, site_server)
    wait_ready(page)
    page.locator("#playground-input-symbol").fill("format-symbol")
    page.get_by_text("demangled(format-symbol)", exact=True).wait_for()
    assert len(requests(page)) == 1

    for view, expected in (
        ("both", "format-symbol ==> demangled(format-symbol)"),
        ("base-name", "base(format-symbol)"),
        ("no-params", "no-params(format-symbol)"),
        ("full", "demangled(format-symbol)"),
    ):
        page.locator(f'label:has(input[name="pg-format"][value="{view}"])').click()
        assert page.locator("#output-display").inner_text() == expected
    assert len(requests(page)) == 1


def test_batch_results_preserve_lines_copy_download_and_cached_views(context, site_server, tmp_path):
    page = open_playground(context, site_server)
    wait_ready(page)
    page.locator("#playground-batch-mode").check()
    page.locator("#playground-input-symbol").fill("first\n\ninvalid\nfirst\n")
    page.wait_for_function(
        "document.querySelector('#output-status-indicator').textContent === '5 lines: 2 parsed, 1 failed, 2 blank'"
    )
    rows = page.locator(".batch-table tbody tr")
    assert rows.count() == 5
    assert [rows.nth(i).locator("th").inner_text() for i in range(5)] == ["1", "2", "3", "4", "5"]
    assert "Invalid" in rows.nth(2).inner_text()
    assert "Injected parse failure" in rows.nth(2).inner_text()
    assert page.locator("#playground-signature-panel").is_hidden()
    assert page.locator("#playground-ast-section").is_hidden()
    sent = len(requests(page))
    page.locator('label:has(input[name="pg-format"][value="base-name"])').click()
    assert len(requests(page)) == sent
    assert [rows.nth(i).locator("td").nth(1).inner_text() for i in range(5)] == [
        "base(first)",
        "",
        "invalid",
        "base(first)",
        "",
    ]
    page.locator("#btn-copy-output").click()
    page.wait_for_function("window.__clipboardWrites.length === 1")
    expected = "base(first)\n\ninvalid\nbase(first)\n"
    assert page.evaluate("window.__clipboardWrites[0]") == expected
    with page.expect_download() as download_info:
        page.locator("#btn-download-output").click()
    download = download_info.value
    assert download.suggested_filename == "demangled.txt"
    target = tmp_path / download.suggested_filename
    download.save_as(target)
    assert target.read_text() == expected

    page.locator("#playground-batch-mode").uncheck()
    page.wait_for_function(
        "document.querySelector('.output-container').getAttribute('aria-busy') === 'false' && "
        "document.querySelector('#batch-results').hidden"
    )
    assert page.locator(".batch-table").count() == 0


def test_batch_share_round_trip_and_invalid_options_restore_defaults(context, site_server):
    page = open_playground(context, site_server)
    wait_ready(page)
    symbol = "first\n\n<&é>\n"
    page.locator("#playground-batch-mode").check()
    page.locator("#playground-input-symbol").fill(symbol)
    page.locator("#playground-select-scheme").select_option("rust")
    page.locator('label:has(input[name="pg-style"][value="gnu"])').click()
    page.locator('label:has(input[name="pg-format"][value="both"])').click()
    page.locator("#btn-share").click()
    page.wait_for_function("window.__clipboardWrites.length === 1")
    shared = page.evaluate("window.__clipboardWrites[0]")
    page.goto(shared, wait_until="domcontentloaded")
    wait_ready(page)
    assert page.locator("#playground-batch-mode").is_checked()
    assert page.locator("#playground-input-symbol").input_value() == symbol
    assert page.locator("#playground-select-scheme").input_value() == "rust"
    assert page.locator('input[name="pg-style"][value="gnu"]').is_checked()
    assert page.locator('input[name="pg-format"][value="both"]').is_checked()
    page.evaluate("location.hash = 'symbol=single&language=unknown&style=wrong&view=wrong&mode=wrong'")
    page.get_by_text("demangled(single)", exact=True).wait_for()
    assert not page.locator("#playground-batch-mode").is_checked()
    assert page.locator("#playground-select-scheme").input_value() == "auto"
    assert page.locator('input[name="pg-style"][value="llvm"]').is_checked()
    assert page.locator('input[name="pg-format"][value="full"]').is_checked()


def test_batch_coalescing_clear_and_limits_disable_stale_exports(context, site_server):
    page = open_playground(context, site_server)
    wait_ready(page)
    page.locator("#playground-batch-mode").check()
    field = page.locator("#playground-input-symbol")
    field.fill("slow")
    page.wait_for_function("window.__demangleWorkerEvents.some(event => event.symbol === 'slow')")
    field.fill("latest\ninvalid")
    page.wait_for_function(
        "document.querySelector('#output-status-indicator').textContent === '2 lines: 1 parsed, 1 failed, 0 blank'"
    )
    assert "demangled(latest)" in page.locator("#batch-results").inner_text()
    count = len(requests(page))
    field.fill("\n" * 500)
    page.get_by_text("Limit exceeded", exact=True).wait_for()
    assert len(requests(page)) == count
    assert page.locator("#btn-copy-output").is_disabled()
    assert "500 lines and 256 KiB" in page.locator("#output-error-message").inner_text()
    page.locator("#btn-clear-input").click()
    assert field.input_value() == ""
    assert not page.locator("#playground-batch-mode").is_checked()
    assert page.locator("#batch-results").is_hidden()


def test_share_length_and_clipboard_failures_are_announced_without_breaking_runtime(context, site_server):
    page = open_playground(context, site_server)
    wait_ready(page)
    field = page.locator("#playground-input-symbol")
    field.fill("x" * 8000)
    page.locator("#btn-share").click()
    assert "too long" in page.locator("#playground-feedback").inner_text()
    assert not page.evaluate("location.hash")
    assert page.evaluate("window.__clipboardWrites.length") == 0
    field.fill("usable")
    page.get_by_text("demangled(usable)", exact=True).wait_for()
    page.evaluate("() => { navigator.clipboard.writeText = async () => {throw new Error('denied');}; }")
    page.locator("#btn-share").click()
    page.get_by_text("Copy failed", exact=True).wait_for()
    assert "Clipboard unavailable" in page.locator("#playground-feedback").inner_text()
    assert page.locator("#playground-feedback").get_attribute("role") == "status"
    assert "status-ready" in page.locator("#playground-status-badge").get_attribute("class")


def test_native_radio_and_batch_keyboard_controls_have_focus_and_result_announcements(context, site_server):
    page = open_playground(context, site_server)
    wait_ready(page)
    page.locator('input[name="pg-style"][value="llvm"]').focus()
    page.keyboard.press("ArrowRight")
    assert page.locator('input[name="pg-style"][value="gnu"]').is_checked()
    page.locator("#playground-batch-mode").focus()
    page.keyboard.press("Space")
    assert page.locator("#playground-batch-mode").is_checked()
    assert page.locator("#playground-batch-mode").evaluate("node => getComputedStyle(node).outlineStyle") != "none"
    page.locator("#playground-input-symbol").fill("keyboard")
    page.wait_for_function(
        "document.querySelector('#output-status-indicator').textContent === '1 line: 1 parsed, 0 failed, 0 blank'"
    )
    assert page.locator("#output-status-indicator").get_attribute("role") == "status"
    assert page.locator(".output-container").get_attribute("aria-busy") == "false"


@pytest.mark.parametrize(
    ("color_scheme", "expected_color"),
    [
        ("light", "rgb(25, 103, 210)"),
        ("dark", "rgb(138, 180, 248)"),
    ],
)
def test_textarea_tab_focus_shows_compliant_outline_in_light_and_dark_themes(
    context, site_server, color_scheme, expected_color
):
    page = open_playground(context, site_server)
    page.emulate_media(color_scheme=color_scheme)
    wait_ready(page)
    page.locator("#playground-batch-mode").focus()
    page.keyboard.press("Tab")
    field = page.locator("#playground-input-symbol")
    assert field.evaluate("node => document.activeElement === node")
    styles = field.evaluate(
        """node => {
          const style = getComputedStyle(node);
          return {
            outlineStyle: style.outlineStyle,
            outlineWidth: style.outlineWidth,
            outlineOffset: style.outlineOffset,
            outlineColor: style.outlineColor,
            boxShadow: style.boxShadow,
          };
        }"""
    )
    assert styles["outlineStyle"] == "solid"
    assert styles["outlineWidth"] == "2px"
    assert styles["outlineOffset"] == "2px"
    assert styles["outlineColor"] == expected_color
    assert styles["boxShadow"] == "none"


def test_every_preset_sends_its_symbol_scheme_and_style_to_the_worker(context, site_server):
    page = open_playground(context, site_server)
    wait_ready(page)
    presets = page.locator(".preset-btn")
    total = presets.count()
    for index in range(total):
        preset = presets.nth(index)
        expected_symbol = preset.get_attribute("data-symbol")
        expected_scheme = preset.get_attribute("data-scheme")
        preset.click()
        page.wait_for_function(
            "count => window.__demangleWorkerEvents.filter(event => event.type === 'request').length === count",
            arg=index + 1,
        )
        page.wait_for_function(
            "symbol => document.querySelector('#output-display').textContent === `demangled(${symbol})`",
            arg=expected_symbol,
        )
        sent = requests(page)[-1]
        assert sent["symbol"] == expected_symbol
        assert sent["language"] == expected_scheme
        assert sent["style"] == preset.get_attribute("data-style")
    assert total >= 8


def test_ast_tabs_support_arrow_home_end_keyboard_navigation(context, site_server):
    page = open_playground(context, site_server)
    wait_ready(page)
    tree = page.locator("#tab-btn-tree")
    raw = page.locator("#tab-btn-json")
    tree.focus()
    page.keyboard.press("ArrowRight")
    assert raw.get_attribute("aria-selected") == "true"
    assert page.locator("#ast-json-panel").is_visible()
    assert page.evaluate("document.activeElement.id") == "tab-btn-json"
    page.keyboard.press("Home")
    assert tree.get_attribute("aria-selected") == "true"
    page.keyboard.press("End")
    assert raw.get_attribute("aria-selected") == "true"


def test_ast_reference_navigation_reopens_collapsed_path(context, site_server):
    page = open_playground(context, site_server)
    wait_ready(page)
    page.locator("#playground-input-symbol").fill("graph")
    page.locator(".ast-ref-badge").wait_for()
    page.locator("#btn-ast-collapse").click()
    assert page.locator("#ast-tree-container > details").evaluate("node => node.open")
    page.locator(".ast-ref-badge").click()
    target = page.locator("#ast-node-id-2")
    assert target.evaluate("node => node.open")
    assert page.evaluate("document.activeElement.closest('details')?.id") == "ast-node-id-2"


def test_large_ast_paginates_and_keeps_full_graph_in_raw_json(context, site_server):
    page = open_playground(context, site_server)
    wait_ready(page)
    page.locator("#playground-input-symbol").fill("large-graph")
    page.locator(".ast-summary").first.wait_for()
    array_branch = page.locator("#ast-tree-container details").nth(1)
    array_summary = array_branch.locator(":scope > summary")
    array_summary.focus()
    page.keyboard.press("Enter")
    page.wait_for_function("node => node.open", arg=array_branch.element_handle())
    load_more = page.locator(".ast-load-more")
    load_more.wait_for()
    clicks = 0
    while load_more.is_visible() and not load_more.is_disabled() and clicks < 40:
        load_more.click()
        clicks += 1
    assert clicks > 1
    assert load_more.is_disabled()
    assert page.locator("#ast-render-notice").is_visible()
    page.locator("#tab-btn-json").click()
    assert '"text": "entry-1799"' in page.locator("#ast-json-content").inner_text()


@pytest.mark.parametrize("storage", ["blocked", "invalid"])
def test_theme_storage_cannot_prevent_runtime_startup(context, site_server, storage):
    if storage == "blocked":
        context.add_init_script("""Object.defineProperty(window, 'localStorage', {get() {
          throw new DOMException('Storage blocked', 'SecurityError');
        }});""")
    else:
        context.add_init_script("localStorage.setItem('demangle-theme', 'invalid');")
    page = open_playground(context, site_server)
    page.emulate_media(color_scheme="dark")
    wait_ready(page)
    button = page.locator("#btn-theme-toggle")
    assert page.get_by_role("button", name="Light", exact=True).is_visible()
    assert page.locator('meta[name="color-scheme"]').get_attribute("content") == "light dark"
    button.click()
    assert page.locator('meta[name="color-scheme"]').get_attribute("content") == "light"
    assert page.get_by_role("button", name="Dark", exact=True).is_visible()
    page.locator("#playground-input-symbol").fill("usable")
    page.wait_for_function("document.querySelector('#output-status-indicator').textContent === 'Valid'")


def test_theme_follows_system_until_overridden_and_persists(context, site_server):
    page = open_playground(context, site_server)
    page.emulate_media(color_scheme="light")
    wait_ready(page)
    button = page.locator("#btn-theme-toggle")
    assert page.get_by_role("button", name="Dark", exact=True).is_visible()
    page.emulate_media(color_scheme="dark")
    page.get_by_role("button", name="Light", exact=True).wait_for()
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(26, 27, 30)"
    button.click()
    assert page.evaluate("localStorage.getItem('demangle-theme')") == "light"
    page.reload(wait_until="domcontentloaded")
    assert page.locator('meta[name="color-scheme"]').get_attribute("content") == "light"
    assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == "light"
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(255, 255, 255)"
    wait_ready(page)
    assert page.get_by_role("button", name="Dark", exact=True).is_visible()


def _contrast_ratio(foreground: str, background: str) -> float:
    def luminance(rgb: str) -> float:
        channels = [int(value) / 255 for value in re.findall(r"\d+", rgb)[:3]]
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    lighter, darker = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


@pytest.mark.parametrize("dark_source", ["system", "toggle"])
def test_dark_mode_status_pill_meets_contrast_in_idle_and_batch_states(context, site_server, dark_source):
    page = open_playground(context, site_server)
    page.emulate_media(color_scheme="dark" if dark_source == "system" else "light")
    wait_ready(page)
    if dark_source == "toggle":
        page.locator("#btn-theme-toggle").click()
        assert page.locator('meta[name="color-scheme"]').get_attribute("content") == "dark"

    indicator = page.locator("#output-status-indicator")
    assert indicator.inner_text() == "Idle"
    idle_colors = indicator.evaluate(
        "node => { const s = getComputedStyle(node); return {color: s.color, background: s.backgroundColor}; }"
    )
    assert idle_colors == {"color": "rgb(203, 213, 225)", "background": "rgb(51, 65, 85)"}
    assert _contrast_ratio(idle_colors["color"], idle_colors["background"]) >= 4.5

    page.locator("#playground-batch-mode").check()
    page.locator("#playground-input-symbol").fill("first\ninvalid")
    page.wait_for_function(
        "document.querySelector('#output-status-indicator').textContent === '2 lines: 1 parsed, 1 failed, 0 blank'"
    )
    batch_colors = indicator.evaluate(
        "node => { const s = getComputedStyle(node); return {color: s.color, background: s.backgroundColor}; }"
    )
    assert batch_colors == {"color": "rgb(203, 213, 225)", "background": "rgb(51, 65, 85)"}
    assert _contrast_ratio(batch_colors["color"], batch_colors["background"]) >= 4.5


def test_landmarks_headings_and_groups_are_exposed_and_emoji_are_not(context, site_server):
    page = open_playground(context, site_server)
    wait_ready(page)
    primary_nav = page.get_by_role("navigation", name="Primary")
    assert primary_nav.is_visible()
    assert primary_nav.get_by_role("link", name="Documentation").is_visible()
    assert primary_nav.get_by_role("link", name="GitHub").is_visible()
    assert page.get_by_role("heading", level=1, name="demangle Playground").is_visible()
    expected_h2s = (
        "Mangled Symbol Input",
        "Demangled Output",
        "Structured Signature Decomposition",
        "Syntax Tree",
    )
    for name in expected_h2s:
        assert page.get_by_role("heading", level=2, name=name).is_visible()
    assert page.get_by_role("heading").count() == 1 + len(expected_h2s)
    sig_cells = page.locator("#playground-signature-panel dl.sig-grid > div.sig-cell")
    assert sig_cells.count() == 8
    assert sig_cells.locator("> dt.sig-label").count() == 8
    assert sig_cells.locator("> dd").count() == 8
    for sig_id in (
        "sig-qualified",
        "sig-base",
        "sig-namespace",
        "sig-params",
        "sig-return",
        "sig-calling-conv",
        "sig-qualifiers",
        "sig-special",
    ):
        assert page.locator(f"#playground-signature-panel dl.sig-grid #{sig_id}").count() == 1
    for name in ("Formatting Style", "Output View"):
        assert page.get_by_role("group", name=name).is_visible()
    assert page.get_by_role("region", name="Demangled Output").is_visible()
    spoken = page.evaluate(
        """() => {
          const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
          const found = [];
          while (walker.nextNode()) {
            const node = walker.currentNode;
            if (/\\p{Extended_Pictographic}/u.test(node.data) && !node.parentElement.closest('[aria-hidden="true"]'))
              found.push(node.data.trim());
          }
          return found;
        }"""
    )
    assert spoken == []


@pytest.mark.parametrize(
    "runtime",
    [
        "fake",
        pytest.param(
            "real",
            marks=pytest.mark.skipif(
                os.environ.get("DEMANGLE_PYODIDE_SMOKE") != "1", reason="the real runtime is opt-in"
            ),
        ),
    ],
)
def test_the_page_runs_under_its_content_security_policy(strict_context, site_server, runtime):
    if runtime == "fake":
        page = open_playground(strict_context, site_server)
    else:
        page = strict_context.new_page()
        page.goto(site_server + PLAYGROUND)
    page.locator("#playground-status-badge.status-ready").wait_for(timeout=120_000)
    page.locator("#playground-input-symbol").fill("_ZNSt6vectorIiSaIiEE9push_backERKi")
    page.locator("#output-status-indicator", has_text="Valid").wait_for(timeout=30_000)
    page.locator("#tab-btn-json").click()
    page.locator("#btn-theme-toggle").click()
    page.locator('.preset-btn[data-scheme="rust"]').click()
    page.locator("#detected-scheme-tag", has_text="rust").wait_for(timeout=30_000)
    assert page.evaluate("window.__cspViolations") == []


@pytest.mark.parametrize("modifier", ["Control", "Meta"])
def test_keyboard_shortcuts_focus_demangle_and_clear(context, site_server, modifier):
    page = open_playground(context, site_server)
    wait_ready(page)
    symbol = page.locator("#playground-input-symbol")
    symbol.fill("shortcut")
    page.locator("#btn-theme-toggle").focus()
    page.keyboard.press("Escape")
    assert symbol.input_value() == "shortcut"
    page.keyboard.press(f"{modifier}+k")
    assert symbol.evaluate("node => document.activeElement === node")
    assert symbol.evaluate("node => node.selectionStart === 0 && node.selectionEnd === node.value.length")
    page.keyboard.press(f"{modifier}+Enter")
    page.wait_for_function("document.querySelector('#output-status-indicator').textContent === 'Valid'")
    assert page.locator("#output-display").inner_text() == "demangled(shortcut)"
    page.keyboard.press("Escape")
    assert symbol.input_value() == ""
    assert page.locator("#btn-copy-output").is_disabled()


@pytest.mark.parametrize("stage", ["startup", "parse"])
def test_stalled_worker_times_out_and_retry_recovers(context, site_server, stage):
    page = context.new_page()
    page.clock.install()
    workers = 0

    def worker_route(route):
        nonlocal workers
        workers += 1
        if workers == 1:
            script = (
                "self.onmessage = () => {};"
                if stage == "startup"
                else FAKE_WORKER.replace(
                    'const delay = data.symbol === "slow" ? 240 : 15;',
                    'if (data.symbol === "stalled") return; const delay = 15;',
                )
            )
        else:
            script = FAKE_WORKER
        route.fulfill(body=script, content_type="application/javascript")

    page.route("**/playground-worker.js", worker_route)
    page.goto(site_server + PLAYGROUND, wait_until="domcontentloaded")
    symbol = page.locator("#playground-input-symbol")
    if stage == "parse":
        wait_ready(page)
    symbol.fill("stalled")
    if stage == "parse":
        page.wait_for_function("window.__demangleWorkerEvents.some(event => event.symbol === 'stalled')")
    page.clock.fast_forward(90_001 if stage == "startup" else 15_001)
    page.locator("#btn-retry-runtime").wait_for(state="visible")
    assert page.locator("#btn-copy-output").is_disabled()
    assert page.locator("#btn-copy-ast").is_disabled()
    assert symbol.input_value() == "stalled"
    page.locator("#btn-retry-runtime").click()
    wait_ready(page)
    page.wait_for_function("document.querySelector('#output-status-indicator').textContent === 'Valid'")
    assert workers == 2
    assert page.locator("#output-display").inner_text() == "demangled(stalled)"


def test_runtime_failure_exposes_retry_and_retry_initializes_worker(context, site_server):
    page = context.new_page()
    workers = 0

    def worker_route(route):
        nonlocal workers
        workers += 1
        script = (
            'setTimeout(() => self.postMessage({type:"error",message:"Injected startup failure"}), 50);'
            if workers == 1
            else FAKE_WORKER
        )
        route.fulfill(body=script, content_type="application/javascript")

    page.route("**/playground-worker.js", worker_route)
    page.goto(site_server + PLAYGROUND, wait_until="domcontentloaded")
    page.get_by_role("button", name="Retry runtime").wait_for(state="visible")
    page.locator("#btn-retry-runtime").click()
    wait_ready(page)
    assert workers == 2
    assert "Injected startup failure" not in page.locator("#playground-status-text").inner_text()


def test_request_error_preserves_input_and_runtime_and_next_request_recovers(context, site_server):
    worker_script = FAKE_WORKER.replace(
        'if (data.type !== "demangle") return;',
        'if (data.type !== "demangle") return; if (data.symbol === "request-error") {self.postMessage({type: "request-error", id: data.id, message: "Injected request failure"}); return;}',
    )
    page = open_playground(context, site_server, worker_script=worker_script)
    wait_ready(page)
    page.locator("#playground-batch-mode").check()
    field = page.locator("#playground-input-symbol")
    field.fill("request-error")
    page.get_by_text("Error", exact=True).wait_for()
    assert field.input_value() == "request-error"
    assert "Injected request failure" in page.locator("#output-error-message").inner_text()
    assert page.locator("#output-error-banner").is_visible()
    assert page.locator("#btn-retry-runtime").is_hidden()
    assert page.locator("#btn-copy-output").is_disabled()
    assert "status-ready" in page.locator("#playground-status-badge").get_attribute("class")
    field.fill("recovered")
    page.wait_for_function(
        "document.querySelector('#output-status-indicator').textContent === '1 line: 1 parsed, 0 failed, 0 blank'"
    )
    assert "demangled(recovered)" in page.locator("#batch-results").inner_text()


@pytest.mark.parametrize("width", [320, 375, 768, 1024, 1280, 1440, 1512, 1728, 1920, 2560])
@pytest.mark.parametrize("font_scale", [1, 2])
def test_layout_fits_viewport_with_enlarged_root_font(context, site_server, width, font_scale):
    page = open_playground(context, site_server)
    page.set_viewport_size({"width": width, "height": 1000})
    page.evaluate(
        "scale => { const root = document.documentElement; root.style.fontSize = `${parseFloat(getComputedStyle(root).fontSize) * scale}px`; }",
        font_scale,
    )
    wait_ready(page)
    page.wait_for_timeout(100)
    metrics = page.evaluate(
        """() => {
          const root = document.querySelector('#playground-app');
          const bounds = root.getBoundingClientRect();
          const nav = document.querySelector('.playground-nav-inner').getBoundingClientRect();
          const innerEdges = ['.presets-label', '.playground-input-card .card-title', '#playground-input-symbol',
            '.control-label', '#output-display', '.sig-cell', '#ast-tree-container']
            .map(selector => root.querySelector(selector).getBoundingClientRect().left);
          const formatRows = Object.values([...root.querySelectorAll('#control-group-format .segmented-option')]
            .reduce((rows, node) => {const top = Math.round(node.getBoundingClientRect().top);
              rows[top] = (rows[top] || 0) + 1; return rows;}, {}));
          const siblings = [...root.children].map(element => element.getBoundingClientRect());
          const controls = [...root.querySelectorAll('button, select, input, textarea')]
            .filter(element => element.getClientRects().length)
            .map(element => element.getBoundingClientRect());
          const groupContent = [...root.querySelectorAll('.control-group')].flatMap(group =>
            [...group.querySelectorAll(':scope > .select-wrapper > select, :scope > .segmented-control')]
              .map(element => [group.getBoundingClientRect(), element.getBoundingClientRect()])
          );
          const segmentOverlaps = [...root.querySelectorAll('.segmented-control')].flatMap(control => {
            const boxes = [...control.querySelectorAll('.segmented-option')].map(element => element.getBoundingClientRect());
            const overlaps = [];
            for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
              if (boxes[i].left < boxes[j].right - 0.5 && boxes[j].left < boxes[i].right - 0.5 &&
                  boxes[i].top < boxes[j].bottom - 0.5 && boxes[j].top < boxes[i].bottom - 0.5) overlaps.push([i, j]);
            }
            return overlaps;
          });
              const overflowing = [...document.body.querySelectorAll('*')].filter(element => {
                const box = element.getBoundingClientRect();
                return box.width > 0 && box.height > 0 && box.right > document.documentElement.clientWidth + 1;
              }).slice(0, 20).map(element => ({tag: element.tagName, id: element.id, className: String(element.className).slice(0, 60), left: element.getBoundingClientRect().left, right: element.getBoundingClientRect().right}));
          return {
            documentWidth: document.documentElement.scrollWidth,
            viewportWidth: document.documentElement.clientWidth,
            rootLeft: bounds.left, rootRight: bounds.right,
            rootWidth: bounds.width, navLeft: nav.left, navRight: nav.right, innerEdges, formatRows,
            siblingBoxes: siblings.map(box => [box.top, box.bottom]),
            controlBoxes: controls.map(box => [box.left, box.right]),
            groupContent: groupContent.map(([group, child]) => [group.left, group.right, group.top, group.bottom, child.left, child.right, child.top, child.bottom]),
                segmentOverlaps, overflowing
          };
        }"""
    )
    assert metrics["documentWidth"] <= metrics["viewportWidth"], json.dumps(metrics["overflowing"])
    assert metrics["rootLeft"] >= 0 and metrics["rootRight"] <= width
    assert metrics["rootLeft"] >= 16 * font_scale
    assert metrics["rootWidth"] <= 1440 * font_scale
    assert abs(metrics["rootLeft"] - (width - metrics["rootRight"])) <= 1
    assert abs(metrics["navLeft"] - metrics["rootLeft"]) <= 1
    assert abs(metrics["navRight"] - metrics["rootRight"]) <= 1
    assert max(metrics["innerEdges"]) - min(metrics["innerEdges"]) <= 1
    assert metrics["formatRows"] in ([4], [2, 2])
    assert all(
        metrics["siblingBoxes"][i][1] <= metrics["siblingBoxes"][i + 1][0] + 1
        for i in range(len(metrics["siblingBoxes"]) - 1)
    )
    assert all(left >= 0 and right <= width for left, right in metrics["controlBoxes"])
    assert all(
        left <= child_left + 1 and child_right <= right + 1 and top <= child_top + 1 and child_bottom <= bottom + 1
        for left, right, top, bottom, child_left, child_right, child_top, child_bottom in metrics["groupContent"]
    )
    assert all(not overlaps for overlaps in metrics["segmentOverlaps"])


@pytest.mark.skipif(os.environ.get("DEMANGLE_PYODIDE_SMOKE") != "1", reason="the real runtime is opt-in")
def test_real_pyodide_runtime_version_presets_invalid_symbol_and_default_auto(context, site_server):
    requested = []
    context.on("request", lambda request: requested.append(request.url))
    page = context.new_page()
    page.goto(site_server + PLAYGROUND, wait_until="domcontentloaded")
    page.wait_for_function(
        f"document.querySelector('#playground-engine-version').textContent.includes('Pyodide {PYODIDE_VERSION}') || "
        "document.querySelector('#playground-status-badge').classList.contains('status-error')",
        timeout=120_000,
    )
    assert f"Pyodide {PYODIDE_VERSION}" in page.locator("#playground-engine-version").inner_text(), page.locator(
        "#playground-status-text"
    ).inner_text()
    # The runtime comes from the site itself: starting Python asks no other host for anything.
    assert any(url.endswith("/assets/pyodide/pyodide.asm.wasm") for url in requested)
    assert [url for url in requested if not url.startswith((site_server, "data:", "blob:"))] == []
    assert page.locator("#playground-select-scheme").input_value() == "auto"

    page.locator("#playground-input-symbol").fill("_ZNSt6vectorIiSaIiEE9push_backERKi")
    page.get_by_text("Valid", exact=True).wait_for(timeout=30_000)
    assert page.locator("#detected-scheme-tag").inner_text() == "itanium"

    presets = page.locator(".preset-btn")
    for index in range(presets.count()):
        preset = presets.nth(index)
        expected_scheme = preset.get_attribute("data-scheme")
        preset.click()
        page.wait_for_function(
            "['Valid', 'Unchanged'].includes(document.querySelector('#output-status-indicator').textContent)",
            timeout=30_000,
        )
        assert page.locator("#playground-select-scheme").input_value() == expected_scheme
        assert page.locator("#detected-scheme-tag").inner_text() == expected_scheme

    # Style and output-format changes are wired to a successful real result as well.
    itanium = page.locator('.preset-btn[data-scheme="itanium"]').first
    itanium.click()
    page.wait_for_function("document.querySelector('#output-status-indicator').textContent === 'Valid'")
    page.locator('label:has(input[name="pg-style"][value="gnu"])').click()
    page.wait_for_function("document.querySelector('#output-status-indicator').textContent === 'Valid'")
    page.locator('label:has(input[name="pg-format"][value="both"])').click()
    assert " ==> " in page.locator("#output-display").inner_text()

    page.locator("#playground-input-symbol").fill("not-a-mangled-symbol")
    page.get_by_text("Unrecognized", exact=True).wait_for()
    assert page.locator("#output-error-banner").is_visible()

    page.locator("#playground-input-symbol").fill("_Z")
    page.get_by_text("Invalid", exact=True).wait_for()
    page.locator("#playground-input-symbol").fill("_ZN3foo3barEi\n\nmemcpy\n_Z\n")
    page.locator("#playground-select-scheme").select_option("auto")
    page.locator("#playground-batch-mode").check()
    page.wait_for_function(
        "document.querySelector('#output-status-indicator').textContent === '5 lines: 1 parsed, 2 failed, 2 blank'",
        timeout=30_000,
    )
    rows = page.locator(".batch-table tbody tr")
    assert "foo::bar(int)" in rows.nth(0).inner_text()
    assert "Unrecognized" in rows.nth(2).inner_text()
    assert "Invalid" in rows.nth(3).inner_text()
    page.locator('label:has(input[name="pg-format"][value="full"])').click()
    page.locator("#btn-copy-output").click()
    page.wait_for_function("window.__clipboardWrites.length === 1")
    assert page.evaluate("window.__clipboardWrites[0]") == "foo::bar(int)\n\nmemcpy\n_Z\n"


@pytest.mark.parametrize("width", [320, 768])
def test_populated_batch_layout_and_actions_fit_with_enlarged_text(context, site_server, width):
    page = open_playground(context, site_server)
    page.set_viewport_size({"width": width, "height": 1000})
    page.evaluate("document.documentElement.style.fontSize = '32px'")
    wait_ready(page)
    page.locator("#playground-batch-mode").check()
    page.locator("#playground-input-symbol").fill("long-" + "x" * 100 + "\ninvalid")
    page.wait_for_function("document.querySelector('#output-status-indicator').textContent.startsWith('2 lines:')")
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    metrics = page.locator(".playground-output-card .card-header").evaluate(
        """header => {
          const boxes = [...header.children].map(node => node.getBoundingClientRect());
          const [a, b] = boxes;
          const table = document.querySelector('.batch-table');
          return {overlap: a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1,
            tableFits: table.scrollWidth <= table.clientWidth + 1};
        }"""
    )
    assert not metrics["overlap"]
    assert metrics["tableFits"]


@pytest.mark.parametrize("width", [320, 1440])
@pytest.mark.parametrize("mode", ["signature", "error", "batch", "json"])
def test_populated_panels_and_dark_theme_keep_content_inside_the_shell(context, site_server, width, mode):
    page = open_playground(context, site_server)
    page.set_viewport_size({"width": width, "height": 1000})
    page.emulate_media(color_scheme="dark")
    wait_ready(page)
    if mode == "batch":
        page.locator("#playground-batch-mode").check()
    page.locator("#playground-input-symbol").fill("invalid" if mode == "error" else "long-" + "x" * 160)
    expected = "1 line: 1 parsed, 0 failed, 0 blank" if mode == "batch" else "Invalid" if mode == "error" else "Valid"
    page.wait_for_function(
        "expected => document.querySelector('#output-status-indicator').textContent === expected", arg=expected
    )
    if mode == "json":
        page.locator("#tab-btn-json").click()
        assert page.locator(".ast-json-pre").evaluate("node => node.scrollWidth > node.clientWidth")
    if mode == "error":
        assert page.locator("#output-error-banner").is_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    assert page.locator("#playground-app").evaluate(
        """root => {
          const bounds = root.getBoundingClientRect();
          return [...root.querySelectorAll('button, select, textarea, .card-header, .sig-cell')]
            .filter(node => node.getClientRects().length)
            .every(node => {const box = node.getBoundingClientRect();
              return box.left >= bounds.left - 1 && box.right <= bounds.right + 1;});
        }"""
    )


@pytest.mark.parametrize("width", [320, 768, 1440])
def test_every_documentation_page_keeps_its_content_gutters_and_contains_overflow(context, site_server, width):
    page = context.new_page()
    page.set_viewport_size({"width": width, "height": 1000})
    pages = [path for path in SITE.rglob("index.html") if path.parent != SITE / "playground"]
    pages.append(SITE / "404.html")
    for path in sorted(pages):
        page.goto(site_server + "/" + path.relative_to(SITE).as_posix(), wait_until="domcontentloaded")
        metrics = page.locator(".md-content__inner").evaluate(
            """content => {
              const bounds = content.getBoundingClientRect();
              return {left: bounds.left, right: bounds.right,
                width: document.documentElement.clientWidth, scrollWidth: document.documentElement.scrollWidth};
            }"""
        )
        assert metrics["scrollWidth"] <= metrics["width"], str(path.relative_to(SITE))
        assert metrics["left"] > 0 and metrics["right"] < width, str(path.relative_to(SITE))


def test_no_page_of_the_built_site_loads_anything_from_another_host():
    """A script, stylesheet, image or frame from a third party is that party's to change. The
    site serves its own: no font stylesheet, no badge image, no CDN runtime."""
    loads = re.compile(
        r"""<(?:script|img|iframe|source|video|audio|object|embed)\b[^>]*?\bsrc=["']((?:https?:)?//[^"']+)"""
        r"""|<link\b(?=[^>]*\brel=["'](?:stylesheet|preconnect|preload|modulepreload|icon)["'])[^>]*?\bhref=["']((?:https?:)?//[^"']+)"""
    )
    pages = sorted(SITE.rglob("*.html"))
    assert pages, "run `python docs/build.py` first"
    found = {
        (page.relative_to(SITE).as_posix(), a or b) for page in pages for a, b in loads.findall(page.read_text("utf-8"))
    }
    assert found == set()


def test_every_page_of_the_built_site_refuses_other_hosts_by_policy():
    """The theme's bundle can still ask for one, a polyfill from unpkg.com in a browser
    without `ResizeObserver` among others; the policy is what stops it there."""
    pages = sorted(SITE.rglob("*.html"))
    assert pages, "run `mkdocs build --strict` first"
    policy = re.compile(r"""<meta http-equiv="Content-Security-Policy" content="default-src 'self';""")
    assert [page.relative_to(SITE).as_posix() for page in pages if not policy.search(page.read_text("utf-8"))] == []


def test_a_documentation_page_asks_no_other_host_for_anything(context, site_server):
    """What the tags above cannot show: a script that fetches, as Material's own repository
    link does for the star count."""
    page = context.new_page()
    asked = []
    page.on("request", lambda request: asked.append(request.url))
    page.goto(site_server + "/usage/", wait_until="networkidle")
    assert asked and [url for url in asked if not url.startswith(site_server + "/")] == []
