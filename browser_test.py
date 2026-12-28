from playwright.sync_api import sync_playwright

TRACKING_URL = "https://www.dtdc.com/track-your-shipment/"

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(headless=False)

    page = browser.new_page()

    print("Opening DTDC tracking website...")
    page.goto(TRACKING_URL, wait_until="domcontentloaded")

    print("\n1. Website open aagum.")
    print("2. Website-la consignment number enter pannu.")
    print("3. CAPTCHA ketta, nee manually complete pannu.")
    print("4. Tracking result display aana, terminal-ku thirumbi va.")

    input("\nTracking result display aana, Enter press pannu...")

    page.wait_for_timeout(2000)

    print("\n" + "=" * 50)
    print("       DTDC TRACKING RESULT")
    print("=" * 50)

    # Read the visible text from the current page
    page_text = page.locator("body").inner_text()

    print(page_text)

    # Save the extracted page text for inspection
    with open("dtdc_tracking_result.txt", "w", encoding="utf-8") as file:
        file.write(page_text)

    print("\n" + "=" * 50)
    print("Tracking page text saved successfully!")
    print("File: dtdc_tracking_result.txt")
    print("=" * 50)

    input("\nPress Enter to close the browser...")

    browser.close()