from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    console_errors = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda exc: console_errors.append("Page error: " + str(exc)))
    page.goto("http://127.0.0.1:8765/", wait_until="networkidle")
    page.evaluate("localStorage.setItem('fitai_token', 'fake_token')")
    page.reload(wait_until="networkidle")
    print("Page title:", page.title())
    print("Console errors:", console_errors[:10])
    print("Landing visible:", page.is_visible("#landingPage"))
    print("Dashboard visible:", page.is_visible("#dashboardPage"))
    print("tab-my-day visible:", page.is_visible("#tab-my-day"))
    print("tab-home visible:", page.is_visible("#tab-home"))
    print("tab-progress exists:", page.locator("#tab-progress").count() > 0)
    print("tab-progress-legacy exists:", page.locator("#tab-progress-legacy").count() > 0)
    print("tab-postepy exists:", page.locator("#tab-postepy").count() > 0)

    # Try clicking the Dziś nav item
    print("\n--- Trying to click Dziś nav item ---")
    try:
        page.click('a[data-tab="my-day"]', timeout=5000)
        page.wait_for_timeout(1000)
        print("After click - tab-my-day visible:", page.is_visible("#tab-my-day"))
        print("Console errors after click:", console_errors[:10])
    except Exception as e:
        print("Click failed:", str(e))

    browser.close()
