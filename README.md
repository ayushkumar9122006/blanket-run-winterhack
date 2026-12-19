# Blanket Run

Blanket Run helps a volunteer group move donated blankets and jackets from collection points to the
shelters that asked for them. It keeps stock correct when two volunteers claim the same load, and when a
shelter's need changes while a volunteer is on the road.

Built for Winter Hacks 2026 (WeMakeDevs x AWS Builder Center).

> Prototype with simulated shelters and volunteers. All names are invented. There are no real users,
> deliveries or measured shortages.

## Documents
- `PLAN.md`: what we build and the rules. This is the source of truth.
- `docs/API.md`: the API contract.
- `CLAUDE.md`: working rules for Claude Code.
- `docs/DEPLOY.md`: AWS deploy steps for a beginner, Mac Terminal first, CloudShell as the alternative.
- `docs/SECURITY.md`: the security checks, their real results, and what was not tested.

## Layout
| Folder | What goes there |
| --- | --- |
| `backend/src` | Python 3.12 Lambda code. Uses only the standard library and `boto3` |
| `backend/tests` | pytest tests. Concurrency tests run on DynamoDB Local |
| `frontend` | React + Vite + TypeScript app |
| `scripts` | `seed.py`, `race.py` and admin scripts |
| `docs` | API contract, deploy steps, diagram |

## Running it
Backend rules and tests (Stage 1). The tests use DynamoDB Local in Docker, never a mock, and never
touch AWS: they replace any AWS keys in the environment with dummy ones.

```bash
docker run -d --rm -p 127.0.0.1:8000:8000 amazon/dynamodb-local
```

```bash
cd backend && pip install -r requirements-dev.txt && python -m pytest -q
```

The rules live in `backend/src/core` (`rules.py`, `matching.py`, `ledger.py`) as plain functions. The Lambda
handlers in `backend/src/handlers` only read the verified token, call a rule and return JSON.

Website (Stage 2). Copy `frontend/.env.example` to `frontend/.env.local`, fill it in, then:

```bash
cd frontend && npm ci && npm run dev
```

To look at screens without AWS, open `http://localhost:5173/?mock=shelter` (also `keeper`, `admin`, `volunteer`, `volunteer-run`, `volunteer-road`, `apply`, `confirm`, `keeper-return`, `volunteer-changed`, `volunteer-nomatch`). This works only in `npm run dev` and uses invented data.

```bash
cd frontend && npm run build
```

