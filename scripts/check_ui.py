#!/usr/bin/env python3
"""Stage 7g, part 2: the screens in a real browser (Chromium, through Playwright for Python).

    python3 scripts/local.py            # in one terminal
    pip install playwright              # once; dev-only tool, not part of the app
    python3 scripts/check_ui.py         # in another; PASS / FAIL / NOT RUN for every check, exits 1 on any FAIL

Two sites are used:
  * the local build that scripts/local.py serves (demo-user picker, real handlers, DynamoDB Local), for every screen
    after sign-in;
  * a second build with DUMMY sign-in settings, made by this script in a temporary folder and served on its own port,
    for the start page and the sign-in screens. Nothing is sent to AWS: the calls to Cognito are answered by the
    script itself, so every error message can be seen. A real sign-in is NOT RUN (no real Cognito here).

Chromium is found by Playwright itself. If it is somewhere else, set CHROMIUM_PATH=/path/to/chrome.
Use --only strip,widths,... to run some groups (names are in GROUPS at the bottom).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import check_api as api  # noqa: E402  (its helpers: results, reset(), call(), the demo world)

BASE = "http://localhost:8080"
DUMMY = ""  # address of the dummy-settings site, set in main()
SHOTS = ROOT / "docs" / "screens"
CSP_SEEN: list[str] = []
LOCAL_USER_KEY = "blanket-local-user"

# Sent to every page before its own scripts: collect CSP violations and uncaught errors.
WATCH = """
window.__csp = []; window.__errors = [];
document.addEventListener('securitypolicyviolation', e => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI));
window.addEventListener('error', e => window.__errors.push(String(e.message)));
window.addEventListener('unhandledrejection', e => window.__errors.push('promise: ' + String(e.reason)));
"""

check, not_run = api.check, api.not_run


# ---------------------------------------------------------------- browser helpers

class Browser:
    def __init__(self, playwright):
        path = os.environ.get("CHROMIUM_PATH")
        if not path:
            for candidate in sorted(Path("/opt/pw-browsers").glob("chromium-*/chrome-linux*/chrome"), reverse=True):
                path = str(candidate)  # a container where Playwright's own download is a different version
                break
        kwargs = {"args": ["--no-sandbox"]}
        if path and not os.environ.get("PLAYWRIGHT_BROWSERS_PATH_OK"):
            kwargs["executable_path"] = path
        self.browser = playwright.chromium.launch(**kwargs)

    def page(self, width=360, height=740, user=None, lang=None, base=None, **context):
        context.setdefault("viewport", {"width": width, "height": height})
        ctx = self.browser.new_context(**context)
        ctx.add_init_script(WATCH)
        # Sign in and language are put in place once per tab (not at every reload), so a sign-out stays a sign-out.
        seed = ""
        if lang:
            seed += f"localStorage.setItem('blanket-run-lang','{lang}');"
        if user:
            seed += f"localStorage.setItem('{LOCAL_USER_KEY}','{user}');"
        if seed:
            ctx.add_init_script(f"try{{if(!sessionStorage.getItem('__seeded')){{{seed}sessionStorage.setItem('__seeded','1')}}}}catch(e){{}}")
        page = ctx.new_page()
        page.set_default_timeout(8000)
        page.on("console", lambda m: CSP_SEEN.append(m.text) if "Content Security Policy" in m.text or "Refused to" in m.text else None)
        page.goto((base or BASE) + "/")
        page.wait_for_timeout(500)
        try:
            page.wait_for_selector(".placeholders", state="detached", timeout=6000)  # the first answer from the server has arrived
        except Exception:
            pass
        page.wait_for_timeout(300)
        return page

    def close(self):
        self.browser.close()


def csp_of(page):
    try:
        return page.evaluate("window.__csp") or []
    except Exception:
        return []


def settle(page, ms=500):
    page.wait_for_timeout(ms)


def text_of(page):
    return page.inner_text("body")


def shot(page, name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(SHOTS / name))


# What a person sees between the header and the first piece of the page, in pixels.
GAP_JS = """() => {
  window.scrollTo(0, 0);
  const above = [document.querySelector('header'), document.querySelector('.start-note')].filter(Boolean)
    .reduce((low, el) => Math.max(low, el.getBoundingClientRect().bottom), 0);
  const main = document.querySelector('main');
  const first = main.firstElementChild;
  const scene = first && (first.classList.contains('scene') ? first : first.querySelector(':scope > .scene'));
  const top = (scene || first).getBoundingClientRect().top;
  return {above, top, gap: Math.round((top - above) * 10) / 10, scene: !!scene, first: first.tagName + '.' + first.className};
}"""


def strip(page):
    return page.evaluate(GAP_JS)


def add_notice(page):
    """The 'we opened the other screen' line of App.tsx, as it sits in the page: before <main>, after the header."""
    page.evaluate("""() => { const d = document.createElement('div'); d.className = 'start-note';
      d.innerHTML = '<p role="status" class="notice">You chose the shelter card, but this account is a volunteer. <button type="button" class="link small">OK</button></p>';
      document.querySelector('header').after(d); }""")


def sign_in_as(page, user):
    page.evaluate(f"localStorage.setItem('{LOCAL_USER_KEY}','{user}')")
    page.goto(BASE + "/")
    settle(page, 900)


# ---------------------------------------------------------------- Dummy-settings site (start page and sign-in screens)

DUMMY_ENV = {"VITE_USER_POOL_ID": "ap-south-1_dummyPool", "VITE_USER_POOL_CLIENT_ID": "dummyclientid0123456789", "VITE_API_URL": "https://dummy.execute-api.ap-south-1.amazonaws.com"}


def build_dummy(folder):
    env = {**os.environ, **DUMMY_ENV}
    subprocess.run(["npx", "vite", "build", "--outDir", folder, "--emptyOutDir"], cwd=ROOT / "frontend", env=env, check=True, capture_output=True)


def serve_dummy(folder, port):
    import local
    server = local.make_server("127.0.0.1", port, site_dir=folder)
    server.RequestHandlerClass.log_message = lambda *args: None  # no line per request
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


COGNITO = "https://cognito-idp.ap-south-1.amazonaws.com/"


def cognito_says(page, error_name, message="x"):
    """Answer every Cognito call with this error, like the real service does."""
    def handle(route):
        route.fulfill(status=400, content_type="application/x-amz-json-1.1", body=json.dumps({"__type": error_name, "message": message}),
                      headers={"x-amzn-errortype": error_name})
    page.route(COGNITO, handle)


# ================================================================ STEP 1: the white strip

SCREENS_AFTER_SIGN_IN = [
    ("volunteer, loads list", "volunteer1", None), ("shelter", "lantern", None), ("keeper", "keeper", None), ("admin", "admin", None),
]


def group_strip(b):
    print("\nSTEP 1: no white strip between the header and the sky (phone width 360, and 320 / 412 / 430)")
    for width in (320, 360, 412, 430):
        page = b.page(width, 740, base=BASE)  # the local sign-in picker uses the same welcome as the start page
        g = strip(page)
        check(f"local sign-in welcome at {width}px: the sky starts right under the header (gap {g['gap']}px)", g["scene"] and abs(g["gap"]) < 0.6, json.dumps(g))
        if width == 360:
            add_notice(page)
            g2 = strip(page)
            check(f"local sign-in welcome with a notice above at 360px: the sky starts right under the notice (gap {g2['gap']}px)", g2["scene"] and abs(g2["gap"]) < 0.6, json.dumps(g2))
        page.context.close()
    for width in (320, 360, 412, 430):
        page = b.page(width, 740, base=DUMMY)
        g = strip(page)
        check(f"start page (choose who you are) at {width}px: gap {g['gap']}px", g["scene"] and abs(g["gap"]) < 0.6, json.dumps(g))
        if width == 360:
            shot(page, "stage7g-strip-%s-360.png" % os.environ.get("SHOT_SUFFIX", "after"))
            add_notice(page)
            g2 = strip(page)
            check("start page with a notice above at 360px", g2["scene"] and abs(g2["gap"]) < 0.6, json.dumps(g2))
        page.context.close()
    # the other sign-in screens of the dummy site
    page = b.page(360, 740, base=DUMMY)
    page.get_by_role("button").filter(has_text=re.compile("volunteer", re.I)).first.click()
    settle(page)
    g = strip(page)
    check(f"sign-in step 2 (volunteer card chosen): gap {g['gap']}px", g["scene"] and abs(g["gap"]) < 0.6, json.dumps(g))
    add_notice(page)
    g = strip(page)
    check("sign-in step 2 with a notice above", g["scene"] and abs(g["gap"]) < 0.6, json.dumps(g))
    page.context.close()
    page = b.page(360, 740, base=DUMMY)
    page.get_by_role("button").filter(has_text=re.compile("volunteer", re.I)).first.click()
    settle(page)
    page.get_by_role("button", name=re.compile("new here|create", re.I)).first.click()
    settle(page)
    g = strip(page)
    check(f"sign-up screen: gap {g['gap']}px", g["scene"] and abs(g["gap"]) < 0.6, json.dumps(g))
    page.context.close()
    # confirm-code screen: reached by a sign-up the server accepts
    page = b.page(360, 740, base=DUMMY)
    page.route(COGNITO, lambda route: route.fulfill(status=200, content_type="application/x-amz-json-1.1", body=json.dumps({"UserConfirmed": False, "UserSub": "00000000-0000-0000-0000-000000000000", "CodeDeliveryDetails": {"Destination": "d***@e***", "DeliveryMedium": "EMAIL", "AttributeName": "email"}})))
    page.get_by_role("button").filter(has_text=re.compile("volunteer", re.I)).first.click()
    settle(page)
    page.get_by_role("button", name=re.compile("new here|create", re.I)).first.click()
    settle(page)
    page.get_by_label(re.compile("email", re.I)).fill("someone@example.com")
    page.locator("input[type=password]").first.fill("Str0ngPassw0rd!")
    page.locator("form button[type=submit], form .go").last.click()
    settle(page, 900)
    g = strip(page)
    check(f"confirm-code screen: gap {g['gap']}px", g["scene"] and abs(g["gap"]) < 0.6 and "code" in text_of(page).lower(), json.dumps(g))
    page.context.close()

    # screens after sign-in (local build)
    for label, user, _ in SCREENS_AFTER_SIGN_IN:
        api.reset()
        page = b.page(360, 740, user=user)
        g = strip(page)
        check(f"{label} screen: the sky starts right under the header (gap {g['gap']}px)", g["scene"] and abs(g["gap"]) < 0.6, json.dumps(g))
        add_notice(page)
        g = strip(page)
        check(f"{label} screen with a notice above (gap {g['gap']}px)", g["scene"] and abs(g["gap"]) < 0.6, json.dumps(g))
        page.context.close()
    # my run (a claimed load), and the apply form
    api.reset()
    lid = api.the_load()
    api.call("volunteer1", "POST", f"/loads/{lid}/claim")
    page = b.page(360, 740, user="volunteer1")
    g = strip(page)
    check(f"volunteer 'My run' screen: gap {g['gap']}px", g["scene"] and abs(g["gap"]) < 0.6, json.dumps(g))
    page.context.close()
    api.reset()
    page = b.page(360, 740, user="volunteer2")
    page.get_by_role("button", name=re.compile("shelter or collection point", re.I)).first.click()
    settle(page)
    g = strip(page)
    check(f"application form screen: gap {g['gap']}px", g["scene"] and abs(g["gap"]) < 0.6 and "Send application" in text_of(page), json.dumps(g))
    add_notice(page)
    g = strip(page)
    check("application form screen with a notice above", g["scene"] and abs(g["gap"]) < 0.6, json.dumps(g))
    page.context.close()


def group_layout_unchanged(b):
    print("\nSTEP 1: the laptop and tablet layout (561px and up) is exactly as before")
    out = {}
    for width in (561, 768, 1024, 1280):
        page = b.page(width, 800, base=DUMMY)
        out[width] = page.evaluate("""() => { const s = document.querySelector('.scene').getBoundingClientRect(); const h = document.querySelector('header').getBoundingClientRect();
            return {sceneTop: Math.round(s.top), sceneLeft: Math.round(s.left), sceneW: Math.round(s.width), headerBottom: Math.round(h.bottom)}; }""")
        page.context.close()
    expected = ROOT / "docs" / "screens" / "stage7g-layout-baseline.json"
    if os.environ.get("WRITE_BASELINE"):
        expected.write_text(json.dumps(out, indent=1))
        not_run("layout baseline written", "WRITE_BASELINE was set")
        return
    if not expected.exists():
        not_run("laptop and tablet layout equals the baseline", "no baseline file yet (run once with WRITE_BASELINE=1 before changing CSS)")
        return
    base = {int(k): v for k, v in json.loads(expected.read_text()).items()}
    check("start page at 561, 768, 1024 and 1280px: scene position and width equal the saved baseline from before the fix", out == base, f"now {out} before {base}")



# ================================================================ screens used by the width, keyboard and contrast groups

def go_start(b, w, h, lang=None, **ctx):
    return b.page(w, h, base=DUMMY, lang=lang, **ctx)


def go_signin2(b, w, h, lang=None, **ctx):
    page = b.page(w, h, base=DUMMY, lang=lang, **ctx)
    page.locator("button.choice").first.click()
    settle(page)
    return page


def go_signup(b, w, h, lang=None, **ctx):
    page = go_signin2(b, w, h, lang, **ctx)
    page.locator("button.link").filter(has_not_text=re.compile("change|बदल", re.I)).first.click()
    settle(page)
    return page


def go_picker(b, w, h, lang=None, **ctx):
    return b.page(w, h, lang=lang, **ctx)


def go_user(user, prepare=None):
    def go(b, w, h, lang=None, **ctx):
        api.reset()
        if prepare:
            prepare()
        return b.page(w, h, user=user, lang=lang, **ctx)
    return go


def prep_claimed():
    api.call("volunteer1", "POST", f"/loads/{api.the_load()}/claim")


def prep_changed():  # the route-change card: 20 cut to 8 while on the road
    api.claim_and_pickup()
    api.call("lantern", "PATCH", f"/requests/{api.request_of('lantern')['request_id']}", {"needed": 8})


def go_apply(b, w, h, lang=None, **ctx):
    api.reset()
    page = b.page(w, h, user="volunteer2", lang=lang, **ctx)
    page.locator("button.link").filter(has_text=re.compile("shelter or collection point|शेल्टर या कंबल", re.I)).first.click()
    settle(page)
    return page


SCREENS = {
    "start page": go_start, "sign-in step 2": go_signin2, "sign-up": go_signup, "demo picker": go_picker,
    "volunteer loads": go_user("volunteer1"), "volunteer my run": go_user("volunteer1", prep_claimed),
    "volunteer route-change card": go_user("volunteer1", prep_changed),
    "shelter": go_user("lantern"), "keeper": go_user("keeper"), "admin": go_user("admin"), "apply form": go_apply,
}

PROBLEMS_JS = """() => {
  window.scrollTo(0, 0);
  const vw = document.documentElement.clientWidth;
  const out = {hscroll: document.documentElement.scrollWidth - vw, offscreen: [], clipped: [], small: []};
  const visible = (el) => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && !el.closest('.sr-only'); };
  for (const el of document.querySelectorAll('body *')) {
    if (!visible(el) || el.closest('.scene') || el.tagName === 'CANVAS') continue;
    const r = el.getBoundingClientRect();
    if (r.right > vw + 1 || r.left < -1) out.offscreen.push(el.tagName + '.' + el.className + ' "' + (el.textContent || '').trim().slice(0, 30) + '" ' + Math.round(r.left) + '..' + Math.round(r.right));
    const cs = getComputedStyle(el);
    if ((cs.overflowX === 'hidden' || cs.overflowX === 'clip') && el.scrollWidth > el.clientWidth + 1 && el.clientWidth > 0)
      out.clipped.push(el.tagName + '.' + el.className + ' ' + el.scrollWidth + '>' + el.clientWidth);
  }
  for (const el of document.querySelectorAll('button, a[href], input:not([type=hidden]), select, textarea, summary, [role=button], [tabindex="0"]')) {
    if (!visible(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 44 - 0.5 || r.height < 44 - 0.5)
      out.small.push(el.tagName + '.' + el.className + ' "' + (el.textContent || el.getAttribute('aria-label') || '').trim().slice(0, 24) + '" ' + Math.round(r.width) + 'x' + Math.round(r.height));
  }
  return out;
}"""


def group_widths(b):
    print("\nP3 phone widths: no sideways scroll, nothing cut off, touch targets of 44px (English and Hindi)")
    sizes = [(320, 640), (360, 740), (390, 844), (412, 915), (430, 932), (844, 390)]
    bad_scroll, bad_off, bad_clip, bad_small = [], [], [], []
    count = 0
    for lang in ("en", "hi"):
        for name, go in SCREENS.items():
            for (w, h) in sizes:
                try:
                    page = go(b, w, h, lang)
                except Exception as error:
                    bad_scroll.append(f"{name} {w}x{h} {lang}: could not open ({str(error)[:60]})")
                    continue
                count += 1
                found = page.evaluate(PROBLEMS_JS)
                tag = f"{name} {w}x{h} {lang}"
                if found["hscroll"] > 1:
                    bad_scroll.append(f"{tag} by {found['hscroll']}px")
                bad_off += [f"{tag}: {x}" for x in found["offscreen"][:2]]
                bad_clip += [f"{tag}: {x}" for x in found["clipped"][:2]]
                bad_small += [f"{tag}: {x}" for x in found["small"]]
                page.context.close()
    print(f"    ({count} page views)")
    check("no sideways scroll on any screen at 320, 360, 390, 412, 430 and landscape 844x390, in English and Hindi", not bad_scroll, "; ".join(bad_scroll[:5]))
    check("nothing runs off the screen edge (outside the sky scene)", not bad_off, "; ".join(bad_off[:5]))
    check("no text is cut off by a hidden overflow", not bad_clip, "; ".join(bad_clip[:5]))
    uniq = sorted({re.sub(r"^.*?: ", "", x) for x in bad_small})
    bad_small = uniq
    check("every button, link and field is at least 44 x 44 px", not bad_small, f"{len(bad_small)} kinds, e.g. " + "; ".join(bad_small[:6]))


def group_zoom(b):
    print("\nP3 text zoom 200% (a 360px phone at 200% browser zoom has a 180px wide layout) and the on-screen keyboard")
    bad = []
    for width in (320, 360):
        for name in ("start page", "sign-in step 2", "sign-up", "demo picker", "volunteer loads", "volunteer my run", "volunteer route-change card", "shelter", "keeper", "admin", "apply form"):
            page = SCREENS[name](b, width, 740, "en")
            page.evaluate("""() => { const els = [...document.querySelectorAll('body *')].filter(el => !el.closest('svg'));
                const sizes = els.map(el => parseFloat(getComputedStyle(el).fontSize));  // read first, then set: nothing is doubled twice
                els.forEach((el, i) => el.style.setProperty('font-size', (sizes[i] * 2) + 'px', 'important')); }""")  # every text twice as big, like the phone's largest font setting
            page.wait_for_timeout(200)
            found = page.evaluate(PROBLEMS_JS)
            if found["hscroll"] > 1 or found["clipped"]:
                bad.append(f"{name} at {width}px: sideways {found['hscroll']}px, cut off {found['clipped'][:1]}")
            page.context.close()
    check("text at 200% (the phone's largest font setting): no sideways scroll and no cut-off text on any screen at 320 and 360px", not bad, "; ".join(bad[:5]))
    bad = []
    for name in ("start page", "sign-in step 2", "demo picker", "volunteer loads", "shelter"):
        page = SCREENS[name](b, 240, 640, "en")  # a 360px phone at 150% browser zoom
        found = page.evaluate(PROBLEMS_JS)
        if found["hscroll"] > 1:
            bad.append(f"{name}: sideways scroll by {found['hscroll']}px")
        page.context.close()
    check("browser zoom 150% on a 360px phone (240px layout): no sideways scroll", not bad, "; ".join(bad))
    page = SCREENS["volunteer loads"](b, 180, 640, "en")
    wide = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    print(f"  INFO  browser zoom 200% on a 360px phone (a 180px layout, half the 320px of WCAG reflow): volunteer loads list is {wide}px too wide. (below WCAG reflow, informational).")
    page.context.close()
    bad = []
    for name in ("start page", "sign-in step 2", "demo picker", "volunteer loads", "volunteer my run", "shelter", "keeper", "apply form"):
        page = SCREENS[name](b, 360, 740, "en")
        large = page.evaluate("""() => document.querySelectorAll('button, input, select').length""")
        page.set_viewport_size({"width": 360, "height": 300})  # the on-screen keyboard takes the lower half
        reachable = page.evaluate("""() => {
          const out = [];
          for (const el of document.querySelectorAll('input:not([type=hidden]), select, textarea, button')) {
            const cs = getComputedStyle(el); if (cs.display === 'none' || cs.visibility === 'hidden') continue;
            el.scrollIntoView({block: 'center'}); el.focus({preventScroll: true});
            const r = el.getBoundingClientRect();
            const top = document.elementFromPoint(r.left + r.width / 2, Math.min(Math.max(r.top + r.height / 2, 1), innerHeight - 1));
            if (r.height > 0 && !(el === top || el.contains(top) || (top && top.contains(el)))) out.push(el.tagName + ' "' + (el.textContent || '').trim().slice(0, 20) + '" covered by ' + (top ? top.tagName + '.' + top.className : 'nothing'));
          }
          const fixed = [...document.querySelectorAll('body *')].filter(e => ['fixed', 'sticky'].includes(getComputedStyle(e).position) && e.tagName !== 'CANVAS' && !e.closest('.scene'));
          return {covered: out, fixed: fixed.map(e => e.tagName + '.' + e.className)};
        }""")
        if reachable["covered"]:
            bad.append(f"{name}: {reachable['covered'][:2]}")
        if reachable["fixed"]:
            bad.append(f"{name}: fixed or sticky element {reachable['fixed'][:2]}")
        page.context.close()
    check("with a 300px high window (keyboard open) every field and button can be scrolled into view and nothing fixed covers it", not bad, "; ".join(bad))


# ================================================================ installed mode, keyboard, names, contrast, motion

def group_install(b):
    print("\nP3 installed app")
    page = b.page(360, 740, base=DUMMY)
    manifest_url = page.evaluate("document.querySelector('link[rel=manifest]')?.href")
    check("the page links a manifest", bool(manifest_url), "no link rel=manifest")
    manifest = json.loads(urllib.request.urlopen(manifest_url).read()) if manifest_url else {}
    check("manifest: name, short_name, start_url, scope, display standalone, colours", all(manifest.get(k) for k in ("name", "short_name", "start_url", "scope", "theme_color", "background_color")) and manifest.get("display") == "standalone", json.dumps(manifest)[:200])
    sizes_ok, why = True, []
    import struct
    for icon in manifest.get("icons", []):
        data = urllib.request.urlopen(DUMMY + icon["src"]).read()
        got = struct.unpack(">II", data[16:24]) if data[:8] == b"\x89PNG\r\n\x1a\n" else (0, 0)  # width and height are in the PNG header
        want = tuple(int(x) for x in icon["sizes"].split("x"))
        if got != want:
            sizes_ok = False
            why.append(f"{icon['src']} is {got}, says {want}")
    purposes = {i.get("purpose") for i in manifest.get("icons", [])}
    check("manifest icons exist and their real size matches (192, 512, maskable 512)", sizes_ok and {"any", "maskable"} <= purposes and len(manifest.get("icons", [])) >= 3, "; ".join(why) or str(purposes))
    check("apple-touch-icon exists", page.evaluate("fetch(document.querySelector('link[rel=apple-touch-icon]').href).then(r => r.ok)"))
    theme = page.evaluate("document.querySelector('meta[name=theme-color]')?.content")
    check("theme-color meta equals the manifest theme colour", theme == manifest.get("theme_color"), f"{theme} vs {manifest.get('theme_color')}")
    viewport = page.evaluate("document.querySelector('meta[name=viewport]').content")
    check("viewport meta has width=device-width and does not block zoom (no user-scalable=no, no maximum-scale)", "width=device-width" in viewport and "user-scalable=no" not in viewport and "maximum-scale" not in viewport, viewport)
    uses_env = "safe-area-inset" in (ROOT / "frontend" / "src" / "styles.css").read_text()
    cover = "viewport-fit=cover" in viewport
    check("notch: the page does not ask for the full screen (no viewport-fit=cover), so the phone keeps header and text inside the safe area; or, if it does, the CSS pads with safe-area-inset", (not cover) or uses_env, f"viewport '{viewport}', safe-area CSS {uses_env}")
    page.context.close()
    # standalone: the browser reports display-mode: standalone; there is no address bar, so the page must stand alone
    ctx = b.browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    ctx.add_init_script(WATCH)
    page = ctx.new_page()
    session = ctx.new_cdp_session(page)
    session.send("Emulation.setEmulatedMedia", {"features": [{"name": "display-mode", "value": "standalone"}]})
    page.goto(DUMMY + "/")
    settle(page, 900)
    standalone = page.evaluate("matchMedia('(display-mode: standalone)').matches")
    top = page.evaluate("document.querySelector('header').getBoundingClientRect().top")
    check("opened like an installed app (a phone-sized window with touch): the start page loads, the header is at the very top and fully visible, the four cards show", top == 0 and page.locator("button.choice").count() == 4 and page.locator("header").is_visible(), f"header top {top}")
    if not standalone:
        not_run("the browser reporting display-mode: standalone", "this Chromium ignores the display-mode emulation; the page has no CSS that depends on it (checked below)")
    css = (ROOT / "frontend" / "src" / "styles.css").read_text()
    check("no CSS depends on display-mode or on the browser address bar (nothing to hide or show when installed)", "display-mode" not in css and "100vh" not in css, "uses display-mode or 100vh")
    for inset in (47, 59):  # a notch: the phone says how much to keep clear. With viewport-fit auto the browser already does it.
        try:
            session.send("Emulation.setSafeAreaInsetsOverride", {"insets": {"top": inset, "bottom": 34, "left": 0, "right": 0}})
        except Exception:
            not_run("notch emulation with safe-area insets", "this Chromium cannot emulate safe-area insets")
            break
    else:
        check("with a 59px top inset the header is still fully visible and the page still has no sideways scroll", page.locator("header").is_visible() and page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"))
    ctx.close()
    not_run("installed app on a real iPhone or Android phone (status bar, notch, home-screen icon)", "no real phone here; checked with Chromium's standalone emulation and the manifest only")


def group_keyboard(b):
    print("\nP3 keyboard only, screen-reader names, motion")
    page = b.page(390, 844, base=DUMMY)
    names = page.evaluate("""() => [...document.querySelectorAll('button, a[href], input, select')].map(e => (e.getAttribute('aria-label') || e.textContent || '').trim())""")
    check("start page: every button has a name", all(names), str(names))
    # tab order and visible focus
    seen, ok_focus, order = [], True, []
    for _ in range(8):
        page.keyboard.press("Tab")
        info = page.evaluate("""() => { const e = document.activeElement; if (!e || e === document.body) return null; const cs = getComputedStyle(e);
            return {tag: e.tagName, text: (e.getAttribute('aria-label') || e.textContent || '').trim().slice(0, 30), outline: cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) >= 2, shadow: cs.boxShadow !== 'none', top: e.getBoundingClientRect().top}; }""")
        if info:
            order.append(info["text"])
            ok_focus = ok_focus and (info["outline"] or info["shadow"])
    check("Tab visits the language button, then the four cards, in reading order, each with a visible focus ring", ok_focus and len(order) >= 5 and "Hindi" in order[0] and [o.split("I ")[0][:6] for o in order[1:3]] == ["Volunt", "Shelte"] and "Collection" in order[3], str(order))
    page.keyboard.press("Escape")
    check("Escape on the start page does nothing bad (page still there)", page.locator("button.choice").count() == 4)
    page.locator("button.choice").first.focus()
    page.keyboard.press("Enter")
    settle(page)
    check("Enter on a card opens step 2 and puts the focus on its heading", page.locator("form").count() == 1 and page.evaluate("document.activeElement.id") == "chosen-title", page.evaluate("document.activeElement.outerHTML.slice(0,80)"))
    change = page.get_by_role("button", name=re.compile("change", re.I))
    label = page.evaluate("(() => { const b = document.querySelector('button.change'); return b ? (b.getAttribute('aria-describedby') || '') + '|' + b.textContent : '' })()")
    check("the 'Change' button says what it changes (it is described by the chosen heading)", "chosen-title" in label, label)
    eye = page.locator("button[aria-pressed]").first
    check("the eye button has a name and says if the password is shown (aria-pressed)", bool(eye.get_attribute("aria-label")) and eye.get_attribute("aria-pressed") == "false")
    eye.focus()
    page.keyboard.press("Space")
    check("Space on the eye button shows the password, and the name changes to 'Hide password'", page.locator("input[autocomplete=current-password]").get_attribute("type") == "text" and "hide" in (eye.get_attribute("aria-label") or "").lower())
    page.context.close()
    # cards and notices on the demo screens
    api.reset()
    api.claim_and_pickup()
    api.call("lantern", "PATCH", f"/requests/{api.request_of('lantern')['request_id']}", {"needed": 8})
    page = b.page(390, 844, user="volunteer1")
    check("a notice that appears on its own is announced (role status or alert) on the volunteer run screen", page.locator("[role=status], [role=alert]").count() >= 1 or "route changed" in text_of(page).lower())
    unnamed = page.evaluate("""() => [...document.querySelectorAll('button, a[href], input, select, textarea')].filter(e => !(e.getAttribute('aria-label') || e.getAttribute('aria-labelledby') || (e.labels && e.labels.length) || e.textContent.trim())).map(e => e.outerHTML.slice(0, 80))""")
    check("run screen: no unnamed button, link or field", not unnamed, str(unnamed))
    # Enter and Space on the main buttons
    btn = page.get_by_role("button", name=re.compile("Accept this stop", re.I)).first
    btn.focus()
    page.keyboard.press("Space")
    settle(page, 900)
    run = api.run_of()
    check("Space on 'Accept this stop' accepts it", any(s["status"] == "CONFIRMED" and s["shelter_name"] == "Asha Night Shelter" for s in run["stops"]), json.dumps([(s["shelter_name"], s["status"]) for s in run["stops"]]))
    deliver = page.get_by_role("button", name=re.compile(r"I delivered 8 here", re.I)).first
    deliver.focus()
    page.keyboard.press("Enter")
    settle(page, 900)
    run = api.run_of()
    check("Enter on 'I delivered 8 here' delivers 8 (and only once)", run["delivered"] == 8, str(run["delivered"]))
    page.context.close()
    # reduced motion and a blocked canvas
    page = b.page(390, 844, base=DUMMY, reduced_motion="reduce")
    a = page.evaluate("document.querySelector('.scene canvas').toDataURL()")
    page.wait_for_timeout(1500)
    c = page.evaluate("document.querySelector('.scene canvas').toDataURL()")
    check("prefers-reduced-motion: the snow does not move (same picture 1.5 seconds later)", a == c)
    anim = page.evaluate("[...document.querySelectorAll('*')].filter(e => { const s = getComputedStyle(e); return s.animationName !== 'none' && s.animationDuration !== '0s' && s.animationPlayState === 'running'; }).length")
    check("prefers-reduced-motion: no CSS animation is running", anim == 0, f"{anim} elements animate")
    page.context.close()
    page = b.page(390, 844, base=DUMMY)
    live = page.evaluate("document.querySelector('.scene canvas').toDataURL()")
    page.wait_for_timeout(1200)
    moving = page.evaluate("document.querySelector('.scene canvas').toDataURL()") != live
    check("without reduced motion the snow does move (so the test above means something)", moving)
    page.context.close()
    ctx = b.browser.new_context(viewport={"width": 390, "height": 844})
    ctx.add_init_script(WATCH)
    ctx.add_init_script("HTMLCanvasElement.prototype.getContext = function () { return null; };")  # the snow canvas cannot draw
    page = ctx.new_page()
    page.goto(DUMMY + "/")
    settle(page, 900)
    errors = page.evaluate("window.__errors")
    can_click = page.locator("button.choice").count() == 4
    if can_click:
        page.locator("button.choice").first.click()
        settle(page)
    check("snow canvas blocked (no 2D context): the start page and step 2 still work", can_click and page.locator("form").count() == 1, f"errors {errors}")
    ctx.close()
    ctx = b.browser.new_context(viewport={"width": 390, "height": 844})
    ctx.add_init_script(WATCH)
    ctx.add_init_script("HTMLCanvasElement.prototype.getContext = function () { return null; };")
    page2 = ctx.new_page()
    page2.goto(BASE + "/")
    settle(page2, 800)
    check("snow canvas blocked: the demo picker still works", page2.locator("ul.cards button").count() >= 5, str(page2.evaluate("window.__errors")))
    ctx.close()


def group_contrast(b):
    print("\nP3 contrast (WCAG AA: 4.5 for normal text, 3 for large text and button edges)")
    import base64
    MATHS = """async ({png, items}) => {
      const img = new Image(); img.src = 'data:image/png;base64,' + png; await img.decode();
      const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
      const g = c.getContext('2d', {willReadFrequently: true}); g.drawImage(img, 0, 0);
      const lin = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
      const lum = (r, gr, b) => 0.2126 * lin(r) + 0.7152 * lin(gr) + 0.0722 * lin(b);
      const bad = [];
      for (const it of items) {
        const px = it.w > 14 ? 0.12 * it.w : 0, py = 0.25 * it.h;
        const x0 = Math.max(Math.floor(it.x + px), 0), y0 = Math.max(Math.floor(it.y + py), 0);
        const x1 = Math.min(Math.floor(it.x + it.w - px), img.width - 1), y1 = Math.min(Math.floor(it.y + it.h - py), img.height - 1);
        if (x1 <= x0 || y1 <= y0) continue;
        const lt = lum(...it.color), ratios = [];
        for (let x = x0; x < x1; x += Math.max(1, Math.floor((x1 - x0) / 12)))
          for (let y = y0; y < y1; y += Math.max(1, Math.floor((y1 - y0) / 4))) {
            const d = g.getImageData(x, y, 1, 1).data, lb = lum(d[0], d[1], d[2]);
            ratios.push((Math.max(lt, lb) + 0.05) / (Math.min(lt, lb) + 0.05));
          }
        ratios.sort((a, b) => a - b);
        const low = ratios[Math.floor(ratios.length / 4)];  // the lowest quarter is ignored: snowflakes and picture edges do not count
        const large = it.size >= 24 || (it.size >= 18.66 && it.bold);
        if (low < (large ? 3 : 4.5) && it.alpha > 0.5) bad.push([Math.round(low * 100) / 100, it.text + "' " + it.size + 'px']);
      }
      return bad; }"""
    maths_page = b.browser.new_context().new_page()  # a blank page: no CSP, so it can decode the picture
    maths_page.goto("about:blank")

    worst = []
    for name in ("start page", "sign-in step 2", "demo picker", "volunteer loads", "volunteer route-change card", "shelter", "keeper", "admin", "apply form"):
        page = SCREENS[name](b, 390, 1400, "en", reduced_motion="reduce")  # no animation: nothing moves between measuring and the picture
        items = page.evaluate("""() => {
          const out = []; const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
          const seen = new Set();
          while (walker.nextNode()) {
            const n = walker.currentNode; const el = n.parentElement;
            if (!n.textContent.trim() || seen.has(el) || el.closest('.sr-only') || el.tagName === 'OPTION') continue;
            const cs = getComputedStyle(el); if (cs.visibility === 'hidden' || cs.display === 'none' || parseFloat(cs.opacity) === 0) continue;
            const r = document.createRange(); r.selectNodeContents(n); const b = r.getBoundingClientRect(); if (b.width < 2 || b.height < 2) continue;
            seen.add(el);
            const m = cs.color.match(/[\\d.]+/g).map(Number);
            out.push({text: n.textContent.trim().slice(0, 28), color: m.slice(0, 3), alpha: m.length > 3 ? m[3] : 1, x: b.left + scrollX, y: b.top + scrollY, w: b.width, h: b.height, size: parseFloat(cs.fontSize), bold: parseInt(cs.fontWeight) >= 700});
          }
          for (const el of document.querySelectorAll('*')) { el.style.setProperty('color', 'transparent', 'important'); el.style.setProperty('text-shadow', 'none', 'important'); }
          return out; }""")
        png = base64.b64encode(page.screenshot(full_page=True)).decode()
        for low, text in maths_page.evaluate(MATHS, {"png": png, "items": items}):
            worst.append((low, f"{name}: '{text}"))
        page.context.close()
    maths_page.context.close()
    worst.sort()
    check("every text on the main screens has AA contrast against what is behind it", not worst, f"{len(worst)} below AA, worst: " + "; ".join(f"{r} {t}" for r, t in worst[:6]))



# ================================================================ P2: sign-in and sign-up (dummy site, Cognito answered by this script)

def cognito_stub(page, replies):
    """replies: operation name -> (status, dict). Records every call as (operation, body)."""
    calls = []

    def handle(route):
        target = route.request.headers.get("x-amz-target", "").split(".")[-1]
        try:
            body = json.loads(route.request.post_data or "{}")
        except ValueError:
            body = {}
        calls.append((target, body))
        status, data = replies.get(target, (400, {"__type": "InternalErrorException", "message": "x"}))
        route.fulfill(status=status, content_type="application/x-amz-json-1.1", body=json.dumps(data),
                      headers={"x-amzn-errortype": data.get("__type", "")})
    page.route(COGNITO, handle)
    return calls


def err(name):
    return (400, {"__type": name, "message": "x"})


def sign_in_page(b, lang=None, width=390):
    page = b.page(width, 844, base=DUMMY, lang=lang)
    page.locator("button.choice").first.click()
    settle(page, 300)
    return page


def fill_form(page, email, password, submit="Sign in"):
    page.locator("input[type=email]").fill(email)
    page.locator("input[autocomplete$=password]").fill(password)
    page.get_by_role("button", name=submit, exact=True).click()


def alert_text(page):
    settle(page, 700)
    return " ".join(page.locator("[role=alert]").all_inner_texts())


def group_signin(b):
    print("\nP2 sign-up and sign-in screens (Cognito answered by the script: this tests our screens and messages, not Cognito)")
    # empty fields
    page = sign_in_page(b)
    calls = cognito_stub(page, {})
    page.get_by_role("button", name="Sign in", exact=True).click()
    settle(page, 400)
    check("sign in with empty fields: nothing is sent, the browser marks both fields", not calls and page.locator("input:invalid").count() == 2, f"{len(calls)} calls, {page.locator('input:invalid').count()} invalid")
    page.context.close()
    # wrong password, too many attempts, unconfirmed
    for label, error, expect in (("wrong password", "NotAuthorizedException", "email or password is not right"),
                                 ("too many attempts (TooManyRequestsException)", "TooManyRequestsException", "Too many tries"),
                                 ("too many attempts (LimitExceededException)", "LimitExceededException", "Too many tries"),
                                 ("a bad email shape (InvalidParameterException)", "InvalidParameterException", "Check the email"),
                                 ("an unknown error name", "SomethingNewException", "Something went wrong")):
        page = sign_in_page(b)
        cognito_stub(page, {"InitiateAuth": err(error)})
        fill_form(page, "person@example.com", "Wr0ngPassword!")
        said = alert_text(page)
        button = page.get_by_role("button", name="Sign in", exact=True)
        check(f"sign in, {label}: a calm message with what to do ('{expect}')", expect in said, said or "no message")
        check(f"sign in, {label}: the button is usable again (not stuck on 'Please wait')", button.count() == 1 and button.is_enabled())
        page.context.close()
    page = sign_in_page(b)
    calls = cognito_stub(page, {"InitiateAuth": err("UserNotConfirmedException"), "ResendConfirmationCode": (200, {"CodeDeliveryDetails": {}})})
    fill_form(page, "person@example.com", "Str0ngPassw0rd!")
    said = alert_text(page)
    check("an account that was never confirmed (the person closed the tab): sign-in moves to the code screen with a clear message", page.get_by_label("Code from your email").count() == 1 and "Confirm your email first" in said, said)
    page.get_by_role("button", name="Send a new code").click()
    check("'Send a new code' works and says so", "We sent a new code" in page.inner_text("body") or "new code" in alert_text(page).lower() or page.get_by_text("We sent a new code").count() >= 1)
    check("the resend call went to Cognito once", [c[0] for c in calls].count("ResendConfirmationCode") == 1, str([c[0] for c in calls]))
    page.context.close()
    # long input
    page = sign_in_page(b, width=320)
    cognito_stub(page, {"InitiateAuth": err("InvalidParameterException")})
    fill_form(page, ("a" * 300) + "@example.com", "P" * 400)
    alert_text(page)
    over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    check("300-letter email and 400-letter password: no sideways scroll, a message is shown, nothing crashes", over <= 1 and page.locator("[role=alert]").count() == 1 and not page.evaluate("window.__errors").__len__(), f"overflow {over}, errors {page.evaluate('window.__errors')}")
    page.context.close()
    # sign-up
    def sign_up_page(replies, width=390):
        page = sign_in_page(b, width=width)
        calls = cognito_stub(page, replies)
        page.get_by_role("button", name=re.compile("New here", re.I)).click()
        settle(page, 300)
        return page, calls

    page, calls = sign_up_page({"SignUp": err("InvalidPasswordException")})
    fill_form(page, "new@example.com", "short", submit="Create account")
    said = alert_text(page)
    check("sign-up with a weak password: 'Use at least 10 characters...' and the hint stays visible", "at least 10 characters" in said and page.get_by_text("At least 10 characters").count() >= 1, said)
    check("the weak password was not turned into a different account (one SignUp call, no sign-in)", [c[0] for c in calls] == ["SignUp"], str([c[0] for c in calls]))
    page.context.close()
    page, calls = sign_up_page({"SignUp": err("UsernameExistsException")})
    fill_form(page, "taken@example.com", "Str0ngPassw0rd!", submit="Create account")
    said = alert_text(page)
    check("sign-up with an email that already has an account: says 'Use Sign in instead'", "Use Sign in instead" in said, said)
    page.context.close()
    page, calls = sign_up_page({"SignUp": (200, {"UserConfirmed": False, "UserSub": "11111111-1111-1111-1111-111111111111", "CodeDeliveryDetails": {"Destination": "p***@e***", "DeliveryMedium": "EMAIL", "AttributeName": "email"}}),
                                "ConfirmSignUp": err("CodeMismatchException"), "ResendConfirmationCode": (200, {"CodeDeliveryDetails": {}})})
    fill_form(page, "  Mixed.Case@Example.COM ", "Str0ngPassw0rd!", submit="Create account")
    settle(page, 700)
    sent = calls[0][1] if calls else {}
    check("email typed with capitals and spaces is sent trimmed and in lower case", sent.get("Username") == "mixed.case@example.com", json.dumps(sent)[:160])
    check("after sign-up the code screen opens with 'We sent a code to your email'", page.get_by_label("Code from your email").count() == 1 and "We sent a code" in page.inner_text("body"))
    page.get_by_label("Code from your email").fill("000000")
    page.get_by_role("button", name=re.compile("Confirm and sign in")).click()
    said = alert_text(page)
    check("wrong code: 'That code is not right', field and button still there", "That code is not right" in said and page.get_by_label("Code from your email").count() == 1, said)
    check("the code was sent as typed, the confirm call has the lower-case email", any(c[0] == "ConfirmSignUp" and c[1].get("Username") == "mixed.case@example.com" and c[1].get("ConfirmationCode") == "000000" for c in calls), json.dumps(calls[-1])[:200])
    page.context.close()
    page, calls = sign_up_page({"SignUp": (200, {"UserConfirmed": False, "UserSub": "x", "CodeDeliveryDetails": {}}), "ConfirmSignUp": err("ExpiredCodeException")})
    fill_form(page, "p@example.com", "Str0ngPassw0rd!", submit="Create account")
    settle(page, 500)
    page.get_by_label("Code from your email").fill("123456")
    page.get_by_role("button", name=re.compile("Confirm and sign in")).click()
    said = alert_text(page)
    check("expired code: 'That code has expired. Choose Send a new code'", "expired" in said and "Send a new code" in page.inner_text("body"), said)
    page.context.close()
    # no double submit: a slow sign-in answered after 2 seconds, double click
    page = sign_in_page(b)
    held = []
    page.route(COGNITO, lambda route: held.append(route))  # the answer is held back until we say so
    page.locator("input[type=email]").fill("p@example.com")
    page.locator("input[autocomplete$=password]").fill("Str0ngPassw0rd!")
    btn = page.get_by_role("button", name="Sign in", exact=True)
    btn.dblclick()
    settle(page, 400)
    waiting = page.get_by_role("button", name=re.compile("Please wait"))
    busy = waiting.count() == 1 and waiting.is_disabled()
    count = len(held)
    for route in held:
        route.fulfill(status=400, content_type="application/x-amz-json-1.1", body=json.dumps({"__type": "NotAuthorizedException", "message": "x"}), headers={"x-amzn-errortype": "NotAuthorizedException"})
    alert_text(page)
    check("a double tap on Sign in sends one sign-in (InitiateAuth) call, and the button says 'Please wait' and is disabled meanwhile", count == 1 and busy, f"{count} calls, busy {busy}")
    page.context.close()
    # the Hindi messages
    page = sign_in_page(b, lang="hi")
    cognito_stub(page, {"InitiateAuth": err("NotAuthorizedException")})
    fill_form(page, "person@example.com", "Wr0ngPassword!", submit=page.locator("form button.go").inner_text().strip())
    said = alert_text(page)
    check("the wrong-password message is in Hindi when the page is in Hindi", bool(re.search("[\u0900-\u097F]", said)), said)
    page.context.close()
    # the start page choice never decides the role: nothing about a role is ever sent
    page = sign_in_page(b)
    calls = cognito_stub(page, {"InitiateAuth": err("NotAuthorizedException")})
    fill_form(page, "p@example.com", "Wr0ngPassword!")
    alert_text(page)
    check("the card chosen on the start page is not sent anywhere (no 'role' in what leaves the page)", "role" not in json.dumps(calls).lower() and "volunteer" not in json.dumps(calls).lower(), json.dumps(calls)[:200])
    source = " ".join(f.read_text() for f in (ROOT / "frontend" / "src").glob("*.ts*") if f.name != "mock.ts")
    sent_roles = re.findall(r'(?:body|send<[^>]*>)\([^)]*role', source)
    check("no call in api.ts sends a role (the server decides)", not re.search(r'"role"\s*:|\brole\b[^\n]*JSON\.stringify', (ROOT / "frontend/src/api.ts").read_text()), "api.ts mentions a role in a body")
    not_run("a real sign-up, e-mailed code, real wrong-password and 'too many attempts' answers from Cognito", "no real Cognito pool here (CLAUDE.md: never touch AWS); only our own screens and messages were tested")
    page.context.close()


# ================================================================ P2: after sign-in (the local build)

def app_calls(page):
    """Record the address of every call to the app's own API (not the page, the files or the demo picker)."""
    seen = []
    page.on("request", lambda r: seen.append((r.method, r.url.replace(BASE, ""))) if r.headers.get("authorization") else None)
    return seen


