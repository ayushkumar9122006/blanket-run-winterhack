# Blanket Run: build plan

Winter Hacks 2026 (WeMakeDevs x AWS Builder Center). Team of three.
Feature freeze: Friday 18 December, 9 pm IST. Submit: Saturday 19 December, 6 pm IST.

## 1. What we are building

Blanket Run helps a volunteer group move donated blankets and jackets from collection points to
shelters that asked for them.

The hard part, in the organisers' words, is keeping stock accurate when two volunteers claim the same
bundle or a shelter's needs change mid-route. We solve both, and the second is our main strength.

**Demo story.** A shelter in Patna needs 20 blankets. Two volunteers claim the same load and only one
wins. While she is driving, the shelter cuts its need to 8. The app proposes 8 there and 12 at the next
shelter. She accepts, delivers both, and the ledger shows 8 + 12 = 20.

**Judging criteria:** idea and impact, built on AWS, design and usability, execution, demo video.
Judges see only the submission, and a feature missing from the video does not count.

## 2. Users

| Role | Main job | How the account is made |
| --- | --- | --- |
| Volunteer | Claim, pick up, deliver | Signs up with email |
| Shelter | Ask for items, reduce or cancel | Applies, then an admin approves |
| Collection point keeper | Record stock, make loads, confirm returns | Applies, then an admin approves |
| Admin | Approve, suspend, watch totals, help stuck loads | Script only, never through the app |

## 3. Core rules

### Words
- **Load:** a bundle of one item type and size, for example 20 double blankets.
- **Request:** what a shelter needs.
- **Stop:** part of a load promised to one request.

### Two equations that must always be true
- Load: `size = delivered + assigned + unassigned + returned`
- Request: `needed = delivered + reserved + open`

Every test that writes data checks both at the end. No quantity may become negative.

### Load status
| Status | Meaning | Can become |
| --- | --- | --- |
| AVAILABLE | On the shelf at the collection point | CLAIMED |
| CLAIMED | One volunteer has it, not picked up yet | AVAILABLE, IN_TRANSIT |
| IN_TRANSIT | Physically with the volunteer | CLOSED |
| CLOSED | Every item delivered or returned | nothing |

A load may go back to AVAILABLE only before pickup. After pickup, items stay with the volunteer until
they are delivered or a keeper confirms their return.

### Stop status
PROPOSED (waiting for the volunteer), CONFIRMED, DELIVERED, CANCELLED.

### Matching
1. Same item type and compatible size. A request with size `any` accepts every size.
2. Higher urgency first: `tonight`, then `this_week`, then `later`.
3. Shorter straight-line distance (haversine, fixed coordinates).
4. Older request first.

Fill the first request, then the next, up to three active stops per load. Before pickup, measure distance
from the collection point. After pickup, measure from the shelter of the affected stop.

### Claim
One DynamoDB transaction: load AVAILABLE to CLAIMED, need reserved on each matched request, stops
created as CONFIRMED, audit entry written. If less than the full load is matched, the rest goes back to
stock and the load size shrinks in the same transaction. If nothing matches, the claim is refused.

- A claim not picked up within 90 minutes is released by the sweeper.
- A volunteer may hold one active load at a time. The claim transaction sets `active_load_id` on the
  volunteer's profile, with the condition that it is empty. Release (by the volunteer or the sweeper) and
  closing the load clear it in the same transaction. So two claims by one volunteer can never both win.
- Requests in a load's `rejected_request_ids` are never matched to that load again automatically.

### When a shelter reduces or cancels
The new need cannot be lower than what is already delivered. Free the extra quantity in this order:
open need, PROPOSED stops, CONFIRMED stops not picked up, then stops in transit (newest first).

