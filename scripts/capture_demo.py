"""Capture the public example on a clean local Streamlit instance. Requires Playwright."""
from pathlib import Path
from playwright.sync_api import sync_playwright

out = Path("docs/images")
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(channel="chrome", args=["--enable-unsafe-swiftshader"])
    page = browser.new_page(viewport={"width": 1440, "height": 850})
    page.set_default_timeout(50000)

    def snapshot(name):
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(1700)
        assert not page.locator('[data-testid="stException"]').count()
        page.screenshot(path=out / f"{name}.jpg", quality=87, animations="disabled")

    page.goto("http://127.0.0.1:8501")
    page.locator("#plan h1").wait_for()
    page.get_by_text("Field selection method", exact=True).first.wait_for()
    snapshot("tour")
    page.locator("#atlas").first.evaluate("e=>e.scrollIntoView({block:'center'})")
    snapshot("coverage")
    page.get_by_text("Quick regional preset", exact=True).first.click()
    page.get_by_text("Demo: Try Pune 20 Oct Rabi example", exact=True).first.click()
    page.get_by_text("3. Documented Crop Decisions for Your Field", exact=True).first.evaluate(
        "e=>e.scrollIntoView({block:'start'})")
    snapshot("planner")
    browser.close()
