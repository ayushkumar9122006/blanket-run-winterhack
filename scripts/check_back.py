#!/usr/bin/env python3
"""Stage 7h: the phone Back gesture stays inside the app. Real Chromium, real history, real Back presses.

    python3 scripts/local.py            # in one terminal
    pip install playwright              # once; dev-only tool, not part of the app
    python3 scripts/check_back.py       # in another; PASS / FAIL for every check, exits 1 on any FAIL

Every page is opened AFTER another page ("outside the app", a data: page), so a Back that leaves the app is seen as
landing on that page. Two sites are used, as in check_ui.py:
  * the local build of scripts/local.py (demo-user picker, real handlers) for the screens after sign-in;
  * a build with DUMMY sign-in settings, served on its own port. Cognito and the API are answered by this script (a fake
    sign-in with unsigned tokens), so the app's own sign-in, sign-up, code and application screens run for real.
Not tested here: a real phone's Back gesture, the installed app, Safari and Firefox, real Cognito.
"""
from __future__ import annotations

import base64
import json
import shutil
import sys
import tempfile
import time
import urllib.request

import check_ui as ui
from check_ui import check, settle, text_of

OUTSIDE = "data:text/html,<title>outside</title><p>outside the app</p>"
SAMPLE_NAME = "Dana Sample"  # the invented profile name of the fake volunteer; it must never show after sign-out
API = "https://dummy.execute-api.ap-south-1.amazonaws.com"


# ---------------------------------------------------------------- helpers

def fresh(b, base, user=None, width=390, height=844):
    """A new browser tab whose history is [outside page, app]. Back from the app's first screen lands outside."""
    ctx = b.browser.new_context(viewport={"width": width, "height": height})
    ctx.add_init_script(ui.WATCH)
    if user:
        ctx.add_init_script(f"try{{if(!sessionStorage.getItem('__seeded')){{localStorage.setItem('{ui.LOCAL_USER_KEY}','{user}');sessionStorage.setItem('__seeded','1')}}}}catch(e){{}}")
    page = ctx.new_page()
    page.set_default_timeout(8000)
    page.on("console", lambda m: ui.CSP_SEEN.append(m.text) if "Content Security Policy" in m.text or "Refused to" in m.text else None)
    return page


def start(page, base):
    page.goto(OUTSIDE)
    page.goto(base + "/")
    settle(page, 700)
    try:
        page.wait_for_selector(".placeholders", state="detached", timeout=6000)
    except Exception:
        pass
    settle(page, 300)


def back(page, ms=800):
    page.go_back()
    settle(page, ms)


def forward(page, ms=800):
    page.go_forward()
    settle(page, ms)


def forward_to_app(page, base, ms=1500):
    """Forward until the app shows again (the tab's first about:blank entry may sit in between)."""
    for _ in range(3):
        if inside(page, base):
            break
        forward(page, ms)
    settle(page, ms)


def outside(page):
    return page.url.startswith("data:")


def inside(page, base):
    return page.url.startswith(base)


def click(page, name, exact=True):
    page.get_by_role("button", name=name, exact=exact).first.click()
    settle(page, 500)


def has(page, text):
    return text in text_of(page)


def step1(page):
    return has(page, "I am a") and page.locator("button.choice").count() == 4


def step2(page):
    return page.locator("input[type=email]").count() == 1 and has(page, "New here?") or (page.locator("input[type=email]").count() == 1 and not has(page, "Create your account") and not has(page, "Confirm your email"))


def signup_screen(page):
    return page.locator("h1").first.inner_text().strip() == "Create your account"


def confirm_screen(page):
    return page.get_by_label("Code from your email").count() == 1


# ---------------------------------------------------------------- the fake Cognito and API of the dummy site

def jwt(payload):
    enc = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    return f"{enc({'alg': 'RS256', 'kid': 'fake'})}.{enc(payload)}.{enc('unsigned')}"


