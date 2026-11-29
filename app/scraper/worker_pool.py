import asyncio
import base64
import hashlib
import logging
import math
from contextlib import asynccontextmanager
from typing import AsyncGenerator
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from app.config import get_settings
from app.security import SSRFError, validate_target_url

logger = logging.getLogger(__name__)

_IGNORE_EXTENSIONS = (
    ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".css", ".js",
    ".zip", ".tar", ".gz", ".mp4", ".mp3", ".avi", ".mov", ".woff", ".woff2"
)

_SCRAPE_TIMEOUT_SECONDS = 30


def _is_internal_link(target_url: str, base_url: str) -> bool:
    target_parsed = urlparse(target_url)
    base_parsed = urlparse(base_url)
    if target_parsed.scheme not in ("http", "https"):
        return False
    return target_parsed.netloc.lower() == base_parsed.netloc.lower()


def _normalize_link(raw_href: str, current_page_url: str) -> str | None:
    if not raw_href:
        return None
    raw_href = raw_href.strip()
    if raw_href.startswith(("mailto:", "tel:", "javascript:", "data:", "ftp:")):
        return None

    joined = urljoin(current_page_url, raw_href)
    parsed = urlparse(joined)
    if parsed.scheme not in ("http", "https"):
        return None

    # Strip fragment
    normalized = parsed._replace(fragment="").geturl()

    # Check extension
    path_lower = parsed.path.lower()
    if any(path_lower.endswith(ext) for ext in _IGNORE_EXTENSIONS):
        return None

    return normalized