| Case | What happens |
| --- | --- |
| Before pickup | Cut or cancel the stop, re-match automatically (new stops are CONFIRMED), notify the volunteer. If a stop is left, unmatched items go back to stock and the load shrinks. If no stop is left, the load becomes AVAILABLE with all its items and the claim is released |
| After pickup | Load stays IN_TRANSIT. Freed items become `unassigned`. New stops are PROPOSED for them |
| Need reduced, not cancelled | The stop stays for what is still needed. Only the extra is re-matched |
| New stop proposed | Need is reserved for 15 minutes. The volunteer must accept |
| Volunteer rejects, or 15 minutes pass | Reservation is freed. Offer the next match, never the same request again for this load (it goes into `rejected_request_ids`) |
| Volunteer rejects a CONFIRMED stop after pickup | Same as above: the stop is cancelled, its quantity becomes `unassigned`, the reservation is freed, and it is matched again. Before pickup, use release instead |
| Nothing matches | Volunteer chooses to hold safely or return to the collection point, or asks the admin |
| Held items and a new request arrives | Match held items before loads on the shelf |
| Return | Items stay `unassigned` with `return_requested` until the keeper confirms. Then stock goes up and `returned` goes up |
| Part of a stop is handed over | Record the delivered part. The remainder becomes `unassigned` and is matched again. The stop's remaining reservation is freed, so that request's need is open again, but that request goes into `rejected_request_ids` and is not offered to this load again. Delivered items are never reassigned |
| Delivery and cancellation at the same moment | Version conditions let one win. The other gets 409 and the true state |

Freeing and re-matching are two transactions. If the second fails, items are safely `unassigned` and the
sweeper tries again.

Reduce and cancel both use `PATCH /requests/{id}`, with either `{"needed": n}` or `{"cancel": true}`:
- `needed` must be at least 1 and not below `delivered`. Use cancel for zero.
- A cancelled request has status CANCELLED even if some items were delivered. Check CANCELLED before MET.
- The audit entry keeps the old `needed` value.

### Admin reassign
`POST /loads/{id}/reassign` with `{"request_id": "...", "qty": 12}`. It never moves a load to another
volunteer, because the items are physically with the first one.
- Only for IN_TRANSIT loads, and only for `unassigned` quantity with no return requested.
- `qty` must fit the request's open need, and the item and size must match.
- It creates a PROPOSED stop with the normal 15-minute limit. The volunteer must still accept.
- The admin may pick a request the volunteer rejected before.
- The limit of three active stops still applies. An audit entry is written.

### Transaction rules
- Use `TransactWriteItems` with conditions on status and `version`. Never target one item twice in a
  transaction.
- Two claims can fail with `TransactionConflict` as well as `ConditionalCheckFailed`. The AWS SDK does not
  retry these. Retry a conflict up to 4 times with a short random wait, re-read the data each time, then
  return 409.
- Indexes lag behind tables. Use them to find candidates, then check with consistent reads or conditions.
- Every write needs an `Idempotency-Key` header. Derive the AuditLog id from the user and that key, and
  put it with `attribute_not_exists`. A repeated key returns the current state and changes nothing.

## 4. Data (DynamoDB, on-demand, encrypted)

| Table | Key | Main fields |
| --- | --- | --- |
| Profiles | `user_id` (Cognito sub) | `ref` (random id), role, status, display_name, language, org_id, active_load_id |
| Organisations | `org_id` | type, name, area, lat, lng, status, verified_how, applicant_ref |
| Stock | `point_id`, `item_size` | qty, version |
| Loads | `load_id` | point_id, item, size_label, size, delivered, assigned, unassigned, returned, status, volunteer_ref, return_requested, help_requested, rejected_request_ids, stop_ids, claimed_at, picked_up_at, version |
| Requests | `request_id` | org_id, item, size_label, urgency, needed, reserved, delivered, status, cancelled, stop_ids, created_at, version |
| Stops | `stop_id` | load_id, request_id, qty, delivered_qty, status, expires_at, version |
| Notices | `user_ref`, `notice_id` | type, data, read, ttl (7 days) |
| AuditLog | `log_id` | actor_ref, action, entity, entity_id, before, after, at |