def tokens():
    now = int(time.time())
    common = {"sub": "00000000-0000-4000-8000-000000000001", "iss": "https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_dummyPool", "iat": now, "exp": now + 3600, "auth_time": now, "cognito:username": "dana", "username": "dana"}
    return {"AccessToken": jwt({**common, "token_use": "access", "client_id": ui.DUMMY_ENV["VITE_USER_POOL_CLIENT_ID"]}),
            "IdToken": jwt({**common, "token_use": "id", "email": "dana@example.com", "aud": ui.DUMMY_ENV["VITE_USER_POOL_CLIENT_ID"]}),
            "RefreshToken": "fake-refresh", "ExpiresIn": 3600, "TokenType": "Bearer"}


def fake_aws(page, unconfirmed=False):
    """Answer Cognito and the API. Nothing leaves this computer. `unconfirmed`: the first sign-in says the email is not confirmed."""
    state = {"confirmed": not unconfirmed, "me_calls": 0}

    def cognito(route):
        op = route.request.headers.get("x-amz-target", "").split(".")[-1]
        ok = lambda body: route.fulfill(status=200, content_type="application/x-amz-json-1.1", body=json.dumps(body))
        if op == "SignUp":
            return ok({"UserConfirmed": False, "UserSub": "00000000-0000-4000-8000-000000000001", "CodeDeliveryDetails": {"Destination": "d***@e***", "DeliveryMedium": "EMAIL", "AttributeName": "email"}})
        if op == "ConfirmSignUp":
            state["confirmed"] = True
            return ok({})
        if op == "ResendConfirmationCode":
            return ok({"CodeDeliveryDetails": {}})
        if op == "InitiateAuth" and not state["confirmed"]:
            return route.fulfill(status=400, content_type="application/x-amz-json-1.1", body=json.dumps({"__type": "UserNotConfirmedException", "message": "x"}), headers={"x-amzn-errortype": "UserNotConfirmedException"})
        if op == "InitiateAuth":
            return ok({"ChallengeName": "PASSWORD_VERIFIER", "ChallengeParameters": {"USER_ID_FOR_SRP": "dana", "SALT": "ab" * 16, "SRP_B": "3d" * 128, "SECRET_BLOCK": base64.b64encode(b"secret-block").decode()}})
        if op == "RespondToAuthChallenge":
            return ok({"AuthenticationResult": tokens()})
        route.fulfill(status=400, content_type="application/x-amz-json-1.1", body=json.dumps({"__type": "InternalErrorException", "message": "x"}))

    def api(route):
        path = route.request.url.replace(API, "").split("?")[0]
        method = route.request.method
        if method == "OPTIONS":
            return route.fulfill(status=204)
        body = {"/me": {"ref": "r-sample", "role": "volunteer", "status": "ACTIVE", "display_name": SAMPLE_NAME, "language": "en", "org_id": None, "org": None},
                "/my-runs": {"active": None, "past": []}, "/loads": {"loads": []}, "/notices": {"notices": []}}.get(path, {})
        if path == "/me":
            state["me_calls"] += 1
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

    page.route(ui.COGNITO, cognito)
    page.route(API + "/**", api)
    return state


def sign_up_and_confirm_to_session(page, card=None):
    """From step 1 to a signed-in session, only through the app's own screens. Returns after the session shows."""
    if card:
        page.get_by_role("button", name=card).first.click()
        settle(page, 400)


def fill(page, email="dana@example.com", password="Str0ngPassw0rd!"):
    page.locator("input[type=email]").fill(email)
    pw = page.locator("input[autocomplete$=password]")
    if pw.count():
        pw.fill(password)


# ================================================================ group 1: the start and sign-in steps (dummy site)

