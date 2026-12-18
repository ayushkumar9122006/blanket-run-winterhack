# Blanket Run API (v0 contract)

The rules behind each call are in `PLAN.md` §3. This file only says how to call the API.

## Basics

- Base URL: `VITE_API_URL` (a stack output). JSON in and out, `snake_case` names.
- Every call needs `Authorization: Bearer <Cognito access token>`.
- Every `POST`, `PATCH` and `DELETE` needs an `Idempotency-Key` header (a UUID made by the browser).
  If the same user sends the same key again, nothing changes and the reply is the current state.
- The server takes role, status and owner from the token and the database, never from the body.
  Any unknown field in a body gives 400.
- Times are ISO 8601 in UTC, for example `2026-12-18T10:30:00Z`.
- Item and size: `blanket` uses `single` or `double`. `jacket` uses `child`, `S`, `M`, `L` or `XL`. Only a
  request may use the size `any`. Every quantity is a whole number from 1 to 500.
- Sizes match exactly, or the request size is `any`.
- A list, object or any non-text value sent as `type`, `area`, `item`, `size_label`, `urgency` or `status`
  gives 400 `INVALID`, never 500.
- Matching only uses requests whose organisation is `APPROVED` when the claim is made. A stop that is already
  in transit is not changed when its shelter is later suspended.
- Active screens poll every 5 seconds. There are no WebSockets.

## Errors

```json
{"error": {"code": "ALREADY_CLAIMED", "message": "Another volunteer claimed this load. Pick another one.", "current": {}}}
```

`current` holds the true state of the item, when there is one. `message` always says what to do next.

| HTTP | Codes |
| --- | --- |
| 400 | `INVALID` (bad, missing or unknown field), `NO_IDEMPOTENCY_KEY` |
| 401 | `NO_TOKEN` |
| 403 | `FORBIDDEN` (wrong role, not yours, org not approved), `SUSPENDED` |
| 404 | `NOT_FOUND` |
| 409 | `ALREADY_CLAIMED`, `ACTIVE_LOAD_EXISTS`, `NOTHING_MATCHES`, `WRONG_STATUS`, `NOT_ENOUGH_STOCK`, `NEED_BELOW_DELIVERED`, `TOO_MANY_STOPS`, `DUPLICATE_ORG`, `ITEMS_IN_TRANSIT`, `HAS_ACTIVE_LOAD` (approving someone who holds a load), `CONFLICT` (still busy after 4 retries) |

## Shapes

One example of each. Lists come back as `{"loads": [...]}`, `{"requests": [...]}` and so on.

