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

# Deliberately isolated module: never calls the real authentication or data APIs.
AUTH_FIXTURE = """
const member={id:'11111111-1111-4111-8111-111111111111',created_at:'2026-01-01',user_metadata:{display_name:'FixtureMember'},app_metadata:{}};
const session=()=>localStorage.getItem('fixture-signed-in')==='1'?{user:member,access_token:'fixture'}:null;
export function createClient(){
 const ok=data=>({data,error:null});
 const auth={
   getSession:async()=>ok({session:session()}),
   refreshSession:async()=>ok({session:session()}),
   getUser:async()=>ok({user:session()?.user||null}),
   signUp:async()=>ok({user:member,session:null}),
   signInWithPassword:async({password})=>{
     if(password!=='FixtureOnly123!')return {data:null,error:{message:'Accesso di prova rifiutato'}};
     localStorage.setItem('fixture-signed-in','1');return ok({user:member,session:session()});
   },
   signOut:async()=>{localStorage.removeItem('fixture-signed-in');return ok({});},
   onAuthStateChange:()=>({data:{subscription:{unsubscribe(){}}}})
 };
 function from(table){
   const builder={};
   for(const name of ['select','eq','in','order','limit','insert','update','delete','upsert'])builder[name]=()=>builder;
   builder.maybeSingle=async()=>ok(table==='profiles'?{id:member.id,display_name:'FixtureMember',avatar_url:null}:null);
   builder.then=(resolve,reject)=>Promise.resolve(ok([])).then(resolve,reject);
   return builder;
 }
 return {auth,from};
}
"""

def check_account_flow(browser, base):
    context=browser.new_context(viewport={"width":390,"height":900},reduced_motion="reduce")
    def network(route):
        url=route.request.url
        if url.startswith(base+"data/articles.json"):
            route.fulfill(json={"archive_status":"active","articles":ARTICLES+[{**ARTICLES[0],"id":"hidden","title":"Bozza esclusa","editorial_status":"generation_deferred"}]})
        elif url.startswith(base):
            route.continue_()
        elif url.startswith("https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2/"):
            route.fulfill(status=200,content_type="application/javascript",body=AUTH_FIXTURE,headers={"Access-Control-Allow-Origin":"*"})
        else:
            route.abort()
    context.route("**/*",network)
    page=context.new_page()
    page.goto(base+"index.html",wait_until="networkidle")
    page.locator("#account-open").click()
    expect(page.locator("#account-dialog")).to_be_visible()
    page.locator('[data-account-view="signup"]').click()
    page.locator("#account-signup-nickname").fill("FixtureMember")
    page.locator("#account-signup-email").fill("fixture@example.invalid")
    page.locator("#account-signup-password").fill("FixtureOnly123!")
    page.locator("#account-signup-form button[type=submit]").click()
    expect(page.locator("#account-message")).to_contain_text("Registrazione avviata")
    page.locator('[data-account-view="login"]').click()
    page.locator("#account-login-email").fill("fixture@example.invalid")
    page.locator("#account-login-password").fill("Incorrect123!")
    page.locator("#account-login-form button[type=submit]").click()
    expect(page.locator("#account-message")).to_contain_text("Accesso di prova rifiutato")
    page.locator("#account-login-password").fill("FixtureOnly123!")
    page.locator("#account-login-form button[type=submit]").click()
    expect(page.locator("#account-dialog")).to_be_hidden()
    expect(page.locator("#account-open")).to_have_attribute("aria-label","Apri il profilo personale")
    expect(page.locator("#story-grid .story-card")).to_have_count(4)
    expect(page.locator("#personal-feed")).to_have_count(0)
    assert page.evaluate("window.ATELIER_ADMIN_ACCESS") is False
    page.locator("#account-open").click()
    expect(page).to_have_url(base+"account.html")
    expect(page.locator("#profile-content")).to_be_visible()
    expect(page.locator("#personal-feed-grid .story-card")).to_have_count(4)
    expect(page.locator("#saved-grid")).to_be_attached()
    expect(page.locator("#open-account-settings")).to_be_visible()
    expect(page.locator("#personal-feed-grid")).not_to_contain_text("Bozza esclusa")
    page.locator("#profile-logout").click()
    expect(page.locator("#profile-guest")).to_be_visible()
    expect(page.locator("#profile-action-status")).to_contain_text("disconnessione")
    context.close()
    print("Chromium: registrazione, errore login, accesso, profilo, feed filtrato e logout — backend simulato")

