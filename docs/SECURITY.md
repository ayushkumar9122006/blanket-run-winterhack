# Security pass (Stage 7)

Results of the security checks in `PLAN.md` section 7, run on 18 December 2026. Every number on this page comes
from a real run. Nothing here was run against AWS. Section 6 lists what was not tested.

**Where it ran:** a Linux cloud container with Python 3.13, Node 22 (npm 10.9.9), DynamoDB Local (the jar,
run with Java because Docker was not available) and Chromium through Playwright 1.63. Lambda runs Python 3.12;
the code uses nothing that changed between 3.12 and 3.13.

## 1. What this stage added

| Item | Where | Checked by |
| --- | --- | --- |
| `DELETE /me`: volunteers only (others are told to ask the admin), 409 `ITEMS_IN_TRANSIT` while they hold a load, deletes the profile and the Cognito user, the history keeps only the random `ref`, a repeat retries Cognito | `core/rules.py` `delete_account`, `handlers/me.py` | `backend/tests/test_stage7.py` (8 tests, including a delete-vs-claim race run 10 times) |
| Only `GET /me` creates a profile. `GET /notices` and `PATCH /me` no longer do | `rules.existing_profile` | `test_a_deleted_account_is_not_brought_back_by_any_call_but_get_me` |
| "Delete my account" button that asks first, in English and Hindi. Shelters and keepers see "To delete your account, ask the admin." After a deletion the page sends no more calls and signs out at once | `frontend/src/ui.tsx`, `api.ts` | Browser run, section 3 |
| Exact IAM for the me function: `DeleteItem` on Profiles, `GetItem` and `PutItem` on AuditLog, `cognito-idp:AdminDeleteUser` on this user pool only. No other function has any Cognito right | `template.yaml` | `backend/tests/test_iam.py` records every DynamoDB call and the Cognito call and compares them with the role, both ways |
| Security headers for classic Amplify Hosting: strict CSP, HSTS, nosniff, `X-Frame-Options: DENY` and `frame-ancestors 'none'`, `Referrer-Policy: no-referrer`, a Permissions-Policy. **The new Amplify, where the live site runs, ignores this file: see section 7** | `customHttp.yml` (repo root, monorepo format) | `test_customhttp_is_strict` |
| The same headers from `scripts/local.py`, read from the same file, without HSTS (local mode is plain http) | `scripts/local.py` `security_headers` | `test_local_mode_sends_the_same_headers_without_hsts` (page, API answer, 401, 404 and 204) |
| One CloudWatch alarm: HTTP API `5xx` plus the sweeper's Lambda `Errors` | `template.yaml` `ErrorAlarm` | `test_one_alarm_watches_api_5xx_and_the_sweeper`, and `cfn-lint 1.64.0` on `template.yaml` (no findings) |
| An unexpected error logs its type, file, line and function, never its message and never a traceback | `handlers/http.py` `where` | `test_an_unexpected_error_logs_its_type_and_place_never_its_message` |

The CSP, word for word:

```
default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self';
connect-src 'self' https://cognito-idp.ap-south-1.amazonaws.com https://*.execute-api.ap-south-1.amazonaws.com;
manifest-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'; object-src 'none'
```

It has no `unsafe-inline`, `unsafe-eval` or `data:`. The production build (`frontend/dist/index.html`) has no
inline script or style, and the font is served from our own site.

## 2. PLAN.md section 7, every row over HTTP

These are real HTTP calls to `scripts/local.py`, which runs the real Lambda handlers on DynamoDB Local with the
seeded demo data. Tests: `backend/tests/test_stage7.py`, names starting `test_s7_`.