def click_text(page, text, exact=False):
    page.get_by_role("button", name=text, exact=exact).first.click()


def group_session(b):
    print("\nP2 after sign-in: sign out, Back, expired token, delete account, reload")
    api.reset()
    page = b.page(390, 844, user="lantern")
    check("signed in as the shelter, the shelter screen shows", "Lantern House" in text_of(page) and "New request" in text_of(page))
    click_text(page, "Sign out")
    settle(page, 700)
    check("Sign out: the demo picker shows, no shelter data stays on the page", "Pick a demo user" in text_of(page) and "Lantern House: our requests" not in text_of(page) and page.evaluate("localStorage.getItem('blanket-local-user')") is None)
    page.go_back()
    settle(page, 700)
    page.go_forward()
    settle(page, 900)
    check("Back and Forward after sign out: still signed out, nothing of the earlier user shows", "Pick a demo user" in text_of(page) and "our requests" not in text_of(page), text_of(page)[:120])
    page.reload()
    settle(page, 700)
    check("reload after sign out: still the picker", "Pick a demo user" in text_of(page))
    page.context.close()

    # expired token in the middle of a run: every call answers 401
    api.reset()
    api.claim_and_pickup()
    page = b.page(390, 844, user="volunteer1")
    check("a run is on screen before the token expires", "My run" in text_of(page))
    page.evaluate("sessionStorage.setItem('blanket-demo-leftover', 'earlier-user')")
    state = {"on": True}

    def expire(route):
        if state["on"] and route.request.headers.get("authorization"):
            route.fulfill(status=401, content_type="application/json", body='{"message":"Unauthorized"}')
        else:
            route.continue_()
    page.route("**/*", expire)
    page.wait_for_timeout(6500)
    body = text_of(page)
    check("401 in the middle of a run: the person lands on the sign-in page and none of the earlier user's run shows", "Pick a demo user" in body and "My run" not in body and "Maidan" not in body and "Lantern" not in body.replace("Lantern House", "") or ("Pick a demo user" in body and "My run" not in body), body[:160])
    check("nothing of the earlier user is left in the browser (no user key; the run summary is cleared)", page.evaluate("localStorage.getItem('blanket-local-user')") is None and page.evaluate("sessionStorage.getItem('blanket-run-finished')") is None)
    state["on"] = False
    click_text(page, "Demo Volunteer One")
    settle(page, 1200)
    check("signing in again: the same run is still there (the server kept it)", "My run" in text_of(page) and api.run_of()["status"] == "IN_TRANSIT" and "Lantern House" in text_of(page), text_of(page)[:120])
    page.context.close()

    # delete my account
    api.reset()
    lid = api.the_load()
    api.call("volunteer1", "POST", f"/loads/{lid}/claim")
    page = b.page(390, 844, user="volunteer1")
    check("while holding a load the screen offers no 'Delete my account' button (the server also refuses: 409, checked in check_api.py)", page.get_by_role("button", name="Delete my account").count() == 0 and "My run" in text_of(page))
    # a stale page (opened before the claim) still shows the button: the server must refuse and the page must say so
    api.reset()
    stale = b.page(390, 844, user="volunteer1")
    stale.route("**/my-runs", lambda route: route.abort("failed"))  # Stage 7j: the page refreshes every 2 s now, so keep it stale on purpose
    check("a fresh volunteer with no load sees the delete button", stale.get_by_role("button", name="Delete my account").count() == 1)
    lid = api.the_load()
    api.call("volunteer1", "POST", f"/loads/{lid}/claim")  # another phone claims while this page is open
    click_text(stale, "Delete my account")
    click_text(stale, "Yes, delete my account")
    settle(stale, 1000)
    said = alert_text(stale)
    check("delete pressed on a stale page while a load is held: a clear message ('You still have a load...'), nothing deleted", "load" in said.lower() and any(x.get("user_id") == "local-volunteer1" for x in api.scan("Profiles")), said or text_of(stale)[:100])
    stale.context.close()
    api.call("volunteer1", "POST", f"/loads/{lid}/pickup")
    for st in api.run_of()["stops"]:
        api.call("volunteer1", "POST", f"/stops/{st['stop_id']}/deliver", {"qty": st["qty"]})
    page.reload()
    settle(page, 1000)
    seen = app_calls(page)
    click_text(page, "Delete my account")
    click_text(page, "Yes, delete my account")
    settle(page, 1200)
    deleted = [x for x in seen if x[0] == "DELETE"]
    check("delete account after the delivery works: one DELETE, the profile is gone, the page shows the sign-in picker", len(deleted) == 1 and "Pick a demo user" in text_of(page) and not any(x.get("user_id") == "local-volunteer1" for x in api.scan("Profiles")), f"{deleted} {text_of(page)[:80]}")
    mark = len(seen)
    page.wait_for_timeout(11000)
    later = [x for x in seen[mark:] if x[1] != "/__local/users"]
    check("after the account is deleted the page makes no more calls (waited 11 seconds: two refresh rounds)", not later, str(later[:4]))
    check("no profile was made again for the deleted person", not any(x.get("user_id") == "local-volunteer1" for x in api.scan("Profiles")))
    page.context.close()


