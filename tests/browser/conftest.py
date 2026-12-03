"""The browser checks (DASH-1): the dashboard and the hub in Chromium, through Playwright for Python.

Playwright is a dev-only dependency, optional as Node is: without it, or without its browser
(`python -m playwright install chromium`), every check here is skipped. `dev/release_check.py --browser`
requires them.
"""

from __future__ import annotations

import pytest

sync_api = pytest.importorskip("playwright.sync_api", reason="Playwright isn't installed (a dev-only dependency)")


@pytest.fixture(scope="module")
def chromium():
    """Chromium, for one module: Playwright's sync API runs an event loop on this thread until it stops, so it never
    outlives the browser checks (the rest of the suite calls asyncio.run)."""
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Exception:  # noqa: BLE001 - its browser isn't downloaded
            pytest.skip("Playwright's Chromium isn't installed: python -m playwright install chromium")
        yield browser
        browser.close()


@pytest.fixture
def page(chromium):
    """A fresh page; every console error and every refused resource (the content security policy) is kept."""
    context = chromium.new_context(viewport={"width": 1280, "height": 900})
    opened = context.new_page()
    opened.problems = []
    opened.on("console", lambda message: opened.problems.append(message.text) if message.type == "error" else None)
    opened.on("pageerror", lambda error: opened.problems.append(str(error)))
    yield opened
    context.close()


@pytest.fixture
def dash(tmp_path, monkeypatch):
    from served import served_signin
    with served_signin(tmp_path, monkeypatch) as served:
        yield served
