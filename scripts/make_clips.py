#!/usr/bin/env python3
"""Stage 8: three silent video clips for the demo video (1920x1080, 30 fps). A dev-only tool, not part of the app.

    python3 scripts/make_clips.py --race-output race.txt --behaviour-output behaviour.txt [--out ../video-clips]
    python3 scripts/make_clips.py ... --stills 5,12,20,28     # only save pictures of those seconds, to check the layout

  intro.mp4  15 s  the real start page (four cards) with its "Every blanket lights a window" scene, and a caption
  aws.mp4    32 s  architecture, what template.yaml creates, the real claim() code, the race test result
  end.mp4     8 s  the title, the live address, "Built on AWS, with Claude Code"

Everything on screen comes from this repo (template.yaml, backend/src/core/rules.py) or from real test output, passed
in as files: race.txt is the output of
    cd backend && python3 -m pytest tests/test_behaviour.py -q -s -k test_1
and behaviour.txt is the output of
    cd backend && python3 -m pytest tests/test_behaviour.py -v
(both need DynamoDB Local on 127.0.0.1:8000, for example from `python3 scripts/local.py`). The clips show no account
number, email or password. They are kept outside git (*.mp4 is in .gitignore).

Needs: Playwright for Python with Chromium, ffmpeg, `npm install` in frontend/ (the app's own fonts), and the dummy
sign-in build that check_ui.py also uses (nothing is sent to AWS). Each frame is a screenshot of a small HTML page
whose look is a function of the time, so the clips are exact and sharp.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

W, H, FPS = 1920, 1080, 30
LIVE = "https://blanket-run-winterhack.amplify.app"
FONTS = ROOT / "frontend" / "node_modules" / "@fontsource"


# ---------------------------------------------------------------- real content from the repo

def template_facts() -> dict:
    text = (ROOT / "template.yaml").read_text()
    found: dict[str, list[str]] = {}
    for match in re.finditer(r"^  (\w+):\n(?:    .*\n|\n)*?    Type: (AWS::[\w:]+)", text, re.M):
        found.setdefault(match.group(2), []).append(match.group(1))
    runtime = re.search(r"Runtime: (\S+)", text).group(1)
    arch = re.search(r"Architectures: \[(\w+)\]", text).group(1)
    rate = re.search(r"ScheduleExpression: (rate\([^)]*\))", text).group(1)
    return {"functions": found["AWS::Serverless::Function"], "tables": found["AWS::DynamoDB::Table"], "runtime": runtime, "arch": arch,
            "rate": rate, "roles": len(found.get("AWS::IAM::Role", [])), "logs": len(found.get("AWS::Logs::LogGroup", [])),
            "alarm": found["AWS::CloudWatch::Alarm"], "pool": found["AWS::Cognito::UserPool"], "api": found["AWS::Serverless::HttpApi"]}


def claim_code() -> list[str]:
    """The middle of rules.claim(): the one transaction. Copied as it is, lines cut only at the ends."""
    lines = (ROOT / "backend" / "src" / "core" / "rules.py").read_text().splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("def claim("))
    first = next(i for i in range(start, len(lines)) if lines[i].strip() == "tx = Tx(db)")
    last = next(i for i in range(first, len(lines)) if lines[i].strip().startswith("return tx"))
    return [l[8:] for l in lines[first:last]]  # drop the 8 spaces of indentation


def race_facts(race_file: Path, behaviour_file: Path) -> dict:
    race = re.search(r"RACE RESULT \(([^)]*)\): (\{[^}]*\})", race_file.read_text())
    if not race:
        raise SystemExit(f"No 'RACE RESULT' line in {race_file}. Run the test with -s, see the top of this file.")
    passed = re.findall(r"tests/test_behaviour.py::(test_\w+(?:\[\d\])?) PASSED", behaviour_file.read_text())
    summary = re.search(r"(\d+ passed in [\d.]+s)", behaviour_file.read_text())
    if not passed or not summary:
        raise SystemExit(f"No PASSED lines in {behaviour_file}. Run the tests with -v, see the top of this file.")
    return {"what": race.group(1), "tally": race.group(2), "passed": passed, "summary": summary.group(1)}


# ---------------------------------------------------------------- the pages

def fonts_css() -> str:
    def face(family, weight, pkg, name):
        return f"@font-face{{font-family:'{family}';font-weight:{weight};src:url('{(FONTS / pkg / 'files' / name).as_uri()}') format('woff2');}}"
    return "".join([face("Baloo 2", 500, "baloo-2", "baloo-2-latin-500-normal.woff2"), face("Baloo 2", 700, "baloo-2", "baloo-2-latin-700-normal.woff2"),
                    face("Modak", 400, "modak", "modak-latin-400-normal.woff2")])


# Each element with data-in (and optionally data-out), in seconds, fades in and out. render(t) returns a key of what is
# on screen, so a frame that looks like the one before is not photographed again.
SHELL = """<!doctype html><meta charset="utf-8"><style>
%(fonts)s
*{box-sizing:border-box}
html,body{margin:0;width:1920px;height:1080px;overflow:hidden;background:#0d2152;color:#f5f9ff;font-family:'Baloo 2',sans-serif}
.stage{position:absolute;inset:0;background:radial-gradient(ellipse at 70%% 0%%,#1f3f95 0%%,#0d2152 60%%)}
[data-in]{opacity:0}
.fill{position:absolute;inset:0}
h1{font-size:88px;margin:0;font-weight:700;line-height:1.05}
h2{font-size:64px;margin:0;font-weight:700}
.gold{color:#ffc243}
.mono{font-family:'DejaVu Sans Mono',monospace}
.badge{position:absolute;left:96px;bottom:56px;padding:14px 28px;border-radius:18px;background:#ffc243;color:#0d2152;font-weight:700;font-size:38px}
.capwrap{position:absolute;left:0;right:0;bottom:70px;display:flex;justify-content:center}
.caption{padding:16px 40px;border-radius:22px;background:rgba(13,33,82,.94);color:#fff;font-size:46px;font-weight:700;white-space:nowrap;border:3px solid #ffc243}
</style><body><div class="stage"></div>%(body)s<script>
const clamp=(x)=>Math.max(0,Math.min(1,x));
const els=[...document.querySelectorAll('[data-in]')];
function render(t){
  const key=[];
  for(const e of els){
    const a=parseFloat(e.dataset.in), b=e.dataset.out?parseFloat(e.dataset.out):1e9, d=parseFloat(e.dataset.dur||'0.5');
    const o=clamp((t-a)/d)*(1-clamp((t-(b-d))/d));
    e.style.opacity=o.toFixed(3);
    e.style.transform=e.dataset.rise?`translateY(${((1-clamp((t-a)/d))*parseFloat(e.dataset.rise)).toFixed(1)}px)`:'';
    key.push(o.toFixed(3));
  }
  const z=document.getElementById('zoom'); if(z){const s=1+0.05*t/%(total)s; z.style.transform=`scale(${s.toFixed(4)})`; key.push(s.toFixed(4));}
  return key.join(',');
}
</script>"""


def page(body: str, total: float) -> str:
    return SHELL % {"fonts": fonts_css(), "body": body, "total": total}


def intro_page(images: list[Path]) -> str:
    base, cards = images[0], images[1:]
    layers = [f'<img class="fill" src="{base.as_uri()}" data-in="0" data-out="5.4" data-dur="0.01">']
    for i, card in enumerate(cards):  # each card lit for 2 seconds, one after another
        a = 5.0 + i * 2.0
        layers.append(f'<img class="fill" src="{card.as_uri()}" data-in="{a}" data-out="{a + 2.3}" data-dur="0.3">')
    layers.append(f'<img class="fill" src="{base.as_uri()}" data-in="13" data-dur="0.5">')
    caption = '<div class="capwrap"><div class="caption" data-in="1.2" data-dur="0.8" data-rise="30">Blanket Run: donated blankets to the right shelter, tonight</div></div>'
    return page(f'<div id="zoom" class="fill" style="transform-origin:50% 40%">{"".join(layers)}</div>{caption}', 15)


def box(x, y, w, h, title, sub, at, color="#1d3b86"):
    return (f'<div data-in="{at}" data-dur="0.5" data-rise="20" style="position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;border-radius:22px;'
            f'background:{color};border:3px solid #7fb0ff;padding:16px 22px"><div style="font-size:40px;font-weight:700">{title}</div>'
            f'<div style="font-size:28px;color:#cfe0ff;line-height:1.15">{sub}</div></div>')


def arrow(x1, y1, x2, y2, at):
    return (f'<svg data-in="{at}" data-dur="0.5" class="fill" width="1920" height="1080" style="pointer-events:none"><defs><marker id="h{at}" markerWidth="12" markerHeight="12" refX="9" refY="6" orient="auto">'
            f'<path d="M0,0 L12,6 L0,12 z" fill="#ffc243"/></marker></defs><line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#ffc243" stroke-width="5" marker-end="url(#h{at})"/></svg>')


def aws_page(facts: dict, code: list[str], race: dict) -> str:
    out = []
    # slide 1: architecture, 0 to 8 s
    s1 = ['<div style="position:absolute;left:96px;top:50px"><h2>How it is built on AWS</h2><div style="font-size:34px;color:#cfe0ff">One <span class="gold">sam deploy</span> from <span class="mono" style="font-size:30px">template.yaml</span>, region ap-south-1</div></div>',
          box(96, 440, 330, 150, "Browser", "React app, installable", 0.8, "#16337a"),
          box(560, 250, 400, 150, "Amplify Hosting", "serves the website", 1.4),
          box(560, 440, 400, 150, "Cognito", "email sign-in", 2.0),
          box(560, 630, 400, 170, "API Gateway", "HTTP API with a JWT authorizer", 2.6),
          box(1100, 630, 330, 170, "8 Lambda", f"Python 3.12, {facts['arch']}, one role each", 3.4),
          box(1560, 630, 290, 170, "8 DynamoDB", "tables, on demand", 4.2),
          box(1030, 870, 400, 130, "EventBridge", f"Scheduler, {facts['rate']}", 5.0),
          box(1560, 870, 290, 130, "CloudWatch", "logs, one alarm", 5.8),
          arrow(330, 440, 556, 330, 1.2), arrow(430, 515, 556, 515, 1.8), arrow(330, 592, 556, 700, 2.8), arrow(962, 715, 1096, 715, 3.6),
          arrow(1432, 715, 1556, 715, 4.4), arrow(1260, 866, 1260, 804, 5.4)]
    out.append(f'<div class="fill" data-in="0" data-out="8" data-dur="0.5">{"".join(s1)}</div>')
    # slide 2: what template.yaml creates, 8 to 16 s
    f, t = facts["functions"], facts["tables"]
    rows = [("Cognito", f"user pool + app client (email sign-in)"),
            ("API Gateway", "HTTP API, JWT authorizer on every route"),
            (f"{len(f)} Lambda", ", ".join(x.replace("Function", "") for x in f) + f" ({facts['runtime']}, {facts['arch']})"),
            (f"{len(t)} DynamoDB", ", ".join(x.replace("Table", "") for x in t) + " (on demand)"),
            ("Scheduler", f"{facts['rate']} runs the Sweeper"),
            ("CloudWatch", f"1 alarm, {facts['logs']} log groups"),
            ("IAM", f"{facts['roles']} roles, one per function")]
    s2 = ['<div style="position:absolute;left:96px;top:60px"><h2>What template.yaml creates</h2></div>']
    for i, (a, b) in enumerate(rows):
        y = 200 + i * 118
        s2.append(f'<div data-in="{8.8 + i * 0.8}" data-dur="0.4" data-rise="16" style="position:absolute;left:96px;top:{y}px;width:1730px;height:100px;border-radius:18px;background:#16337a;padding:12px 28px;display:flex;gap:36px;align-items:center">'
                  f'<div class="gold" style="font-size:44px;font-weight:700;min-width:300px">{html.escape(a)}</div><div style="font-size:31px;line-height:1.15">{html.escape(b)}</div></div>')
    out.append(f'<div class="fill" data-in="8" data-out="16" data-dur="0.5">{"".join(s2)}</div>')
    # slide 3: the claim code, 16 to 24 s
    shown = code[:22]
    s3 = ['<div style="position:absolute;left:96px;top:36px"><h2>claim(): one DynamoDB transaction</h2><div class="mono" style="font-size:26px;color:#cfe0ff;margin-top:4px">backend/src/core/rules.py</div></div>']
    for i, line in enumerate(shown):
        mark = any(k in line for k in ("tx.versioned", "set_active_load", "add_audit"))
        s3.append(f'<div class="mono" data-in="{16.7 + i * 0.25}" data-dur="0.2" style="position:absolute;left:96px;top:{200 + i * 38}px;font-size:28px;white-space:pre;color:{"#ffc243" if mark else "#e8f0ff"}">{html.escape(line)}</div>')
    s3.append('<div data-in="22.2" data-dur="0.5" style="position:absolute;right:96px;bottom:40px;font-size:36px;color:#cfe0ff;text-align:right">Every change has a version condition.<br>If anyone got there first, nothing is written.</div>')
    out.append(f'<div class="fill" data-in="16" data-out="24" data-dur="0.5" style="background:#0a1a44">{"".join(s3)}</div>')
    # slide 4: the race result, 24 to 32 s
    s4 = ['<div style="position:absolute;left:96px;top:60px"><h2>The race, tested on DynamoDB Local</h2></div>',
          f'<div class="mono" data-in="24.8" data-dur="0.5" style="position:absolute;left:96px;top:200px;font-size:36px;color:#cfe0ff">{html.escape(race["what"])}</div>',
          f'<div class="mono gold" data-in="25.6" data-dur="0.5" style="position:absolute;left:96px;top:270px;font-size:48px;font-weight:700">{html.escape(race["tally"])}</div>',
          '<div data-in="26.4" data-dur="0.5" style="position:absolute;left:96px;top:370px;font-size:40px">One winner every round. The other 19 get 409.</div>']
    for i, name in enumerate(race["passed"][:13]):
        col, row = divmod(i, 7)
        s4.append(f'<div class="mono" data-in="{27.0 + i * 0.1}" data-dur="0.3" style="position:absolute;left:{96 + col * 900}px;top:{470 + row * 46}px;font-size:23px"><span style="color:#7be0a0">PASSED</span> {html.escape(name[5:].replace("_", " "))}</div>')
    s4.append(f'<div class="mono" data-in="28.6" data-dur="0.4" style="position:absolute;left:96px;top:820px;font-size:34px;color:#cfe0ff">{html.escape(race["summary"])} (backend/tests/test_behaviour.py)</div>')
    s4.append('<div class="badge" data-in="24.6" data-dur="0.4">tested on DynamoDB Local, not on the live site</div>')
    out.append(f'<div class="fill" data-in="24" data-dur="0.5">{"".join(s4)}</div>')
    return page("".join(out), 32)


def end_page() -> str:
    logo = ('<svg viewBox="0 0 32 32" width="150" height="150"><rect x="1" y="1" width="30" height="30" rx="8" fill="#f5f9ff"/>'
            '<path d="M5 11h22M5 16h22M5 21h22" stroke="#0d2152" stroke-width="3" stroke-linecap="round"/><path d="M22 5v22" stroke="#ffc243" stroke-width="3.5" stroke-linecap="round"/></svg>')
    body = (f'<div class="fill" style="display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:26px">'
            f'<div data-in="0.2" data-dur="0.7" data-rise="24">{logo}</div>'
            f'<h1 data-in="0.6" data-dur="0.7" data-rise="24" style="font-size:150px">Blanket Run</h1>'
            f'<div data-in="1.8" data-dur="0.7" data-rise="24" style="font-size:64px" class="gold mono">{LIVE}</div>'
            f'<div data-in="3.2" data-dur="0.7" data-rise="24" style="font-size:58px">Built on AWS, with Claude Code</div>'
            f'<div data-in="4.4" data-dur="0.7" style="font-size:34px;color:#cfe0ff">Prototype with simulated shelters and volunteers.</div></div>')
    return page(body, 8)


# ---------------------------------------------------------------- frames to video

def render_clip(browser, html_text: str, seconds: float, out: Path, work: Path, stills: list[float] | None):
    path = work / (out.stem + ".html")
    path.write_text(html_text)
    ctx = browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
    page = ctx.new_page()
    page.goto(path.as_uri())
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(600)
    if stills is not None:
        for t in stills:
            if t <= seconds:
                page.evaluate(f"render({t})")
                page.wait_for_timeout(150)
                page.screenshot(path=str(work / f"{out.stem}-{t:g}s.png"))
        ctx.close()
        return
    frames = round(seconds * FPS)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "17",
                           "-preset", "medium", "-pix_fmt", "yuv420p", "-r", str(FPS), "-movflags", "+faststart", "-an", str(out)], stdin=subprocess.PIPE)
    last_key, last_png = None, b""
    for n in range(frames):
        key = page.evaluate(f"render({n / FPS})")
        if key != last_key:
            last_png = page.screenshot(type="png")
            last_key = key
        ff.stdin.write(last_png)
    ff.stdin.close()
    if ff.wait() != 0:
        raise SystemExit("ffmpeg failed")
    ctx.close()


def start_page_shots(browser, work: Path) -> list[Path]:
    """The real start page, from the build with dummy sign-in settings (nothing is sent to AWS), plain and with each card lit."""
    import check_ui as ui
    site = work / "site"
    ui.build_dummy(str(site))
    server = ui.serve_dummy(str(site), 8094)
    try:
        ctx = browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
        page = ctx.new_page()
        page.goto("http://127.0.0.1:8094/")
        page.wait_for_timeout(2500)
        shots = []
        page.mouse.move(5, 5)
        page.wait_for_timeout(300)
        base = work / "start-base.png"
        page.screenshot(path=str(base))
        shots.append(base)
        cards = page.locator("button.choice")
        assert cards.count() == 4, "the start page should show four cards"
        for i in range(4):
            cards.nth(i).hover()
            page.wait_for_timeout(500)
            shot = work / f"start-card{i}.png"
            page.screenshot(path=str(shot))
            shots.append(shot)
        ctx.close()
        return shots
    finally:
        server.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--race-output", required=True, type=Path)
    parser.add_argument("--behaviour-output", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=ROOT.parent / "video-clips")
    parser.add_argument("--stills", help="comma list of seconds: save pictures of those moments instead of making videos")
    parser.add_argument("--only", help="comma list: intro, aws, end")
    args = parser.parse_args()
    facts, code, race = template_facts(), claim_code(), race_facts(args.race_output, args.behaviour_output)
    wanted = (args.only or "intro,aws,end").split(",")
    stills = [float(x) for x in args.stills.split(",")] if args.stills else None
    work = Path(tempfile.mkdtemp(prefix="blanket-clips-"))
    args.out.mkdir(parents=True, exist_ok=True)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        import check_ui as ui
        browser = ui.Browser(p).browser
        jobs = []
        if "intro" in wanted:
            jobs.append(("intro", lambda: intro_page(start_page_shots(browser, work)), 15))
        if "aws" in wanted:
            jobs.append(("aws", lambda: aws_page(facts, code, race), 32))
        if "end" in wanted:
            jobs.append(("end", end_page, 8))
        for name, build, seconds in jobs:
            out = args.out / f"{name}.mp4"
            print(f"{name}: {seconds} s ...", flush=True)
            render_clip(browser, build(), seconds, out, work, stills)
            if stills is None:
                print("  wrote", out.resolve(), flush=True)
        browser.close()
    if stills is not None:
        print("pictures in", work)
    else:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