def _extract_links_from_html(html: str, current_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    links: list[str] = []
    for a in soup.find_all("a", href=True):
        href = a.get("href")
        normalized = _normalize_link(href, current_url)
        if normalized:
            links.append(normalized)
    return links


def _scope_html_content(raw_html: str, css_scope_selector: str | None) -> str:
    if not css_scope_selector:
        return raw_html
    soup = BeautifulSoup(raw_html, "html.parser")
    scoped = soup.select_one(css_scope_selector)
    return scoped.get_text("\n") if scoped else raw_html


def _format_pages(scraped_pages: list[tuple[str, str]]) -> str:
    if not scraped_pages:
        return ""
    if len(scraped_pages) == 1:
        return scraped_pages[0][1]
    return "\n\n".join(
        f"--- Page: {page_url} ---\n{page_content}"
        for page_url, page_content in scraped_pages
    )


async def _scrape_with_playwright(
    validated_url: str,
    css_scope_selector: str | None,
    capture_screenshot: bool,
    max_pages: int,
) -> tuple[list[tuple[str, str]], bytes | None]:
    from playwright.async_api import async_playwright

    screenshot: bytes | None = None
    scraped_pages: list[tuple[str, str]] = []
    visited_urls: set[str] = {validated_url}
    to_visit: list[str] = [validated_url]

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()

            while to_visit and len(scraped_pages) < max_pages:
                current_url = to_visit.pop(0)

                try:
                    valid_current = validate_target_url(current_url)
                except SSRFError:
                    continue

                try:
                    await page.goto(
                        valid_current,
                        timeout=_SCRAPE_TIMEOUT_SECONDS * 1000,
                        wait_until="domcontentloaded",
                    )
                except Exception:
                    continue

                if css_scope_selector:
                    element = await page.query_selector(css_scope_selector)
                    if element:
                        content = await element.inner_text()
                    else:
                        content = await page.content()
                else:
                    content = await page.content()

                scraped_pages.append((valid_current, content))

                if valid_current == validated_url and capture_screenshot:
                    try:
                        screenshot = await page.screenshot(full_page=True)
                    except Exception:
                        pass

                # Discover internal links
                try:
                    raw_links = await page.eval_on_selector_all(
                        "a[href]", "els => els.map(e => e.getAttribute('href'))"
                    )
                except Exception:
                    raw_links = []

                for href in raw_links:
                    normalized = _normalize_link(href, valid_current)
                    if (
                        normalized
                        and normalized not in visited_urls
                        and _is_internal_link(normalized, validated_url)
                    ):
                        visited_urls.add(normalized)
                        to_visit.append(normalized)
        finally:
            await browser.close()

    return scraped_pages, screenshot


def _capture_full_page_screenshot(driver) -> bytes:
    try:
        metrics = driver.execute_cdp_cmd("Page.getLayoutMetrics", {})
        content_size = metrics.get("cssContentSize") or metrics.get("contentSize") or {}
        width = math.ceil(content_size.get("width", 0))
        height = math.ceil(content_size.get("height", 0))
        if width <= 0 or height <= 0:
            return driver.get_screenshot_as_png()

        result = driver.execute_cdp_cmd(
            "Page.captureScreenshot",
            {
                "format": "png",
                "fromSurface": True,
                "captureBeyondViewport": True,
                "clip": {
                    "x": 0,
                    "y": 0,
                    "width": width,
                    "height": height,
                    "scale": 1,
                },
            },
        )
        data = result.get("data")
        if not data:
            return driver.get_screenshot_as_png()
        return base64.b64decode(data)
    except Exception:
        return driver.get_screenshot_as_png()


def _scrape_with_selenium(
    validated_url: str,
    css_scope_selector: str | None,
    capture_screenshot: bool,
    max_pages: int,
) -> tuple[list[tuple[str, str]], bytes | None]:
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options

    options = Options()
    options.add_argument("--headless=new")
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1920,1080")
    options.page_load_strategy = "eager"

    driver = webdriver.Chrome(options=options)
    screenshot: bytes | None = None
    scraped_pages: list[tuple[str, str]] = []
    visited_urls: set[str] = {validated_url}
    to_visit: list[str] = [validated_url]

    try:
        driver.set_page_load_timeout(_SCRAPE_TIMEOUT_SECONDS)

        while to_visit and len(scraped_pages) < max_pages:
            current_url = to_visit.pop(0)

            try:
                valid_current = validate_target_url(current_url)
            except SSRFError:
                continue

            try:
                driver.get(valid_current)
            except Exception:
                continue

            raw_html = driver.page_source
            content = _scope_html_content(raw_html, css_scope_selector)
            scraped_pages.append((valid_current, content))

            if valid_current == validated_url and capture_screenshot:
                try:
                    screenshot = _capture_full_page_screenshot(driver)
                except Exception:
                    pass

            # Discover internal links
            for link in _extract_links_from_html(raw_html, valid_current):
                if link not in visited_urls and _is_internal_link(link, validated_url):
                    visited_urls.add(link)
                    to_visit.append(link)
    finally:
        try:
            driver.quit()
        except Exception:
            pass

    return scraped_pages, screenshot


async def _scrape_with_httpx(
    validated_url: str,
    css_scope_selector: str | None,
    max_pages: int,
) -> tuple[list[tuple[str, str]], None]:
    import httpx

    scraped_pages: list[tuple[str, str]] = []
    visited_urls: set[str] = {validated_url}
    to_visit: list[str] = [validated_url]

    async with httpx.AsyncClient(
        timeout=float(_SCRAPE_TIMEOUT_SECONDS), follow_redirects=True
    ) as client:
        while to_visit and len(scraped_pages) < max_pages:
            current_url = to_visit.pop(0)

            try:
                valid_current = validate_target_url(current_url)
            except SSRFError:
                continue

            try:
                resp = await client.get(valid_current)
                resp.raise_for_status()
                raw_html = resp.text
            except Exception:
                continue

            content = _scope_html_content(raw_html, css_scope_selector)
            scraped_pages.append((valid_current, content))

            # Discover internal links
            for link in _extract_links_from_html(raw_html, valid_current):
                if link not in visited_urls and _is_internal_link(link, validated_url):
                    visited_urls.add(link)
                    to_visit.append(link)

    return scraped_pages, None


class ScraperWorkerPool:
    def __init__(self, max_concurrency: int = 3) -> None:
        self.max_concurrency = max(1, min(max_concurrency, 5))
        self._semaphore = asyncio.Semaphore(self.max_concurrency)

    @asynccontextmanager
    async def acquire(self) -> AsyncGenerator[None, None]:
        async with self._semaphore:
            yield

    async def scrape_url(
        self,
        url: str,
        css_scope_selector: str | None = None,
        capture_screenshot: bool = False,
        max_pages: int = 25,
    ) -> tuple[str, str, bytes | None]:
        # 1. SSRF Target Validation
        validated_url = validate_target_url(url)

        async with self.acquire():
            engine = (get_settings().headless_browser or "playwright").strip().lower()
            if engine not in ("playwright", "selenium"):
                logger.warning(
                    "Unknown DOCVERSION_HEADLESS_BROWSER=%r; falling back to playwright",
                    engine,
                )
                engine = "playwright"

            try:
                if engine == "selenium":
                    scraped_pages, screenshot = await asyncio.to_thread(
                        _scrape_with_selenium,
                        validated_url,
                        css_scope_selector,
                        capture_screenshot,
                        max_pages,
                    )
                else:
                    scraped_pages, screenshot = await _scrape_with_playwright(
                        validated_url,
                        css_scope_selector,
                        capture_screenshot,
                        max_pages,
                    )
            except Exception:
                # Fallback to HTTP client fetch if the browser engine fails.
                scraped_pages, screenshot = await _scrape_with_httpx(
                    validated_url,
                    css_scope_selector,
                    max_pages,
                )

            full_content = _format_pages(scraped_pages)
            content_hash = hashlib.sha256(full_content.encode("utf-8")).hexdigest()
            return full_content, content_hash, screenshot