**Profile**
```json
{"ref": "u_7f3k2q", "role": "volunteer", "status": "ACTIVE", "display_name": "Asha", "language": "en", "org_id": null}
```
The server also stores `active_load_id` (the volunteer's one active load, or empty); it is not sent to the browser.
`role` is one of `volunteer`, `shelter`, `keeper` or `admin`. `status` is `ACTIVE` or `SUSPENDED`. `language` is `en` or `hi`.

**Org**
```json
{"org_id": "org_k2", "type": "shelter", "name": "Lantern House", "area": "Kankarbagh", "lat": 25.594, "lng": 85.160, "status": "PENDING", "verified_how": null}
```
`type` is `shelter` or `collection_point`. `status` is one of `PENDING`, `APPROVED`, `REJECTED` or `SUSPENDED`.

**Stock row**
```json
{"item": "blanket", "size_label": "double", "qty": 42}
```

**Load**
```json
{"load_id": "ld_91", "point_id": "org_c1", "point_name": "Gandhi Maidan Point", "item": "blanket", "size_label": "double",
 "size": 20, "delivered": 0, "assigned": 20, "unassigned": 0, "returned": 0,
 "status": "IN_TRANSIT", "volunteer_ref": "u_7f3k2q", "return_requested": false, "help_requested": false, "rejected_request_ids": [],
 "claimed_at": "2026-12-18T10:00:00Z", "picked_up_at": "2026-12-18T10:20:00Z", "version": 4, "stops": []}
```
Always `size = delivered + assigned + unassigned + returned`. `assigned` counts PROPOSED and CONFIRMED stops.
`stops` holds Stop objects in route order. `rejected_request_ids` lists requests that are never matched to
this load again automatically (rejected, expired or part-delivered). `help_requested` flags the load to the admin.

**Request**
```json
{"request_id": "rq_33", "org_id": "org_k2", "org_name": "Lantern House", "area": "Kankarbagh", "item": "blanket", "size_label": "any",
 "urgency": "tonight", "needed": 20, "reserved": 12, "delivered": 8, "open": 0, "status": "COVERED",
 "created_at": "2026-12-18T09:00:00Z", "version": 6}
```
Always `needed = delivered + reserved + open`. `urgency` is one of `tonight`, `this_week` or `later`.
`status` is worked out by checking these rules in order:

| Status | When |
| --- | --- |
| CANCELLED | the shelter cancelled it (even if some items were delivered) |
| MET | `delivered = needed` |
| COVERED | `open = 0` |
| PARTLY_COVERED | `reserved + delivered > 0` |
| OPEN | everything else |

**Stop**
```json
{"stop_id": "st_5", "load_id": "ld_91", "request_id": "rq_33", "shelter_name": "Lantern House", "area": "Kankarbagh",
 "lat": 25.594, "lng": 85.160, "qty": 12, "delivered_qty": 0, "status": "PROPOSED", "expires_at": "2026-12-18T10:45:00Z", "version": 1}
```
`status` is one of `PROPOSED`, `CONFIRMED`, `DELIVERED` or `CANCELLED`. `expires_at` is set only on PROPOSED stops.

**Notice**
```json
{"notice_id": "n_12", "type": "ROUTE_CHANGED", "data": {"load_id": "ld_91", "request_id": "rq_33", "stop_id": "st_5", "shelter_name": "Asha Night Shelter", "old_qty": 20, "new_qty": 8, "old_needed": 20, "new_needed": 8, "cancelled": false},
 "read": false, "created_at": "2026-12-18T10:30:00Z"}
```
`type` is one of `ROUTE_CHANGED`, `STOP_PROPOSED`, `PROPOSAL_EXPIRED`, `CLAIM_RELEASED`, `NOTHING_MATCHES`,
`RETURN_CONFIRMED`, `ORG_APPROVED`, `ORG_REJECTED` or `ACCOUNT_SUSPENDED`.

**Audit entry**
```json
{"log_id": "a_x1", "actor_ref": "u_9", "action": "REQUEST_REDUCED", "entity": "request", "entity_id": "rq_33",
 "before": {"needed": 20}, "after": {"needed": 8}, "at": "2026-12-18T10:30:00Z"}
```

## Endpoints

"Returns" means a success code of 200, unless the table says 201 or 204.

### Anyone signed in
| Call | Body | Returns |
| --- | --- | --- |
| `GET /me` | | Profile plus `org` (the person's organisation or application, or null). On first use, it creates a volunteer profile. No other call creates a profile: without one, every other call gives 403 |
| `PATCH /me` | `{"language"}` (`en` or `hi`) | Profile. Only the screen language can change; role, status and name cannot |
| `DELETE /me` | | 204, no body. Volunteers only: others get 403 `FORBIDDEN` ("ask the admin"). Gives 409 `ITEMS_IN_TRANSIT` while the volunteer holds a load (claimed or picked up). Deletes the profile and the Cognito user; the AuditLog keeps only the random `ref` (entry `ACCOUNT_DELETED`). If the profile is already gone it still answers 204 and tries the Cognito delete again, so a failed first try can be repeated |
| `GET /notices` | | `{"notices": [...]}` from the last 7 days, newest first |
| `POST /org-applications` | `{"type", "name", "area"}` | 201 Org (PENDING). The server sets lat and lng from the area (Gandhi Maidan, Kankarbagh, Rajendra Nagar, Boring Road or Danapur). Gives 409 `DUPLICATE_ORG` (same name and area, or this person already applied). The applicant stays an ACTIVE volunteer until an admin approves |

### Keeper (approved collection point)
| Call | Body | Returns |
| --- | --- | --- |
| `GET /stock` | | `{"stock": [...]}` for the keeper's point |
| `POST /stock` | `{"item", "size_label", "add"}` | Stock row. Records donated items |
| `GET /loads?mine=1` | | Loads from the keeper's point |
| `POST /loads` | `{"item", "size_label", "size"}` | 201 Load (AVAILABLE), taken from stock. Gives 409 `NOT_ENOUGH_STOCK` |
| `POST /loads/{id}/confirm-return` | | Load. Stock goes up and `returned` goes up, once |

### Shelter (approved)
| Call | Body | Returns |
| --- | --- | --- |
| `GET /requests` | | The shelter's own requests |
| `POST /requests` | `{"item", "size_label", "urgency", "needed"}` | 201 Request |
| `PATCH /requests/{id}` | `{"needed": n}` or `{"cancel": true}`, never both | Request. `needed` is at least 1 and not below `delivered` |

### Volunteer
| Call | Body | Returns |
| --- | --- | --- |
| `GET /loads` | | AVAILABLE loads that match an open request, each with `match_qty` and `distance_km` |
| `POST /loads/{id}/claim` | | Load with CONFIRMED stops. Gives 409 `ALREADY_CLAIMED`, `ACTIVE_LOAD_EXISTS` (the profile's `active_load_id` is already set) or `NOTHING_MATCHES` |
| `POST /loads/{id}/release` | | Load (AVAILABLE). Only before pickup |
| `POST /loads/{id}/pickup` | | Load (IN_TRANSIT) |
| `POST /loads/{id}/hold` | `{"help"?: true}` | Load. Keeps `unassigned` items safely. `help` flags the load to the admin |
| `POST /loads/{id}/return` | | Load with `return_requested: true` |
| `GET /my-runs` | | `{"active": Load (with `stops`) or null, "past": [Load, up to 10 finished loads]}` |
| `POST /stops/{id}/accept` | | Load. The PROPOSED stop becomes CONFIRMED |
| `POST /stops/{id}/reject` | | Load. Works on a PROPOSED stop, or on a CONFIRMED stop after pickup. The quantity becomes `unassigned`, the reservation is freed, the request is added to `rejected_request_ids`, and the next match is offered |
| `POST /stops/{id}/deliver` | `{"qty"}` | Load. A part delivery sends the remainder to `unassigned`, frees the rest of the reservation, adds the request to `rejected_request_ids`, and offers the remainder elsewhere |

### Admin
| Call | Body | Returns |
| --- | --- | --- |
| `GET /dashboard` | | `{"totals": {"delivered", "on_the_road", "still_needed"}, "pending_orgs", "loads_needing_help": [...]}` |
| `GET /audit?entity_id=&limit=50&next=` | | `{"entries": [...], "next"}` |
| `GET /orgs?status=PENDING` | | `{"orgs": [...]}` |
| `PATCH /orgs/{id}` | `{"status", "verified_how"?}` | Org. Allowed: PENDING to APPROVED or REJECTED, APPROVED to SUSPENDED, SUSPENDED to APPROVED. Approving sets the applicant's role and `org_id` in the same transaction (409 `HAS_ACTIVE_LOAD` if they hold a load). Suspending blocks its members |
| `PATCH /users/{ref}/status` | `{"status": "ACTIVE" or "SUSPENDED"}` | Profile. An admin cannot change their own account (403). No call can make an admin |
| `POST /loads/{id}/reassign` | `{"request_id", "qty"}` | Load with a new PROPOSED stop. See `PLAN.md`, "Admin reassign" |
