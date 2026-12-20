#!/usr/bin/env python3
"""Stage 7j: the faster refresh, in a real browser (Chromium through Playwright for Python).

    python3 scripts/local.py            # in one terminal
    pip install playwright              # once; dev-only tool, not part of the app
    python3 scripts/check_refresh.py    # in another; PASS / FAIL for every check, exits 1 on any FAIL

Uses the local build of scripts/local.py (real handlers, DynamoDB Local). Checks:
  * the pace: about every 2 seconds while visible, about 15 seconds hidden, at once on focus / visible / online,
    never two calls of a screen at the same time, longer waits after errors, no calls after sign-out;
  * a refresh does not overwrite a form being typed in or an open "are you sure?" card;
  * the demo cases: a shelter raises 20 to 30 and a shelter cuts 20 to 8, seen by a volunteer on another screen.
Not tested: a real phone, a phone that is asleep or has the browser in the background.
"""
from __future__ import annotations

import sys
import time
import urllib.request

import check_back as cb
import check_ui as ui
from check_ui import check, settle, text_of

LOCAL_API = ("/requests", "/my-runs", "/loads", "/notices", "/me", "/stock", "/dashboard", "/orgs", "/audit")


def watch_calls(page, prefix):
    """Record (seconds since start, path) of every GET the app makes to an API path starting with prefix."""
    seen = []
    t0 = time.time()
    page.on("request", lambda r: seen.append((time.time() - t0, r.url.split("?")[0].replace(ui.BASE, ""))) if r.method == "GET" and r.url.split("?")[0].replace(ui.BASE, "").startswith(prefix) else None)
    return seen


def go(b, user):
    page = cb.fresh(b, ui.BASE, user=user)
    cb.start(page, ui.BASE)
    return page


def hide(page):
    page.evaluate("""() => { Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'hidden'});
      document.dispatchEvent(new Event('visibilitychange')); }""")


def show(page):
    page.evaluate("""() => { Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'visible'});
      document.dispatchEvent(new Event('visibilitychange')); }""")


def wait_text(page, text, seconds=8):
    """Seconds until the text is on the page (None if it never shows)."""
    start = time.time()
    while time.time() - start < seconds:
        if text in text_of(page):
            return time.time() - start
        page.wait_for_timeout(100)
    return None