- All history uses the random `ref`, never the Cognito id or email. Deleting an account deletes the profile
  and the Cognito user, so the history can no longer be linked to a person. Deletion is refused while the
  user still has items in transit.
- Duplicate organisations: also write a key item made from the normalised name and area, with
  `attribute_not_exists`.
- Loads keep a copy of the point's name and coordinates, and requests a copy of the shelter's, so matching
  needs no extra reads. `stop_ids` lists every stop of a load or request, so stops are read consistently.
- Indexes: Profiles `by_ref` (ref), Requests `by_item` (item, created_at), Loads `by_status` (status, load_id).
- Request status shown to users: OPEN, PARTLY_COVERED, COVERED, MET, CANCELLED.
- Items: blanket (single, double), jacket (child, S, M, L, XL), or `any` in a request. Quantity 1 to 500.

## 5. API

| Who | Endpoints |
| --- | --- |
| Anyone signed in | `GET /me`, `PATCH /me`, `DELETE /me`, `GET /notices`, `POST /org-applications` |
| Keeper | `GET /stock`, `POST /stock`, `GET /loads?mine=1`, `POST /loads`, `POST /loads/{id}/confirm-return` |
| Shelter | `GET /requests`, `POST /requests`, `PATCH /requests/{id}` |
| Volunteer | `GET /loads`, `POST /loads/{id}/claim`, `/release`, `/pickup`, `/hold`, `/return`, `GET /my-runs` |
| Volunteer | `POST /stops/{id}/accept`, `/reject`, `/deliver` |
| Admin | `GET /dashboard`, `GET /audit`, `GET /orgs`, `PATCH /orgs/{id}`, `PATCH /users/{ref}/status`, `POST /loads/{id}/reassign` |

- `GET /me` creates a volunteer profile on first use. It never accepts a role from the browser.
- `GET /loads` shows volunteers only loads that match an open request.
- Errors: `{"error": {"code": "ALREADY_CLAIMED", "message": "..."}}`. Codes: 400 invalid, 401 no token,
  403 not allowed, 404 not found, 409 conflict.
- The frontend refreshes active screens every 5 seconds. No WebSockets.

## 6. AWS

```
Browser -> Amplify Hosting (React)
        -> Cognito (sign-in)
        -> API Gateway HTTP API (checks the token)
             -> Lambda (one function per area, one IAM role each) -> DynamoDB
EventBridge Scheduler (every 5 minutes) -> sweeper Lambda
CloudWatch: logs and one error alarm      AWS Budgets: alert at USD 10
```

- Lambda functions: me, orgs, stock, requests, loads, stops, admin, sweeper. They share `backend/src`.
- The sweeper releases old claims, expires old proposals, retries unmatched items, and flags loads in
  transit for more than 4 hours to the admin. It never releases a picked-up load.
- Access tokens last 15 minutes. CORS allows only the Amplify address, passed as a template parameter,
  plus localhost during development.
- Outputs: API address, user pool id, app client id. The frontend reads them from `VITE_` variables.

## 7. Security tests that must pass

| Test | Expected |
| --- | --- |
| Call the API with no token | 401 |
| Sign up and send role `admin` | Still a volunteer |
| Pending shelter posts a request | 403 |
| Shelter A edits shelter B's request | 403 |
| Volunteer opens the dashboard | 403 |
| Shelter claims a load | 403 |
| Suspended user with a live session makes a call | 403 |
| Same organisation applies twice | 409 |
| Negative, zero, text or huge quantity; unknown field | 400 |

Also: least-privilege IAM per function, only `GetItem` and `PutItem` on AuditLog for the app (GetItem finds repeated idempotency keys), never
`UpdateItem` or `DeleteItem`, security headers and CSP
from Amplify (`customHttp.yml`), no names, emails or tokens in logs, secret scan, `npm audit`, `pip-audit`.

Say it accurately: HTTP API throttling covers the API or a route, not each user. Cognito's built-in email
is limited to 50 messages a day, so demo accounts are created by script.