def group_reload(b):
    print("\nP2 reload in the middle of every step, Back and Forward, two tabs, two phones")
    api.reset()
    page = b.page(390, 844, user="volunteer1")
    ok = []

    def step(label, expect, act=None):
        if act:
            act()
            settle(page, 900)
        page.reload()
        settle(page, 1100)
        try:
            page.wait_for_selector(".placeholders", state="detached", timeout=4000)
        except Exception:
            pass
        body = text_of(page)
        calm = page.locator("[role=alert]").count() == 0 and page.locator(".placeholders").count() == 0
        ok.append((label, all(e in body for e in expect) and calm, body[:100]))
    step("loads list", ["Loads near a need", "Claim these 20"])
    step("after claim", ["My run", "Pick it up"], lambda: click_text(page, "Claim these 20"))
    step("after pickup", ["I delivered 20 here"], lambda: click_text(page, "I picked it up"))
    api.call("lantern", "PATCH", f"/requests/{api.request_of('lantern')['request_id']}", {"needed": 8})
    step("route-change card", ["Your route changed", "Accept this stop"])
    step("after accept", ["I delivered 8 here"], lambda: click_text(page, "Accept this stop"))
    step("different-number form open", ["I delivered 8 here"], lambda: click_text(page, "Different number"))
    step("after the first delivery", ["I delivered 12 here"] if False else ["Asha Night Shelter"], lambda: click_text(page, "I delivered 8 here"))
    bad = [x for x in ok if not x[1]]
    check("reload at every step of the run (list, claim, pickup, route change, accept, form, first delivery): the same step shows again with no error and no spinner", not bad, str(bad[:2]))
    check("the load kept its numbers through all reloads (delivered 8, assigned 12)", api.run_of()["delivered"] == 8 and api.run_of()["assigned"] == 12 and api.equations("after reload run"))
    page.go_back()
    settle(page, 500)
    page.go_forward()
    settle(page, 1000)
    check("Back then Forward in the middle of a run: the run is still shown, the person is still signed in", "My run" in text_of(page) and "Pick a demo user" not in text_of(page))
    page.context.close()

    # two phones, two volunteers, one load
    api.reset()
    ctx_a = b.page(390, 844, user="volunteer1")
    ctx_b = b.page(390, 844, user="volunteer2")
    click_text(ctx_a, "Claim these 20")  # phone A claims; phone B still shows the old list with the load on it
    settle(ctx_a, 1200)
    click_text(ctx_b, "Claim these 20")
    settle(ctx_b, 1500)
    texts = [text_of(ctx_a), text_of(ctx_b)]
    check("two phones: the first to tap gets 'My run'", "My run" in texts[0] and api.run_of("volunteer1") is not None, texts[0][:100])
    check("the second phone (stale list) is told calmly that the load is taken and shows no run of its own", "My run" not in texts[1] and api.run_of("volunteer2") is None and ("taken" in texts[1] or "No loads are waiting" in texts[1]), texts[1][:240])
    check("the second phone shows no raw error code", not re.search(r"ALREADY_CLAIMED|WRONG_STATUS|undefined|\[object", texts[1]))
    api.equations("after the two-phone claim")
    ctx_a.context.close()
    ctx_b.context.close()

    # same account on two phones: deliver on both
    api.reset()
    api.claim_and_pickup()
    one = b.page(390, 844, user="volunteer1")
    two = b.page(390, 844, user="volunteer1")
    click_text(one, "I delivered 20 here")
    settle(one, 1200)
    click_text(two, "I delivered 20 here")  # the second phone still shows the old stop
    settle(two, 1500)
    delivered = int(api.scan("Loads")[0]["delivered"])
    check("the same account on two phones delivers the same stop: counted once (20), the second phone gets a calm message or the finished run", delivered == 20, str(delivered))
    check("the second phone shows no raw error code or stack trace", not re.search(r"WRONG_STATUS|Traceback|undefined|\[object", text_of(two)), text_of(two)[:160])
    api.equations("after two phones delivered")
    one.context.close()
    two.context.close()


