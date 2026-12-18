"""Record the demo video of Blanket Run from the real app, with real clicks. Simulated data only.

    python3 scripts/local.py --reset           # in one terminal: the real handlers, DynamoDB Local, the website
    python3 scripts/record_demo.py             # in another: about 4 minutes to record, then about 8 to compose
    python3 scripts/record_demo.py --test      # a 10-second test of the route change only

Needs: Playwright for Python with Chromium (`pip install playwright`, `playwright install chromium`), ffmpeg, and
`npm install` in frontend/ (the video uses the app's own fonts). Writes blanket-run-demo.mp4 (kept out of git).

How it stays honest and sharp:
1. Record. Each person is a real browser tab on scripts/local.py, signed in as a demo user, phone size, at 2x.
   Chrome's screencast sends every frame the tab draws (about 60 a second) with the time it was drawn. Both phones
   come from the same browser and the same clock, so the claim race shows the same moment on both. Taps are real
   mouse clicks at the centre of the button; the script remembers where and when, to draw a tap mark there.
   The browser reports 8 CPU cores, so the app draws its normal snow, not the reduced snow for slow phones.
2. Compose. Only the steps are kept; the gaps between them (setting up the next step off camera) are cut. For each
   video frame (30 a second) a local page draws the night background, the two phones (the frame each tab drew at
   that moment), names, tap marks, the caption and the "Simulated data" label. Nothing in a phone is changed.
3. Encode with ffmpeg: H.264, 1920x1080, 30 fps.
"""
import argparse
import asyncio
import base64
import bisect
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://localhost:8080"
FPS = 30
PHONE = {"width": 390, "height": 844}
HOLD = 2.0  # seconds to hold after each animation has finished
LEAD = 1.3  # seconds at the start of each step, to read the caption
EIGHT_CORES = ("Object.defineProperty(Navigator.prototype,'hardwareConcurrency',{get:()=>8});"
               "Object.defineProperty(Navigator.prototype,'deviceMemory',{get:()=>8});")
PEOPLE = {  # key: (button on the demo sign-in page, name shown above the phone)
    "volunteer1": ("Demo Volunteer One (volunteer)", "Volunteer One"),
    "volunteer2": ("Demo Volunteer Two (volunteer)", "Volunteer Two"),
    "lantern": ("Lantern House (shelter)", "Lantern House, shelter"),
    "admin": ("Demo Admin (admin)", "Admin"),
}
NEW_SHELTER = "Ganga Ghat Night Shelter"  # invented


def reset_demo():
    """The same reset as `local.py --reset`, on the running DynamoDB Local."""
    code = ("import sys; sys.path.insert(0, 'scripts'); import local; local.point_boto3_at_local(8000); "
            "local.prepare_demo(local.make_db(8000), True)")
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True, capture_output=True)