| Test | Expected | Result |
| --- | --- | --- |
| Call the API with no token | 401 | Passed. Writes with no Authorization header, and GETs with an empty, malformed or unsigned bearer token, all get 401 (see the note below) |
| Sign up and send role `admin` | Still a volunteer | Passed. First sign-in with `?role=admin` and `{"role": "admin"}` gives `role: volunteer`. `PATCH /me {"role": "admin"}` gives 400. The dashboard then gives 403. Cognito: the app client can write only `email` |
| Pending shelter posts a request | 403 | Passed. Also passes for a shelter whose organisation is suspended |
| Shelter A edits shelter B's request | 403 | Passed. B's need stays at 20 |
| Volunteer opens the dashboard | 403 | Passed for `/dashboard`, `/audit` and `/orgs` |
| Shelter claims a load | 403 | Passed. `GET /loads` is 403 for a shelter too |
| Suspended user with a live session makes a call | 403 | Passed. The same token gets 403 `SUSPENDED` on `GET /me`, `GET /loads`, `GET /notices` and `DELETE /me` |
| Same organisation applies twice | 409 | Passed. `"  hope   CORNER "` matches `Hope Corner`, and the same person applying again also gets 409 |
| Negative, zero, text or huge quantity; unknown field | 400 | Passed. -1, 0, "ten", "5", 501, 10^12, 1.5, true, null, [5] and {"n": 5} on `POST /requests`, `POST /stock`, `POST /loads` and `PATCH /requests/{id}`. Unknown fields on six routes |

**Note on 401:** on AWS the API Gateway JWT authorizer gives the 401. In local mode, `scripts/local.py` copies
that behaviour, so this row tests our copy and not API Gateway itself. Local mode also serves the website to a
GET with no Authorization header at all, because that is a browser opening a page.

**Also in section 7:**
- *Least-privilege IAM per function:* `test_iam.py`, 8 functions, each role equal to what its code calls. Passed.
- *AuditLog only `GetItem` and `PutItem` for the app:* passed (only the admin function may also `Scan` it, to
  list the history).
- *Security headers and CSP from Amplify:* `customHttp.yml`, checked in this repo only (section 6).
- *Logs:* section 4. *Secret scan, npm audit, pip-audit:* section 5.

## 3. The full story in a browser, with the CSP on, three times

`scripts/local.py --reset`, then Chromium at 390 px, with one browser profile per demo user. Each round:
reset the demo, two volunteers press "Claim these 20" at the same moment, the winner picks up, Lantern House
cuts 20 to 8, the winner accepts the 12 for the next shelter and delivers both, the admin sees 20 delivered,
the shelter sees "ask the admin", and the volunteer who lost the race deletes their account.

| Round | Race | 8 + 12 delivered, admin shows 20 | CSP violations | Calls after `DELETE /me` |
| --- | --- | --- | --- | --- |
| 1 | one winner | yes | 0 | none (back on the sign-in page) |
| 2 | one winner | yes | 0 | none |
| 3 | one winner | yes | 0 | none |

The only console error in each round was the losing claim's expected `409`. Every page answer carried the CSP,
`nosniff` and `DENY`, and none carried HSTS.

## 4. Logs hold no names, emails, ids or tokens

- `test_the_full_story_logs_no_names_emails_ids_or_tokens` plays the whole story over HTTP, plus a rule error
  whose body contains a demo name, plus a deletion. It captures every Python log record and everything
  `scripts/local.py` writes. It looks for the demo names, emails and user ids, `local:`, `Bearer`, `eyJ` and
  `@`. Result: none found. Passed.
- The real `scripts/local.py` log of the three browser rounds (372 lines): the only line matching that list is
  npm's `blanket-run-frontend@0.2.0` build line. Request lines are method and path only, and paths hold only
  random ids.
- Both tests were checked against deliberate leaks: putting back `log.exception`, and adding the user id to the
  rule-error line. Each made its test fail. Both changes were then removed.
- What the backend logs: `rule error <CODE>`, `unexpected error <Type> at <file>:<line> in <function>`, the
  sweeper's counts, and a skipped load's id and error type.

## 5. Concurrency, three times; dependency and secret scans

**The 20-volunteer race and the 200 random actions, three runs.** Each run is `test_1` (20 rounds of 20
volunteers), `test_2`, `test_10` (200 random actions, both equations checked after every step) with three fresh
random seeds per run (`BLANKET_SEEDS`), the delete-vs-claim race, and `scripts/race.py --local`.

| Run | Seeds for the 200 random actions | 20-volunteer race | Tests | `race.py --local` |
| --- | --- | --- | --- | --- |
| 1 | 173097, 118326, 340302 | 20 × 200, 380 × 409 `ALREADY_CLAIMED` | 5 passed | one winner, one 409 |
| 2 | 633679, 601715, 147146 | 20 × 200, 380 × 409 `ALREADY_CLAIMED` | 5 passed | one winner, one 409 |
| 3 | 196829, 561455, 696019 | 20 × 200, 380 × 409 `ALREADY_CLAIMED` | 5 passed | one winner, one 409 |

