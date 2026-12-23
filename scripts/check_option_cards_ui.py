"""Optional Playwright smoke test. Run against a local Streamlit instance.

Example: python scripts/check_option_cards_ui.py --port 8521
The UI checks do not require external images or a connection to the CDP.
"""

import argparse

from playwright.sync_api import expect, sync_playwright


SHEET = "https://www.hyundai.com/contents/repn-car/catalog/the-new-santafe_price.pdf#page=2"


def swipe(page, rail):
    """Move across the real scroll area in Chromium's touch emulation."""
    session = page.context.new_cdp_session(page)
    box = rail.bounding_box()
    for i in range(15):
        session.send("Input.dispatchTouchEvent", {
            "type": "touchMove" if i else "touchStart",
            "touchPoints": [{
                "x": box["x"] + box["width"] * (.91 - i * .05),
                "y": box["y"] + box["height"] * .45,
            }],
        })
        page.wait_for_timeout(20)  # Pace the finger movement.
    session.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    session.detach()


def check(page, port, mobile):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("https://**/*", lambda route: route.abort())
    page.goto(f"http://127.0.0.1:{port}/")
    rows = page.locator("article.vehicle-card")
    expect(rows).to_have_count(10, timeout=30000)
    search = page.get_by_role("textbox", name="차량명 검색")
    segment = page.get_by_role("combobox", name="차급 필터")

    def query(value, count):
        search.fill(value)
        search.press("Enter")
        expect(rows).to_have_count(count)
        if count:
            expect(page.locator(".st-key-sales_rows")).to_have_attribute("data-controls-ready", "true")

    def activate(control):
        control.evaluate("e => e.scrollIntoView({block:'center', behavior:'instant'})")
        expect(control).to_be_in_viewport(ratio=.98)
        if mobile:
            control.tap()
        else:
            control.click()

    query("싼타페", 1)
    row = rows.filter(has_text="현대 싼타페")
    trigger = row.locator(".option-trigger")
    panel = row.locator(".consult-panel")
    rail = panel.locator(".consult-rail")
    activate(trigger)
    expect(trigger).to_have_attribute("aria-expanded", "true")
    expect(trigger).to_have_accessible_name("주요 옵션 접기")
    expect(rail.locator("li")).to_have_count(6)
    first = rail.locator("li").first
    expect(first).to_be_in_viewport(ratio=.98)
    for text in ("빌트인 캠 2 Plus", "총 145만 원", "단독 선택 불가", "플레오스 75만 원 + 캠 70만 원", "H-Pick"):
        expect(first).to_contain_text(text)
    expect(panel.locator(".option-count")).to_have_count(0)
    for link in [row.locator("a.rank-price"), panel.locator(".consult-source a")]:
        expect(link).to_have_attribute("href", SHEET)
        expect(link).to_have_attribute("target", "_blank")
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    assert page.locator('[data-testid="stMain"]').evaluate("e => e.scrollWidth === e.clientWidth")
    visible = 1 if mobile else 3
    expect(rail.locator("li").nth(visible - 1)).to_be_in_viewport(ratio=.98)
    peek = rail.locator("li").nth(visible)
    expect(peek).to_be_in_viewport()
    expect(peek).not_to_be_in_viewport(ratio=.98)
    if mobile:
        swipe(page, rail)
    else:
        row.get_by_role("button", name="다음 옵션").click()
    expect(first).not_to_be_in_viewport()
    if not mobile:
        row.get_by_role("button", name="이전 옵션").click()
        expect(first).to_be_in_viewport(ratio=.98)
    rail.press("End")
    expect(rail.locator("li").last).to_be_in_viewport(ratio=.98)
    rail.press("Home")
    expect(first).to_be_in_viewport(ratio=.98)
    rail.press("Escape")
    expect(panel).to_be_hidden()
    expect(trigger).to_be_focused()
    trigger.press("Enter")
    expect(panel).to_be_visible()
    trigger.press("Space")
    expect(trigger).to_have_attribute("aria-expanded", "false")

    query("없는차량xyz", 0)
    query("현대", 10)
    activate(segment)
    page.get_by_role("option", name="SUV", exact=True).click()
    expect(rows.locator(".rank-badge")).to_have_text(["2", "10", "12", "15", "38"])
    expect(segment).to_have_attribute("aria-expanded", "false")
    for button in (trigger, rows.nth(2).locator(".option-trigger"), trigger):
        expect(button).to_have_attribute("aria-expanded", "false")
        activate(button)
        expect(button).to_have_attribute("aria-expanded", "true")
        expect(page.locator(".consult-panel:visible")).to_have_count(1)
        expect(search).to_have_value("현대")
        expect(segment).to_have_value("SUV")
        expect(row.locator(".rank-badge")).to_have_text("10")
    query("", 10)
    # Streamlit reuses the DOM position of the selected row after filtering.
    expect(page.locator(".consult-panel:visible")).to_have_count(0)
    assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8501)
    parser.add_argument("--chromium", help="Path to an installed Chromium browser")
    args = parser.parse_args()
    expect.set_options(timeout=15000)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium)
        for width, height, mobile in ((1440, 960, False), (390, 844, True)):
            page = browser.new_page(viewport={"width": width, "height": height},
                                    is_mobile=mobile, has_touch=mobile, locale="ko-KR")
            check(page, args.port, mobile)
            page.close()
            print(f"{width} × {height} passed", flush=True)
        browser.close()