class Recorder:
    def __init__(self, browser, work: Path):
        self.browser, self.work = browser, work
        self.pages, self.cdp, self.saving = {}, {}, set()
        self.events = {"steps": [], "taps": []}
        self.step_now = None
        self.names = {}  # a name above a phone that differs from PEOPLE, for example "New shelter"

    async def phone(self, key, sign_in=True):
        context = await self.browser.new_context(viewport=PHONE, device_scale_factor=2, has_touch=False)
        await context.add_init_script(EIGHT_CORES)
        page = await context.new_page()
        await page.goto(BASE + "/")
        if sign_in:
            await page.get_by_role("button", name=PEOPLE[key][0]).click()
        self.pages[key] = page
        (self.work / "frames" / key).mkdir(parents=True, exist_ok=True)
        cdp = await context.new_cdp_session(page)
        cdp.on("Page.screencastFrame", lambda f, key=key: self.frame(key, f))
        self.cdp[key] = cdp
        return page

    def frame(self, key, f):
        asyncio.ensure_future(self.cdp[key].send("Page.screencastFrameAck", {"sessionId": f["sessionId"]}))
        if key in self.saving:
            stamp = f["metadata"]["timestamp"]
            (self.work / "frames" / key / f"{stamp:.4f}.jpg").write_bytes(base64.b64decode(f["data"]))

    async def show(self, *keys):
        """Put these people on the two phones (off camera, between steps)."""
        for key in list(self.saving):
            if key not in keys:
                await self.cdp[key].send("Page.stopScreencast")
        for key in keys:
            if key not in self.saving:
                await self.cdp[key].send("Page.startScreencast", {"format": "jpeg", "quality": 92, "maxWidth": 780,
                                                                  "maxHeight": 1688, "everyNthFrame": 1})
        self.saving = set(keys)
        self.slots = list(keys)
        await asyncio.sleep(0.5)

    async def start(self, caption, zoom=None):
        self.step_now = {"caption": caption, "slots": self.slots, "zoom": zoom, "start": time.time(),
                         "names": [self.names.get(key, PEOPLE[key][1]) for key in self.slots]}
        await asyncio.sleep(LEAD)

    async def end(self, hold=HOLD):
        await asyncio.sleep(hold)
        self.step_now["end"] = time.time()
        self.events["steps"].append(self.step_now)
        self.step_now = None

    async def aim(self, key, locator):
        """Bring the button into view with a smooth scroll (as a finger would), and return its centre."""
        page = self.pages[key]
        await locator.wait_for(state="visible", timeout=20000)
        moved = await locator.evaluate("""el => { const r = el.getBoundingClientRect();
            if (r.top >= 70 && r.bottom <= innerHeight - 24) return false;
            el.scrollIntoView({ behavior: "smooth", block: "center" }); return true; }""")
        if moved:
            await page.wait_for_timeout(900)
        for _ in range(40):  # wait until enabled
            if await locator.is_enabled():
                break
            await page.wait_for_timeout(100)
        box = await locator.bounding_box()
        return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    async def tap_at(self, key, x, y):
        self.events["taps"].append({"key": key, "x": x, "y": y, "t": time.time()})
        await self.pages[key].mouse.click(x, y)

    async def tap(self, key, locator):
        x, y = await self.aim(key, locator)
        await self.tap_at(key, x, y)

    async def type(self, key, locator, text):
        await self.tap(key, locator)
        await locator.press("Control+A")
        await locator.press("Backspace")
        await self.pages[key].keyboard.type(text, delay=160)


