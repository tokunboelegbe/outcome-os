"""Opt-in external observer. Run from a pinned verifier outside the candidate."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from shutil import which
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://tokunboelegbe.com"
PATH = "/building-outcome-os"
TARGET = BASE + PATH
REPO = "https://github.com/tokunboelegbe/outcome-os/"


def require(value, reason):
    if not value:
        raise ValueError(reason)


def validate(document, assets, routes):
    require(document["final_url"] == TARGET and document["status_code"] == 200, "wrong target")
    require(document["title"] == "Building Outcome OS: Live", "unexpected document title")
    require(document["heading"] == "Building Outcome OS — Live", "missing viewer or SPA fallback")
    require(document["assets"] == assets and len(assets) == 4, "wrong release bytes")
    require(document["routes"] == routes and len(routes) > 0, "existing page changed")
    require(document["sessions"] == [1366, 375] and document["reload"], "missing user journey")


def visit(page, url, reload=False):
    response = (page.reload if reload else page.goto)(
        *([] if reload else [url]), wait_until="domcontentloaded", timeout=30000)
    require(response and response.status == 200 and page.url == url
            and not response.request.redirected_from, "redirect or non-200")
    page.locator("h1:visible").first.wait_for()
    return response


def observe(browser, assets, routes):
    report = {"sessions": [], "routes": {}, "assets": {}, "reload": False}
    errors = []
    def public_reads(route):
        request = route.request
        url = urlsplit(request.url)
        allowed = ((url.netloc == "tokunboelegbe.com" and request.resource_type in
                    {"document", "script", "stylesheet", "font", "fetch"})
                   or (url.netloc == "api.github.com" and
                       url.path.startswith("/repos/tokunboelegbe/outcome-os/")))
        if request.method == "GET" and url.scheme == "https" and allowed:
            route.continue_()
        else:
            route.abort()

    for width in (1366, 375):
        context = browser.new_context(viewport={"width": width, "height": 900}, service_workers="block",
                                      reduced_motion="reduce")
        context.route("**/*", public_reads)
        page = context.new_page()
        page.set_default_timeout(15000)
        page.on("pageerror", lambda error: errors.append(type(error).__name__))
        responses = []
        page.on("response", lambda response: responses.append(response)
                if response.url.startswith(BASE + "/outcome-live/") else None)
        response = visit(page, TARGET)
        require(page.locator("outcome-live h1").inner_text().strip() == "Building Outcome OS — Live",
                "missing viewer")
        page.locator("#selected a").first.wait_for()
        # A live refresh can add events while the browser is interacting.
        current = int(page.locator("#total").inner_text())
        require(current >= 110, "unexpected history loss")
        require(page.locator("#selected a").first.get_attribute("href").startswith(REPO),
                "missing public evidence")
        page.locator("#back").click()
        position = int(page.locator("#total").inner_text())
        page.locator("#next").click()
        require(int(page.locator("#total").inner_text()) == position + 1, "broken replay")
        page.locator("#back").click()
        page.locator("#latest").click()
        page.locator("#source").select_option("verified")
        require(page.locator("#list button").count() > 0, "empty filter")
        page.locator("#source").select_option("")
        page.locator("#deps").click()
        require(page.locator("#map-title").inner_text() == "Task map", "missing dependency map")
        require(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "overflow")
        observed = {}
        for item in responses:
            name = urlsplit(item.url).path.split("/")[-1]
            if name in assets:
                require(item.status == 200 and item.request.redirected_from is None, "asset unavailable")
                digest = sha256(item.body()).hexdigest()
                require(digest == assets[name], "unexpected asset bytes")
                observed[name] = digest
        require(observed == assets, "incomplete asset readback")
        visit(page, TARGET, reload=True)
        page.locator("#selected a").first.wait_for()
        icon = page.locator('link[rel="icon"]')
        report["icon"] = "png" if icon.count() and icon.first.get_attribute("href") == "/favicon.png" else "other-or-absent"
        report.update(final_url=page.url, status_code=response.status, reload=True, title=page.title(),
                      assets=observed, heading=page.locator("outcome-live h1").inner_text().strip())
        report["sessions"].append(width)
        if width == 1366:
            for path in routes:
                require(path.startswith("/") and not path.startswith("//"), "invalid route")
                visit(page, BASE + path)
                page.locator("h1:visible").first.wait_for()
                page.wait_for_function("expected => document.title === expected", arg=routes[path]["title"])
                headings = [" ".join(x.split()) for x in page.locator("h1:visible,h2:visible").all_inner_texts()]
                report["routes"][path] = {"title": page.title(), "headings": headings}
        context.close()
    require(not errors, "page script failed")
    report["observed_at"] = datetime.now(timezone.utc).isoformat()
    validate(report, assets, routes)
    return report


def main():
    from playwright.sync_api import sync_playwright
    manifests = ROOT / "evaluations" / "audit"
    assets, routes = [json.loads((manifests / name).read_bytes()) for name in ("assets.json", "routes.json")]
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=which("google-chrome") or which("chromium")) as browser:
            result = observe(browser, assets, routes)
            # Emit counts and fixed keys only. Never put arbitrary DOM text into a workflow log.
            result["routes"] = len(result["routes"])
            print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit("Observation failed: " + (str(error) if type(error) is ValueError else type(error).__name__))
