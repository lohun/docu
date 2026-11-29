import base64
from types import SimpleNamespace

import httpx
import pytest

from app.config import Settings
from app.scraper import worker_pool

FULL_PAGE_PNG = b"full-page-png"
VIEWPORT_PNG = b"viewport-png"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"

PAGES = {
    "https://example.org/docs": """
    <html>
      <body>
        <div id="content">
          <h1>Main Doc</h1>
          <a href="/docs/page2">Page 2</a>
          <a href="https://external.com">External</a>
        </div>
      </body>
    </html>
    """,
    "https://example.org/docs/page2": """
    <html>
      <body>
        <div id="content">
          <h2>Page 2 Content</h2>
          <a href="/docs">Main Doc</a>
        </div>
      </body>
    </html>
    """,
}


def _install_fake_chrome(monkeypatch, pages: dict[str, str]) -> list:
    instances: list = []

    class FakeChrome:
        def __init__(self, options=None, **kwargs):
            self.options = options
            self.current_url = None
            self.quit_called = False
            self.cdp_calls: list[tuple[str, dict]] = []
            instances.append(self)

        def set_page_load_timeout(self, seconds: float) -> None:
            self.page_load_timeout = seconds

        def get(self, url: str) -> None:
            if url not in pages:
                raise RuntimeError(f"unexpected URL: {url}")
            self.current_url = url

        @property
        def page_source(self) -> str:
            return pages[self.current_url]

        def execute_cdp_cmd(self, cmd: str, params: dict) -> dict:
            self.cdp_calls.append((cmd, params))
            if cmd == "Page.getLayoutMetrics":
                return {"cssContentSize": {"width": 1200, "height": 3000}}
            if cmd == "Page.captureScreenshot":
                return {"data": base64.b64encode(FULL_PAGE_PNG).decode()}
            return {}

        def get_screenshot_as_png(self) -> bytes:
            return VIEWPORT_PNG

        def quit(self) -> None:
            self.quit_called = True

    monkeypatch.setattr("selenium.webdriver.Chrome", FakeChrome)
    return instances


def _use_selenium(monkeypatch) -> None:
    monkeypatch.setattr(
        worker_pool,
        "get_settings",
        lambda: SimpleNamespace(headless_browser="selenium"),
    )


def test_headless_browser_defaults_to_playwright(monkeypatch) -> None:
    monkeypatch.delenv("DOCVERSION_HEADLESS_BROWSER", raising=False)
    assert Settings(_env_file=None).headless_browser == "playwright"


def test_headless_browser_env_override(monkeypatch) -> None:
    monkeypatch.setenv("DOCVERSION_HEADLESS_BROWSER", "selenium")
    assert Settings(_env_file=None).headless_browser == "selenium"


@pytest.mark.anyio
async def test_selenium_recursive_scrape_and_full_page_screenshot(monkeypatch) -> None:
    instances = _install_fake_chrome(monkeypatch, PAGES)
    _use_selenium(monkeypatch)

    pool = worker_pool.ScraperWorkerPool()
    content, content_hash, screenshot = await pool.scrape_url(
        "https://example.org/docs",
        css_scope_selector="#content",
        capture_screenshot=True,
        max_pages=10,
    )

    assert "--- Page: https://example.org/docs ---" in content
    assert "Main Doc" in content
    assert "--- Page: https://example.org/docs/page2 ---" in content
    assert "Page 2 Content" in content
    assert "external.com" not in content
    assert len(content_hash) == 64
    assert screenshot == FULL_PAGE_PNG

    assert len(instances) == 1
    driver = instances[0]
    assert driver.quit_called is True
    assert driver.page_load_timeout == 30
    assert any(
        cmd == "Page.captureScreenshot" and params.get("captureBeyondViewport") is True
        for cmd, params in driver.cdp_calls
    )


@pytest.mark.anyio
async def test_selenium_failure_falls_back_to_httpx(monkeypatch) -> None:
    class BrokenChrome:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("chrome unavailable")

    monkeypatch.setattr("selenium.webdriver.Chrome", BrokenChrome)
    _use_selenium(monkeypatch)

    async def mock_get(self, url, **kwargs):
        req = httpx.Request("GET", str(url))
        if str(url) == "https://example.org/docs":
            return httpx.Response(
                200,
                text="<html><body><h1>Fallback Content</h1></body></html>",
                request=req,
            )
        return httpx.Response(404, text="Not Found", request=req)

    monkeypatch.setattr(httpx.AsyncClient, "get", mock_get)

    pool = worker_pool.ScraperWorkerPool()
    content, _, screenshot = await pool.scrape_url("https://example.org/docs")

    assert "Fallback Content" in content
    assert screenshot is None
