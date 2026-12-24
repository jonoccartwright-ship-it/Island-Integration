"""Local Chrome checks for real resources, article cards, nav, fallback and desktop playback."""
from pathlib import Path
from contextlib import contextmanager
import socket
import subprocess
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SIZES = [(320,568), (360,800), (375,667), (390,844), (430,932), (568,320),
         (740,360), (768,1024), (844,390), (900,680), (901,600), (960,640),
         (1024,500), (1024,768), (1280,720), (1366,768), (1440,900), (1920,1080)]


@contextmanager
def preview():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    server = subprocess.Popen(
        ["node", str(ROOT / "delivery/preview.mjs"), str(ROOT), str(port), "accept"],
        stdout=subprocess.PIPE, text=True
    )
    try:
        assert url in server.stdout.readline(), "Local preview failed to start"
        yield url
    finally:
        server.terminate()
        server.wait(timeout=10)


def check_pages(page, url):
    files = sorted(ROOT.glob("*.html"))
    for section in ["posts", "areas", "services"]:
        files.extend(sorted((ROOT / section).glob("*.html")))
    services = sorted("/services/" + p.name for p in (ROOT / "services").glob("*.html"))
    post_dates = {}
    cards = []
    for f in files:
        path = "/" + f.relative_to(ROOT).as_posix()
        page.goto(url + path)
        if path.startswith("/posts/"):
            post_dates[path] = page.locator("main time").first.get_attribute("datetime")
        cards += page.locator(".post-card").evaluate_all("""cards => cards.map(c =>
            [c.querySelector('a').pathname, c.querySelector('time').dateTime])""")
        for css in ['.nav__sub-list[aria-label="Services"] a', 'footer nav[aria-label="Services"] a']:
            assert sorted(page.locator(css).evaluate_all("links=>links.map(a=>a.pathname)")) == services, path
        page.evaluate("""async () => Promise.all([...document.images].map(i => {
            i.loading='eager'; return i.decode();
        }))""")
        for w,h in SIZES:
            page.set_viewport_size(dict(width=w, height=h))
            info = page.evaluate("""() => {
              const rect = s => document.querySelector(s)?.getBoundingClientRect();
              return {
                width: document.documentElement.scrollWidth, header: rect('header').height,
                fixed: rect('.mobile-bar').height, actions: rect('.hero .hero__actions')?.bottom,
                note: rect('.hero__note')?.bottom, strip: rect('.hero__strip')?.top
              };
            }""")
            assert info["width"] == w and info["header"] <= 71, (path,w,h,info)
            assert (info["fixed"] > 0) == (w < 768), (path,w,h,info)
            if path == "/index.html" and w >= 768:
                assert info["actions"] <= h and info["strip"] >= info["note"], (w,h,info)
    for link, date in cards:
        assert post_dates[link] == date, (link, date, post_dates[link])
    print(f"{len(files)} pages, {len(files)*len(SIZES)} layouts and {len(cards)} article cards passed.")


def check_interactions(page, url):
    page.goto(url + "/")
    video = page.locator("video")
    assert video.locator("source").count() == 0
    play = page.locator(".hero__pause")
    play.click()
    page.locator("video.is-ready").wait_for()
    # Use native media events so the test works under the site's script policy.
    assert video.evaluate("""video => new Promise(resolve => {
        if (video.currentTime > 0) return resolve(true);
        const timer = setTimeout(() => resolve(false), 5000);
        video.addEventListener('timeupdate', () => {
            if (video.currentTime > 0) { clearTimeout(timer); resolve(true); }
        });
    })""")
    play.click()
    assert video.evaluate("v => v.paused")
    for w,h in [(375,667), (844,390), (901,450), (1024,500), (1280,720)]:
        page.set_viewport_size(dict(width=w,height=h))
        toggle = page.locator(".nav-toggle")
        if toggle.is_visible():
            toggle.click()
        sub = page.locator(".nav__sub-toggle")
        sub.focus()
        page.keyboard.press("Enter")
        last = page.locator('.nav__sub-list[aria-label="Services"] a').last
        last.scroll_into_view_if_needed()
        assert last.evaluate("a=>a.getBoundingClientRect().bottom <= innerHeight+1")
        page.keyboard.press("Escape")
        assert sub.evaluate("s => document.activeElement===s && s.getAttribute('aria-expanded')==='false'")
        if toggle.is_visible():
            page.keyboard.press("Escape")
    page.set_viewport_size(dict(width=375,height=667))
    for f in sorted((ROOT / "services").glob("*.html")):
        page.goto(url + "/services/" + f.name)
        page.locator(".mobile-bar__cta").click()
        page.locator("#f-name").wait_for()
        page.locator(".mobile-bar").wait_for(state="hidden")
        assert page.locator("#f-interest option:checked").get_attribute("data-service") == f.stem
        assert page.locator("#f-name").evaluate("i=>i.getBoundingClientRect().bottom<innerHeight")
    print("Video, menu keyboard controls and service preselection passed.")


if __name__ == "__main__":
    with preview() as origin, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        tab = browser.new_page(reduced_motion="reduce")
        errors = []
        tab.on("pageerror", lambda e: errors.append(str(e)))
        tab.on("response", lambda r: errors.append((r.status, r.url)) if r.status >= 400 else None)
        tab.set_default_timeout(8000)
        check_pages(tab, origin)
        check_interactions(tab, origin)
        assert not errors, errors[:8]
        fallback = browser.new_page(java_script_enabled=False, viewport=dict(width=375,height=667))
        fallback.goto(origin + "/#contact")
        expect(fallback.locator(".contact__fallback")).to_be_in_viewport(ratio=1)
        browser.close()
        print("Local resources, script errors and phone fallback passed.")