async def record(work: Path, test: bool):
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--disable-renderer-backgrounding", "--disable-background-timer-throttling",
                                                "--disable-backgrounding-occluded-windows"])
        r = Recorder(browser, work)
        v1 = await r.phone("volunteer1", sign_in=False)
        v2 = await r.phone("volunteer2", sign_in=False)
        lantern = await r.phone("lantern")
        admin = await r.phone("admin")
        role = lambda page, name: page.get_by_role("button", name=name)

        await r.show("volunteer1", "volunteer2")
        await v1.get_by_text("Pick a demo user").wait_for()
        await v1.wait_for_timeout(1500)
        if not test:
            await r.start("Blanket Run: two volunteers sign in")
            await v1.wait_for_timeout(3500)
            await r.tap("volunteer1", role(v1, PEOPLE["volunteer1"][0]))
            await v1.wait_for_timeout(500)
            await r.tap("volunteer2", role(v2, PEOPLE["volunteer2"][0]))
            await role(v2, "Claim these 20").wait_for()
            await v2.wait_for_timeout(1000)
            await r.end()
        else:
            await role(v1, PEOPLE["volunteer1"][0]).click()
            await role(v2, PEOPLE["volunteer2"][0]).click()

        # Both tap "Claim these 20" at the same moment. The server picks one.
        claim1, claim2 = role(v1, "Claim these 20"), role(v2, "Claim these 20")
        a, b = await r.aim("volunteer1", claim1), await r.aim("volunteer2", claim2)
        if not test:
            await r.start("Both claim the same 20 at once. Only one wins")
            await v1.wait_for_timeout(2200)
        await asyncio.gather(r.tap_at("volunteer1", *a), r.tap_at("volunteer2", *b))
        await v1.wait_for_timeout(2000)
        won1 = await role(v1, "I picked it up").is_visible()
        won2 = await role(v2, "I picked it up").is_visible()
        if won1 == won2:
            raise SystemExit(f"race: expected one winner, got {won1} {won2}")
        me_key, other_key = ("volunteer1", "volunteer2") if won1 else ("volunteer2", "volunteer1")
        me, other = r.pages[me_key], r.pages[other_key]
        await other.get_by_text("This load was just taken").wait_for()
        if not test:
            await r.end(HOLD + 0.5)
            await r.start("Pickup: 20 blankets on the road")
            await r.tap(me_key, role(me, "I picked it up"))
            await role(me, "I delivered 20 here").wait_for()
            await me.wait_for_timeout(2800)  # the e-rickshaw drives off
            await r.end()
        else:
            await role(me, "I picked it up").click()
            await role(me, "I delivered 20 here").wait_for()

        # Lantern House needs only 8 now. The other 12 are offered to Asha Night Shelter.
        await lantern.reload()
        await r.show(me_key, "lantern")
        await me.evaluate("window.scrollTo(0, 0)")
        if not test:
            await r.start("Lantern House now needs only 8")
            await lantern.wait_for_timeout(1300)
        await r.tap("lantern", role(lantern, "Change the number").first)
        await r.type("lantern", lantern.locator("input[type=number]").first, "8")
        # Save just after the volunteer's phone has refreshed (every 5 s), so her next refresh, and the windows flying
        # to the new house, come while the camera is on her phone. Nothing is held back or changed.
        save = await r.aim("lantern", role(lantern, "Save"))
        async with me.expect_response(lambda resp: "/my-runs" in resp.url, timeout=12000):
            pass
        await r.tap_at("lantern", *save)
        await lantern.wait_for_timeout(900)
        if not test:
            await r.end(0.3)
        await r.start("Route changed: 12 go to Asha Night Shelter", zoom=me_key)
        await role(me, "Accept this stop").wait_for(timeout=12000)
        await me.wait_for_timeout(1400 + int(HOLD * 1000))  # the windows fly to the new house
        await r.tap(me_key, role(me, "Accept this stop"))
        await me.wait_for_timeout(2000)
        await r.end()
        if test:
            await browser.close()
            return r.events

        await r.start("Deliver 8 at Lantern House. Its windows light up")
        await me.evaluate("window.scrollTo({ top: 0, behavior: 'smooth' })")
        await me.wait_for_timeout(700)
        await r.tap(me_key, role(me, "I delivered 8 here"))
        await lantern.get_by_text("All delivered").first.wait_for(timeout=12000)
        await lantern.wait_for_timeout(2500)
        await r.end()

        await r.start("Deliver 12 at Asha. Every window is lit", zoom=me_key)
        await r.tap(me_key, role(me, "I delivered 12 here"))
        await me.get_by_text("Run complete").first.wait_for()
        await me.wait_for_timeout(3400)  # the count-up and the windows
        await r.end(HOLD + 0.5)

        await admin.reload()
        await r.show("admin", me_key)
        await me.evaluate("window.scrollTo(0, 0)")
        await admin.locator(".totals").wait_for()
        await r.start("Admin: 20 delivered, and every step in the history")
        await admin.wait_for_timeout(2800)
        await admin.evaluate("document.querySelector('.history').scrollIntoView({ behavior: 'smooth', block: 'start' })")
        await admin.wait_for_timeout(2800)
        await r.end()

        # A new shelter applies. It cannot ask for blankets until an admin approves it.
        await other.reload()
        r.names[other_key] = "New shelter"  # this volunteer now applies as a new shelter
        await r.show("admin", other_key)
        await admin.evaluate("window.scrollTo(0, 0)")
        await r.start("A new shelter applies. It waits for approval")
        await r.tap(other_key, other.get_by_role("button", name="We are a shelter or collection point"))
        await other.wait_for_timeout(600)
        await r.type(other_key, other.get_by_label("Name of your place"), NEW_SHELTER)
        await r.tap(other_key, role(other, "Send application"))
        await other.get_by_text("waiting for an admin").wait_for()
        await other.wait_for_timeout(1500)
        await r.end(1.5)
        await r.start("Only after the admin approves can it ask for blankets")
        card = admin.locator("li", has_text=NEW_SHELTER)
        await r.type("admin", card.get_by_label("How did you check?"), "Called the shelter")
        await r.tap("admin", card.get_by_role("button", name="Approve"))
        await other.get_by_role("button", name="New request").wait_for(timeout=12000)
        await other.wait_for_timeout(2400)
        await r.end()

        await r.start("Volunteer and shelter screens also work in Hindi")
        await r.tap(other_key, other.get_by_role("button", name="Show this page in Hindi"))
        await other.wait_for_timeout(2500)
        await r.end(HOLD + 1.0)

        await browser.close()
        return r.events