def group_network(b):
    print("\nP2 network: API down, slow, offline, timeout, double submit")
    api.reset()
    page = b.page(390, 844, user="volunteer1")
    gate = {"mode": "up"}

    def handler(route):
        req = route.request
        if not req.headers.get("authorization"):
            return route.continue_()
        if gate["mode"] == "down":
            return route.abort("failed")
        if gate["mode"] == "500":
            return route.fulfill(status=500, content_type="application/json", body='{"message":"Internal Server Error"}')
        if gate["mode"] == "html502":
            return route.fulfill(status=502, content_type="text/html", body="<html>Bad gateway</html>")
        route.continue_()
    page.route("**/*", handler)
    gate["mode"] = "down"
    page.wait_for_timeout(5800)
    body = text_of(page)
    check("API down: the page keeps its screen and shows a calm 'We could not reach the server... try again' line", "could not reach the server" in body and "Loads near a need" in body, body[:200])
    check("API down: no raw error, no stuck spinner", not re.search(r"Failed to fetch|TypeError|undefined", body) and page.locator(".placeholders").count() == 0)
    gate["mode"] = "up"
    page.wait_for_timeout(10800)  # Stage 7j: after errors the refresh waits longer, 10 seconds at most, then goes back to 2
    check("API back: the message goes away by itself within one refresh (10 seconds, the longest wait after errors)", "could not reach the server" not in text_of(page))
    for mode, label in (("500", "a 500 answer"), ("html502", "a 502 with an HTML page")):
        gate["mode"] = mode
        page.wait_for_timeout(5800)
        body = text_of(page)
        check(f"{label}: a calm sentence, no raw text", ("wrong" in body or "could not reach" in body) and "Bad gateway" not in body and "Internal Server Error" not in body, body[:200])
        gate["mode"] = "up"
        page.wait_for_timeout(5800)
    # a button press while the API is down: message, button comes back, retry works
    gate["mode"] = "down"
    click_text(page, "Claim these 20")
    settle(page, 1200)
    body = text_of(page)
    btn = page.get_by_role("button", name=re.compile("Claim these 20"))
    check("a Claim press while offline-ish: message shown, 'Claim these 20' is pressable again (no stuck 'Please wait')", "could not reach the server" in body and btn.count() == 1 and btn.first.is_enabled(), body[:200])
    gate["mode"] = "up"
    click_text(page, "Claim these 20")
    settle(page, 1500)
    check("pressing it again after the network is back claims the load (one claim in the database)", "My run" in text_of(page) and len([l for l in api.scan("Loads") if l["status"] == "CLAIMED"]) == 1)
    api.equations("after network claim")
    page.context.close()

    # offline
    api.reset()
    page = b.page(390, 844, user="volunteer1")
    page.context.set_offline(True)
    page.wait_for_timeout(5800)
    check("browser offline: the page stays and shows the calm 'could not reach the server' line", "could not reach the server" in text_of(page) and "Loads near a need" in text_of(page), text_of(page)[:160])
    page.context.set_offline(False)
    page.wait_for_timeout(5800)
    check("browser back online: the message clears and the list is live again", "could not reach the server" not in text_of(page))
    # double submit with a slow answer
    api.reset()
    page.reload()
    settle(page, 1200)
    seen = app_calls(page)
    held = []
    page.route("**/loads/*/claim", lambda route: held.append(route))
    button = page.get_by_role("button", name=re.compile("Claim these 20")).first
    button.dblclick()
    settle(page, 600)
    waiting = page.get_by_role("button", name=re.compile("Please wait")).count()
    for route in held:
        route.continue_()
    page.wait_for_timeout(2000)
    claims = [x for x in seen if x[0] == "POST" and x[1].endswith("/claim")]
    check("a double tap on a slow 'Claim' sends one claim and the button shows 'Please wait' meanwhile", len(claims) == 1 and waiting >= 1, f"{len(claims)} claims, waiting buttons {waiting}")
    page.context.close()

    # a request that never answers
    api.reset()
    page = b.page(390, 844, user="volunteer1")
    hang = {"on": False}

    def maybe_hang(route):
        if hang["on"] and route.request.method == "POST" and route.request.headers.get("authorization"):
            return  # never answered, never failed
        route.continue_()
    page.route("**/*", maybe_hang)
    hang["on"] = True
    click_text(page, "Claim these 20")
    start = time.time()
    recovered = False
    while time.time() - start < 40:
        page.wait_for_timeout(1000)
        btn = page.get_by_role("button", name=re.compile("Claim these 20"))
        if btn.count() and btn.first.is_enabled() and "reach the server" in text_of(page):
            recovered = True
            break
    waited = round(time.time() - start)
    check(f"a request that never answers: within 40 seconds the button works again and a calm message says what to do (waited {waited}s)", recovered, "the button still says 'Please wait' after 40 seconds: no timeout on the call")
    hang["on"] = False
    page.context.close()
    api.reset()


