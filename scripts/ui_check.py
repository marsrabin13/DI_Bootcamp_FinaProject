"""Click through every tab of both flows at phone and desktop width; save screenshots; fail on app errors or sideways scroll."""
import sys
from playwright.sync_api import sync_playwright
url, out = sys.argv[1], sys.argv[2]; bad = []
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    for name, w, h in (("phone", 390, 844), ("desktop", 1280, 800)):
        pg = b.new_page(viewport={"width": w, "height": h}); errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.goto(url); pg.get_by_role("heading", name="BidScopeAI").wait_for(timeout=60000)
        def shot(n):
            pg.wait_for_timeout(700); pg.wait_for_function("!document.querySelector('[data-testid=stStatusWidget]')", timeout=60000)
            over = pg.evaluate("Math.max(...[document.documentElement,document.querySelector('[data-testid=stMain]')].map(e=>e.scrollWidth-e.clientWidth))")
            if over > 1: bad.append(f"{name} {n}: {over}px too wide")
            if pg.locator("[data-testid=stException]").count(): bad.append(f"{name} {n}: exception " + pg.locator("[data-testid=stException]").first.inner_text()[:300])
            H = pg.evaluate("document.querySelector('[data-testid=stMain]').scrollHeight"); pg.set_viewport_size({"width": w, "height": min(max(h, H + 20), 5000)}); pg.wait_for_timeout(500); pg.screenshot(path=f"{out}/{name}_{n}.png"); pg.set_viewport_size({"width": w, "height": h})
        def tab(t): pg.get_by_role("tab", name=t, exact=True).click(); pg.wait_for_timeout(300)
        def go(t): pg.get_by_role("button", name=t, exact=True).click(); pg.wait_for_timeout(900)
        go("Screen bidders"); pg.locator("summary").filter(has_text="Hiraya Builders").click(); shot("a1_screen"); tab("Company check"); go("Check"); pg.get_by_label("Owner's first and last name").fill("Dela Cruz"); go("Look up"); bad.extend([] if pg.get_by_text("A surname alone is never matched").count() else ["surname lookup was not refused"]); shot("a2_company"); tab("Ask"); go("Ask"); pg.get_by_text("How the agent works").click(); go("Load the graph"); pg.wait_for_timeout(1500); shot("a3_ask")
        tab("Classify"); go("Classify"); shot("a4_classify"); tab("Model and data"); shot("a5_model"); tab("API"); go("Send"); shot("a6_api")
        pg.get_by_text("Contractor", exact=True).click(); pg.wait_for_timeout(1500); tab("Find"); go("Search"); shot("c1_find"); tab("Assess"); go("Assess"); shot("c2_assess"); tab("Partners"); go("List firms"); shot("c3_partners"); tab("Ask"); bad.extend(["old answer still shown after switching user"] if pg.get_by_text("Pre-screen of 11 bidders").count() else []); go("Ask"); shot("c4_ask"); tab("API"); shot("c5_api")
        if errs: bad.append(f"{name}: {errs[:3]}")
        pg.close()
    b.close()
print("UI check:", bad or "no exceptions, no page errors, no sideways scroll"); sys.exit(bool(bad))
