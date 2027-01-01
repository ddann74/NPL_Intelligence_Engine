"""OUT OF DATE: written for the first version of the page. Use scripts/verify_frontend.js.

Runs MANUAL_TESTS.md steps 1-6 against a real headless browser.

Requires `pip install playwright` and a running server (`uvicorn app.main:app
--port 8000`). Set CHROMIUM_EXECUTABLE_PATH to a chromium binary if Playwright's
own browser lookup can't find one (e.g. `playwright install chromium` was blocked
by network policy but a system/prefetched chromium exists).
"""
import os
import pathlib
from playwright.sync_api import sync_playwright

INDEX = pathlib.Path(__file__).parent.parent / "index.html"
URL = f"file://{INDEX.resolve()}"

results = {}

with sync_playwright() as p:
    launch_kwargs = {"args": ["--no-sandbox"]}
    executable_path = os.environ.get("CHROMIUM_EXECUTABLE_PATH")
    if executable_path:
        launch_kwargs["executable_path"] = executable_path
    browser = p.chromium.launch(**launch_kwargs)
    page = browser.new_page()

    # Step 1: Load Sample
    page.goto(URL)
    page.click("#sample-btn")
    page.wait_for_selector("li.moment")
    moments = page.query_selector_all("li.moment")
    types = [m.get_attribute("data-type") for m in moments]
    summary = page.inner_text("#summary-line")
    results["1_load_sample"] = {
        "count": len(moments),
        "types": types,
        "summary": summary,
        "pass": len(moments) == 4
        and types == ["goal", "yellow_card", "substitution", "red_card"]
        and summary == "2 goals | 2 cards | 1 substitutions | 4 total moments (sample data)",
    }

    # Step 2: server-not-running state -- abort requests to the API to simulate a dead server
    page.goto(URL)
    page.route("http://localhost:8000/**", lambda route: route.abort("connectionrefused"))
    page.fill("#url-input", "https://www.youtube.com/watch?v=fBQJzP8Rr4E")
    page.click("#detect-btn")
    page.wait_for_selector("#status-banner.show")
    banner_text = page.inner_text("#status-banner")
    banner_visible = page.is_visible("#status-banner")
    body_text_len = len(page.inner_text("body"))
    results["2_server_not_running"] = {
        "banner_text": banner_text,
        "banner_visible": banner_visible,
        "page_not_blank": body_text_len > 100,
        "pass": banner_visible
        and "Failed to reach the proxy server" in banner_text
        and "python mcp_proxy_fixed.py" in banner_text,
    }

    # Step 3: live detect against real running FastAPI server
    page.unroute("http://localhost:8000/**")
    page.goto(URL)
    page.fill("#url-input", "https://www.youtube.com/watch?v=fBQJzP8Rr4E")
    page.click("#detect-btn")
    page.wait_for_selector("li.moment", timeout=10000)
    moments3 = page.query_selector_all("li.moment")
    types3 = [m.get_attribute("data-type") for m in moments3]
    results["3_live_detect"] = {
        "count": len(moments3),
        "types": types3,
        "pass": len(moments3) == 2 and set(types3) == {"goal", "yellow_card"},
    }

    # Step 4: search
    page.fill("#search-input", "goal")
    page.click("#search-btn")
    page.wait_for_timeout(500)
    moments4 = page.query_selector_all("li.moment")
    types4 = [m.get_attribute("data-type") for m in moments4]
    summary4 = page.inner_text("#summary-line")
    results["4_search"] = {
        "count": len(moments4),
        "types": types4,
        "summary": summary4,
        "pass": all(t == "goal" for t in types4) and 'result(s) for "goal"' in summary4,
    }

    # Step 5: clear
    page.click("#clear-btn")
    page.wait_for_timeout(300)
    empty_visible = page.is_visible("#empty-state")
    moments5 = page.query_selector_all("li.moment")
    results["5_clear"] = {
        "empty_state_visible": empty_visible,
        "moment_count": len(moments5),
        "pass": empty_visible and len(moments5) == 0,
    }

    # Step 6: mobile viewport 375px
    page.goto(URL)
    page.set_viewport_size({"width": 375, "height": 800})
    page.click("#sample-btn")
    page.wait_for_selector("li.moment")
    scroll_width = page.evaluate("document.documentElement.scrollWidth")
    client_width = page.evaluate("document.documentElement.clientWidth")
    row_flex_direction = page.evaluate(
        "getComputedStyle(document.querySelector('.row')).flexDirection"
    )
    button_width = page.evaluate(
        "document.getElementById('detect-btn').getBoundingClientRect().width"
    )
    container_width = page.evaluate(
        "document.querySelector('main').getBoundingClientRect().width"
    )
    results["6_mobile_viewport"] = {
        "scroll_width": scroll_width,
        "client_width": client_width,
        "no_horizontal_scroll": scroll_width <= client_width,
        "row_flex_direction": row_flex_direction,
        "button_full_width": abs(button_width - container_width) < 40,
        "pass": scroll_width <= client_width and row_flex_direction == "column",
    }

    browser.close()

import json
print(json.dumps(results, indent=2))
all_pass = all(r["pass"] for r in results.values())
print("\nALL PASS" if all_pass else "SOME FAILED")