def run():
    with server() as base, sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for width in WIDTHS:
            context = browser.new_context(viewport={"width": width, "height": 900}, reduced_motion="reduce")
            state = {"archive_status": "active", "articles": ARTICLES + [{**ARTICLES[0], "id": "invalid-fixture", "title": "Bozza non pubblicabile", "editorial_status": "generation_deferred"}]}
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
                if path in ("index.html", "account.html", "atelier-hub.html"):
                    assert page.evaluate("(data) => window.ATELIER_EDITORIAL.publishedArticles(data).length", state) == 4
                    assert page.evaluate("(data) => window.ATELIER_EDITORIAL.publishedArticles({...data,archive_status:'maintenance'}).length", state) == 0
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
            expect(page.locator("#archive-all")).to_be_visible()
            expect(page.locator("#archive-all")).to_contain_text("VEDI TUTTI GLI ARTICOLI")
            page.locator("#archive-all").click()
            expect(page.locator("#archive-heading")).to_have_text("Tutti gli articoli.")
            expect(page.locator("#story-grid .story-card")).to_have_count(4)
            page.locator("#archive-all").click()
            expect(page.locator("#archive-heading")).to_have_text("Le ultime storie.")
            assert page.evaluate("""() => {
              const range=document.createRange(), title=document.querySelector('.edition-wordmark h1'), intro=document.querySelector('.edition-intro');
              range.selectNodeContents(title);
              const text=range.getBoundingClientRect(), box=title.getBoundingClientRect(), aside=intro.getBoundingClientRect();
              const overlaps=text.right>aside.left+1 && text.bottom>aside.top+1 && text.top<aside.bottom-1;
              return text.right<=box.right+1 && !overlaps;
            }"""), f"Testata sovrapposta a {width}px"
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
            expect(page.locator("#filters [data-filter='Streetwear']")).to_have_count(0)
            expect(page.locator("#main-nav [data-jump-filter='Streetwear']")).to_have_count(0)
            # Streetwear is no longer a top-level category; its stories remain in Moda.
            original = state["articles"]
            state["articles"] = original + [{**ARTICLES[0], "id": "streetwear-fixture", "category": "Streetwear", "title": "Articolo streetwear di prova"}]
            page.goto(base + "index.html?tema=Streetwear#latest", wait_until="networkidle")
            expect(page.locator("#filters [data-filter='Fashion']")).to_have_attribute("aria-pressed", "true")
            expect(page.locator("#story-grid .story-card")).to_have_count(3)
            expect(page.locator("#story-grid")).to_contain_text("Articolo streetwear di prova")
            state["articles"] = original
            page.goto(base + "index.html?tema=Fashion#latest", wait_until="networkidle")
            page.locator("#filters [data-filter='Technology']").click()
            expect(page.locator("#empty-state")).to_contain_text("questa sezione")
            # The archive link must reset even an empty category and show every eligible item.
            expect(page.locator("#archive-all")).to_be_visible()
            page.locator("#archive-all").click()
            expect(page.locator("#archive-heading")).to_have_text("Tutti gli articoli.")
            expect(page.locator("#filters [data-filter='Tutti']")).to_have_attribute("aria-pressed", "true")
            expect(page.locator("#story-grid .story-card")).to_have_count(4)
            if width == 390:
                original = state["articles"]
                state["articles"] = original + [{**ARTICLES[0], "id": f"extra-{i}", "title": f"Notizia aggiuntiva {i}"} for i in range(8)]
                page.goto(base+"index.html", wait_until="networkidle")
                expect(page.locator("#story-grid .story-card")).to_have_count(9)
                page.locator("#archive-all").click()
                expect(page.locator("#story-grid .story-card")).to_have_count(12)
                page.locator("#archive-sort").select_option("oldest")
                expect(page.locator("#story-grid .story-card")).to_have_count(12)
                page.locator("#archive-all").click()
                expect(page.locator("#story-grid .story-card")).to_have_count(9)
                state["articles"] = original
                page.reload(wait_until="networkidle")
                expect(page.locator("#story-grid .story-card")).to_have_count(4)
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
        check_account_flow(browser, base)
        browser.close()

if __name__ == "__main__":
    run()
