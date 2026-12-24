"""Full browser flow in Microsoft Edge (skipped if the live system or Edge is not available).

    .venv\\Scripts\\python -m pytest tests/test_ui_flow.py -v

Register -> sign in -> load demo -> change a priority -> see the order update
-> switch algorithm -> log out.
"""
import secrets
import urllib.request

import pytest

BASE = "http://127.0.0.1:8000"


def _up():
    try:
        with urllib.request.urlopen(BASE + "/api/health", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _up(), reason="live system not running on localhost:8000")
sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def page():
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="msedge", headless=True)
        except Exception as e:  # pragma: no cover
            pytest.skip(f"Microsoft Edge not available: {e}")
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        pg = ctx.new_page()
        yield pg
        ctx.close()
        browser.close()


def queue_names(page):
    """Job names in the 'Next in line' section, top to bottom."""
    return page.evaluate("""() => {
        const h = [...document.querySelectorAll('#order h3')].find(x => x.textContent.startsWith('Next in line'));
        let el = h.nextElementSibling; while (el && el.tagName !== 'UL') el = el.nextElementSibling;
        return [...el.querySelectorAll('.ticket .n span:not(.pos)')].map(s => s.textContent);
    }""")


SECTION_JS = """() => {
    const names = (title) => {
        const h = [...document.querySelectorAll('#order h3')].find(x => x.textContent.startsWith(title));
        let el = h.nextElementSibling; while (el && el.tagName !== 'UL') el = el.nextElementSibling;
        return [...el.querySelectorAll('.ticket')].map(b => b.textContent).join('|');
    };
"""


def api(page, method, path, body=None):
    return page.evaluate("""async ([m, p, b]) => {
        const r = await fetch(p, {method: m, headers: {'Content-Type': 'application/json'},
                                  body: b === null ? undefined : JSON.stringify(b)});
        return r.json();
    }""", [method, path, body])


