"""Public UI smoke tests using Chromium and synthetic editorial data; no production writes."""
from contextlib import contextmanager
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread
from urllib.parse import quote
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
PAGES = ("index.html", "account.html", "community.html", "atelier-hub.html", "ghost.html", "settings.html")
WIDTHS = (390, 820, 1440)
WORDS = " ".join(["contenuto editoriale originale per la verifica locale"] * 11)
PARAGRAPHS = [WORDS, WORDS, "**Questo articolo sintetico serve soltanto a verificare la pagina.** " + WORDS, WORDS]
SUMMARY = "\n\n".join(PARAGRAPHS)
ARTICLES = [{
    "id": "browser-fixture-" + str(i), "url": "https://example.com/fixture/" + str(i),
    "title": "Archivio di prova " + str(i), "source": "Fixture", "date": "2026-12-01",
    "category": "Fashion" if i % 2 == 0 else "Design", "editorial_status": "ready",
    "editorial_level": "standard", "editorial_summary": SUMMARY,
    "editorial_word_count": len(SUMMARY.replace("**", "").split()), "image": "https://example.com/fixture.jpg",
    "image_verified": True,
} for i in range(4)]

class SilentHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)
    def log_message(self, *_):
        pass

@contextmanager
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), SilentHandler)
    thread = Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{httpd.server_port}/"
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()

def run():
    with server() as base, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for width in WIDTHS:
            context = browser.new_context(viewport={"width": width, "height": 900}, reduced_motion="reduce")
            state = {"archive_status": "active", "articles": ARTICLES}
            def controlled_network(route):
                url = route.request.url
                if url.startswith(base + "data/articles.json"):
                    route.fulfill(json=state)
                elif url.startswith(base):
                    route.continue_()
                else:
                    route.abort()
            context.route("**/*", controlled_network)
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            for path in PAGES:
                page.goto(base + path, wait_until="networkidle")
                expect(page.locator("main")).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"), path
                assert page.evaluate("""() => [...document.querySelectorAll('.site-header > *')].filter(e => getComputedStyle(e).display !== 'none').every(e => { const r=e.getBoundingClientRect(); return r.left>=-1 && r.right<=document.documentElement.clientWidth+1; })"""), f"Header overflow: {path} at {width}"
                page.keyboard.press("Tab")
                expect(page.locator(".skip-link")).to_be_focused()
                page.keyboard.press("Enter")
                expect(page.locator("main")).to_be_focused()
                if path in ("community.html", "atelier-hub.html"):
                    assert page.locator('script[src*="account.js"]').count() == 0, "Duplicate auth client"
                    btn = page.locator("#community-account-open" if path == "community.html" else "#hub-account")
                    dialog = page.locator("#community-auth-dialog" if path == "community.html" else "#hub-auth-dialog")
                    btn.click()
                    expect(dialog).to_be_visible()
                    page.keyboard.press("Escape")
                    expect(dialog).to_be_hidden()
                nav = page.locator(".main-nav")
                toggle = page.locator(".menu-toggle")
                if width <= 1100:
                    expect(toggle).to_be_visible()
                    expect(nav).to_be_hidden()
                    toggle.focus()
                    page.keyboard.press("Enter")
                    expect(toggle).to_have_attribute("aria-expanded", "true")
                    expect(nav).to_be_visible()
                    page.keyboard.press("Escape")
                    expect(nav).to_be_hidden()
                    expect(toggle).to_be_focused()
                else:
                    expect(nav).to_be_visible()
                    expect(toggle).to_be_hidden()
            page.goto(base + "index.html", wait_until="networkidle")
            expect(page.locator("#story-grid .story-card")).to_have_count(4)
            expect(page.locator("#edition-lead")).to_be_visible()
            expect(page.locator("#edition-lead h2")).to_have_text(ARTICLES[0]["title"])
            expect(page.locator("#edition-fallback")).to_be_hidden()
            page.locator('[data-view="list"]').click()
            expect(page.locator("#story-grid")).to_have_class("story-grid is-compact-selection is-list-view")
            page.reload(wait_until="networkidle")
            expect(page.locator('[data-view="list"]')).to_have_attribute("aria-pressed", "true")
            page.locator('[data-view="grid"]').click()
            page.locator("#story-grid .article-image").first.scroll_into_view_if_needed()
            expect(page.locator("#story-grid .article-image.image-unavailable").first).to_be_visible()
            active_color = page.locator("#filters [data-filter='Tutti']").evaluate("(e) => getComputedStyle(e).backgroundColor")
            inactive_color = page.locator("#filters [data-filter='Fashion']").evaluate("(e) => getComputedStyle(e).backgroundColor")
            assert active_color != inactive_color, "Active filter must be visually distinct"
            page.locator("#filters [data-filter='Fashion']").click()
            expect(page.locator("#story-grid .story-card")).to_have_count(2)
            page.reload(wait_until="networkidle")
            expect(page.locator("#filters [data-filter='Fashion']")).to_have_attribute("aria-pressed", "true")
            expect(page.locator("#story-grid .story-card")).to_have_count(2)
            page.locator("#archive-sort").select_option("oldest")
            expect(page.locator("#archive-sort")).to_have_value("oldest")
            page.locator("#filters [data-filter='Streetwear']").click()
            expect(page.locator("#empty-state")).to_contain_text("questa sezione")
            page.locator("#search-open").click()
            expect(page.locator("#search-dialog")).to_be_visible()
            page.locator("#search-input").fill("Archivio di prova 1")
            expect(page.locator("#search-results")).to_contain_text("Archivio di prova 1")
            page.keyboard.press("Escape")
            expect(page.locator("#search-dialog")).to_be_hidden()
            page.emulate_media(reduced_motion="no-preference")
            page.locator("#ticker-toggle").click()
            expect(page.locator("#ticker-toggle")).to_have_attribute("aria-pressed", "true")
            expect(page.locator("#ticker-track")).to_have_class("is-paused")
            page.locator("#ticker-toggle").click()
            expect(page.locator("#ticker-toggle")).to_have_attribute("aria-pressed", "false")
            page.emulate_media(reduced_motion="reduce")
            page.goto(base + "article.html?id=" + quote(ARTICLES[0]["id"]), wait_until="networkidle")
            expect(page.locator("#article-content h1")).to_have_text(ARTICLES[0]["title"])
            expect(page.locator(".editorial-summary strong")).to_have_count(1)
            expect(page.locator(".related-list a")).to_have_count(3)
            state["archive_status"] = "maintenance"
            page.reload(wait_until="networkidle")
            expect(page.locator("#article-content h1")).to_have_text("Articolo non disponibile.")
            state["archive_status"] = "active"
            assert not errors, (width, errors)
            context.close()
            print(f"Chromium: {width}px — 7 pagine, navigazione, ricerca, filtri, immagini e archivio OK")
        browser.close()

if __name__ == "__main__":
    run()