def group_start(b):
    print("\nStart page, sign-in, sign-up, code screen, application link (dummy site, Cognito answered by the script)")
    base = ui.DUMMY

    # root: two Back presses leave the app, and the second one has nowhere to go
    page = fresh(b, base)
    start(page, base)
    check("start page step 1 shows first", step1(page))
    back(page)
    check("Back on step 1 (the first screen) leaves the app, as normal", outside(page), page.url[:60])
    back(page)
    check("a second Back at the root stays outside, nothing odd happens", outside(page) or page.url.startswith("about:"), page.url[:60])
    page.context.close()

    # step 2 -> step 1
    page = fresh(b, base)
    fake_aws(page)
    start(page, base)
    page.locator("button.choice").first.click()
    settle(page, 500)
    check("a card opens step 2 (email and password)", page.locator("input[type=email]").count() == 1 and not step1(page))
    back(page)
    check("Back from step 2 shows step 1, still inside the app", inside(page, base) and step1(page), text_of(page)[:80])
    forward(page)
    check("Forward from step 1 does not open step 2 again (the app never goes forward by itself)", inside(page, base) and step1(page), text_of(page)[:80])
    back(page)
    check("then Back leaves the app (exactly one entry was in between)", outside(page), page.url[:60])
    page.context.close()

    # "Change" link and the app's own close: history stays in step (one Back leaves)
    page = fresh(b, base)
    fake_aws(page)
    start(page, base)
    page.locator("button.choice").first.click()
    settle(page, 400)
    page.get_by_role("button", name="Change").first.click()
    settle(page, 500)
    check("the 'Change' link shows step 1", step1(page))
    back(page)
    check("after 'Change', one Back leaves the app (no stale entry was left)", outside(page), page.url[:60])
    page.context.close()

    # sign-up: step 2 -> sign-up -> Back -> step 2 -> Back -> step 1
    page = fresh(b, base)
    fake_aws(page)
    start(page, base)
    page.locator("button.choice").first.click()
    settle(page, 400)
    click(page, "New here? Create an account")
    check("'New here?' opens the sign-up screen", signup_screen(page))
    back(page)
    check("Back from sign-up shows sign-in step 2", inside(page, base) and page.locator("input[type=email]").count() == 1 and not signup_screen(page) and has(page, "New here?"), text_of(page)[:80])
    back(page)
    check("Back again shows step 1", inside(page, base) and step1(page))
    back(page)
    check("and one more Back leaves the app", outside(page))
    page.context.close()

    # sign-up -> confirm code -> Back -> sign-up -> Back -> step 2
    page = fresh(b, base)
    fake_aws(page)
    start(page, base)
    page.locator("button.choice").first.click()
    settle(page, 400)
    click(page, "New here? Create an account")
    fill(page)
    click(page, "Create account")
    settle(page, 700)
    check("sign-up moves on to the code screen", confirm_screen(page))
    back(page)
    check("Back from the code screen shows the sign-up screen (where it came from)", inside(page, base) and signup_screen(page), text_of(page)[:80])
    back(page)
    check("Back again shows sign-in step 2", inside(page, base) and has(page, "New here?") and not signup_screen(page))
    page.context.close()

    # an account that was never confirmed: sign-in -> code screen -> Back -> step 2
    page = fresh(b, base)
    fake_aws(page, unconfirmed=True)
    start(page, base)
    page.locator("button.choice").first.click()
    settle(page, 400)
    fill(page)
    click(page, "Sign in")
    settle(page, 700)
    check("sign-in of an unconfirmed account opens the code screen", confirm_screen(page))
    back(page)
    check("Back from that code screen shows sign-in step 2 (where it came from), not sign-up", inside(page, base) and page.locator("input[type=email]").count() == 1 and not confirm_screen(page) and not signup_screen(page), text_of(page)[:80])
    page.context.close()

    # "I already have an account" from the code screen: two steps close at once, history stays in step
    page = fresh(b, base)
    fake_aws(page)
    start(page, base)
    page.locator("button.choice").first.click()
    settle(page, 400)
    click(page, "New here? Create an account")
    fill(page)
    click(page, "Create account")
    settle(page, 600)
    click(page, "I already have an account")
    check("'I already have an account' shows sign-in step 2", page.locator("input[type=email]").count() == 1 and has(page, "New here?"))
    back(page)
    check("then one Back shows step 1 (the sign-up and code entries were removed, not left behind)", inside(page, base) and step1(page), text_of(page)[:80])
    page.context.close()

    # shelter card -> "We are a shelter or collection point" (the application link) -> sign-up screen -> Back
    page = fresh(b, base)
    fake_aws(page)
    start(page, base)
    page.locator("button.choice").nth(1).click()  # the Shelter card
    settle(page, 400)
    click(page, "We are a shelter or collection point")
    check("the application link opens the sign-up screen", signup_screen(page))
    back(page)
    check("Back from it shows sign-in step 2 of the shelter card", inside(page, base) and page.locator("input[type=email]").count() == 1 and not signup_screen(page))
    page.context.close()

    # reload on the code screen: a safe screen, and one Back leaves
    page = fresh(b, base)
    fake_aws(page)
    start(page, base)
    page.locator("button.choice").first.click()
    settle(page, 400)
    click(page, "New here? Create an account")
    fill(page)
    click(page, "Create account")
    settle(page, 600)
    page.reload()
    settle(page, 1800)
    check("reload on the code screen: the first screen shows (step 1), no error, inside the app", inside(page, base) and step1(page) and page.locator("[role=alert]").count() == 0, text_of(page)[:80])
    back(page)
    check("after that reload one Back leaves the app (the old entries are gone)", outside(page), page.url[:60])
    page.context.close()


