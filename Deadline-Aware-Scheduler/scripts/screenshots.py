"""Screenshot every page at 1440px and 390px wide (uses the installed Microsoft Edge).

    .venv\\Scripts\\python scripts\\screenshots.py

Needs the live system running. Creates a throwaway account, loads the demo, waits for it
to finish (about 3 minutes) for the last picture, and writes PNGs to screenshots/.
"""
import secrets
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8000"
OUT = Path(__file__).resolve().parent.parent / "screenshots"
WIDTHS = {"desktop": (1440, 900), "phone": (390, 844)}


def main():
    OUT.mkdir(exist_ok=True)
    user, pw = f"shots_{secrets.token_hex(3)}", secrets.token_urlsafe(12)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        for label, (w, hgt) in WIDTHS.items():
            ctx = browser.new_context(viewport={"width": w, "height": hgt})
            page = ctx.new_page()
            page.goto(f"{BASE}/login")
            page.wait_for_timeout(400)
            page.screenshot(path=OUT / f"{label}-1-login.png", full_page=True)
            page.goto(f"{BASE}/register")
            page.click("#submit")                              # empty form -> errors shown
            page.wait_for_timeout(200)
            page.screenshot(path=OUT / f"{label}-2-register-errors.png", full_page=True)
            if label == "desktop":
                page.fill("#username", user); page.fill("#email", f"{user}@example.com"); page.fill("#password", pw)
                page.click("#submit")
                page.wait_for_url("**/login?registered=*")
            # failed sign-ins to show the CAPTCHA state (on a different throwaway name)
            page.goto(f"{BASE}/login")
            bad = f"nobody_{secrets.token_hex(3)}"
            for _ in range(3):
                page.fill("#username", bad); page.fill("#password", "wrong-password")
                page.wait_for_function("!document.getElementById('submit').disabled", timeout=10000)
                page.click("#submit")
                page.wait_for_timeout(500)
            page.wait_for_selector("#captcha:not([hidden])")
            page.screenshot(path=OUT / f"{label}-3-login-captcha.png", full_page=True)

            page.goto(f"{BASE}/login")
            page.fill("#username", user); page.fill("#password", pw)
            page.click("#submit")
            page.wait_for_url(f"{BASE}/")
            if label == "desktop":
                page.wait_for_selector("#content:not([hidden])")
                page.click("#demo-load")
                page.wait_for_timeout(500)
                if page.locator("dialog.confirm[open]").count():         # jobs left from earlier: replace them
                    page.click("dialog.confirm[open] .btn:not(.secondary)")
                page.wait_for_function("document.getElementById('demo-msg').textContent.includes('Loaded')")
                page.wait_for_timeout(20000)                    # let the demo get going
            page.wait_for_selector("#content:not([hidden])")
            page.wait_for_timeout(1500)
            page.screenshot(path=OUT / f"{label}-4-dashboard.png", full_page=True)
            page.screenshot(path=OUT / f"{label}-4b-dashboard-top.png")
            page.goto(f"{BASE}/submit")
            page.fill("#name", "Monthly report"); page.fill("#runtime", "30"); page.fill("#deadline", "10")
            page.wait_for_timeout(200)
            page.screenshot(path=OUT / f"{label}-5-submit-warning.png", full_page=True)
            page.goto(f"{BASE}/jobs")
            page.wait_for_selector("#table-wrap:not([hidden])")
            page.wait_for_timeout(1200)
            page.screenshot(path=OUT / f"{label}-6-jobs.png", full_page=True)
            page.goto(f"{BASE}/compare")
            page.wait_for_selector("#content:not([hidden])")
            page.wait_for_timeout(500)
            page.screenshot(path=OUT / f"{label}-7-compare.png", full_page=True)
            ctx.close()

        # the demo loaded above, once it has finished: the comparison panel with the missed jobs
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.goto(f"{BASE}/login")
        page.fill("#username", user); page.fill("#password", pw)
        page.click("#submit")
        page.wait_for_url(f"{BASE}/")
        page.wait_for_function("/Jobs that missed|Every job met/.test(document.getElementById('dc-live').textContent)",
                               timeout=300000)
        page.wait_for_timeout(500)
        page.locator("#demo-compare").screenshot(path=OUT / "desktop-8-demo-finished.png")
        ctx.close()
        browser.close()
    print(f"Screenshots in {OUT}")


if __name__ == "__main__":
    main()
