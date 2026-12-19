# Stage 7g: every check

298 checks: 295 PASS, 0 FAIL, 3 NOT RUN. Made by `scripts/check_api.py` and `scripts/check_ui.py`; run them again to refresh this file.

| Check | Result | Why, if not PASS |
| --- | --- | --- |
| two volunteers claim one load at once: exactly one 200 and one 409, 20 of 20 times | PASS |  |
| every time: one set of stops and one volunteer holds the load | PASS |  |
| after the last race: both equations hold, nothing negative, stops agree | PASS |  |
| shelter cuts 20 to 8 while the volunteer is on the road | PASS |  |
| route-change: 8 stay at Lantern House, 12 are proposed at Asha | PASS |  |
| the volunteer gets a ROUTE_CHANGED notice with old 20 and new 8 | PASS |  |
| after the cut: both equations hold, nothing negative, stops agree | PASS |  |
| accept the proposed stop | PASS |  |
| deliver 8 at Lantern House | PASS |  |
| deliver 12 at Asha Night Shelter | PASS |  |
| load ledger: 8 + 12 = 20, load CLOSED | PASS |  |
| admin dashboard shows 20 delivered | PASS |  |
| the volunteer is free again (can claim the next load) | PASS |  |
| after the story: both equations hold, nothing negative, stops agree | PASS |  |
| shelter cancels while IN_TRANSIT | PASS |  |
| cancelled request shows CANCELLED | PASS |  |
| load stays IN_TRANSIT; freed items go to Asha (12 proposed), the rest is unassigned 8 | PASS |  |
| after cancel in transit: both equations hold, nothing negative, stops agree | PASS |  |
| reduce needed to 0: refused with 400 and a message | PASS |  |
| reduce needed to -3: refused with 400 and a message | PASS |  |
| reduce needed to 1.5: refused with 400 and a message | PASS |  |
| reduce needed to 'ten': refused with 400 and a message | PASS |  |
| reduce needed to None: refused with 400 and a message | PASS |  |
| reduce needed to True: refused with 400 and a message | PASS |  |
| reduce needed to 1000000000: refused with 400 and a message | PASS |  |
| both refused cuts changed nothing | PASS |  |
| needed and cancel together: 400 | PASS |  |
| another shelter edits Lantern's request: 403 | PASS |  |
| shelter raises the need 20 to 30 before pickup | PASS |  |
| raise: reserved stays 20, open becomes 10 | PASS |  |
| after raise before pickup: both equations hold, nothing negative, stops agree | PASS |  |
| raise again in transit to 40: accepted | PASS |  |
| after raise in transit: both equations hold, nothing negative, stops agree | PASS |  |
| deliver 5 of 20 at Lantern (part delivery) | PASS |  |
| after part delivery: both equations hold, nothing negative, stops agree | PASS |  |
| reduce below what was delivered (3 < 5): 409 NEED_BELOW_DELIVERED | PASS |  |
| reduce to exactly 5 (= delivered) works | PASS |  |
| after reduce following part delivery: both equations hold, nothing negative, stops agree | PASS |  |
| deliver 0: refused (400) with a clear message | PASS |  |
| deliver negative: refused (400) with a clear message | PASS |  |
| deliver more than needed (21): refused (409) with a clear message | PASS |  |
| deliver decimal 2.5: refused (400) with a clear message | PASS |  |
| deliver text: refused (400) with a clear message | PASS |  |
| deliver empty text: refused (400) with a clear message | PASS |  |
| deliver missing: refused (400) with a clear message | PASS |  |
| deliver null: refused (400) with a clear message | PASS |  |
| deliver 1000000: refused (400) with a clear message | PASS |  |
| deliver true: refused (400) with a clear message | PASS |  |
| deliver a list: refused (400) with a clear message | PASS |  |
| deliver unknown field: refused (400) with a clear message | PASS |  |
| deliver with an empty body: refused | PASS |  |
| deliver with a body that is not JSON: 400 | PASS |  |
| nothing changed after all the refused deliveries | PASS |  |
| another volunteer cannot deliver this stop (403) | PASS |  |
| after refused deliveries: both equations hold, nothing negative, stops agree | PASS |  |
| deliver 1 of 20 is a valid part delivery (PLAN.md: the rest is offered elsewhere), not a refusal | PASS |  |
| after delivering 1: both equations hold, nothing negative, stops agree | PASS |  |
| after delivering 1: delivered 1, the other 19 are not lost | PASS |  |
| 'I can't deliver here' after pickup: 200 | PASS |  |
| the 20 items stay with the volunteer, none lost | PASS |  |
| the freed items are offered to the next shelter (Asha, 12), never back to Lantern | PASS |  |
| rejecting that one too leaves all 20 with the volunteer, nothing assigned | PASS |  |
| after reject in transit: both equations hold, nothing negative, stops agree | PASS |  |
| hold keeps the items safely (200) | PASS |  |
| keeper cannot confirm a return the volunteer did not ask for (409) | PASS |  |
| volunteer chooses 'return to the collection point' | PASS |  |
| after return requested: both equations hold, nothing negative, stops agree | PASS |  |
| keeper confirms the return (200) | PASS |  |
| stock went up by exactly the load's items (20) | PASS |  |
| confirming again (same key, then a new key) never adds stock a second time | PASS |  |
| four keeper taps at the same moment add no more stock | PASS |  |
| after confirmed return: both equations hold, nothing negative, stops agree | PASS |  |
| delivery vs cancellation, 10 times: each call answers 200 or 409, the load and the stops agree, nothing counted twice | PASS |  |
| the same deliver sent twice with one Idempotency-Key (double tap) counts once, 5 of 5 | PASS |  |
| two tabs deliver the same stop with different keys: one 200, one 409, counted once, 5 of 5 | PASS |  |
| release while CLAIMED works and frees the volunteer | PASS |  |
| the load is on the shelf again with all 20 | PASS |  |
| after release: both equations hold, nothing negative, stops agree | PASS |  |
| release after pickup is refused (409) | PASS |  |
| load is still IN_TRANSIT after the refused release | PASS |  |
| sweeper never releases an IN_TRANSIT load (even 5 hours old); it only flags it for the admin | PASS |  |
| sweeper releases a CLAIMED load older than 90 minutes | PASS |  |
| after sweeper: both equations hold, nothing negative, stops agree | PASS |  |
| volunteer1: every call outside its role gives 403 (13 calls) | PASS |  |
| keeper: every call outside its role gives 403 (6 calls) | PASS |  |
| lantern: every call outside its role gives 403 (6 calls) | PASS |  |
| admin: every call outside its role gives 403 (5 calls) | PASS |  |
| none of the refused calls changed anything | PASS |  |
| no token: 401 on a read and on a write | PASS |  |
| PATCH /me with a role: 400, role not changed | PASS |  |
| PATCH /me with language and role together: 400 | PASS |  |
| PATCH /me with an unknown language: 400 | PASS |  |
| admin cannot suspend themselves (403) | PASS |  |
| nobody can make an admin: PATCH /users to ADMIN is 400 | PASS |  |
| PENDING shelter cannot create or change requests (403, 403) | PASS |  |
| SUSPENDED shelter cannot create or change requests (403, 403) | PASS |  |
| REJECTED shelter cannot create or change requests (403, 403) | PASS |  |
| PENDING collection point cannot add stock or make loads (403, 403) | PASS |  |
| SUSPENDED collection point cannot add stock or make loads (403, 403) | PASS |  |
| admin suspends a volunteer | PASS |  |
| a suspended person is blocked on every call (all 403) | PASS |  |
| volunteer1 can still claim after volunteer2's suspension | PASS |  |
| admin lifts the suspension and the person works again | PASS |  |
| after role checks: both equations hold, nothing negative, stops agree | PASS |  |
| application with missing name: 400 and a message | PASS |  |
| application with missing area: 400 and a message | PASS |  |
| application with missing type: 400 and a message | PASS |  |
| application with unknown area: 400 and a message | PASS |  |
| application with unknown type: 400 and a message | PASS |  |
| application with empty name: 400 and a message | PASS |  |
| application with name of 5000 letters: 400 and a message | PASS |  |
| application with name as a list: 400 and a message | PASS |  |
| application with an extra field status=APPROVED: 400 and a message | PASS |  |
| application with an extra field role=admin: 400 and a message | PASS |  |
| no application was stored by the refused ones | PASS |  |
| a name with a script tag is stored as plain text (201) | PASS |  |
| the same person applying twice: 409 DUPLICATE_ORG | PASS |  |
| another person, same name and area: 409 DUPLICATE_ORG | PASS |  |
| while pending the person is still a volunteer and sees the PENDING application | PASS |  |
| pending applicant cannot post a request (403) | PASS |  |
| a volunteer cannot approve their own application (403) | PASS |  |
| admin approves (200) | PASS |  |
| the person now sees the new role: shelter | PASS |  |
| new shelter can post a request | PASS |  |
| the new shelter can no longer use volunteer calls (403) | PASS |  |
| admin suspends the organisation | PASS |  |
| suspended shelter is blocked (403) | PASS |  |
| admin approves it again, it works again | PASS |  |
| a shelter cannot delete the account through the app (403, ask the admin) | PASS |  |
| after applications: both equations hold, nothing negative, stops agree | PASS |  |
| delete account while holding a load (CLAIMED): refused 409 ITEMS_IN_TRANSIT with a message | PASS |  |
| delete account while the load is IN_TRANSIT: refused 409 | PASS |  |
| the profile and the load are untouched after the refusals | PASS |  |
| delete account after the delivery works (204) | PASS |  |
| history keeps only the random ref, no email or name | PASS |  |
| deleting twice still answers 204 (a failed first try can be repeated) | PASS |  |
| after delete account: both equations hold, nothing negative, stops agree | PASS |  |
| a 1.2 MB body is refused by the server (413) | PASS |  |
| add stock 501 (over 500): 400 | PASS |  |
| add stock 0: 400 | PASS |  |
| add stock -1: 400 | PASS |  |
| add stock 1.2: 400 | PASS |  |
| add stock '5': 400 | PASS |  |
| add stock None: 400 | PASS |  |
| make a load larger than the stock (21 of 20): 409 NOT_ENOUGH_STOCK | PASS |  |
| a jacket in size 'double': 400 | PASS |  |
| a request with size any on a load (only requests may use any): 400 | PASS |  |
| Idempotency-Key missing on a write: 400 | PASS |  |
| after odd input: both equations hold, nothing negative, stops agree | PASS |  |
| local sign-in welcome at 320px: the sky starts right under the header (gap 0px) | PASS |  |
| local sign-in welcome at 360px: the sky starts right under the header (gap 0px) | PASS |  |
| local sign-in welcome with a notice above at 360px: the sky starts right under the notice (gap 0px) | PASS |  |
| local sign-in welcome at 412px: the sky starts right under the header (gap 0px) | PASS |  |
| local sign-in welcome at 430px: the sky starts right under the header (gap 0px) | PASS |  |
| start page (choose who you are) at 320px: gap 0px | PASS |  |
| start page (choose who you are) at 360px: gap 0px | PASS |  |
| start page with a notice above at 360px | PASS |  |
| start page (choose who you are) at 412px: gap 0px | PASS |  |
| start page (choose who you are) at 430px: gap 0px | PASS |  |
| sign-in step 2 (volunteer card chosen): gap 0px | PASS |  |
| sign-in step 2 with a notice above | PASS |  |
| sign-up screen: gap 0px | PASS |  |
| confirm-code screen: gap 0px | PASS |  |
| volunteer, loads list screen: the sky starts right under the header (gap 0px) | PASS |  |
| volunteer, loads list screen with a notice above (gap 0px) | PASS |  |
| shelter screen: the sky starts right under the header (gap 0px) | PASS |  |
| shelter screen with a notice above (gap 0px) | PASS |  |
| keeper screen: the sky starts right under the header (gap 0px) | PASS |  |
| keeper screen with a notice above (gap 0px) | PASS |  |
| admin screen: the sky starts right under the header (gap 0px) | PASS |  |
| admin screen with a notice above (gap 0px) | PASS |  |
| volunteer 'My run' screen: gap 0px | PASS |  |
| application form screen: gap 0px | PASS |  |
| application form screen with a notice above | PASS |  |
| start page at 561, 768, 1024 and 1280px: scene position and width equal the saved baseline from before the fix | PASS |  |
| no sideways scroll on any screen at 320, 360, 390, 412, 430 and landscape 844x390, in English and Hindi | PASS |  |
| nothing runs off the screen edge (outside the sky scene) | PASS |  |
| no text is cut off by a hidden overflow | PASS |  |
| every button, link and field is at least 44 x 44 px | PASS |  |
| text at 200% (the phone's largest font setting): no sideways scroll and no cut-off text on any screen at 320 and 360px | PASS |  |
| browser zoom 150% on a 360px phone (240px layout): no sideways scroll | PASS |  |
| with a 300px high window (keyboard open) every field and button can be scrolled into view and nothing fixed covers it | PASS |  |
| the page links a manifest | PASS |  |
| manifest: name, short_name, start_url, scope, display standalone, colours | PASS |  |
| manifest icons exist and their real size matches (192, 512, maskable 512) | PASS |  |
| apple-touch-icon exists | PASS |  |
| theme-color meta equals the manifest theme colour | PASS |  |
| viewport meta has width=device-width and does not block zoom (no user-scalable=no, no maximum-scale) | PASS |  |
| notch: the page does not ask for the full screen (no viewport-fit=cover), so the phone keeps header and text inside the safe area; or, if it does, the CSS pads with safe-area-inset | PASS |  |
| opened like an installed app (a phone-sized window with touch): the start page loads, the header is at the very top and fully visible, the four cards show | PASS |  |
| the browser reporting display-mode: standalone | NOT RUN | this Chromium ignores the display-mode emulation; the page has no CSS that depends on it (checked below) |
| no CSS depends on display-mode or on the browser address bar (nothing to hide or show when installed) | PASS |  |
| with a 59px top inset the header is still fully visible and the page still has no sideways scroll | PASS |  |
| installed app on a real iPhone or Android phone (status bar, notch, home-screen icon) | NOT RUN | no real phone here; checked with Chromium's standalone emulation and the manifest only |
| start page: every button has a name | PASS |  |
| Tab visits the language button, then the four cards, in reading order, each with a visible focus ring | PASS |  |
| Escape on the start page does nothing bad (page still there) | PASS |  |
| Enter on a card opens step 2 and puts the focus on its heading | PASS |  |
| the 'Change' button says what it changes (it is described by the chosen heading) | PASS |  |
| the eye button has a name and says if the password is shown (aria-pressed) | PASS |  |
| Space on the eye button shows the password, and the name changes to 'Hide password' | PASS |  |
| a notice that appears on its own is announced (role status or alert) on the volunteer run screen | PASS |  |
| run screen: no unnamed button, link or field | PASS |  |
| Space on 'Accept this stop' accepts it | PASS |  |
| Enter on 'I delivered 8 here' delivers 8 (and only once) | PASS |  |
| prefers-reduced-motion: the snow does not move (same picture 1.5 seconds later) | PASS |  |
| prefers-reduced-motion: no CSS animation is running | PASS |  |
| without reduced motion the snow does move (so the test above means something) | PASS |  |
| snow canvas blocked (no 2D context): the start page and step 2 still work | PASS |  |
| snow canvas blocked: the demo picker still works | PASS |  |
| every text on the main screens has AA contrast against what is behind it | PASS |  |
| sign in with empty fields: nothing is sent, the browser marks both fields | PASS |  |
| sign in, wrong password: a calm message with what to do ('email or password is not right') | PASS |  |
| sign in, wrong password: the button is usable again (not stuck on 'Please wait') | PASS |  |
| sign in, too many attempts (TooManyRequestsException): a calm message with what to do ('Too many tries') | PASS |  |
| sign in, too many attempts (TooManyRequestsException): the button is usable again (not stuck on 'Please wait') | PASS |  |
| sign in, too many attempts (LimitExceededException): a calm message with what to do ('Too many tries') | PASS |  |
| sign in, too many attempts (LimitExceededException): the button is usable again (not stuck on 'Please wait') | PASS |  |
| sign in, a bad email shape (InvalidParameterException): a calm message with what to do ('Check the email') | PASS |  |
| sign in, a bad email shape (InvalidParameterException): the button is usable again (not stuck on 'Please wait') | PASS |  |
| sign in, an unknown error name: a calm message with what to do ('Something went wrong') | PASS |  |
| sign in, an unknown error name: the button is usable again (not stuck on 'Please wait') | PASS |  |
| an account that was never confirmed (the person closed the tab): sign-in moves to the code screen with a clear message | PASS |  |
| 'Send a new code' works and says so | PASS |  |
| the resend call went to Cognito once | PASS |  |
| 300-letter email and 400-letter password: no sideways scroll, a message is shown, nothing crashes | PASS |  |
| sign-up with a weak password: 'Use at least 10 characters...' and the hint stays visible | PASS |  |
| the weak password was not turned into a different account (one SignUp call, no sign-in) | PASS |  |
| sign-up with an email that already has an account: says 'Use Sign in instead' | PASS |  |
| email typed with capitals and spaces is sent trimmed and in lower case | PASS |  |
| after sign-up the code screen opens with 'We sent a code to your email' | PASS |  |
| wrong code: 'That code is not right', field and button still there | PASS |  |
| the code was sent as typed, the confirm call has the lower-case email | PASS |  |
| expired code: 'That code has expired. Choose Send a new code' | PASS |  |
| a double tap on Sign in sends one sign-in (InitiateAuth) call, and the button says 'Please wait' and is disabled meanwhile | PASS |  |
| the wrong-password message is in Hindi when the page is in Hindi | PASS |  |
| the card chosen on the start page is not sent anywhere (no 'role' in what leaves the page) | PASS |  |
| no call in api.ts sends a role (the server decides) | PASS |  |
| a real sign-up, e-mailed code, real wrong-password and 'too many attempts' answers from Cognito | NOT RUN | no real Cognito pool here (CLAUDE.md: never touch AWS); only our own screens and messages were tested |
| signed in as the shelter, the shelter screen shows | PASS |  |
| Sign out: the demo picker shows, no shelter data stays on the page | PASS |  |
| Back and Forward after sign out: still signed out, nothing of the earlier user shows | PASS |  |
| reload after sign out: still the picker | PASS |  |
| a run is on screen before the token expires | PASS |  |
| 401 in the middle of a run: the person lands on the sign-in page and none of the earlier user's run shows | PASS |  |
| nothing of the earlier user is left in the browser (no user key; the run summary is cleared) | PASS |  |
| signing in again: the same run is still there (the server kept it) | PASS |  |
| while holding a load the screen offers no 'Delete my account' button (the server also refuses: 409, checked in check_api.py) | PASS |  |
| a fresh volunteer with no load sees the delete button | PASS |  |
| delete pressed on a stale page while a load is held: a clear message ('You still have a load...'), nothing deleted | PASS |  |
| delete account after the delivery works: one DELETE, the profile is gone, the page shows the sign-in picker | PASS |  |
| after the account is deleted the page makes no more calls (waited 11 seconds: two refresh rounds) | PASS |  |
| no profile was made again for the deleted person | PASS |  |
| reload at every step of the run (list, claim, pickup, route change, accept, form, first delivery): the same step shows again with no error and no spinner | PASS |  |
| after reload run: both equations hold, nothing negative, stops agree | PASS |  |
| the load kept its numbers through all reloads (delivered 8, assigned 12) | PASS |  |
| Back then Forward in the middle of a run: the run is still shown, the person is still signed in | PASS |  |
| two phones: the first to tap gets 'My run' | PASS |  |
| the second phone (stale list) is told calmly that the load is taken and shows no run of its own | PASS |  |
| the second phone shows no raw error code | PASS |  |
| after the two-phone claim: both equations hold, nothing negative, stops agree | PASS |  |
| the same account on two phones delivers the same stop: counted once (20), the second phone gets a calm message or the finished run | PASS |  |
| the second phone shows no raw error code or stack trace | PASS |  |
| after two phones delivered: both equations hold, nothing negative, stops agree | PASS |  |
| API down: the page keeps its screen and shows a calm 'We could not reach the server... try again' line | PASS |  |
| API down: no raw error, no stuck spinner | PASS |  |
| API back: the message goes away by itself within one refresh (5 seconds) | PASS |  |
| a 500 answer: a calm sentence, no raw text | PASS |  |
| a 502 with an HTML page: a calm sentence, no raw text | PASS |  |
| a Claim press while offline-ish: message shown, 'Claim these 20' is pressable again (no stuck 'Please wait') | PASS |  |
| pressing it again after the network is back claims the load (one claim in the database) | PASS |  |
| after network claim: both equations hold, nothing negative, stops agree | PASS |  |
| browser offline: the page stays and shows the calm 'could not reach the server' line | PASS |  |
| browser back online: the message clears and the list is live again | PASS |  |
| a double tap on a slow 'Claim' sends one claim and the button shows 'Please wait' meanwhile | PASS |  |
| a request that never answers: within 40 seconds the button works again and a calm message says what to do (waited 20s) | PASS |  |
| form with the name missing: the browser asks for it, nothing is sent | PASS |  |
| a name of only spaces: refused with a message, nothing stored | PASS |  |
| a 400-letter name: refused with a message in the page, no sideways scroll | PASS |  |
| a name with HTML, a script tag, quotes and an ampersand is accepted or refused cleanly (never a crash) | PASS |  |
| the application is stored and the volunteer sees 'waiting for an admin' on the main screen | PASS |  |
| the name is shown exactly as typed, as plain text | PASS |  |
| nothing typed in the name ran: no script, no picture element, no dialog | PASS |  |
| admin's waiting-approvals list shows the same name as plain text; nothing ran | PASS |  |
| after approval the person sees the new role: a shelter screen with their own name | PASS |  |
| the name still shows as plain text on their own screen, nothing ran | PASS |  |
| volunteers see the new shelter's name only as text too | PASS |  |
| after the admin suspends the organisation, the shelter screen shows a calm message (no crash, no raw code) | PASS |  |
| English at first | PASS |  |
| switch to Hindi in the middle of a run: the run screen is in Hindi | PASS |  |
| the choice is saved in the profile (language hi on the server) | PASS |  |
| reload: still Hindi | PASS |  |
| switching back to English works | PASS |  |
| Hindi run screen at 390px: no sideways scroll | PASS |  |
| a second phone of the same person opens in Hindi (profile language) | PASS |  |
| keeper stays in English even when the saved language is Hindi, and has no language button | PASS |  |
| admin stays in English even when the saved language is Hindi, and has no language button | PASS |  |
| 0 CSP violations in every page this script opened (the browser's own 'Refused to ...' messages) | PASS |  |