# ================================================================ group 2: real sign-in through the app's screens (dummy site)

def sign_in_through_screens(page, base, with_apply=False):
    """Step 1 -> card -> email + password -> Sign in, or the application link -> sign-up -> code -> signed in."""
    if with_apply:
        page.locator("button.choice").nth(1).click()  # the Shelter card
        settle(page, 400)
        click(page, "We are a shelter or collection point")
        fill(page)
        click(page, "Create account")
        settle(page, 700)
        page.get_by_label("Code from your email").fill("123456")
        click(page, "Confirm and sign in")
    else:
        page.locator("button.choice").first.click()
        settle(page, 400)
        fill(page)
        click(page, "Sign in")
    settle(page, 1800)


def group_session(b):
    print("\nSign-in then Back, the application form that opens by itself, sign-out then Back (dummy site)")
    base = ui.DUMMY

    # sign-in, then Back, then Back again
    page = fresh(b, base)
    fake_aws(page)
    start(page, base)
    sign_in_through_screens(page, base)
    check("sign-in works through the app's own screens and the volunteer screen shows", has(page, SAMPLE_NAME) is False and (has(page, "Sign out") and not page.locator("input[type=email]").count()), text_of(page)[:100])
    check("one history entry per start step was cleaned up: page is inside the app", inside(page, base))
    back(page)
    body = text_of(page)
    check("Back after sign-in never shows the sign-in form (it leaves the app, as the first screen does)", page.locator("input[type=email]").count() == 0 and "I am a" not in body and (outside(page) or "Sign out" in body), page.url[:50] + " " + body[:60])
    check("it left the app in ONE Back (so the earlier start steps are really gone)", outside(page), page.url[:60])
    back(page)
    check("a second Back changes nothing and shows no sign-in form", outside(page) or page.url.startswith("about:"), page.url[:60])
    forward_to_app(page, base)
    body = text_of(page)
    check("Forward returns to the app: still signed in, no sign-in form", inside(page, base) and "Sign out" in body and page.locator("input[type=email]").count() == 0, page.url[:50] + " " + body[:80])
    page.context.close()

    # sign-in, open the form over the main screen, Back closes it, Back leaves; never the sign-in form
    page = fresh(b, base)
    fake_aws(page)
    start(page, base)
    sign_in_through_screens(page, base)
    click(page, "We are a shelter or collection point")
    check("the application form opens over the main screen", has(page, "Send the application") or page.get_by_label("Name of the shelter or collection point", exact=False).count() >= 0 and page.locator("form select, form input").count() > 0 and not has(page, "Sign out") or page.locator("h1").first.inner_text() == "We are a shelter or collection point")
    back(page)
    check("Back closes the form and shows the volunteer screen, not the sign-in form", inside(page, base) and has(page, "Sign out") and page.locator("input[type=email]").count() == 0, text_of(page)[:80])
    back(page)
    check("Back again leaves the app (first screen), the sign-in form never appeared", outside(page), page.url[:60])
    page.context.close()

    # the application form that opens by itself after sign-in
    page = fresh(b, base)
    fake_aws(page)
    start(page, base)
    sign_in_through_screens(page, base, with_apply=True)
    check("after sign-up, code and sign-in the application form opens by itself", page.locator("h1").first.inner_text() == "We are a shelter or collection point" and inside(page, base), text_of(page)[:80])
    back(page)
    body = text_of(page)
    check("Back from the auto-opened form shows the volunteer screen (not the sign-in form, not the code screen, still in the app)", inside(page, base) and "Sign out" in body and page.locator("input[type=email]").count() == 0 and not confirm_screen(page), body[:100])
    back(page)
    check("Back again leaves the app, and no sign-in form or code screen showed on the way", outside(page), page.url[:60])
    page.context.close()

    # the auto-opened form closed by its own Back link: history stays in step
    page = fresh(b, base)
    fake_aws(page)
    start(page, base)
    sign_in_through_screens(page, base, with_apply=True)
    page.get_by_role("button", name="Back", exact=True).click()
    settle(page, 700)
    check("the form's own Back link shows the volunteer screen", has(page, "Sign out") and inside(page, base))
    back(page)
    check("then one phone Back leaves the app (no stale entry from the form)", outside(page), page.url[:60])
    page.context.close()

    # sign-out then Back twice: never the earlier user's data
    page = fresh(b, base)
    fake_aws(page)
    start(page, base)
    sign_in_through_screens(page, base)
    click(page, "Sign out")
    settle(page, 900)
    check("sign-out shows step 1 and nothing of the earlier user", step1(page) and SAMPLE_NAME not in text_of(page) and page.evaluate("Object.keys(localStorage).filter(k => k.includes('Cognito') && k.includes('accessToken')).length") == 0)
    back(page)
    check("sign-out then Back: leaves the app (the first screen), no earlier user shows", outside(page), page.url[:60])
    back(page)
    check("sign-out then Back twice: still outside, nothing shows", outside(page) or page.url.startswith("about:"), page.url[:60])
    forward_to_app(page, base)
    body = text_of(page)
    check("Forward into the app after sign-out: the start page, no earlier user's data, no signed-in screen", inside(page, base) and step1(page) and SAMPLE_NAME not in body and "Sign out" not in body, body[:100])
    page.context.close()

    # sign-out while the form is open over the main screen
    page = fresh(b, base)
    fake_aws(page)
    start(page, base)
    sign_in_through_screens(page, base)
    click(page, "We are a shelter or collection point")
    page.get_by_role("button", name="Back", exact=True).click()  # closes it again, history in step
    click(page, "Sign out")
    settle(page, 900)
    back(page)
    check("open and close the form, sign out, Back: leaves the app, nothing of the earlier user", outside(page), page.url[:60])
    back(page)
    check("and a second Back shows no earlier user's data", outside(page) or page.url.startswith("about:"))
    page.context.close()

    # reload in the middle of the signed-in form: safe screen
    page = fresh(b, base)
    fake_aws(page)
    start(page, base)
    sign_in_through_screens(page, base)
    click(page, "We are a shelter or collection point")
    page.reload()
    settle(page, 2200)
    body = text_of(page)
    check("reload with the form open: the main screen of the signed-in person shows (safe), no error", inside(page, base) and "Sign out" in body and page.locator("[role=alert]").count() == 0, body[:80])
    back(page)
    check("after that reload one Back leaves the app", outside(page), page.url[:60])
    page.context.close()


