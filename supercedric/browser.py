"""Browser lifecycle shared by the interactive CRM commands."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from playwright.async_api import Browser, Page, async_playwright


async def new_crm_page(browser: Browser) -> Page:
    page = await browser.new_page(locale="en-US", viewport={"width": 1440, "height": 960})
    page.set_default_timeout(15_000)
    return page


@asynccontextmanager
async def browser_page(*, headless: bool, channel: str | None) -> AsyncIterator[Page]:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=headless, channel=channel)
        page = await new_crm_page(browser)
        try:
            yield page
        finally:
            await page.context.close()