def group_pace(b):
    print("\nPace: 2 s visible, 15 s hidden, at once on focus / visible / online, one call at a time, back off, stop after sign-out")
    ui.api.reset()
    page = go(b, "lantern")
    seen = watch_calls(page, "/requests")
    page.wait_for_timeout(10200)
    gaps = [round(b2[0] - a[0], 1) for a, b2 in zip(seen, seen[1:])]
    check("visible: the shelter list is asked for 4 to 6 times in 10 seconds (every 2 s, not every 5 s)", 4 <= len(seen) <= 6, f"{len(seen)} calls, gaps {gaps}")
    check("visible: the gaps are about 2 seconds", all(1.7 <= g <= 2.6 for g in gaps), str(gaps))

    # hidden: slow
    hide(page)
    page.wait_for_timeout(2500)  # the call already planned may still come
    mark = len(seen)
    page.wait_for_timeout(16000)
    hidden_calls = len(seen) - mark
    check("hidden: at most 2 calls in 16 seconds (about every 15 s)", hidden_calls <= 2, f"{hidden_calls} calls")
    # back to visible: at once
    mark = len(seen)
    started = time.time()
    show(page)
    page.wait_for_timeout(600)
    check("the page is shown again: a refresh starts at once (within 0.6 s)", len(seen) > mark, f"{len(seen) - mark} new calls")
    # focus and online
    hide(page)
    page.wait_for_timeout(300)
    show(page)  # settle to a clean state; the next two events are focus and online while visible
    page.wait_for_timeout(2600)
    mark = len(seen)
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    page.wait_for_timeout(500)
    check("window focus: a refresh at once (unless one is just running)", len(seen) > mark, f"{len(seen) - mark} new calls")
    page.wait_for_timeout(2600)
    mark = len(seen)
    page.evaluate("window.dispatchEvent(new Event('online'))")
    page.wait_for_timeout(500)
    check("the 'online' event: a refresh at once", len(seen) > mark, f"{len(seen) - mark} new calls")
    page.context.close()

    # one call at a time: answers take 3 seconds; the page must not start a second call meanwhile
    ui.api.reset()
    page = cb.fresh(b, ui.BASE, user="lantern")
    held = []      # routes whose answer is being held back: (time held, route)
    state = {"max": 0, "total": 0}

    def hold(route):
        state["total"] += 1
        held.append((time.time(), route))
        state["max"] = max(state["max"], len(held))
    page.route("**/requests", hold)
    page.goto(ui.BASE + "/")
    start = time.time()
    last_focus = 0.0
    while time.time() - start < 14:
        if time.time() - last_focus > 0.8 and time.time() - start < 4:
            page.evaluate("window.dispatchEvent(new Event('focus'))")
            last_focus = time.time()
        for item in list(held):
            if time.time() - item[0] >= 3:
                held.remove(item)
                item[1].continue_()
        page.wait_for_timeout(100)
    for item in held:  # let go of any answer still held, so nothing is left hanging when the page closes
        item[1].continue_()
    held.clear()
    check("answers that take 3 seconds: never two list calls at the same time, even with focus events", state["max"] <= 1 and state["total"] >= 2, str(state))
    page.context.close()

    # back-off after errors, back to normal after success
    ui.api.reset()
    page = cb.fresh(b, ui.BASE, user="lantern")
    cb.start(page, ui.BASE)
    seen = watch_calls(page, "/requests")
    broken = {"on": True}
    page.route("**/requests", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error":{"code":"ERROR","message":"x"}}') if broken["on"] else route.continue_())
    page.wait_for_timeout(21000)
    gaps = [round(b2[0] - a[0], 1) for a, b2 in zip(seen, seen[1:])]
    check("errors: the wait grows (2, then 4, 8, 10 seconds), 3 to 5 calls in 21 s instead of about 10", 3 <= len(seen) <= 5 and all(gaps[i] <= gaps[i + 1] + 0.4 for i in range(len(gaps) - 1)), f"gaps {gaps}")
    check("errors: no wait is longer than about 10.5 seconds", all(g <= 10.8 for g in gaps), str(gaps))
    broken["on"] = False
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    page.wait_for_timeout(1000)
    mark = len(seen)
    page.wait_for_timeout(6200)
    after = [round(b2[0] - a[0], 1) for a, b2 in zip(seen[mark - 1:], seen[mark:])]
    check("after a success the wait is 2 seconds again", len(seen) - mark >= 2 and all(g <= 2.6 for g in after), f"{after}")
    page.context.close()

    # sign-out stops everything
    ui.api.reset()
    page = go(b, "lantern")
    cb.click(page, "Sign out")
    settle(page, 800)
    authed = []
    page.on("request", lambda r: authed.append(r.url) if r.headers.get("authorization") else None)
    page.wait_for_timeout(7000)
    check("after sign-out no call with a token leaves the page (waited 7 seconds)", not authed, str(authed[:3]))
    page.context.close()


def group_typing(b):
    print("\nA refresh never overwrites what is typed or an open question")
    ui.api.reset()
    page = go(b, "lantern")
    cb.click(page, "Change the number")
    box = page.get_by_label("New number needed")
    box.fill("37")
    page.wait_for_timeout(6500)  # three refreshes
    check("shelter: a number typed in 'Change the number' is still there after 6.5 seconds, and the form is still open", box.count() == 1 and box.input_value() == "37")
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    page.wait_for_timeout(800)
    check("shelter: and after a focus refresh too", box.count() == 1 and box.input_value() == "37")
    page.get_by_role("button", name="Keep", exact=False).first.click()
    settle(page, 400)
    cb.click(page, "Cancel request")
    page.wait_for_timeout(6500)
    check("shelter: the open 'Cancel request' question is still open after 6.5 seconds", page.get_by_role("button", name="Yes, cancel", exact=False).count() >= 1 or "Yes" in text_of(page), text_of(page)[:80])
    page.context.close()

    ui.api.reset()
    page = go(b, "volunteer1")
    cb.click(page, "Claim these 20")
    settle(page, 1200)
    cb.click(page, "Release this load")
    page.wait_for_timeout(6500)
    check("volunteer: the open 'Release this load' question is still open after 6.5 seconds", "Yes, release it" in text_of(page))
    page.go_back()
    settle(page, 500)
    cb.click(page, "I picked it up")
    settle(page, 1200)
    cb.click(page, "Different number")
    qty = page.locator("input[type=number]").first
    qty.fill("7")
    page.wait_for_timeout(6500)
    check("volunteer: a number typed in 'Different number' is still there after 6.5 seconds", qty.count() == 1 and qty.input_value() == "7")
    page.context.close()


def group_cases(b):
    print("\nCases for the team: a shelter raises 20 to 30; a shelter cuts 20 to 8 (volunteer's screen, in the browser)")
    # raise 20 -> 30
    ui.api.reset()
    ui.api.claim_and_pickup()
    rid = ui.api.request_of("lantern")["request_id"]
    vol = go(b, "volunteer1")
    shelter = go(b, "lantern")
    check("before: the volunteer sees 'I delivered 20 here'", "I delivered 20 here" in text_of(vol))
    status, body = ui.api.call("lantern", "PATCH", f"/requests/{rid}", {"needed": 30})
    started = time.time()
    check("the shelter's raise from 20 to 30 is accepted by the server (200)", status == 200, f"{status} {body}")
    took = wait_text(shelter, "10", 6)
    after = ui.api.request_of("lantern")
    run = ui.api.run_of()
    print(f"  INFO  server after the raise: needed {after['needed']}, reserved {after['reserved']}, delivered {after['delivered']}, open {after['open']}; load size {run['size']}, assigned {run['assigned']}, unassigned {run['unassigned']}")
    vol.wait_for_timeout(3200)
    body_text = text_of(vol)
    check("the volunteer's card still says 'I delivered 20 here' (the load has 20; nothing is invented) 3 seconds later", "I delivered 20 here" in body_text and "Your route changed" not in body_text, body_text[:120])
    check("the server shows the extra 10 as still open (needed 30, reserved 20, open 10)", status == 200 and after["needed"] == 30 and after["reserved"] == 20 and after["open"] == 10, str({k: after.get(k) for k in ("needed", "reserved", "delivered", "open")}))
    check("both equations hold after the raise (load size = delivered + assigned + unassigned + returned; request needed = delivered + reserved + open)", ui.api.equations("after raise 20 -> 30"))
    shelter.wait_for_timeout(500)
    check("the shelter's own screen shows the extra 10 as still needed (the '10' appears within 3.5 seconds)", took is not None and took <= 3.5, f"{took}")
    vol.context.close(); shelter.context.close()

    # cut 20 -> 8, volunteer must see the route-change card quickly
    for round_no in (1, 2, 3):
        ui.api.reset()
        ui.api.claim_and_pickup()
        rid = ui.api.request_of("lantern")["request_id"]
        vol = go(b, "volunteer1")
        check(f"cut, round {round_no}: before, no route-change card", "Your route changed" not in text_of(vol) and "I delivered 20 here" in text_of(vol))
        status, _ = ui.api.call("lantern", "PATCH", f"/requests/{rid}", {"needed": 8})
        t = wait_text(vol, "Your route changed", 6)
        check(f"cut, round {round_no}: 200, and the route-change card shows within 3 seconds (took {t if t is None else round(t, 1)} s)", status == 200 and t is not None and t <= 3.0, f"status {status}, {t}")
        ok_text = "Accept this stop" in text_of(vol) or "now needs 8" in text_of(vol)
        check(f"cut, round {round_no}: the card names the change", ok_text, text_of(vol)[:160])
        check(f"cut, round {round_no}: both equations hold", ui.api.equations(f"after cut round {round_no}"))
        vol.context.close()


GROUPS = {"pace": group_pace, "typing": group_typing, "cases": group_cases}


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:8080")
    parser.add_argument("--only", help="comma list of groups: " + ", ".join(GROUPS))
    args = parser.parse_args()
    ui.BASE = args.url.rstrip("/")
    ui.api.BASE = ui.BASE
    try:
        urllib.request.urlopen(ui.BASE + "/__local/users", timeout=5).read()
    except Exception as error:
        raise SystemExit(f"Cannot reach {ui.BASE}. Start it first: python3 scripts/local.py ({error})")
    from playwright.sync_api import sync_playwright
    ui.api.connect()
    with sync_playwright() as p:
        b = ui.Browser(p)
        try:
            for name in (args.only.split(",") if args.only else GROUPS):
                try:
                    GROUPS[name](b)
                except Exception as error:
                    check(f"group '{name}' ran to the end", False, f"script error: {type(error).__name__}: {str(error)[:300]}")
        finally:
            b.close()
    ui.api.reset()
    check("0 CSP violations in every page this script opened", not ui.CSP_SEEN, "; ".join(sorted(set(ui.CSP_SEEN))[:3]))
    results = ui.api.RESULTS
    failed = [r for r in results if r[1] == "FAIL"]
    print(f"\n{len(results)} checks: {sum(r[1] == 'PASS' for r in results)} PASS, {len(failed)} FAIL")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
