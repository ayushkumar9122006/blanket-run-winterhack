# Run Blanket Run on your own computer (no AWS)

This runs the real app on your Mac: the same Lambda handlers, a real DynamoDB database (DynamoDB Local) and the
website. Nothing touches AWS and no account or password is needed. All shelters and volunteers are invented.

## 1. Install these once

| What | Why | How |
| --- | --- | --- |
| **Python 3.12 or newer** | runs `scripts/local.py` | https://www.python.org/downloads/ or `brew install python@3.12` |
| **boto3** (the only Python package) | talks to the database | `python3 -m pip install boto3` |
| **Node.js 20.19 or newer** (22 is fine) | builds the website | https://nodejs.org (LTS) or `brew install node` |
| **Docker Desktop** *or* **Java 17 or newer** | runs DynamoDB Local | https://www.docker.com/products/docker-desktop/ (open it and wait until it says it is running), or `brew install openjdk@17` |

You need Docker **or** Java, not both. If something is missing, `scripts/local.py` says what and how to install it.
Homebrew is the Mac tool at https://brew.sh (the `brew` commands above need it).

## 2. Start

```bash
python3 scripts/local.py
```

The first run downloads DynamoDB Local and the website's packages and builds the website, so give it a few
minutes. It then prints two addresses. Open the first one in your browser, and **Pick a demo user**:

| Person | Use it to |
| --- | --- |
| Demo Volunteer One, Demo Volunteer Two | claim a load and deliver it |
| Lantern House, Asha Night Shelter, Riverside Warm Home | ask for blankets, cut the need |
| Demo Keeper | add stock, make loads, confirm returns |
| Demo Admin | approvals, totals, reassign |

Press `Ctrl+C` to stop. Data is kept in memory, so stopping also clears it, and the next start begins fresh.

## 3. Two phones on the same Wi-Fi

Open the second address the script printed, for example `http://192.168.1.23:8080`, on each phone. It is plain
`http`, on purpose, so the browser may say "not secure". That is fine for a demo on your own Wi-Fi. If a phone
cannot open it, check that it is on the same Wi-Fi (not guest or mobile data) and allow incoming connections for
Python if macOS asks. Only the app's port (8080) is open to the Wi-Fi. DynamoDB Local listens on your
computer only.

## 4. Play the demo story

1. On phone A sign in as **Demo Volunteer One**, on phone B as **Demo Volunteer Two**. Both tap the 20 blankets.
   One wins, the other is told it is taken.
2. The winner picks up the load. Open **Lantern House** on a laptop tab, and cut the need from 20 to 8.
3. The winner sees "Your route changed": 8 at Lantern House, 12 offered to Asha Night Shelter. Accept it, then
   deliver both. **Demo Admin** shows 8 + 12 = 20.

## 5. Start again: `--reset`

```bash
python3 scripts/local.py --reset
```

Puts the demo back to the start: one load of 20, Lantern House needs 20 tonight, Asha needs 12. It also removes every
organisation that is not a demo one, and lets volunteers apply again.

## Good to know

- Other options: `--port 9000` (app), `--db-port 8001` (database), `--rebuild` (build the website again).
  The website rebuilds by itself when its files change.
- If DynamoDB Local is already running on port 8000, the script uses it, but only if it listens on this computer
  only. If it is open to the Wi-Fi the script stops and tells you how to restart it. Start it like this:
  `docker run -d --rm -p 127.0.0.1:8000:8000 amazon/dynamodb-local`
- The sweeper (releases claims nobody picked up, and offers that timed out) runs in the background every minute.
- The demo user list and the `local:` sign-in exist only in this local build
  (`frontend/dist-local`, ignored by git). The website that goes to AWS (`npm run build`, folder `dist`) does not
  contain them, and the Lambda code does not know about them. Tests check both.
- Tests: `cd backend && pip install -r requirements-dev.txt && python -m pytest -q` (needs DynamoDB Local on
  `127.0.0.1:8000`), and `cd frontend && npm test`.
