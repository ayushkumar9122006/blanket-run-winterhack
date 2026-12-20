# Blanket Run: write-up

Winter Hacks 2026 (WeMakeDevs x AWS Builder Center). Live: https://blanket-run-winterhack.amplify.app

## The problem
In winter, donated blankets sit in one place while a shelter elsewhere runs short. Volunteers move them, and two things go wrong: two volunteers take the same bundle, or a shelter's need changes while someone is already driving. Then a shelter is promised blankets that do not exist. Blanket Run is for volunteer groups, shelters, collection points and their admin. It keeps counts right.

## What it does
The demo story (invented shelters in Patna):
1. A collection point has one load of 20 blankets. A shelter needs 20.
2. Two volunteers tap Claim at the same moment. One wins. The other is calmly told the load is taken.
3. While the winner is driving, the shelter cuts its need from 20 to 8.
4. Within about 2 seconds her screen says "Your route changed" and offers the other 12 to a second shelter. She accepts.
5. She delivers 8, then 12. The admin page shows 20 delivered, and the ledger adds up: 8 + 12 = 20.

Volunteers sign up themselves. Shelters and collection points apply and an admin approves. Admins are made only by a script. Donor accounts are not built.

## AWS services
- **Amplify Hosting:** the React website, built from the `main` branch of this repo.
- **Cognito:** email sign-in.
- **API Gateway (HTTP API):** one JWT authorizer checks every call.
- **Lambda:** 8 functions (Python 3.12, arm64), one IAM role each.
- **DynamoDB:** 8 on-demand tables.
- **EventBridge Scheduler:** runs a sweeper every 5 minutes (frees old claims, expires old offers).
- **CloudWatch:** logs and one alarm.

`template.yaml` (AWS SAM) defines all but Amplify. One `sam deploy` in ap-south-1 builds it.

## How a claim works
A claim is one DynamoDB transaction: the load goes AVAILABLE to CLAIMED, the need is reserved on each matched request, the stops are created, the volunteer's "active load" is set only if it is empty, and an audit entry is written. Each change has a version condition, so if anyone changed the same item first, the whole transaction fails and nothing is half done. A conflict is re-read and retried up to 4 times, then the caller gets 409. Every write carries an Idempotency-Key; the audit id is made from the user and that key, so the same call sent twice counts once.

## Two things that must always be true
- Load: `size = delivered + assigned + unassigned + returned`
- Request: `needed = delivered + reserved + open`

Every test that writes data checks both. Nothing may go negative.

## Security and privacy
- The server decides role, status and ownership on every call. The start page's card choice is only a screen choice and is never sent.
- No phone numbers, documents, photos or volunteer locations are collected, and nothing about people who receive blankets. History uses a random reference, not the Cognito id or email.
- The page carries a strict Content-Security-Policy and a no-referrer policy as `<meta>` tags.
- Honest limit: Amplify sends HSTS and nosniff itself, but the new Amplify cannot send X-Frame-Options, frame-ancestors or Permissions-Policy for a static site. So another site could frame ours.
- All shelters, collection points and volunteers are simulated. There are no real users, deliveries or measured shortages. The named demo shelters appear only after sign-in, as simulated data.

## Tested and not tested
**Checked live by a team member:** the stack deployed and the seed ran; the demo volunteer saw the load of 20; a new volunteer made an account with their own email and signed in; the CSP and referrer tags are on the page. The backend was redeployed on 20 Dec 2026 with the final code.

**Tested locally:** backend 198 tests on DynamoDB Local (no mocks), including 20 volunteers racing for one load, 20 rounds; frontend 90 tests; browser checks `check_api.py`, `check_ui.py`, `check_back.py` and `check_refresh.py`.

**Live full story:** on 20 Dec 2026 the team ran the whole story on the live site with two devices (two volunteers claim at once, shelter cuts 20 to 8, route change, deliver 8 and 12, admin shows 20). Result: pass, as reported by the team. The 20-round race test (20 volunteers) was run on DynamoDB Local only.

**Not tested:** a real phone, Safari, Firefox. At browser zoom 200% (a 180 px layout) one screen is a little too wide. Cognito's built-in email has a small daily limit, so judges who sign up may be affected. Screens poll: they update within about 2 seconds (15 when hidden), not in real time. It is an installable web app (Add to Home Screen) and needs internet.

Next steps: donor pledges, notifications, GPS.

## Built with Claude Code
Claude Code wrote and reviewed the code with the team, one stage at a time. A team member merged every change. The Hindi is drafted by Claude Code and needs a teammate's check.

## Tools and libraries (licence)
- boto3 (Apache-2.0); pytest, PyYAML (MIT, tests only)
- React, React DOM, Vite, @vitejs/plugin-react (MIT); TypeScript (Apache-2.0); amazon-cognito-identity-js (Apache-2.0)
- Baloo 2 and Modak fonts, @fontsource (SIL OFL 1.1), self-hosted
- AWS SAM CLI, AWS CLI (Apache-2.0), cfn-lint (MIT-0): deploy and checks, not shipped
- DynamoDB Local: the Amazon DynamoDB Local License Agreement (not open source; personal and limited use with AWS). We run it for tests only; we never ship it.
- Playwright for Python (Apache-2.0, dev-only) and ffmpeg (GPL): browser checks, screenshots, clips
- pip-audit (Apache-2.0), gitleaks (MIT): scans; Node.js test runner (MIT)