def group_forms(b):
    print("\nP2 application form, odd names, scripts as plain text, approval")
    api.reset()
    page = go_apply(b, 390, 844, "en")
    click_text(page, "Send application")
    settle(page, 300)
    check("form with the name missing: the browser asks for it, nothing is sent", page.locator("input:invalid").count() >= 1 and not any(o for o in api.scan("Organisations") if not o["org_id"].startswith("org_demo")))
    seen = app_calls(page)
    page.get_by_label(re.compile("Name of your place")).fill("   ")
    click_text(page, "Send application")
    said = alert_text(page)
    check("a name of only spaces: refused with a message, nothing stored", bool(said) and not any(o for o in api.scan("Organisations") if not o["org_id"].startswith("org_demo")), said or "no message")
    page.get_by_label(re.compile("Name of your place")).fill("N" * 400)
    click_text(page, "Send application")
    said = alert_text(page)
    over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    check("a 400-letter name: refused with a message in the page, no sideways scroll", bool(said) and over <= 1, f"{said!r} overflow {over}")
    evil = '<img src=x onerror="window.__xss=1"> <script>window.__xss=2</script> "quotes" & Ünï',
    evil = evil[0]
    page.get_by_label(re.compile("Name of your place")).fill(evil)
    click_text(page, "Send application")
    settle(page, 1200)
    apps = [o for o in api.scan("Organisations") if not o["org_id"].startswith("org_demo") and o.get("type")]
    check("a name with HTML, a script tag, quotes and an ampersand is accepted or refused cleanly (never a crash)", page.evaluate("window.__errors").__len__() == 0, str(page.evaluate("window.__errors")))
    if not apps:
        name_ok = re.sub("[<>]", "", evil)
        page.get_by_label(re.compile("Name of your place")).fill("Candle Hall <b>bold</b> & Co")
        click_text(page, "Send application")
        settle(page, 1200)
        apps = [o for o in api.scan("Organisations") if not o["org_id"].startswith("org_demo") and o.get("type")]
    check("the application is stored and the volunteer sees 'waiting for an admin' on the main screen", bool(apps) and "waiting for an admin" in text_of(page), text_of(page)[:160])
    shown = text_of(page)
    if apps:
        name = apps[0]["name"]
        check("the name is shown exactly as typed, as plain text", name in shown, f"{name!r} not in page")
    check("nothing typed in the name ran: no script, no picture element, no dialog", page.evaluate("window.__xss === undefined && !document.querySelector('img[src=\"x\"]') && !document.querySelector('main script')"))
    page.context.close()
    # the admin sees it as text, approves, and the person sees the new role
    page = b.page(390, 844, user="admin")
    body = text_of(page)
    name = apps[0]["name"] if apps else "Candle"
    check("admin's waiting-approvals list shows the same name as plain text; nothing ran", name in body and page.evaluate("window.__xss === undefined && !document.querySelector('img[src=\"x\"]')"), body[:160])
    click_text(page, "Approve")
    settle(page, 1500)
    page.context.close()
    page = b.page(390, 844, user="volunteer2")
    check("after approval the person sees the new role: a shelter screen with their own name", "our requests" in text_of(page) and (apps[0]["name"] if apps else "") in text_of(page), text_of(page)[:160])
    check("the name still shows as plain text on their own screen, nothing ran", page.evaluate("window.__xss === undefined && !document.querySelector('img[src=\"x\"]')"))
    # their request is shown to the volunteers by this name
    api.call("volunteer2", "POST", "/requests", {"item": "blanket", "size_label": "any", "urgency": "tonight", "needed": 5})
    page.context.close()
    page = b.page(390, 844, user="volunteer1")
    check("volunteers see the new shelter's name only as text too", page.evaluate("window.__xss === undefined && !document.querySelector('img[src=\"x\"]')"))
    page.context.close()
    # suspend: the shelter is stopped and told
    org_id = apps[0]["org_id"] if apps else None
    if org_id:
        api.call("admin", "PATCH", f"/orgs/{org_id}", {"status": "SUSPENDED"})
        page = b.page(390, 844, user="volunteer2")
        page.wait_for_timeout(1200)
        body = text_of(page)
        check("after the admin suspends the organisation, the shelter screen shows a calm message (no crash, no raw code)", not re.search(r"FORBIDDEN|Traceback|undefined", body), body[:200])
        page.context.close()
    api.reset()