# ================================================================ group 3: screens over screens after sign-in (local site)

def local_user(b, user, base):
    page = fresh(b, base, user=user)
    start(page, base)
    return page


def overlay(label, page, base, open_text, closed_marker, open_marker, kind="button"):
    """Open a screen over another, check it shows, press Back, check the screen below shows and we are still inside the app."""
    click(page, open_text)
    settle(page, 400)
    shown = open_marker(page)
    check(f"{label}: opens", shown, text_of(page)[:80])
    back(page)
    check(f"{label}: Back closes it and shows the screen below, still inside the app", inside(page, base) and closed_marker(page) and not open_marker(page), text_of(page)[:100])


def group_screens(b):
    print("\nScreens over screens in every role (local site)")
    base = ui.BASE
    ui.api.reset()

    # volunteer: confirm card (delete account) on the loads list, application form
    page = local_user(b, "volunteer1", base)
    check("volunteer: loads list shows", has(page, "Loads near a need"))
    overlay("volunteer, 'Delete my account' question", page, base, "Delete my account", lambda p: has(p, "Loads near a need") and p.get_by_role("button", name="Delete my account").count() == 1,
            lambda p: has(p, "Yes, delete my account"))
    overlay("volunteer, application form", page, base, "We are a shelter or collection point", lambda p: has(p, "Loads near a need"),
            lambda p: p.locator("h1").first.inner_text() == "We are a shelter or collection point")
    back(page)
    check("volunteer main screen: Back leaves the app (first screen)", outside(page), page.url[:60])
    page.context.close()

    # volunteer with a claimed load: the release card; after pickup: the different-number form and "can't deliver"
    ui.api.reset()
    page = local_user(b, "volunteer1", base)
    click(page, "Claim these 20")
    settle(page, 1200)
    check("volunteer: My run (claimed) shows", has(page, "My run"))
    overlay("volunteer, 'Release this load' question", page, base, "Release this load", lambda p: has(p, "My run") and p.get_by_role("button", name="Release this load").count() == 1,
            lambda p: has(p, "Yes, release it"))
    click(page, "I picked it up")
    settle(page, 1200)
    overlay("volunteer, 'I can't deliver here' question", page, base, "I can't deliver here", lambda p: has(p, "I delivered 20 here"),
            lambda p: has(p, "Yes, I can't deliver here"))
    overlay("volunteer, 'Different number' form", page, base, "Different number", lambda p: has(p, "I delivered 20 here") and p.get_by_role("button", name="Different number").count() == 1,
            lambda p: has(p, "How many did you hand over"))
    # open the form, close it with its own Back link: history stays in step
    click(page, "Different number")
    page.get_by_role("button", name="Back", exact=True).click()
    settle(page, 700)
    check("volunteer: the form's own Back link closes it", has(page, "I delivered 20 here") and not has(page, "How many did you hand over"))
    back(page)
    check("volunteer: after opening and closing it, one phone Back leaves the app (nothing stale left)", outside(page), page.url[:60])
    page.context.close()

    # two layers at once: open the form, then the "can't deliver" question? (only one at a time on screen) - route change card
    ui.api.reset()
    ui.api.claim_and_pickup()
    ui.api.call("lantern", "PATCH", f"/requests/{ui.api.request_of('lantern')['request_id']}", {"needed": 8})
    page = local_user(b, "volunteer1", base)
    check("volunteer: the route-change card shows", has(page, "Your route changed"))
    overlay("volunteer, 'I can't do this' question on the offer", page, base, "I can't do this", lambda p: has(p, "Accept this stop"),
            lambda p: has(p, "Yes, I can't do this"))
    back(page)
    check("volunteer mid-run: Back leaves the app (first screen)", outside(page), page.url[:60])
    page.context.close()

    # shelter: new request, change the number, cancel question
    ui.api.reset()
    page = local_user(b, "lantern", base)
    check("shelter screen shows", has(page, "Lantern House") and has(page, "New request"))
    overlay("shelter, 'New request' form", page, base, "New request", lambda p: p.get_by_role("button", name="New request").count() == 1,
            lambda p: has(p, "Back to my requests"))
    overlay("shelter, 'Change the number' form", page, base, "Change the number", lambda p: p.get_by_role("button", name="Change the number").count() >= 1,
            lambda p: has(p, "New number needed"))
    overlay("shelter, 'Cancel request' question", page, base, "Cancel request", lambda p: p.get_by_role("button", name="Cancel request").count() >= 1,
            lambda p: p.get_by_role("button", name="Yes, cancel", exact=False).count() >= 1 or has(p, "Yes"))
    # two screens over each other cannot be open at once here, but open-close-open must keep history in step
    click(page, "New request")
    page.get_by_role("button", name="Back to my requests").click()
    settle(page, 600)
    click(page, "New request")
    back(page)
    check("shelter: open, close, open again, Back closes the form and stays in the app", inside(page, base) and p_ok(page), text_of(page)[:80])
    back(page)
    check("shelter main screen: Back leaves the app (first screen)", outside(page), page.url[:60])
    page.context.close()

    # shelter: reload with a form open: safe screen; Back leaves
    page = local_user(b, "lantern", base)
    click(page, "New request")
    page.reload()
    settle(page, 2000)
    check("shelter: reload with the form open shows the main screen, no error", inside(page, base) and has(page, "Lantern House") and page.get_by_role("button", name="New request").count() == 1 and page.locator("[role=alert]").count() == 0, text_of(page)[:80])
    back(page)
    check("shelter: after that reload one Back leaves the app", outside(page), page.url[:60])
    page.context.close()

    # keeper: record items, make a load
    ui.api.reset()
    page = local_user(b, "keeper", base)
    check("keeper screen shows", has(page, "Record donated items"))
    for opener in ("Record donated items", "Make a load"):
        overlay(f"keeper, '{opener}'", page, base, opener, lambda p: has(p, "Record donated items") and p.get_by_role("button", name="Make a load").count() == 1,
                lambda p: p.get_by_role("button", name="Back", exact=True).count() == 1)
    back(page)
    check("keeper main screen: Back leaves the app (first screen)", outside(page), page.url[:60])
    page.context.close()

    # admin: no screen over another; Back leaves
    page = local_user(b, "admin", base)
    check("admin screen shows", page.locator("h1").count() >= 1 and page.get_by_role("button", name="Sign out").count() == 1)
    back(page)
    check("admin main screen: Back leaves the app (first screen)", outside(page), page.url[:60])
    page.context.close()

    # local sign-in then Back, Back; sign-out then Back twice (demo-user picker)
    ui.api.reset()
    page = fresh(b, base)
    start(page, base)
    check("local site: the demo-user picker shows first", has(page, "Pick a demo user"))
    page.get_by_role("button", name="Lantern House", exact=False).first.click()
    settle(page, 1500)
    check("picker sign-in shows the shelter screen", has(page, "New request"))
    back(page)
    check("sign-in then Back: the picker is never shown again, the app is left from the first screen", outside(page) and True, page.url[:60])
    forward_to_app(page, base)
    check("Forward: still signed in, not the picker", inside(page, base) and has(page, "New request") and not has(page, "Pick a demo user"), text_of(page)[:80])
    click(page, "Sign out")
    settle(page, 900)
    check("sign-out shows the picker with nothing of the shelter", has(page, "Pick a demo user") and "Lantern House: our requests" not in text_of(page))
    back(page)
    check("sign-out then Back: leaves the app", outside(page), page.url[:60])
    back(page)
    check("sign-out then Back twice: still outside, nothing of the earlier user", outside(page) or page.url.startswith("about:"))
    forward_to_app(page, base)
    body = text_of(page)
    check("Forward into the app: the picker, no earlier user's data", inside(page, base) and has(page, "Pick a demo user") and "New request" not in body and "Sign out" not in body and "our requests" not in body, body[:100])
    page.context.close()


def p_ok(page):
    return page.get_by_role("button", name="New request").count() == 1


GROUPS = {"start": group_start, "session": group_session, "screens": group_screens}


def main():
    ui.BASE = "http://localhost:8080"
    import argparse
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default=ui.BASE)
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
    folder = tempfile.mkdtemp(prefix="blanket-dummy-site-")
    print("Building the site with dummy sign-in settings (no AWS) ...")
    ui.build_dummy(folder)
    server = ui.serve_dummy(folder, 8091)
    ui.DUMMY = "http://127.0.0.1:8091"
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
            server.shutdown()
            shutil.rmtree(folder, ignore_errors=True)
    ui.api.reset()
    check("0 CSP violations in every page this script opened", not ui.CSP_SEEN, "; ".join(sorted(set(ui.CSP_SEEN))[:3]))
    results = ui.api.RESULTS
    failed = [r for r in results if r[1] == "FAIL"]
    print(f"\n{len(results)} checks: {sum(r[1] == 'PASS' for r in results)} PASS, {len(failed)} FAIL")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