## 8. Behaviour tests that must pass

1. 20 volunteers claim one load at once: one 200, nineteen 409, one set of stops. Repeat 20 times.
2. Two loads race for the last open need: it is never promised twice.
3. Need drops 20 to 8 in transit: 8 stay, 12 are proposed elsewhere, both equations hold.
4. The next shelter needs only 5: the split continues to a third shelter.
5. Nothing matches: hold, then return, then the keeper confirms and stock goes up once.
6. Reject and expiry free the reservation, and the same request is not offered again.
7. Delivery races cancellation: one wins, nothing is counted twice.
8. The same deliver call sent twice counts once.
9. The sweeper releases an old CLAIMED load and never an IN_TRANSIT one.
10. 200 random actions in a row: both equations hold after every step.

## 9. Screens

Phone first. One main button per screen. Plain words, in English and Hindi. Every error says what to do next.

- **Sign in / sign up.** A link for "We are a shelter or collection point" opens the application form.
- **Volunteer:** loads near a need, then "My run" with stops in order, and a clear card when the route
  changes: what changed, the new stops, Accept or Can't do this.
- **Shelter:** my requests with progress, new request, reduce or cancel.
- **Keeper:** stock, make a load, confirm returns.
- **Admin:** waiting approvals, totals (delivered, on the road, still needed), loads needing help, audit.

**Load ledger:** one bar split into delivered, on the way, not assigned and returned, with numbers. It appears
on My run and on the admin page, and it is the picture people should remember from the video.

Accessibility: readable contrast, large touch targets, labels on every field, meaning never by colour alone.

## 10. Demo data

Invented names in real Patna areas. Coordinates are approximate area centres and must be checked on a map:
Gandhi Maidan 25.617, 85.145; Kankarbagh 25.594, 85.160; Rajendra Nagar 25.603, 85.165;
Boring Road 25.615, 85.115; Danapur 25.630, 85.045.

- `scripts/seed.py --reset` returns the deployed app to the start of the demo story. It creates demo users and
  asks for their password at run time.
- `scripts/race.py` sends two claims at the same moment to the live API and prints both results.
- The footer says: "Prototype with simulated shelters and volunteers."

## 11. Stages

| Stage | Result | Done when | AWS | By (IST) |
| --- | --- | --- | --- | --- |
| 0. Contract | Repo layout, `docs/API.md`, README, `.gitignore`, LICENSE | All three agree on the API | No | Thu evening |
| 1. Core rules | Matching, claim, pickup, deliver, reduce, split, return, as functions with tests | Section 8 passes on DynamoDB Local | No | Thu night |
| 2. Live skeleton | `template.yaml`, sign-in, `GET /me`, seeded data on a React page, `docs/DEPLOY.md` | The public link works on a phone | Yes | Thu late night |
| 3. Organisations, stock, requests | Apply, approve, suspend; keeper and shelter screens | Pending is blocked, approved works | Yes | Fri 11 am |
| 4. Volunteer run | Load list, claim, pickup, deliver, conflict message | Two phones race, one wins | Yes | Fri 2 pm |
| 5. Mid-route changes | Route change card, split, hold, return, notices, sweeper | 20 to 8 works on the live site | Yes | Fri 5 pm |
| 6. Admin and polish | Dashboard, ledger, audit, Hindi, demo data | An outsider claims a load without help | Yes | Fri 7:30 pm |
| 7. Security pass | Section 7 on the live site, scans, checklist | Full demo works three times in a row | Yes | Fri 9 pm |
| 8. Submit | WRITEUP.md, diagram, video, form | Links open signed out | No | Sat 6 pm |

**If we run late, cut in this order:** audit screen, Hindi on admin pages, account deletion screen,
organisation application form (the admin creates organisations instead).
**Never cut:** the claim race, the mid-route split, roles, the security tests.

**Not building:** SMS, email alerts, live GPS, payments, donor accounts, document uploads, AI features.
**Only if early:** map view, handoff code at delivery.
