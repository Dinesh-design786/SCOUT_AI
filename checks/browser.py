"""Optional browser regression check. Run with the local server on port 8765."""

from playwright.sync_api import expect, sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto("http://127.0.0.1:8765")
    page.fill("[name=location]", "Hyderabad")
    expect(page.locator("[name=country]")).to_have_value("in")
    page.fill("[name=role]", "C++ Developer")
    expect(page.locator("#externalLinks a")).to_have_count(3)
    link = page.locator("#externalLinks a").first.get_attribute("href")
    assert (
        "linkedin.com/jobs/search/" in link
        and "C%2B%2B+Developer" in link
        and "Hyderabad%2C+India" in link
    )
    page.locator("#intake summary").click()
    page.select_option("[name=currency]", "INR")
    page.check("#remember")
    expect(page.locator("#saved")).to_contain_text("Preferences saved")
    page.reload()
    expect(page.locator("#remember")).to_be_checked()
    expect(page.locator("[name=currency]")).to_have_value("INR")
    page.uncheck("#remember")
    expect(page.locator("#saved")).to_contain_text("cleared")
    sample = page.request.get("http://127.0.0.1:8765/sample").json()
    jobs = sample["brief"]["evidence"]
    expect(page.locator(".opening a")).to_have_count(min(3, len(jobs)))
    if len(jobs) > 3:
        page.locator("#openings button").click()
        expect(page.locator(".opening a")).to_have_count(len(jobs))
        assert [a.get_attribute("href") for a in page.locator(".opening a").all()] == [
            j["link"] for j in jobs
        ]
        page.locator("#openings button").click()
    paid = [j for j in jobs if j["annual"] is not None]
    comparison = page.locator("#comparison")
    if paid:
        main = page.locator("#exclude").input_value()
        remaining = [j for j in paid if j["company"] != main]
        expect(comparison).to_contain_text(
            f"{len(paid) - len(remaining)} of {len(paid)} usable salaries"
        )
    by_id = {j["id"]: j["link"] for j in jobs}
    for panel, finding in zip(
        page.locator(".proof").all(),
        [x for x in sample["brief"]["insights"] if x["count"]],
        strict=True,
    ):
        panel.locator("summary").click()
        expect(panel.locator("a")).to_have_count(finding["count"])
        assert [a.get_attribute("href") for a in panel.locator("a").all()] == [
            by_id[i] for i in finding["evidence"]
        ]
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.evaluate(
        """() => employerCheck([100,200,300,400,500].map((annual,i)=>({annual,company:i<2?'A':'B'})), 'USD')"""
    )
    expect(comparison).to_contain_text("2 usable salaries remain")
    page.select_option("#exclude", "A")
    expect(comparison).to_contain_text("USD 400 (+33.3%")
    page.evaluate("""() => employerCheck([{annual:null,company:'A'}],'USD')""")
    expect(comparison).to_contain_text("No comparable pay")
    assert not errors, errors
    browser.close()
    print("Employer comparison, source links and mobile layout passed.")