COMPOSE_HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
@font-face { font-family: "Baloo 2"; font-weight: 500; src: url("FONTS/baloo-2/files/baloo-2-latin-500-normal.woff2"); }
@font-face { font-family: "Baloo 2"; font-weight: 700; src: url("FONTS/baloo-2/files/baloo-2-latin-700-normal.woff2"); }
@font-face { font-family: "Modak"; src: url("FONTS/modak/files/modak-latin-400-normal.woff2"); }
html, body { margin: 0; width: 1920px; height: 1080px; overflow: hidden; background: #0d2152; font-family: "Baloo 2", sans-serif; }
#sky { position: absolute; inset: 0; background: radial-gradient(ellipse 120% 90% at 50% 0%, #24509a 0%, #0d2152 62%, #081638 100%); }
#snow { position: absolute; inset: 0; }
.phone { position: absolute; left: 0; top: 0; width: 390px; height: 844px; transform-origin: 0 0; }
.screen { position: absolute; inset: 0; border-radius: 36px; overflow: hidden; background: #f5f9ff;
  box-shadow: 0 0 0 9px #050d24, 0 0 0 11px #2b4f8f, 0 40px 90px #0009; }
.screen img { width: 390px; height: 844px; display: block; }
.name { position: absolute; left: -100px; right: -100px; bottom: 100%; margin-bottom: 26px; text-align: center; color: #fff;
  font-weight: 700; font-size: 30px; line-height: 1; margin-bottom: 20px; }
.tap { position: absolute; width: 46px; height: 46px; margin: -23px 0 0 -23px; border-radius: 50%;
  border: 4px solid #ffc243; background: rgba(255, 194, 67, .35); box-sizing: border-box; }
#cap { position: absolute; left: 0; right: 0; bottom: 0; height: 128px; display: flex; align-items: center; justify-content: center;
  background: linear-gradient(transparent, rgba(8, 22, 56, .92) 45%); color: #fff; font-weight: 700; font-size: 44px; }
#badge { position: absolute; right: 40px; top: 34px; padding: 10px 24px; border-radius: 999px; background: #ffc243; color: #10264f;
  font-weight: 700; font-size: 26px; }
#title { position: absolute; left: 44px; top: 30px; color: #fff; font-weight: 700; font-size: 34px; }
#title b { font-family: "Modak"; font-weight: 400; color: #ffc243; font-size: 40px; }
</style></head><body>
<div id="sky"></div><canvas id="snow" width="1920" height="1080"></canvas>
<div id="title">Blanket Run</div>
<div class="phone" id="p0"><div class="name"></div><div class="screen"><img><div class="taps"></div></div></div>
<div class="phone" id="p1"><div class="name"></div><div class="screen"><img><div class="taps"></div></div></div>
<div id="cap"><span></span></div>
<div id="badge">Simulated data</div>
<script>
const flakes = Array.from({ length: 150 }, (_, i) => {
  const r = (n) => { const x = Math.sin(i * 12.9898 + n * 78.233) * 43758.5453; return x - Math.floor(x); };
  return { x: r(1) * 1920, y: r(2) * 1080, s: 1 + r(3) * 2.6, v: 24 + r(4) * 46, w: 10 + r(5) * 26, f: .3 + r(6) * .7, a: .35 + r(7) * .5 };
});
function snow(t) {
  const c = document.getElementById("snow").getContext("2d");
  c.clearRect(0, 0, 1920, 1080);
  for (const f of flakes) {
    const y = (f.y + f.v * t) % 1120 - 20, x = f.x + Math.sin(t * f.f + f.x) * f.w;
    c.globalAlpha = f.a; c.fillStyle = "#fff"; c.beginPath(); c.arc(x, y, f.s, 0, 6.283); c.fill();
  }
}
window.render = async (s) => {
  snow(s.t);
  const loads = [];
  s.phones.forEach((p, i) => {
    const el = document.getElementById("p" + i);
    el.style.transform = `translate(${p.x}px, ${p.y}px) scale(${p.scale})`;
    el.style.opacity = p.opacity;
    el.style.display = p.opacity > 0.01 ? "block" : "none";
    el.querySelector(".name").textContent = p.name;
    el.querySelector(".name").style.opacity = p.nameOpacity;
    const img = el.querySelector("img");
    if (p.src && img.getAttribute("src") !== p.src) { img.src = p.src; loads.push(img.decode().catch(() => {})); }
    const taps = el.querySelector(".taps");
    taps.replaceChildren(...p.taps.map((m) => {
      const d = document.createElement("div"); d.className = "tap";
      d.style.left = m.x + "px"; d.style.top = m.y + "px";
      d.style.transform = `scale(${0.7 + m.age * 1.6})`; d.style.opacity = 1 - m.age; return d;
    }));
  });
  const cap = document.querySelector("#cap span");
  cap.textContent = s.caption; cap.style.opacity = s.captionOpacity;
  await Promise.all(loads);
};
</script></body></html>"""


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def layout(zoom_slot, z, names, n):
    """Where the two phones are. z goes 0 -> 1 while zooming to one phone."""
    base, scale_zoom = 1.0, 1.3
    phones = []
    for i in range(2):
        x0, y0 = 960 + (i - 0.5) * 560 - 390 * base / 2, 96
        if zoom_slot is None:
            phones.append({"x": x0, "y": y0, "scale": base, "opacity": 1, "nameOpacity": 1})
            continue
        if i == zoom_slot:
            x1, y1 = 960 - 390 * scale_zoom / 2, 20
            phones.append({"x": x0 + (x1 - x0) * z, "y": y0 + (y1 - y0) * z, "scale": base + (scale_zoom - base) * z,
                           "opacity": 1, "nameOpacity": 1 - z})
        else:
            push = (-1 if i < zoom_slot else 1) * 260 * z
            phones.append({"x": x0 + push, "y": y0, "scale": base, "opacity": 1 - z, "nameOpacity": 1 - z})
    for i, p in enumerate(phones):
        p["name"] = names[i]
    return phones


def plan_frames(events, frames):
    """For every video frame: which recorded frame each phone shows, the zoom, taps and caption."""
    steps = events["steps"]
    out, offset = [], 0.0
    zoom_prev = None
    for n, step in enumerate(steps):
        length = step["end"] - step["start"]
        count = int(round(length * FPS))
        zoom_slot = step["slots"].index(step["zoom"]) if step["zoom"] else None
        nxt = steps[n + 1] if n + 1 < len(steps) else None
        next_zoom = nxt["slots"].index(nxt["zoom"]) if nxt and nxt["zoom"] and nxt["slots"] == step["slots"] else None
        for k in range(count):
            local = k / FPS
            wall = step["start"] + local
            # Zoom in over the first 0.9 s; zoom out over the last 0.9 s unless the next step stays zoomed.
            if zoom_slot is None:
                z, slot = 0.0, None
            else:
                z_in = 1.0 if zoom_prev == zoom_slot else ease(local / 0.9)
                z_out = 1.0 if next_zoom == zoom_slot else ease((length - local) / 0.9)
                z, slot = min(z_in, z_out), zoom_slot
            names = step["names"]
            phones = layout(slot, z, names, n)
            for i, key in enumerate(step["slots"]):
                stamps = frames[key]
                j = bisect.bisect_right(stamps, wall) - 1
                phones[i]["stamp"] = stamps[max(j, 0)]
                phones[i]["key"] = key
                phones[i]["taps"] = [{"x": t["x"], "y": t["y"], "age": (wall - t["t"]) / 0.7} for t in events["taps"]
                                     if t["key"] == key and 0 <= wall - t["t"] < 0.7]
            fade = min(1.0, local / 0.35)
            out.append({"t": offset + local, "phones": phones, "caption": step["caption"], "captionOpacity": fade})
        offset += count / FPS
        zoom_prev = zoom_slot
    return out


def check_motion(events, frames):
    """Look for stutter in what was recorded. Chrome sends a frame only when the screen changed, so a long gap is a
    still screen (fine). A short irregular gap (40 to 150 ms) between 60 fps frames is a dropped frame (stutter)."""
    report = []
    for step in events["steps"]:
        for key in step["slots"]:
            stamps = [t for t in frames[key] if step["start"] <= t <= step["end"]]
            gaps = [b - a for a, b in zip(stamps, stamps[1:])]
            moving = sum(g for g in gaps if g <= 0.04)
            dropped = sum(1 for g in gaps if 0.04 < g <= 0.15)
            report.append(f"{step['caption'][:34]:34} {key:10} moving {moving:4.1f} of {step['end'] - step['start']:4.1f} s, "
                          f"dropped frames {dropped}")
    return report


async def compose(work: Path, events, out: Path):
    frames = {}
    for key_dir in (work / "frames").iterdir():
        frames[key_dir.name] = sorted(float(f.stem) for f in key_dir.glob("*.jpg"))
    plan = plan_frames(events, frames)
    print(f"video: {len(plan)} frames, {len(plan) / FPS:.1f} s")
    for line in check_motion(events, frames):
        print("  " + line)
    fonts = (ROOT / "frontend" / "node_modules" / "@fontsource").as_uri()
    page_file = work / "compose.html"
    page_file.write_text(COMPOSE_HTML.replace("FONTS", fonts))
    encoder = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS),
                                "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "24",
                                "-pix_fmt", "yuv420p", "-r", str(FPS), "-movflags", "+faststart", str(out)],
                               stdin=subprocess.PIPE)
    checks = work / "check"
    checks.mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--allow-file-access-from-files"])
        page = await browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        await page.goto(page_file.as_uri())
        await page.evaluate("document.fonts.ready")
        last_caption = None
        for n, frame in enumerate(plan):
            for phone in frame["phones"]:
                phone["src"] = (work / "frames" / phone["key"] / f"{phone['stamp']:.4f}.jpg").as_uri()
            await page.evaluate("s => render(s)", frame)
            shot = await page.screenshot(type="jpeg", quality=94)
            encoder.stdin.write(shot)
            if frame["caption"] != last_caption or n % (FPS * 5) == 0:  # frames to look at: each step, every 5 s
                (checks / f"{n:05d}.jpg").write_bytes(shot)
                last_caption = frame["caption"]
            if n % (FPS * 10) == 0:
                print(f"  composed {n / FPS:.0f} s")
        await browser.close()
    encoder.stdin.close()
    if encoder.wait() != 0:
        raise SystemExit("ffmpeg failed")
    print(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB); frames to check in {checks}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--test", action="store_true", help="record only the route change (about 10 seconds)")
    parser.add_argument("--out", default="blanket-run-demo.mp4", help="the MP4 to write (default: %(default)s)")
    parser.add_argument("--work", help="folder for the recorded frames (default: a new temporary folder)")
    args = parser.parse_args()
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg is needed")
    work = Path(args.work or tempfile.mkdtemp(prefix="blanket-demo-"))
    if (work / "frames").exists():
        shutil.rmtree(work / "frames")
    reset_demo()
    events = asyncio.run(record(work, args.test))
    (work / "events.json").write_text(json.dumps(events, indent=1))
    asyncio.run(compose(work, events, Path(args.out).resolve()))


if __name__ == "__main__":
    main()
