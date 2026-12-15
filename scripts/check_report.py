"""Optional browser smoke test for the standalone report. Runs on the author's machine."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright


def check(browser, path, width, dark=False):
    page = browser.new_page(viewport={"width":width,"height":900}, color_scheme="dark" if dark else "light",
                            offline=True)
    errors=[]
    page.on("pageerror",lambda error:errors.append(str(error)))
    page.set_default_timeout(4000)
    page.goto(path.as_uri())
    assert not errors, errors
    cases = 0
    for i in range(page.locator("#study option").count()):
        page.locator("#study").select_option(index=i)
        for j in range(page.locator("#scope option").count()):
            page.locator("#scope").select_option(index=j)
            for value in ("first","any","avg"):
                page.locator("#metric").select_option(value)
                content = page.locator("main").inner_text()
                assert not any(token in content for token in ("NaN","undefined","[object Object]"))
                assert page.locator("#comparisons tbody tr").count()>=1
                if page.locator("#quality table").count():
                    assert page.locator("#quality tbody tr").count()==page.locator("#summary tbody tr").count()
                assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
            page.locator("#matrix button").last.click()
            assert page.locator("#matrix .focus").count()==1
            assert page.locator("#question tbody tr").count()==page.locator("#summary tbody tr").count()*4
            assert page.locator("#question th").count()==(8 if page.locator("#quality table").count() else 7)
            assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
            assert not errors,errors
            cases+=1
    page.locator("#run").locator("xpath=ancestor::details").locator("summary").click()
    for i in range(page.locator("#run option").count()):
        page.locator("#run").select_option(index=i)
        assert page.locator("#lags tbody tr").count()>0
    page.locator("#zero").click()
    assert "0.00000" in page.locator("#effect").inner_text()
    page.locator("#paper").click()
    assert "-0.00410" in page.locator("#effect").inner_text()
    for name in ("sensitivity","secondary"):
        page.locator("#study").select_option(index=0)
        if page.locator("#"+name).is_visible():
            page.locator("#"+name+" summary").click()
            assert page.locator("#"+name+" tbody tr").count()
            assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    if page.locator("#gradient").is_visible():
        assert page.locator("#gradient tbody tr").count()==4
    assert not errors,errors
    assert cases
    print(f"width {width}, {cases} panels, all metrics and credit controls passed")
    page.close()


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("path",type=Path,nargs="?",default=Path("results/report.html"))
    p.add_argument("--channel",default="chrome")
    a = p.parse_args()
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch(channel=a.channel,headless=True)
        for width in (1280,390,320):
            check(browser,a.path.resolve(),width,dark=width==390)
        browser.close()
