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
- `docs/DEPLOY.md`: AWS deploy commands (added in Stage 2).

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
docker run -d -p 8000:8000 amazon/dynamodb-local
```

```bash
cd backend && pip install -r requirements-dev.txt && python -m pytest -q
```

The rules live in `backend/src/core` (`rules.py`, `matching.py`, `ledger.py`) as plain functions with no
Lambda handlers. Libraries so far: boto3 (Apache-2.0), pytest (MIT, tests only).
Frontend and deploy steps come in Stage 2.

## Progress
- [x] Stage 0. Contract: repo layout, `docs/API.md`, README, `.gitignore`, LICENSE
- [x] Stage 1. Core rules: matching, claim, pickup, deliver, reduce, split and return, as functions with tests
- [ ] Stage 2. Live skeleton: `template.yaml`, sign-in, `GET /me`, seeded data, `docs/DEPLOY.md`
- [ ] Stage 3. Organisations, stock and requests
- [ ] Stage 4. Volunteer run
- [ ] Stage 5. Mid-route changes
- [ ] Stage 6. Admin and polish
- [ ] Stage 7. Security pass
- [ ] Stage 8. Submit

## Licence
MIT. See `LICENSE`.
