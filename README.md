# Blanket Run

Blanket Run helps volunteers move donated blankets and jackets from collection points to the shelters that asked
for them, and keeps the counts correct when two volunteers claim the same load or a shelter changes its need.

**Live app:** https://blanket-run-winterhack.amplify.app

**Demo video:** https://youtu.be/hVtltE7Lqo8 

> Prototype for Winter Hacks 2026 (WeMakeDevs x AWS Builder Center). All names, shelters and volunteers are
> simulated. There are no real users, deliveries or measured shortages.

## Try it in 2 minutes
1. Open the live app.
2. Choose a card (Volunteer, Shelter, Collection point or Admin).
3. Sign in with one of these demo accounts.

| Role | Card to choose | Email | What to try |
| --- | --- | --- | --- |
| Volunteer | Volunteer | `demo.volunteer1@example.com`, `demo.volunteer2@example.com` | Claim the load of 20. Open it on two devices at once: only one wins. |
| Shelter | Shelter | `demo.lantern@example.com`, `demo.asha@example.com`, `demo.riverside@example.com` | Change or cancel what the shelter needs. Add a request. |
| Collection point | Collection point | `demo.keeper@example.com` | Record donated items, make a load, confirm returns. |
| Admin | Admin | `demo.admin@example.com` | See totals and history. Approve applications. |

**Password for all demo accounts:** `Snow71af6ccd6c8Run`

You can also create your own volunteer account with your own email (Cognito sends a code; its free email has a
small daily limit).

### A 6-step story
1. Sign in as volunteer 1 on one device and volunteer 2 on another. Both try to claim the load of 20. Only one wins; the other is told it is taken.
2. Sign in as Lantern House (shelter) and cut its need from 20 to 8.
3. The winning volunteer sees the "Your route changed" card and accepts it.
4. The volunteer delivers 8 to Lantern House, then the other 12 to the next shelter.
5. Sign in as admin: the dashboard shows 20 delivered.
6. Sign in as the collection point and add new stock.

All names, shelters and volunteers are simulated. Other visitors use the same demo data, so the numbers may
differ; the team resets it.

## What it looks like
All three pictures are simulated data. The start page is the built site with dummy sign-in settings (nothing is
sent to AWS). The other two are from local mode (`python3 scripts/local.py`).

| Start page | Volunteer: "Your route changed" | Admin after the story: 20 delivered |
| --- | --- | --- |
| ![Start page with four cards](docs/img/start-page.png) | ![Volunteer screen: Lantern House cut its need from 20 to 8](docs/img/volunteer-route-changed.png) | ![Admin dashboard: 20 delivered](docs/img/admin-dashboard.png) |

## How it works
```mermaid
flowchart LR
  B["Browser (React app)"] -->|"static files"| AM["Amplify Hosting"]
  B -->|"sign in"| CG["Cognito"]
  B -->|"HTTPS + token"| AG["API Gateway HTTP API<br/>(JWT authorizer)"]
  AG --> L["8 Lambda functions<br/>(Python 3.12, arm64)"]
  L --> D[("8 DynamoDB tables")]
  S["EventBridge Scheduler<br/>(every 5 minutes)"] --> SW["sweeper Lambda"]
  SW --> D
  L -. logs .-> CW["CloudWatch<br/>(logs, one alarm)"]
```
- **One transaction per claim.** A claim is one DynamoDB transaction with version conditions, so two volunteers cannot both win.
- **Two equations always hold.** Load: size = delivered + assigned + unassigned + returned. Request: needed = delivered + reserved + open.
- **The server decides.** Role, status and ownership are checked on every call. The browser is never trusted.
- **Strict security policy (CSP).** No outside scripts. On the live site the policy is in a `<meta>` tag.
- **Updates within about 2 seconds.** The screens ask for fresh data every 2 seconds (15 seconds when the page is hidden). It is polling, not real time.

Everything except Amplify Hosting is defined in `template.yaml` (AWS SAM) and deployed to ap-south-1.

## What we tested and what we did not
- **Tested locally:** 198 backend tests on DynamoDB Local (no mocks, including the claim race), 90 frontend tests, and browser checks in Chromium (`scripts/check_api.py`, `check_ui.py`, `check_back.py`, `check_refresh.py`).
- **Live:** a team member checked the stack, the seed data, the demo volunteer's load of 20, a new volunteer's own-email sign-up and the security tags. The backend was redeployed on 20 Dec 2026.
- **Live full story:** on 20 Dec 2026 the team ran the whole story on the live site with two devices (two volunteers claim at once, shelter cuts 20 to 8, route change, deliver 8 and 12, admin shows 20). Result: pass, as reported by the team. The 20-round race test (20 volunteers) was run on DynamoDB Local only.
- **Not tested:** a real phone, Safari, Firefox.
- **Known limits:** Amplify cannot send X-Frame-Options, frame-ancestors or Permissions-Policy for a static site. Cognito's built-in email has a small daily limit. No donor accounts, notifications or GPS yet. The Hindi text was drafted by Claude Code and still needs a teammate's check.

Details: `WRITEUP.md` and `docs/SECURITY.md`.

## Run it on your own computer
No AWS and no account needed. You need Python 3.12, `boto3`, Node.js, and Docker or Java (see [docs/LOCAL.md](docs/LOCAL.md)).

```bash
git clone https://github.com/ayushkumar9122006/blanket-run-winterhack.git
cd blanket-run-winterhack
python3 scripts/local.py
```

It opens the site at `http://localhost:8080` with a picker of invented demo users.

## More
- [WRITEUP.md](WRITEUP.md): the write-up, with every library and its licence
- [PLAN.md](PLAN.md): what we build and the rules
- [docs/API.md](docs/API.md): the API contract
- [docs/DEPLOY.md](docs/DEPLOY.md): AWS deploy steps
- [docs/SECURITY.md](docs/SECURITY.md): security checks and real results
- [docs/PROGRESS.md](docs/PROGRESS.md): the full stage list

Built in stages 0 to 8c, see [docs/PROGRESS.md](docs/PROGRESS.md).

## Licence
MIT. See [LICENSE](LICENSE).
