# Blanket Run: write-up

(Started in Stage 2. The full write-up comes in Stage 8.)

## Tools and libraries

| Name | Licence | Used for |
| --- | --- | --- |
| Claude Code (Anthropic) | Commercial tool | Wrote and reviewed code with the team. A team member reviews and merges every change |
| boto3 | Apache-2.0 | Backend, DynamoDB and seed script |
| pytest | MIT | Backend tests only |
| PyYAML | MIT | Backend tests only (reads `template.yaml` to check IAM roles) |
| Node.js built-in test runner (`node:test`) | MIT (part of Node.js) | Frontend test for the Idempotency-Key rule, no extra package |
| Playwright | Apache-2.0 | Phone-size screenshots of mock screens, and the Stage 7 and 7c browser runs with the CSP on (not in the repo) |
| React, React DOM | MIT | Frontend |
| Vite, @vitejs/plugin-react | MIT | Frontend build |
| TypeScript | Apache-2.0 | Frontend |
| amazon-cognito-identity-js (6.x) | Apache-2.0 | Sign-in from the browser |
| @fontsource/baloo-2 (Baloo 2 by Ek Type) | SIL Open Font License 1.1 | All text, English and Hindi. Self-hosted: two weights, Latin and Devanagari, served from our own site |
| @fontsource/modak (Modak by Ek Type) | SIL Open Font License 1.1 | Only the big number in the sky. Self-hosted, Latin digits 0-9 only (the number uses 0-9 in Hindi too) |
| AWS SAM CLI, AWS CLI | Apache-2.0 | Deploying the stack (tools, not shipped) |
| DynamoDB Local (Docker image, or the jar run with Java) | AWS terms (to be confirmed in Stage 8), local use only, not shipped | Concurrency tests and `scripts/local.py` |
| Python standard library `http.server` | PSF | The local server in `scripts/local.py` (no web framework) |
| Playwright for Python | Apache-2.0 | Records the demo video with `scripts/record_demo.py`, makes the app icons once with `scripts/make_icons.py`, and runs the Stage 7g browser checks `scripts/check_ui.py` (tools, not shipped; the icon PNGs are committed) |
| ffmpeg | GPL-2.0 or later (the build used here is a GPL build) | Joins the recorded frames into the demo MP4 (a recording tool, not shipped) |
| pip-audit | Apache-2.0 | Stage 7 check of the Python dependencies (a tool, not shipped) |
| gitleaks | MIT | Stage 7 secret scan of the whole git history (a tool, not shipped) |
| cfn-lint | MIT-0 | Stage 7 check of `template.yaml` (a tool, not shipped) |

All shelters, collection points and volunteers are simulated. There are no real users or deliveries.

## Security policy on the live site

The live site is on the new AWS Amplify, which ignores `customHttp.yml`: a static single-page site there cannot set
response headers. Amplify itself sends HSTS and `X-Content-Type-Options: nosniff`. Since Stage 7c, the built
`index.html` carries our Content-Security-Policy and a no-referrer policy as `<meta>` tags, taken at build time from
`customHttp.yml` so there is one source. The site does not send `X-Frame-Options`, `frame-ancestors` or a
Permissions-Policy: those work only as response headers, so another site could show ours in a frame. The meta tags
were checked in Chromium on a local copy of the build. They have not been checked on the live site yet. Details:
`docs/SECURITY.md` section 7. No new library was added for this.

## Choose who you are before sign-in

The start page asks "I am a..." (Volunteer, Shelter or collection point, Admin) before it shows the sign-in form. This
is only a screen choice: it is kept in the page's memory and never sent to the server, a header, storage or the address.
The server alone decides the role after sign-in. If the real role is on another card, the right screen opens with one
calm line. Admin accounts cannot be created in the app. The Hindi on this page was drafted by Claude Code and still needs
a teammate's check. No new library was added. Details: `docs/SECURITY.md` section 8.

## Installable web app

Blanket Run is an installable web app (Add to Home Screen), needs internet, not an app-store app. It has a web app
manifest and icons, but no service worker and no offline mode, on purpose: the counts of blankets must always be live,
so an old copy must never be shown. It does not work offline. No new library was added for this or for the
show-password button.

## Snowy night design

The look follows a design reference (a snowy night town) that was made with Claude, directed by the team. Its colours, fonts, town, snow and animations were adapted into the app with Claude Code. The snow is a winter theme, not real Patna weather. The town draws the server's real numbers: one window is one blanket, up to 40 windows; above that, each window stands for about N blankets and the page says so.

## Hindi text

The Hindi on the sign-in, volunteer and shelter screens was drafted by Claude Code in simple everyday words. It is all in
`frontend/src/text.ts`. A Hindi speaker on the team must read and correct it before the video. Admin and keeper
screens are English only. No new library was added in Stage 6.