**Scans:**

| Check | Version | Result |
| --- | --- | --- |
| `npm audit` (all packages, and `--omit=dev`) in `frontend/` | npm 10.9.9 | found 0 vulnerabilities |
| `pip-audit -r backend/requirements-dev.txt` (boto3, pytest, PyYAML and their dependencies) | pip-audit 2.10.1 | No known vulnerabilities found |
| `gitleaks git .` with `--redact`: the whole git history | gitleaks v8.30.1, built from source through the Go module proxy | 10 commits scanned, no leaks found. All 10 remote branches point to commits in that history. The clone is not shallow |
| `gitleaks dir .` with `--redact`: the working tree, including this stage's uncommitted files | same | no leaks found |
| `cfn-lint` on `template.yaml` | 1.64.0 | no findings |

**Full suite before the commit:** backend 195 passed (161 before this stage), frontend 31 passed, the production
build works.

## 6. Not tested, and known limits

**Not tested:**
- **No AWS at all.** The template was never deployed in this stage, so these never ran: the real Cognito
  `AdminDeleteUser` (we pass the Cognito `sub` as the username, which Cognito accepts for a user pool with email
  sign-in, but that was not tried), the API Gateway JWT authorizer, CORS, the alarm and its metrics, the
  EventBridge schedule, and the IAM roles on real AWS. The IAM test proves the roles match the code. It cannot
  prove AWS accepts every policy.
- **Amplify headers.** `customHttp.yml` was checked as a file and served by our local server. The live site
  turned out to be on the new Amplify, which ignores it (section 7). The policy inside the page (Stage 7c) was
  checked in Chromium on a local copy of the build, not on the live site.
- **The alarm.** It was checked by a test and by cfn-lint, but never in CloudWatch. It has no email action.
- **CloudWatch logs.** Our own log lines were checked. Lambda's own START/END/REPORT lines and anything AWS adds
  were not seen. API Gateway access logs are off, so no request line with a token is written.
- **Cognito.** No Cognito Local exists, so tests use a stand-in for the client. Sign-up, the 50-emails-a-day
  limit and token lifetimes were not tested.