Frontend test (Node's built-in runner, no extra library): `cd frontend && npm test`.

The claim race on DynamoDB Local, without AWS (Stage 4): `python3 scripts/race.py --local`. Phone-size
screenshots of the volunteer screens, made from mock data, are in `docs/screens/`. Stage 5 adds the mock
modes `volunteer-changed`, `volunteer-nomatch` and `keeper-return`.

Running on your own computer with no AWS: see `docs/LOCAL.md`. Deploying to AWS, the demo data and deleting everything: see `docs/DEPLOY.md`. The libraries and their
licences are listed in `WRITEUP.md`.

## Progress
- [x] Stage 0. Contract: repo layout, `docs/API.md`, README, `.gitignore`, LICENSE
- [x] Stage 1. Core rules: matching, claim, pickup, deliver, reduce, split and return, as functions with tests
- [~] Stage 2. Live skeleton: `template.yaml`, sign-in, `GET /me` and `GET /loads`, seed script, `docs/DEPLOY.md`. Built and tested locally; not yet deployed (a team member runs `docs/DEPLOY.md`, then ticks this)
- [~] Stage 3. Organisations, stock and requests: apply, approve, reject, suspend, stock, loads, requests, with phone screens. Built and tested locally on DynamoDB Local; not yet deployed (a team member runs `docs/DEPLOY.md`, then ticks this)
- [~] Stage 4. Volunteer run: claim, release, pickup, deliver and `GET /my-runs`, the Claim and My run screens, `scripts/race.py`, and three fixes (suspended shelters skipped in matching, list or object input gives 400, one Idempotency-Key per retried action). Built and tested locally on DynamoDB Local; not yet deployed (a team member runs `docs/DEPLOY.md`, then ticks this)
- [~] Stage 5. Mid-route changes: accept, reject, hold, return, confirm-return, `GET /notices`, the sweeper every 5 minutes, the "Your route changed" card, the keeper's returned-items list, "Promised" before pickup, and the delivery form following a changed quantity. Built and tested locally on DynamoDB Local and with mock screens (`docs/screens/stage5-*.png`); not yet deployed (a team member runs `docs/DEPLOY.md`, then ticks this)
- [~] Stage 6. Admin and polish: `GET /dashboard`, `GET /audit`, `POST /loads/{id}/reassign` (admin only, 403 for everyone else, tested), `PATCH /me` for the screen language, the admin screen (totals, load ledger, loads needing help with a reassign form, approvals, history), `seed.py --reset`, spacing and logo polish, Hindi and English on sign-in, volunteer and shelter screens (all text in `frontend/src/text.ts`). Built and tested locally on DynamoDB Local and with mock screens at 360 px (`docs/screens/stage6-*.png`); not yet deployed. Run `sam deploy` first (new routes and roles), then `seed.py --reset` (a team member runs `docs/DEPLOY.md`, then ticks this)
- [x] Local mode (extra, no stage number). `python3 scripts/local.py` runs the real handlers, DynamoDB Local, the demo and the website on a Mac with no AWS; demo-user sign-in only in the local build; two phones on the same Wi-Fi; `--reset`; the full story is tested over HTTP. See `docs/LOCAL.md`. Also fixed: Hindi links run together, the name "Blanket Run" in both languages, reset removes non-demo organisations and lets volunteers apply again
- [x] Redesign (extra, no stage number). A warm night look: night blue, marigold as the one accent, Mukta self-hosted for English and Hindi. The load ledger is now a woven blanket strip (one band per stop on My run, each with its own colour, pattern and number). A sign-in welcome (also on the local demo-user page), load cards, a route line on My run, a "Run complete" card, two columns for admin on a laptop, and short CSS-only animations that are off with reduced motion and never replay on the 5-second refresh. `scripts/local.py` now moves to the next free port if 8080 is busy. No rule or API changed. Checked in Chromium at 360 px, 390 px and 1280 px in English and Hindi, and with the full story on `scripts/local.py`. Stage 7 note: the font is served from our own site, so `font-src 'self'` in the CSP is enough
- [x] Snowy night design (extra, no stage number). The look of the team's design reference: a snowy town where one window is one blanket (up to 40, then scaled with "1 window is about N blankets"), a text key for every window colour, one snow canvas per page (top scene only, paused when the tab is hidden, still with reduced motion), Baloo 2 and Modak self-hosted (OFL-1.1, replacing Mukta and the blanket strip). "I delivered 8 here" is one tap and sends the number shown; if the stop changed, the server refuses and the new number is shown; a double tap sends one request. Animations play only on a real change, never on the 5-second refresh. No rule or API changed. Checked: 38 frontend and 195 backend tests, the full story on `scripts/local.py` with the CSP on (0 violations), headings at 360 px in English and Hindi. Smooth snow was checked only on an emulated slow phone in Chromium (6x CPU), not on a real phone; not deployed. Fixes: no pale strip under the header (measured 0 px), the far town keeps its shape on wide screens, and after a delivery, a route change or run complete the page scrolls smoothly to the scene (never on a refresh with no change, never while typing, no smoothing with reduced motion)
- [x] Snow design: last fixes (extra, no stage number). Only a scene that is the first thing on a page sits under the header; below a notice it keeps a normal gap (checked with one and two notices: 12 px). A background refresh that gets a 403 reads the profile again at once and shows no error if the role changed (a volunteer just approved as a shelter); button presses still show their errors (tested). Scenes without houses keep the Golghar below the big number (admin, keeper, shelter at 360, 390 and 1280 px). On run complete, "delivered" sits under the big number
- [x] Demo recording script (extra, no stage number). `scripts/record_demo.py` records the demo video from the real app on `scripts/local.py` with real clicks: two phones side by side from one browser clock (so the claim race is the same moment on both), tap marks, one caption per step, zoom for the route change and the finish, "Simulated data" always shown. Output: 1920x1080 H.264, 30 fps, about 100 to 105 s; the MP4 stays out of git. Captions say only what is true ("Volunteer and shelter screens also work in Hindi"), and the applying phone is named "New shelter". Checked: 0 identical neighbouring frames, at most 2 dropped phone frames in a step, frames from every step looked at. Needs Playwright for Python and ffmpeg
- [~] Stage 7. Security pass: `DELETE /me` (volunteers only, 409 while holding a load, deletes the profile and the Cognito user, history keeps only the random ref) with a "Delete my account" button that asks first; only `GET /me` creates a profile; `customHttp.yml` (strict CSP, HSTS, nosniff, no framing, referrer policy), also sent by `scripts/local.py` without HSTS; one CloudWatch alarm (HTTP API 5xx plus sweeper errors); error logs name the type and place, never the message. Every row of PLAN.md section 7 passes over HTTP; the race, the 200 random actions and the full browser story (with the CSP on) each passed three times; npm audit, pip-audit and a gitleaks scan of the whole history found nothing. Real results and what was not tested: `docs/SECURITY.md`. Not yet deployed: run `sam deploy` again, then check the headers (`docs/DEPLOY.md`), then tick this
- [~] Stage 7b. Sign-in polish and installable app (asked for by the team after the first real AWS deploy). A show-password button (an eye) inside the password box on sign-in and create-account, with "Show password" / "Hide password" in English and Hindi; it hides the password again when the screen changes or the page is left, and never logs or keeps the password. Blanket Run is now an installable web app (Add to Home Screen), needs internet, not an app-store app: `manifest.webmanifest`, icons made from the logo by `scripts/make_icons.py`, no service worker and no offline mode, because the counts must always be live. The CSP already had `manifest-src 'self'`, so nothing was loosened. Checked: frontend tests, tsc and the build; in Chromium with the exact `customHttp.yml` headers, the toggle, the focus ring, Chrome reading the manifest with 0 errors, and 0 CSP violations on sign-in. Not yet checked: installing on a real phone, and a real sign-in on AWS (a team member deploys, then ticks this)
- [~] Stage 7c. Security policy inside the page. The live site is on the new AWS Amplify, which ignores `customHttp.yml` and sends only HSTS and nosniff. The built `index.html` now carries the same CSP (minus `frame-ancestors`, which a meta tag cannot carry) and `no-referrer` as `<meta>` tags, read from `customHttp.yml` at build time by a small Vite plugin (`frontend/csp.ts`, build only, so `npm run dev` still works). `customHttp.yml` stays for classic Amplify Hosting. Checked: 4 new frontend tests (the meta policy equals `customHttp.yml` minus `frame-ancestors`); in Chromium on `dist/` served with plain headers, 0 CSP violations on sign-in, manifest and icons load, fonts load, a script from another origin is blocked. Still missing on the live site: `X-Frame-Options`/`frame-ancestors` and Permissions-Policy (only a response header can set them). Not yet checked on the live site (a team member deploys and runs the check in `docs/DEPLOY.md`, then ticks this)
- [~] Stage 7d. Choose who you are before sign-in. A two-step start page: step 1 "I am a..." with three big buttons (Volunteer, Shelter or collection point, Admin) and nothing preselected; step 2 shows email, password (with the eye) and Sign in, plus a "Change" link back, and only the links that fit: "New here? Create an account" for volunteers, the existing application form link for shelters and collection points, and for admins only the line "Admin accounts are made by the team, not in the app." The choice is only a screen choice, kept in memory: it is never sent to the server, a header, storage or the address, and the server alone decides the role after sign-in. If the real role is on another card, the right screen opens with one calm line ("This is a shelter account, so we opened the shelter screen.") and an OK button; nothing is said about any account before sign-in. English and Hindi in `text.ts` (the Hindi is drafted by Claude Code and a teammate must check it). `scripts/local.py` keeps its demo-user picker; the strict CSP and its Stage 7c meta tag, the installable app and the show-password eye are unchanged. Checked: 9 new frontend tests (and the "never leaves the screen" test fails when the rule is broken on purpose); in Chromium on the built site, 0 CSP violations at 360 px and 1280 px in English and Hindi on both steps. The mismatch line was seen on screen only with faked Cognito and API answers (no real account). Not yet checked: a real sign-in on AWS and on a real phone (a team member deploys, then ticks this)
- [~] Stage 7e. Layout for tablet and laptop (extra, asked for by the team). Almost all CSS in `styles.css`, inside `min-width` queries, so a phone (560 px and narrower) gets the old rules. Tablet (561 to 959 px): one centred column of 720 px, forms and main buttons kept to a sensible width, cards in two columns where they fit, the three "I am a..." choices side by side. Laptop (960 px and up): a two-column page, 1180 px at most and centred. The snow scene stays on the left at about phone width (440 px) and stays in view while you scroll; cards, stops and forms are on the right. The scene is never stretched: the snow hills now repeat sideways instead of one picture being widened (a small change in `Scene.tsx`, plus one class in `ui.tsx`). Text lines stay under about 68 characters. Unchanged: the CSP and its meta tag, the installable app, the show-password eye, the "I am a..." step, 44 px touch targets, focus rings, Hindi text and reduced motion. Checked in Chromium on the built site at 360, 768, 1024, 1440 and 1920 px, English and Hindi, on sign-in steps 1 and 2, the demo-user picker, volunteer (list and My run), shelter, keeper, admin and the application form: no sideways scroll, no text outside the page, 0 CSP violations. At 360 px the 14 main screens are pixel-identical to before. Not checked: a real tablet or phone, touch gestures, other browsers, and the live AWS site (a team member checks it after the next deploy, then ticks this)
- [~] Stage 7f. Four user types and a layout that fits every screen (extra, asked for by the team). Step 1 of the start page now has four cards in this order: Volunteer, Shelter, Collection point, Admin (the old "Shelter or collection point" card is split in two). Shelter and Collection point both get sign-in and the same link to the existing application form (nothing preselected, nothing stored or sent); Admin gets sign-in and the line "Admin accounts are made by the team, not in the app." The calm line after sign-in is shown only when the real role is not the card chosen, and names the real role (a shelter account on the Shelter card, or a keeper on the Collection point card, shows nothing). The choice is still only a screen choice in memory and never leaves the screen. Hindi lines for the new cards are drafted by Claude Code and a teammate must check them. Layout: from 1600 px wide, CSS `zoom` on the root element in steps about every 300 to 400 px (1.2 up to 3.0; a smaller factor on 2:1 and wider windows such as 3440x1440), so the whole page, scene and text scale together and stay sharp, and the page always lays out at about 1330 to 1590 CSS px. Phones and tablets are not zoomed, and at 360 px the screens that did not change are pixel-identical to before. Laptop page 1280 px at most, four cards as 2 x 2, the footer stays at the bottom on tall windows, the short start and sign-in pages sit in the middle, text lines about 75 characters. The snow canvas now draws in page pixels at screen resolution, so snow grows with the page and stays sharp. Checked: 60 frontend tests (3 new, the 7d ones updated), tsc and the build; in Chromium at 360, 768, 1024, 1280x720, 1366x768, 1440x900, 1920x1080, 2560x1440 and 3440x1440 (and four realistic browser heights), English and Hindi, on the built site (sign-in steps 1 and 2 for all four cards: no sideways scroll, no overlap, no cut text, 0 CSP violations) and on `scripts/local.py` (demo-user picker, volunteer, shelter, keeper, admin: same result), plus the mock screens in `npm run dev`. The first screen fits without scrolling at 1366x768 and 1440x900. At 360 px 22 of 24 screens are pixel-identical to before (snow hidden); the other two are step 1, which has the extra card. Not checked: Safari and Firefox (zoom is untested there), a real phone, tablet or big monitor, the mismatch line on screen at wide sizes, and the live AWS site (a team member checks it after the next deploy, then ticks this)
- [ ] Stage 8. Submit

## Licence
MIT. See `LICENSE`.