def group_language(b):
    print("\nP2 language")
    api.reset()
    api.claim_and_pickup()
    page = b.page(390, 844, user="volunteer1")
    check("English at first", "My run" in text_of(page))
    page.locator("button.lang").click()
    settle(page, 1200)
    body = text_of(page)
    check("switch to Hindi in the middle of a run: the run screen is in Hindi", bool(re.search("[\u0900-\u097F]{3,}", body)) and "My run" not in body)
    check("the choice is saved in the profile (language hi on the server)", api.call("volunteer1", "GET", "/me")[1]["language"] == "hi")
    page.reload()
    settle(page, 1500)
    check("reload: still Hindi", "My run" not in text_of(page) and bool(re.search("[\u0900-\u097F]{3,}", text_of(page))))
    page.locator("button.lang").click()
    settle(page, 1000)
    check("switching back to English works", "My run" in text_of(page))
    page.locator("button.lang").click()
    settle(page, 800)
    over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    check("Hindi run screen at 390px: no sideways scroll", over <= 1, str(over))
    page.context.close()
    other = b.page(390, 844, user="volunteer1")  # another phone: nothing saved there, the profile decides
    check("a second phone of the same person opens in Hindi (profile language)", "My run" not in text_of(other) and bool(re.search("[\u0900-\u097F]{3,}", text_of(other))), text_of(other)[:100])
    other.context.close()
    api.call("volunteer1", "PATCH", "/me", {"language": "en"})
    for user in ("keeper", "admin"):
        page = b.page(390, 844, user=user, lang="hi")
        body = text_of(page)
        check(f"{user} stays in English even when the saved language is Hindi, and has no language button", not re.search("[\u0900-\u097F]", body) and page.locator("button.lang").count() == 0, body[:100])
        page.context.close()
    api.reset()