- **DynamoDB Local is not DynamoDB.** All concurrency and IAM checks ran on DynamoDB Local.
- **Phones.** The browser run used desktop Chromium at phone size, not a real phone or Safari.
- **`npm run dev`** (Vite's development server) has no CSP. Only the built site has it (as a `<meta>` tag).
- **The scans cover known problems only.** npm audit and pip-audit know only published advisories, and gitleaks
  uses patterns, so it can miss a secret in an unusual format.

**Known limits:**
- **A token outlives the account by up to 15 minutes.** Deleting the Cognito user stops new sign-ins and new
  tokens. An access token already issued stays valid until it expires (15 minutes), and API Gateway still
  accepts it. During that time every call except `GET /me` gets 403, because there is no profile. `GET /me`
  would make a fresh volunteer profile with a new random `ref`, not linked to the old history. The website
  never makes that call: it stops all calls before it sends `DELETE /me`. So only someone replaying the token by
  hand could do it.
- **A refresh already in flight.** If a 5-second refresh left the browser just before the delete, and the
  server answers it after the delete, the same kind of fresh, unlinked profile could appear. It holds no data.
- **A failed Cognito delete.** If Cognito fails after the profile is gone, the call answers 500 and the
  person can still sign in. Pressing delete again (or any repeat of `DELETE /me`) removes the Cognito user. In
  the meantime, signing in makes a fresh, unlinked profile.
- **Throttling** is per API route (burst 50, rate 25 per second), not per user.
- **Notices** keep the random `ref` and expire after 7 days. They are not deleted with the account.

## 7. Stage 7c: the security policy inside the page (19 December 2026)

**What the team saw on the live site (19 December 2026).** The website is on the new AWS Amplify. There
`customHttp.yml` is not used, and a static single-page site cannot set response headers. The live site sends
only `Strict-Transport-Security` and `X-Content-Type-Options: nosniff`, and Amplify adds those itself. It does not
send `Content-Security-Policy`, `X-Frame-Options`, `Referrer-Policy` or `Permissions-Policy`.

**What we changed.** The production build now writes two `<meta>` tags into `index.html`, right after
`<meta charset>` and before every link and script (a policy in a meta tag covers only what comes after it):

- `<meta http-equiv="Content-Security-Policy" content="...">`: the CSP of `customHttp.yml` word for word, minus
  `frame-ancestors`, which browsers ignore in a meta tag.
- `<meta name="referrer" content="no-referrer">`.

`frontend/csp.ts` reads the policy from `customHttp.yml` at build time, so there is one source of truth. A small
Vite plugin with `apply: "build"` adds the tags to `npm run build` and `npm run build:local`, never to
`npm run dev` (Vite's development server needs inline scripts). The build stops if `customHttp.yml` has no CSP,
if `index.html` has no `<meta charset>`, or if the policy has a character that would break the tag. No new package.

**What the live site sends, once this is deployed.**

| Protection | How | On the live site |
| --- | --- | --- |
| HSTS | Header, added by Amplify | Yes (seen by the team) |
| `X-Content-Type-Options: nosniff` | Header, added by Amplify | Yes (seen by the team) |
| Content-Security-Policy (all of it except `frame-ancestors`) | `<meta>` in `index.html` | Expected after the next deploy. **Not checked on the live site yet** |
| Referrer policy `no-referrer` | `<meta>` in `index.html` | Expected after the next deploy. **Not checked on the live site yet** |
| `X-Frame-Options` / `frame-ancestors` (no framing) | Only a response header can do this | **No.** Another site can show ours in a frame |
| Permissions-Policy | Only a response header can do this | **No.** The app uses no camera, microphone, location or payment anyway |

**Why the last two are missing.** Browsers ignore `frame-ancestors` in a meta tag and have no meta form of
`X-Frame-Options` or Permissions-Policy. The new Amplify lets a static single-page site set no response headers.
So the risk left is clickjacking: a site that frames ours could try to trick a signed-in user into a click. A
real fix needs a host that sends headers (classic Amplify Hosting reads `customHttp.yml`, or a CloudFront response
headers policy in front). We did not add that in this stage.

**Tests.** `frontend/tests/csp.test.ts` (4 tests): the meta policy equals the `customHttp.yml` policy, directive by
directive, minus `frame-ancestors`; the plugin, run on the real `index.html`, writes exactly one CSP meta and the
referrer meta after `<meta charset>` and before every `<link>` and `<script>`, and is build-only; a missing CSP or
charset stops the build; a policy with `"`, `<` or `>` is refused. The built `dist/index.html` and
`dist-local/index.html` were also compared with `customHttp.yml` by a separate script (parsing the YAML with
PyYAML): equal, minus `frame-ancestors`.

**Chromium check on the built site, with plain headers.** `dist/` served by Python's `http.server` (with a
single-page fallback). The page answer had only `Content-Length`, `Content-Type`, `Date`, `Last-Modified` and
`Server`: no CSP header, no `X-Frame-Options`. Chromium through Playwright, at 390 px. The site was built with
made-up `VITE_` values for ap-south-1, so the real sign-in form showed. What we saw:

| Check | Result |
| --- | --- |
| CSP violations on sign-in | 0 (and no console errors) |
| CSP violations after pressing Sign in (the page calls `cognito-idp.ap-south-1.amazonaws.com`; the call fails because the user pool is made up) | 0. The call was allowed and sent no `Referer` |
| Manifest | Chrome read `manifest.webmanifest` with 0 errors (name "Blanket Run") |
| Icons | 192x192, 512x512, maskable 512x512 and apple-touch 180x180 all loaded |
| Fonts | Baloo 2 500 and 700 (Latin, and Devanagari 700) loaded from our own site, all `200`. Modak was not requested on the sign-in page, so it was not checked |
| A `<script src="https://evil.example.com/steal.js">` added to the page | Blocked. Violation `script-src-elem blocked https://evil.example.com/steal.js`; the request failed with reason `csp`; the script's `onerror` ran |
| `npm run dev` | Still works: the page loads with no errors and has no CSP meta |

**A limit we saw.** The document, the script, the stylesheet and the Cognito call carried no `Referer`. The font
files, which the stylesheet asks for, did carry `Referer: <our site>/assets/index-....css`, because the meta
referrer policy did not reach requests made from the stylesheet in this Chromium run. These go only to our own
site and name only our stylesheet, so no page address leaves the site.

## 8. Stage 7d: "I am a..." before sign-in (19 December 2026)

The start page now asks who you are before it shows the sign-in form (`frontend/src/start.ts`, `ChooseRole.tsx`).
**The choice is only a screen choice. It is not a permission.**

| Rule | How it holds |
| --- | --- |
| The choice never goes to the server, a header, storage or the address | It is React state in `AuthForms`, passed on only to the screen that shows one line after sign-in. It is not an argument of `signIn`, `getMe` or any API call. `start.ts` and `ChooseRole.tsx` make no browser calls at all |
| The server alone decides role, status and ownership | Unchanged. `GET /me` creates a volunteer and never reads a role from the browser. The screen opened after sign-in comes from the role in the server's answer |
| Nothing is said about any account before sign-in | Step 2 shows the same form and the same errors for every card ("The email or password is not right" is unchanged). The admin card shows one generic line that is the same for everyone |
| A wrong card does not give access | A volunteer who picks "Admin" signs in as a volunteer and sees the volunteer screen, with the line "This is a volunteer account, so we opened the volunteer screen." |

The only `sessionStorage` write on this page is the old application-link flag (`blanket-run-wants-apply` = `"1"`),
set when someone taps "We are a shelter or collection point". It says "open the application form after sign-up",
never a role, and it is unchanged from before this stage.

**Tests** (`frontend/tests/start.test.ts`, 9 tests): nothing chosen at first and never preselected; each card shows the
right links; admin has no sign-up and no application link; "Change" goes back; the mismatch rule and its exact text;
the logic runs with `fetch`, `XMLHttpRequest`, `localStorage`, `sessionStorage`, `history`, `location`, `document` and
`navigator` replaced by spies, and none is touched; a source scan shows the two new files use none of these, that
`api.ts`, `auth.ts` and the other server files never import them, that the choice is never an argument of a sign-in or
API call or on a storage line in `App.tsx`, and that the only `sessionStorage.setItem` there is the old flag. I broke
the rule on purpose three times (a storage write, the choice passed to `signIn`, a `fetch` in `ChooseRole.tsx`) and the
test failed each time; the code was restored after each.

**Chromium on the built site** (`dist/` served with plain headers, built with made-up `VITE_` values), at 360 px and
1280 px, English and Hindi:

| Check | Result |
| --- | --- |
| Step 1 on first load | Three buttons, none preselected, no form. Buttons are 80 px tall. At 360 x 740 two buttons fit on the first screen and the third is a short scroll; at 360 x 640 one fits. No sideways scroll |
| Step 2, each card | Heading names the choice, "Change" is visible (44 px high), email, password with the eye, Sign in. Volunteer: create-account link. Shelter or collection point: the application link. Admin: only the one line |
| "Change" | Back to step 1 with nothing chosen. Focus moves to the step heading |
| Eye toggle, keyboard focus ring | Works (password shown, then hidden). A 3 px focus ring on the email box |
| Sign-up and application link | Open the existing "Create your account" screen; "I already have an account" returns to step 2 with the same card |
| CSP violations | 0, and no console errors, in all four combinations |
| Storage | Before the application link is tapped, `sessionStorage` is empty. After it, only the old flag. `localStorage` holds only the language |
| The mismatch line | Seen on screen with **faked** Cognito and API answers (Playwright `page.route`; no real account, no AWS). Volunteer card with a shelter account, admin card with a volunteer account and shelter card with an admin account each showed the right line; shelter card with a keeper account showed none. The OK button hides it, and it did not come back after a 5-second refresh. English and Hindi. The requests that were sent had none of the choice in the address, headers or body |

**Not tested:** a real sign-in (Cognito and the real API), a real phone or Safari, a screen reader. The Hindi lines were
not read by a Hindi speaker. `scripts/local.py` was not started: it still shows its own demo-user picker, untouched.

