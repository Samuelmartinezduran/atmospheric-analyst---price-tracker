"""BrowserSession sin navegador: Playwright se sustituye por objetos falsos."""

from types import SimpleNamespace

import pytest
from playwright.sync_api import Error as PlaywrightError

from app.scrapers import base
from app.scrapers.base import BrowserSession, ForeignRedirectError, ScraperError

HTML = "<html><body>" + "producto " * 40 + "</body></html>"


class FakePage:
    def __init__(self, browser) -> None:
        self.browser = browser
        self.url = ""

    def route(self, *_args) -> None:
        pass

    def goto(self, url, **_kwargs) -> None:
        action = self.browser.on_goto.pop(0) if self.browser.on_goto else None
        if action == "crash":
            self.browser.connected = False
            raise PlaywrightError("Target page, context or browser has been closed")
        if action == "blocked":
            raise PlaywrightError(f"net::ERR_BLOCKED_BY_CLIENT at {url}")
        self.url = action if isinstance(action, str) and action.startswith("http") else url

    def wait_for_timeout(self, _ms) -> None:
        pass

    def content(self) -> str:
        return HTML


class FakeContext:
    def __init__(self, browser) -> None:
        self.browser = browser

    def new_page(self) -> FakePage:
        return FakePage(self.browser)

    def close(self) -> None:
        if not self.browser.connected:
            raise PlaywrightError("Browser has been closed")


class FakeBrowser:
    def __init__(self, on_goto=None) -> None:
        self.connected = True
        self.on_goto = list(on_goto or [])

    def is_connected(self) -> bool:
        return self.connected

    def new_context(self, **_kwargs) -> FakeContext:
        if not self.connected:
            raise PlaywrightError("Browser has been closed")
        return FakeContext(self)

    def close(self) -> None:
        self.connected = False


def session_with(*browsers: FakeBrowser) -> tuple[BrowserSession, list]:
    queue = list(browsers)
    launched = []

    def launch(**_kwargs):
        browser = queue.pop(0)
        launched.append(browser)
        return browser

    session = BrowserSession()
    session._playwright = SimpleNamespace(chromium=SimpleNamespace(launch=launch))
    session._browser = session._launch()
    return session, launched


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(base.time, "sleep", lambda _s: None)


def test_a_dead_browser_is_relaunched_before_the_next_product() -> None:
    session, launched = session_with(FakeBrowser(), FakeBrowser())
    launched[0].connected = False  # se cayó al terminar el producto anterior

    assert session.fetch_html("https://www.amazon.es/dp/B0DTHV8THW") == HTML
    assert len(launched) == 2


def test_a_crash_mid_page_is_retried_with_a_new_browser() -> None:
    session, launched = session_with(FakeBrowser(on_goto=["crash"]), FakeBrowser())

    assert session.fetch_html("https://www.amazon.es/dp/B0DTHV8THW") == HTML
    assert len(launched) == 2


def test_a_redirect_out_of_the_store_is_not_retried() -> None:
    session, launched = session_with(FakeBrowser(on_goto=["blocked", "blocked", "blocked"]))

    with pytest.raises(ForeignRedirectError):
        session.fetch_html("https://www.amazon.es/dp/B0DTHV8THW")
    assert launched[0].on_goto == ["blocked", "blocked"]  # solo se intentó una vez


def test_a_final_url_outside_the_store_is_rejected() -> None:
    session, _ = session_with(FakeBrowser(on_goto=["http://169.254.169.254/"]))

    with pytest.raises(ForeignRedirectError):
        session.fetch_html("https://www.amazon.es/dp/B0DTHV8THW")


def test_gives_up_after_the_configured_attempts(monkeypatch) -> None:
    monkeypatch.setattr(BrowserSession().settings, "scraper_max_retries", 1)
    browsers = [FakeBrowser(on_goto=["crash"]) for _ in range(2)]
    session, launched = session_with(*browsers)

    with pytest.raises(ScraperError, match="tras 2 intentos"):
        session.fetch_html("https://www.amazon.es/dp/B0DTHV8THW")
    assert len(launched) == 2


def test_must_be_used_inside_with() -> None:
    with pytest.raises(RuntimeError):
        BrowserSession().fetch_html("https://www.amazon.es/dp/B0DTHV8THW")