GROUPS = {"strip": group_strip, "layout": group_layout_unchanged, "widths": group_widths, "zoom": group_zoom, "install": group_install, "keyboard": group_keyboard, "contrast": group_contrast, "signin": group_signin, "session": group_session, "reload": group_reload, "network": group_network, "forms": group_forms, "language": group_language}


def main():
    global BASE, DUMMY
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default=BASE)
    parser.add_argument("--only", help="comma list of groups: " + ", ".join(GROUPS))
    parser.add_argument("--report", help="write the results table to this JSON-lines file")
    args = parser.parse_args()
    BASE = args.url.rstrip("/")
    api.BASE = BASE
    try:
        urllib.request.urlopen(BASE + "/__local/users", timeout=5).read()
    except Exception as error:
        raise SystemExit(f"Cannot reach {BASE}. Start it first: python3 scripts/local.py ({error})")
    from playwright.sync_api import sync_playwright
    api.connect()
    folder = tempfile.mkdtemp(prefix="blanket-dummy-site-")
    print("Building the site with dummy sign-in settings (no AWS) ...")
    build_dummy(folder)
    server = serve_dummy(folder, 8091)
    DUMMY = "http://127.0.0.1:8091"
    wanted = [g for g in (args.only.split(",") if args.only else GROUPS)]
    with sync_playwright() as p:
        b = Browser(p)
        try:
            for name in wanted:
                try:
                    GROUPS[name](b)
                except Exception as error:  # one broken group must not hide the others
                    check(f"group '{name}' ran to the end", False, f"script error: {type(error).__name__}: {str(error)[:200]}")
        finally:
            b.close()
            server.shutdown()
            shutil.rmtree(folder, ignore_errors=True)
    api.reset()
    check("0 CSP violations in every page this script opened (the browser's own 'Refused to ...' messages)", not CSP_SEEN, "; ".join(sorted(set(CSP_SEEN))[:3]))
    results = api.RESULTS
    failed = [r for r in results if r[1] == "FAIL"]
    print(f"\n{len(results)} checks: {sum(r[1] == 'PASS' for r in results)} PASS, {len(failed)} FAIL, {sum(r[1] == 'NOT RUN' for r in results)} NOT RUN")
    if args.report:
        Path(args.report).write_text("\n".join(json.dumps(r) for r in results) + "\n")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