def test_full_flow(page):
    user, pw = f"flow_{secrets.token_hex(4)}", secrets.token_urlsafe(12)

    # not signed in -> the home page sends you to sign in
    page.goto(BASE + "/")
    page.wait_for_url("**/login**")
    assert page.locator("h1:visible").inner_text().replace("\n", " ") == "Sign in to Deadline Scheduler"

    # register
    page.click("text=Create an account")
    page.wait_for_url("**/register")
    page.fill("#username", user)
    page.fill("#email", f"{user}@example.com")
    page.fill("#password", pw)
    page.click("#submit")
    page.wait_for_url("**/login?registered=*")

    # sign in (show/hide password works)
    page.fill("#username", user)
    page.fill("#password", pw)
    page.click("text=Show")
    assert page.get_attribute("#password", "type") == "text"
    page.click("#submit")
    page.wait_for_url(BASE + "/")
    page.wait_for_selector("#content:not([hidden])")
    assert page.inner_text("#who") == user

    # load the demo from a clean state
    api(page, "POST", "/api/demo/reset", None)
    api(page, "PUT", "/api/config", {"algorithm": "edf", "time_slice": 1.0})   # loading must change these
    page.wait_for_timeout(1500)                         # let the page see the empty state
    page.click("#demo-load")
    if page.locator("dialog.confirm[open]").count():
        page.click("dialog.confirm[open] .btn:not(.secondary)")
    page.wait_for_function("document.getElementById('demo-msg').textContent.includes('Loaded 30 jobs')", timeout=10000)
    page.wait_for_function("document.querySelectorAll('#order .ticket').length >= 5", timeout=10000)
    # loading the demo selects PDRR v2 with a 2 second time slice
    page.wait_for_function("document.getElementById('intro').textContent.includes('PDRR v2')", timeout=5000)
    assert "every 2 s" in page.inner_text("#intro")
    assert page.input_value("#slice") == "2"
    assert page.input_value("#algo") == "pdrr2"

    # "Same jobs, every algorithm": eight simulator rows, best first, PDRR v2 highlighted,
    # and the same numbers as the API's simulator run
    panel = page.locator("#demo-compare")
    assert "Same jobs, every algorithm" in panel.inner_text()
    assert "Simulator results for the original demo jobs" in panel.inner_text()
    assert ("This demo was chosen to show an overloaded system. See Compare algorithms for average "
            "results over 30 workloads.") in " ".join(panel.inner_text().split())
    page.wait_for_function("document.querySelectorAll('#dc-rows tr').length === 8", timeout=10000)
    comparison = api(page, "GET", "/api/demo/comparison", None)
    rows = page.locator("#dc-rows tr")
    for i, row in enumerate(comparison["rows"]):
        cells = rows.nth(i).locator("td").all_inner_texts()
        assert cells[1] == row["label"] and cells[2] == f"{row['missed']} of 30"
        assert cells[3] == f"{row['weighted_miss_rate'] * 100:.1f}%"
        assert ("ours" in (rows.nth(i).get_attribute("class") or "")) == (row["id"] == "pdrr2")
    live_text = page.inner_text("#dc-live")
    assert "This live run" in live_text and "missed so far" in live_text

    # four 18 s jobs, all due in 30 s, on three workers: only three can finish on time,
    # so the one with the least priority for its work is set aside
    api(page, "POST", "/api/demo/reset", None)
    for name, prio in [("Report X", 5), ("Report Y", 5), ("Report A", 5), ("Report B", 1)]:
        api(page, "POST", "/api/jobs", {"name": name, "estimated_runtime": 18, "priority": prio, "deadline_in": 30})
    page.wait_for_function(SECTION_JS + "return names('Running now').includes('Report A') && "
                           "names('Next in line').includes('Report B'); }", timeout=6000)

    # change priorities through the interface: B up to Highest, A down to Lowest
    for name, prio in [("Report B", "5"), ("Report A", "1")]:
        page.click(f"#order .ticket:has-text('{name}')")
        page.wait_for_function(f"document.getElementById('ja-name').textContent.includes('{name}')")
        page.select_option("#ja-priority", prio)
        page.click("#ja-apply")
        page.wait_for_function("document.getElementById('ja-msg').textContent.includes('is now')")

    # the order updates: B now runs and A waits, set aside
    page.wait_for_function(SECTION_JS + "return names('Running now').includes('Report B') && "
                           "names('Next in line').includes('Report A'); }", timeout=8000)
    # the selected job (A) is still selected and its explanation says why it was set aside
    try:
        page.wait_for_function("document.getElementById('detail').textContent.includes('lower priority')", timeout=8000)
    except Exception:
        raise AssertionError("detail was: " + page.inner_text("#detail").replace("\n", " / ")
                             + " || order: " + page.inner_text("#order").replace("\n", " / "))
    assert "Report A" in page.inner_text("#detail")
    assert "Set aside" in page.inner_text("#detail")

    # switch algorithm
    page.select_option("#algo", "edf_late")
    page.click("#algo-apply")
    page.wait_for_function("document.getElementById('intro').textContent.includes('EDF + late handling')", timeout=5000)
    page.select_option("#algo", "pdrr2")
    page.click("#algo-apply")
    page.wait_for_function("document.getElementById('intro').textContent.includes('PDRR v2')", timeout=5000)

    # no raw JSON or internal names on screen
    body = page.inner_text("body")
    for bad in ["{\"", "/api/", "pdrr2", "edf_late", "null", "undefined", "NaN"]:
        assert bad not in body, bad

    # log out ends the session on the server
    page.click("#logout")
    page.wait_for_url("**/login**")
    status = page.evaluate("async () => (await fetch('/api/jobs')).status")
    assert status == 401
    page.goto(BASE + "/jobs")
    page.wait_for_url("**/login**")

    api_reset = page.context.request.post(BASE + "/api/demo/reset")
    assert api_reset.status == 401
