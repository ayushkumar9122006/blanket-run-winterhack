"""Blanket Run business rules as plain functions (PLAN.md section 3).

Every write takes an `actor` (who is calling, as the server knows it) and an idempotency `key`.
Each write is one DynamoDB transaction with conditions on status and version, retried by db.run.
Freeing items and matching them again are two transactions: if the second one fails, the items
are safely `unassigned` and the sweeper tries again.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from boto3.dynamodb.conditions import Key

from . import ledger, matching
from .db import Tx, audit_id, batch_get, get, plain, query_index, run
from .errors import RuleError, StaleRead

log = logging.getLogger(__name__)

ITEMS = {"blanket": ("single", "double"), "jacket": ("child", "S", "M", "L", "XL")}
URGENCIES = ("tonight", "this_week", "later")
MAX_QTY = 500
STOP_LIMIT = 3
ACTIVE = ("PROPOSED", "CONFIRMED")
CLAIM_TIMEOUT = timedelta(minutes=90)
PROPOSAL_TIMEOUT = timedelta(minutes=15)
STUCK_AFTER = timedelta(hours=4)
NOTICE_LIFETIME = timedelta(days=7)


@dataclass(frozen=True)
class Actor:
    user_id: str
    ref: str
    role: str
    org_id: str | None = None


SYSTEM = Actor("system", "system", "system")


# ---------- small helpers ----------

def utcnow():
    return datetime.now(timezone.utc)


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def new_id(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def check_qty(value, field):
    if type(value) is not int or not 1 <= value <= MAX_QTY:
        raise RuleError("INVALID", f"{field} must be a whole number from 1 to {MAX_QTY}.")


def is_one_of(value, allowed):
    """True only for a real string in `allowed`. A list or object is refused, never looked up (that was a 500)."""
    return type(value) is str and value in allowed


def check_item(item, size_label, allow_any=False):
    if not is_one_of(item, ITEMS):
        raise RuleError("INVALID", "Item must be blanket or jacket.")
    sizes = ITEMS[item]
    if not is_one_of(size_label, sizes) and not (allow_any and size_label == "any"):
        raise RuleError("INVALID", f"Size for {item} must be one of: {', '.join(sizes)}.")


def must_get(db, table, what, **key):
    item = get(db, table, **key)
    if item is None:
        raise RuleError("NOT_FOUND", f"This {what} does not exist. Refresh the page.")
    return item


def require_role(actor, *roles):
    if actor.role not in roles:
        raise RuleError("FORBIDDEN", "Your account cannot do this.")


def require_org(db, actor, org_type):
    org = get(db, "Organisations", org_id=actor.org_id) if actor.org_id else None
    if not org or org["type"] != org_type or org["status"] != "APPROVED":
        raise RuleError("FORBIDDEN", "Your organisation is not approved, or it is suspended. Contact the admin.")
    return org


def require_owner(actor, load):
    if actor is not SYSTEM and load.get("volunteer_ref") != actor.ref:
        raise RuleError("FORBIDDEN", "This is not your load.")


def wrong_status(message, current=None):
    return RuleError("WRONG_STATUS", message, current)


def load_actor(db, user_id):
    """The server's view of the caller. Never built from anything the browser sends."""
    profile = get(db, "Profiles", user_id=user_id)
    if profile is None:
        raise RuleError("FORBIDDEN", "Sign in again to create your profile.")
    if profile["status"] == "SUSPENDED":
        raise RuleError("SUSPENDED", "Your account is suspended. Contact the admin.")
    return Actor(user_id, profile["ref"], profile["role"], profile.get("org_id"))


PUBLIC_PROFILE_FIELDS = ("ref", "role", "status", "display_name", "language", "org_id")
ORG_TYPES = {"shelter": "shelter", "collection_point": "keeper"}  # organisation type -> role of its member
# Fixed area centres (PLAN.md section 10). The server picks the coordinates, never the browser.
AREAS = {
    "Gandhi Maidan": (25.617, 85.145), "Kankarbagh": (25.594, 85.160), "Rajendra Nagar": (25.603, 85.165),
    "Boring Road": (25.615, 85.115), "Danapur": (25.630, 85.045),
}
ORG_KEY_PREFIX = "key#"  # marker items in Organisations that stop the same name and area applying twice
ORG_STATUSES = ("PENDING", "APPROVED", "REJECTED", "SUSPENDED")
ORG_TRANSITIONS = {  # (from, to) pairs an admin may make
    ("PENDING", "APPROVED"), ("PENDING", "REJECTED"), ("APPROVED", "SUSPENDED"), ("SUSPENDED", "APPROVED"),
}


def get_or_create_profile(db, user_id):
    """First sign-in makes a volunteer. The role is never taken from the caller."""
    profile = get(db, "Profiles", user_id=user_id)
    if profile is None:
        profile = {"user_id": user_id, "ref": new_id("u"), "role": "volunteer", "status": "ACTIVE",
                   "display_name": "Volunteer", "language": "en"}
        try:
            db.table("Profiles").put_item(Item=profile, ConditionExpression="attribute_not_exists(user_id)")
        except db.client.exceptions.ConditionalCheckFailedException:
            profile = get(db, "Profiles", user_id=user_id)  # two first calls at once: the other one won
    if profile["status"] == "SUSPENDED":
        raise RuleError("SUSPENDED", "Your account is suspended. Contact the admin.")
    return profile


def existing_profile(db, user_id):
    """The caller's profile, never created here: only GET /me makes a profile, so a deleted account stays deleted."""
    profile = get(db, "Profiles", user_id=user_id)
    if profile is None:
        raise RuleError("FORBIDDEN", "This account does not exist. Sign in again.")
    if profile["status"] == "SUSPENDED":
        raise RuleError("SUSPENDED", "Your account is suspended. Contact the admin.")
    return profile


def delete_account(db, user_id, key, now=None):
    """DELETE /me. Only an active volunteer with no load may delete their own account. Their profile goes, and with
    it the only link between the random ref and the Cognito id, so the history (refs only) no longer points to a
    person. Returns True if a profile was deleted, False if it was already gone (the caller still removes the
    Cognito user, so a failed first try can be repeated)."""
    now = now or utcnow()
    if not key:
        raise RuleError("NO_IDEMPOTENCY_KEY", "Send an Idempotency-Key header with every change.")
    profile = get(db, "Profiles", user_id=user_id)
    if profile is None:
        return False
    actor = Actor(user_id, profile["ref"], profile["role"], profile.get("org_id"))
    log_id = idempotent_id(actor, key)

    def build(log_id):
        current = get(db, "Profiles", user_id=user_id)
        if current is None:
            return None
        if current["status"] == "SUSPENDED":
            raise RuleError("SUSPENDED", "Your account is suspended. Contact the admin.")
        if current["role"] != "volunteer":
            raise RuleError("FORBIDDEN", "Ask the admin to delete your account.")
        if current.get("active_load_id"):
            raise RuleError("ITEMS_IN_TRANSIT", "You still have a load. Deliver it, return it or release it first.")
        tx = Tx(db)
        # The condition repeats the checks, so a claim made after our read makes this fail and be read again.
        tx.delete("Profiles", {"user_id": user_id}, "#r = :vol AND #st = :active AND attribute_not_exists(#a)",
                  {"#r": "role", "#st": "status", "#a": "active_load_id"}, {":vol": "volunteer", ":active": "ACTIVE"})
        add_audit(tx, log_id, actor, "ACCOUNT_DELETED", "user", current["ref"], {"role": "volunteer"}, {}, now)
        return tx

    run(db, log_id, build, lambda: None)
    return True


LANGUAGES = ("en", "hi")


def set_language(db, user_id, language):
    """PATCH /me: the person's own screen language. Nothing else on the profile can be changed here."""
    if not is_one_of(language, LANGUAGES):
        raise RuleError("INVALID", "Language must be en or hi.")
    profile = existing_profile(db, user_id)
    db.table("Profiles").update_item(
        Key={"user_id": user_id}, UpdateExpression="SET #l = :l", ConditionExpression="attribute_exists(user_id)",
        ExpressionAttributeNames={"#l": "language"}, ExpressionAttributeValues={":l": language})
    return profile_with_org(db, {**profile, "language": language})


def public_profile(profile):
    """What the browser may see. active_load_id and user_id stay on the server."""
    return {field: profile.get(field) for field in PUBLIC_PROFILE_FIELDS}


def profile_with_org(db, profile):
    """The public profile plus the person's organisation or application, so screens can say what is waiting."""
    shown = public_profile(profile)
    org_id = profile.get("org_id") or profile.get("application_org_id")
    org = get(db, "Organisations", org_id=org_id) if org_id else None
    shown["org"] = org_view(org) if org else None
    return shown


def open_loads_with_matches(db):
    """AVAILABLE loads that match an open request, each with match_qty and distance_km."""
    hits = query_index(db, "Loads", "by_status", "status", "AVAILABLE")
    loads = batch_get(db, "Loads", "load_id", [h["load_id"] for h in hits]).values()
    shown = []
    for load in loads:
        if load["status"] != "AVAILABLE":  # the index may lag behind the table
            continue
        origin = point_origin(load)
        ranked = candidates(db, load, origin, set(load["rejected_request_ids"]))
        plan = matching.plan_stops(load["unassigned"], ranked, STOP_LIMIT)
        if not plan:
            continue
        first = plan[0][0]
        shown.append({**{k: v for k, v in load.items() if k not in ("stop_ids", "version")},
                      "match_qty": sum(qty for _, qty in plan),
                      "distance_km": round(matching.haversine_km(origin, (first["lat"], first["lng"])), 1),
                      "needed_by": first["urgency"], "shelter_name": first["org_name"]})
    return sorted(shown, key=lambda l: (matching.URGENCY_RANK[l["needed_by"]], l["distance_km"], l["load_id"]))


def profile_by_ref(db, ref):
    for hit in query_index(db, "Profiles", "by_ref", "ref", ref):
        profile = get(db, "Profiles", user_id=hit["user_id"])
        if profile and profile["ref"] == ref:
            return profile
    return None


def stops_of(db, stop_ids):
    found = batch_get(db, "Stops", "stop_id", stop_ids)
    return [found[i] for i in stop_ids if i in found]


def active_stops(stops):
    return [s for s in stops if s["status"] in ACTIVE]


def load_view(db, load_id):
    load = get(db, "Loads", load_id=load_id)
    if load is not None:
        load["stops"] = stops_of(db, load["stop_ids"])
    return load


def request_view(db, request_id):
    request = get(db, "Requests", request_id=request_id)
    if request is not None:
        request["open"] = ledger.request_open(request)
    return request


def stock_view(db, point_id, item, size_label):
    row = get(db, "Stock", point_id=point_id, item_size=f"{item}#{size_label}")
    return {"item": item, "size_label": size_label, "qty": row["qty"] if row else 0}


# ---------- pieces of a transaction ----------

def request_changes(request, reserved=0, delivered=0, needed=None, cancelled=None, add_stop=None):
    new = {
        "needed": request["needed"] if needed is None else needed,
        "reserved": request["reserved"] + reserved,
        "delivered": request["delivered"] + delivered,
    }
    ledger.check_request({**request, **new})
    is_cancelled = request.get("cancelled", False) if cancelled is None else cancelled
    new["status"] = ledger.request_status(new["needed"], new["reserved"], new["delivered"], is_cancelled)
    new["cancelled"] = is_cancelled
    if add_stop:
        new["stop_ids"] = request["stop_ids"] + [add_stop]
    return new


def load_changes(load, size=0, delivered=0, assigned=0, unassigned=0, returned=0, **fields):
    new = {"size": load["size"] + size, "delivered": load["delivered"] + delivered,
           "assigned": load["assigned"] + assigned, "unassigned": load["unassigned"] + unassigned,
           "returned": load["returned"] + returned}
    ledger.check_load({**load, **new})
    new.update(fields)
    return new


def new_stop(load, request, qty, status, now):
    stop = {"stop_id": new_id("st"), "load_id": load["load_id"], "request_id": request["request_id"],
            "shelter_name": request["org_name"], "area": request["area"],
            "lat": request["lat"], "lng": request["lng"], "qty": qty, "delivered_qty": 0,
            "status": status, "created_at": iso(now), "version": 1}
    if status == "PROPOSED":
        stop["expires_at"] = iso(now + PROPOSAL_TIMEOUT)
    return stop


def add_audit(tx, log_id, actor, action, entity, entity_id, before, after, now):
    tx.put("AuditLog", {"log_id": log_id, "actor_ref": actor.ref, "action": action, "entity": entity,
                        "entity_id": entity_id, "before": before, "after": after, "at": iso(now)})


def add_notice(tx, user_ref, kind, data, now):
    tx.put("Notices", {"user_ref": user_ref, "notice_id": f"{iso(now)}#{uuid.uuid4().hex[:8]}",
                       "type": kind, "data": data, "read": False, "created_at": iso(now),
                       "ttl": int((now + NOTICE_LIFETIME).timestamp())})


def notices_of(db, actor, now=None):
    """The caller's own notices from the last 7 days, newest first. The table's own expiry may lag,
    so old ones are filtered here too."""
    now = now or utcnow()
    reply = db.table("Notices").query(
        KeyConditionExpression="user_ref = :r", ExpressionAttributeValues={":r": actor.ref},
        ScanIndexForward=False, ConsistentRead=True, Limit=100)
    fresh = [plain(n) for n in reply["Items"] if int(n["ttl"]) > now.timestamp()]
    return [{k: n[k] for k in ("notice_id", "type", "data", "read", "created_at")} for n in fresh]


def change_stock(tx, point_id, item, size_label, delta):
    """ADD is safe without a version check. Taking items out also needs enough stock."""
    names = {"#qty": "qty", "#version": "version", "#item": "item", "#size": "size_label"}
    values = {":d": delta, ":one": 1, ":item": item, ":size": size_label}
    condition = None
    if delta < 0:
        values[":need"] = -delta
        condition = "#qty >= :need"
    tx.update("Stock", {"point_id": point_id, "item_size": f"{item}#{size_label}"},
              "SET #item = :item, #size = :size ADD #qty :d, #version :one", names, values, condition)


def set_active_load(tx, user_id, load_id):
    # Fix 1: one volunteer can never hold two loads, because this condition is part of the claim.
    tx.update("Profiles", {"user_id": user_id}, "SET #a = :load",
              {"#a": "active_load_id", "#status": "status"}, {":load": load_id, ":active": "ACTIVE"},
              condition="attribute_not_exists(#a) AND #status = :active")


def clear_active_load(tx, user_id, load_id):
    tx.update("Profiles", {"user_id": user_id}, "REMOVE #a", {"#a": "active_load_id"},
              {":load": load_id}, condition="#a = :load")


def clear_volunteer(db, tx, actor, load):
    """Clear active_load_id of the load's volunteer in this transaction."""
    if actor.role == "volunteer":
        user_id = actor.user_id
    else:
        profile = profile_by_ref(db, load["volunteer_ref"])
        if profile is None or profile.get("active_load_id") != load["load_id"]:
            return
        user_id = profile["user_id"]
    clear_active_load(tx, user_id, load["load_id"])


def with_rejected(load, request_id):
    """The load's rejected list plus this request: never matched to this load again automatically."""
    rejected = load["rejected_request_ids"]
    return rejected if request_id in rejected else rejected + [request_id]


def cancel_stop(tx, stop):
    tx.versioned("Stops", {"stop_id": stop["stop_id"]}, stop, {"status": "CANCELLED"}, remove=["expires_at"])


def candidates(db, load, origin, exclude):
    """Open requests for this load, best first. Only APPROVED organisations count.

    The status is read from the Organisations table now (a consistent read), not copied onto the request:
    a copy would be out of date after a suspension. Stops already in transit are not affected."""
    hits = query_index(db, "Requests", "by_item", "item", load["item"])
    requests = batch_get(db, "Requests", "request_id", [h["request_id"] for h in hits])
    orgs = batch_get(db, "Organisations", "org_id", [r["org_id"] for r in requests.values()])
    approved = [r for r in requests.values() if orgs.get(r["org_id"], {}).get("status") == "APPROVED"]
    return matching.rank_requests(approved, load["item"], load["size_label"], origin, exclude)


def point_origin(load):
    return (load["point_lat"], load["point_lng"])


def default_origin(load, stops):
    """Before pickup, measure from the collection point. After, from the latest stop's shelter."""
    if load["status"] != "IN_TRANSIT" or not stops:
        return point_origin(load)
    return (stops[-1]["lat"], stops[-1]["lng"])


# ---------- keeper and shelter ----------

def add_stock(db, actor, key, item, size_label, add, now=None):
    now = now or utcnow()
    require_role(actor, "keeper")
    check_item(item, size_label)
    check_qty(add, "add")
    log_id = idempotent_id(actor, key)

    def build(log_id):
        org = require_org(db, actor, "collection_point")
        tx = Tx(db)
        change_stock(tx, org["org_id"], item, size_label, add)
        add_audit(tx, log_id, actor, "STOCK_ADDED", "stock", f"{org['org_id']}#{item}#{size_label}",
                  None, {"add": add}, now)
        return tx

    return run(db, log_id, build, lambda: stock_view(db, actor.org_id, item, size_label))


def create_load(db, actor, key, item, size_label, size, now=None):
    now = now or utcnow()
    require_role(actor, "keeper")
    check_item(item, size_label)
    check_qty(size, "size")
    log_id = idempotent_id(actor, key)
    load_id = new_id("ld")

    def build(log_id):
        org = require_org(db, actor, "collection_point")
        if stock_view(db, org["org_id"], item, size_label)["qty"] < size:
            raise RuleError("NOT_ENOUGH_STOCK", "There is not enough stock for this load. Make a smaller load.")
        tx = Tx(db)
        change_stock(tx, org["org_id"], item, size_label, -size)  # taken from stock in the same transaction
        tx.put("Loads", {
            "load_id": load_id, "point_id": org["org_id"], "point_name": org["name"],
            "point_lat": org["lat"], "point_lng": org["lng"], "item": item, "size_label": size_label,
            "size": size, "delivered": 0, "assigned": 0, "unassigned": size, "returned": 0,
            "status": "AVAILABLE", "return_requested": False, "help_requested": False,
            "rejected_request_ids": [], "stop_ids": [], "created_at": iso(now), "version": 1})
        add_audit(tx, log_id, actor, "LOAD_CREATED", "load", load_id, None, {"size": size}, now)
        return tx

    return run(db, log_id, build, lambda: load_view(db, load_id) or _created_by(db, log_id, "Loads"))


def create_request(db, actor, key, item, size_label, urgency, needed, now=None):
    now = now or utcnow()
    require_role(actor, "shelter")
    check_item(item, size_label, allow_any=True)
    check_qty(needed, "needed")
    if not is_one_of(urgency, URGENCIES):
        raise RuleError("INVALID", "Urgency must be tonight, this_week or later.")
    log_id = idempotent_id(actor, key)
    request_id = new_id("rq")

    def build(log_id):
        org = require_org(db, actor, "shelter")
        tx = Tx(db)
        tx.put("Requests", {
            "request_id": request_id, "org_id": org["org_id"], "org_name": org["name"], "area": org["area"],
            "lat": org["lat"], "lng": org["lng"], "item": item, "size_label": size_label, "urgency": urgency,
            "needed": needed, "reserved": 0, "delivered": 0, "cancelled": False, "status": "OPEN",
            "stop_ids": [], "created_at": iso(now), "version": 1})
        add_audit(tx, log_id, actor, "REQUEST_CREATED", "request", request_id, None, {"needed": needed}, now)
        return tx

    result = run(db, log_id, build, lambda: request_view(db, request_id) or _created_by(db, log_id, "Requests"))
    offer_held_items(db, result, now)
    return result


def _created_by(db, log_id, table):
    """On a repeated key, find what the first call created."""
    entry = get(db, "AuditLog", log_id=log_id)
    if table == "Loads":
        return load_view(db, entry["entity_id"])
    return request_view(db, entry["entity_id"])


def update_request(db, actor, key, request_id, needed=None, cancel=False, now=None):
    """Reduce or cancel. Frees the extra: open need, PROPOSED stops, CONFIRMED stops not picked up,
    then stops in transit, newest first. Then the freed items are matched again."""
    now = now or utcnow()
    require_role(actor, "shelter")
    if (needed is None) == (not cancel):
        raise RuleError("INVALID", "Send either needed or cancel, not both.")
    if needed is not None:
        check_qty(needed, "needed")
    log_id = idempotent_id(actor, key)
    touched = {}  # load_id -> origin for matching again

    def build(log_id):
        touched.clear()
        require_org(db, actor, "shelter")
        request = must_get(db, "Requests", "request", request_id=request_id)
        if request["org_id"] != actor.org_id:
            raise RuleError("FORBIDDEN", "This request belongs to another shelter.")
        if request["cancelled"]:
            raise wrong_status("This request is already cancelled.", request)
        target = request["delivered"] if cancel else needed
        if target < request["delivered"]:
            raise RuleError("NEED_BELOW_DELIVERED",
                            f"{request['delivered']} items are already delivered. Ask for at least that many.",
                            request)
        to_free = max(0, request["needed"] - target - ledger.request_open(request))
        tx = Tx(db)
        freed = 0
        for stop, load in _stops_to_cut(db, request):
            if freed == to_free:
                break
            cut = min(stop["qty"], to_free - freed)
            freed += cut
            if cut == stop["qty"]:
                cancel_stop(tx, stop)
            else:
                tx.versioned("Stops", {"stop_id": stop["stop_id"]}, stop, {"qty": stop["qty"] - cut})
            tx.versioned("Loads", {"load_id": load["load_id"]}, load,
                         load_changes(load, assigned=-cut, unassigned=cut))
            add_notice(tx, load["volunteer_ref"], "ROUTE_CHANGED",
                       {"load_id": load["load_id"], "request_id": request_id, "stop_id": stop["stop_id"],
                        "shelter_name": stop["shelter_name"], "old_qty": stop["qty"],
                        "new_qty": stop["qty"] - cut, "old_needed": request["needed"],
                        "new_needed": target, "cancelled": bool(cancel)}, now)
            touched[load["load_id"]] = (request["lat"], request["lng"]) if load["status"] == "IN_TRANSIT" else None
        tx.versioned("Requests", {"request_id": request_id}, request,
                     request_changes(request, reserved=-freed, needed=target, cancelled=cancel or None))
        add_audit(tx, log_id, actor, "REQUEST_CANCELLED" if cancel else "REQUEST_REDUCED", "request",
                  request_id, {"needed": request["needed"]}, {"needed": target}, now)
        return tx

    result = run(db, log_id, build, lambda: request_view(db, request_id))
    for load_id, origin in touched.items():
        offer_unassigned(db, load_id, origin, now)
    offer_held_items(db, result, now)  # in case the need went up
    return result


def _stops_to_cut(db, request):
    """Active stops of a request with their loads, in the order the extra is freed."""
    stops = active_stops(stops_of(db, request["stop_ids"]))
    loads = batch_get(db, "Loads", "load_id", [s["load_id"] for s in stops])
    newest_first = list(reversed(stops))

    def group(stop):
        if stop["status"] == "PROPOSED":
            return 0
        return 1 if loads[stop["load_id"]]["status"] == "CLAIMED" else 2

    return [(s, loads[s["load_id"]]) for s in sorted(newest_first, key=group)]


def confirm_return(db, actor, key, load_id, now=None):
    now = now or utcnow()
    require_role(actor, "keeper")
    log_id = idempotent_id(actor, key)

    def build(log_id):
        require_org(db, actor, "collection_point")
        load = must_get(db, "Loads", "load", load_id=load_id)
        if load["point_id"] != actor.org_id:
            raise RuleError("FORBIDDEN", "This load belongs to another collection point.")
        if load["status"] != "IN_TRANSIT" or not load["return_requested"]:
            raise wrong_status("No return is waiting for this load.", load)
        qty = load["unassigned"]
        tx = Tx(db)
        change_stock(tx, load["point_id"], load["item"], load["size_label"], qty)
        changes = load_changes(load, unassigned=-qty, returned=qty, return_requested=False)
        if changes["assigned"] == 0:
            changes["status"] = "CLOSED"
            clear_volunteer(db, tx, actor, load)
        tx.versioned("Loads", {"load_id": load_id}, load, changes)
        add_notice(tx, load["volunteer_ref"], "RETURN_CONFIRMED", {"load_id": load_id, "qty": qty}, now)
        add_audit(tx, log_id, actor, "RETURN_CONFIRMED", "load", load_id, {"returned": load["returned"]},
                  {"returned": changes["returned"]}, now)
        return tx

    return run(db, log_id, build, lambda: load_view(db, load_id))


# ---------- volunteer ----------

def claim(db, actor, key, load_id, now=None):
    now = now or utcnow()
    require_role(actor, "volunteer")
    log_id = idempotent_id(actor, key)

    def build(log_id):
        load = must_get(db, "Loads", "load", load_id=load_id)
        if load["status"] != "AVAILABLE":
            raise RuleError("ALREADY_CLAIMED", "Another volunteer claimed this load. Pick another one.")
        profile = must_get(db, "Profiles", "profile", user_id=actor.user_id)
        if profile.get("active_load_id"):
            raise RuleError("ACTIVE_LOAD_EXISTS", "You already have a load. Finish or release it first.")
        ranked = candidates(db, load, point_origin(load), set(load["rejected_request_ids"]))
        plan = matching.plan_stops(load["unassigned"], ranked, STOP_LIMIT)
        if not plan:
            if get(db, "Loads", load_id=load_id)["version"] != load["version"]:
                raise StaleRead("the load changed while we matched; read again")  # likely claimed
            raise RuleError("NOTHING_MATCHES", "No shelter needs this load right now. Pick another one.")
        tx = Tx(db)
        stops = [new_stop(load, request, qty, "CONFIRMED", now) for request, qty in plan]
        for stop, (request, qty) in zip(stops, plan):
            tx.put("Stops", stop)
            tx.versioned("Requests", {"request_id": request["request_id"]}, request,
                         request_changes(request, reserved=qty, add_stop=stop["stop_id"]))
        matched = sum(qty for _, qty in plan)
        rest = load["unassigned"] - matched
        if rest:  # the part nobody needs goes back to stock and the load shrinks
            change_stock(tx, load["point_id"], load["item"], load["size_label"], rest)
        tx.versioned("Loads", {"load_id": load_id}, load, load_changes(
            load, size=-rest, assigned=matched, unassigned=-load["unassigned"], status="CLAIMED",
            volunteer_ref=actor.ref, claimed_at=iso(now),
            stop_ids=load["stop_ids"] + [s["stop_id"] for s in stops]))
        set_active_load(tx, actor.user_id, load_id)
        add_audit(tx, log_id, actor, "LOAD_CLAIMED", "load", load_id, {"status": "AVAILABLE"},
                  {"status": "CLAIMED", "assigned": matched, "returned_to_stock": rest}, now)
        return tx

    return run(db, log_id, build, lambda: load_view(db, load_id))


def release(db, actor, key, load_id, now=None):
    """Give a claimed load back before pickup. Also used by the sweeper."""
    now = now or utcnow()
    if actor is not SYSTEM:
        require_role(actor, "volunteer")
    log_id = idempotent_id(actor, key)

    def build(log_id):
        load = must_get(db, "Loads", "load", load_id=load_id)
        require_owner(actor, load)
        if load["status"] != "CLAIMED":
            raise wrong_status("Only a load that is not picked up yet can be released.", load)
        stops = active_stops(stops_of(db, load["stop_ids"]))
        requests = batch_get(db, "Requests", "request_id", [s["request_id"] for s in stops])
        tx = Tx(db)
        for stop in stops:
            cancel_stop(tx, stop)
            request = requests[stop["request_id"]]
            tx.versioned("Requests", {"request_id": request["request_id"]}, request,
                         request_changes(request, reserved=-stop["qty"]))
        tx.versioned("Loads", {"load_id": load_id}, load,
                     load_changes(load, assigned=-load["assigned"], unassigned=load["assigned"],
                                  status="AVAILABLE"),
                     remove=["volunteer_ref", "claimed_at"])
        clear_volunteer(db, tx, actor, load)
        if actor is SYSTEM:
            add_notice(tx, load["volunteer_ref"], "CLAIM_RELEASED", {"load_id": load_id}, now)
        add_audit(tx, log_id, actor, "CLAIM_RELEASED", "load", load_id, {"status": "CLAIMED"},
                  {"status": "AVAILABLE"}, now)
        return tx

    return run(db, log_id, build, lambda: load_view(db, load_id))


def pickup(db, actor, key, load_id, now=None):
    now = now or utcnow()
    require_role(actor, "volunteer")
    log_id = idempotent_id(actor, key)

    def build(log_id):
        load = must_get(db, "Loads", "load", load_id=load_id)
        require_owner(actor, load)
        if load["status"] != "CLAIMED":
            raise wrong_status("This load cannot be picked up now.", load)
        tx = Tx(db)
        tx.versioned("Loads", {"load_id": load_id}, load, {"status": "IN_TRANSIT", "picked_up_at": iso(now)})
        add_audit(tx, log_id, actor, "LOAD_PICKED_UP", "load", load_id, {"status": "CLAIMED"},
                  {"status": "IN_TRANSIT"}, now)
        return tx

    return run(db, log_id, build, lambda: load_view(db, load_id))


def my_runs(db, actor):
    """The volunteer's active load (with its stops in the order they were planned) and finished loads."""
    require_role(actor, "volunteer")
    profile = must_get(db, "Profiles", "profile", user_id=actor.user_id)
    active_id = profile.get("active_load_id")
    active = load_view(db, active_id) if active_id else None
    if active is not None and active["volunteer_ref"] != actor.ref:  # never show someone else's load
        active = None
    closed = batch_get(db, "Loads", "load_id", [h["load_id"] for h in query_index(db, "Loads", "by_status", "status", "CLOSED")])
    past = sorted((l for l in closed.values() if l.get("volunteer_ref") == actor.ref and l["status"] == "CLOSED"),
                  key=lambda l: l.get("picked_up_at", ""), reverse=True)[:10]
    return {"active": active, "past": [{k: v for k, v in l.items() if k not in ("stop_ids", "version")} for l in past]}


def accept(db, actor, key, stop_id, now=None):
    now = now or utcnow()
    require_role(actor, "volunteer")
    log_id = idempotent_id(actor, key)
    load_id = must_get(db, "Stops", "stop", stop_id=stop_id)["load_id"]

    def build(log_id):
        stop = must_get(db, "Stops", "stop", stop_id=stop_id)
        require_owner(actor, must_get(db, "Loads", "load", load_id=load_id))
        if stop["status"] != "PROPOSED" or parse_time(stop["expires_at"]) <= now:
            raise wrong_status("This offer is no longer open. Check your run for the latest stops.", stop)
        tx = Tx(db)
        tx.versioned("Stops", {"stop_id": stop_id}, stop, {"status": "CONFIRMED"}, remove=["expires_at"])
        add_audit(tx, log_id, actor, "STOP_ACCEPTED", "stop", stop_id, {"status": "PROPOSED"},
                  {"status": "CONFIRMED"}, now)
        return tx

    return run(db, log_id, build, lambda: load_view(db, load_id))


def reject(db, actor, key, stop_id, now=None):
    """Fix 2: works on a PROPOSED stop, and on a CONFIRMED stop after pickup."""
    require_role(actor, "volunteer")
    return _drop_stop(db, actor, idempotent_id(actor, key), stop_id, now or utcnow(), expired=False)


def _drop_stop(db, actor, log_id, stop_id, now, expired):
    """Cancel a stop: its quantity becomes unassigned, the reservation is freed, and the request is
    never offered to this load again. Then the items are matched again."""
    first = must_get(db, "Stops", "stop", stop_id=stop_id)
    load_id = first["load_id"]

    def build(log_id):
        stop = must_get(db, "Stops", "stop", stop_id=stop_id)
        load = must_get(db, "Loads", "load", load_id=load_id)
        require_owner(actor, load)
        if expired:
            if stop["status"] != "PROPOSED" or parse_time(stop["expires_at"]) > now:
                return None
        elif not (stop["status"] == "PROPOSED"
                  or (stop["status"] == "CONFIRMED" and load["status"] == "IN_TRANSIT")):
            raise wrong_status("Only an offered stop, or a confirmed stop after pickup, can be rejected. "
                               "Before pickup, release the load instead.", stop)
        request = must_get(db, "Requests", "request", request_id=stop["request_id"])
        tx = Tx(db)
        cancel_stop(tx, stop)
        tx.versioned("Requests", {"request_id": request["request_id"]}, request,
                     request_changes(request, reserved=-stop["qty"]))
        tx.versioned("Loads", {"load_id": load_id}, load, load_changes(
            load, assigned=-stop["qty"], unassigned=stop["qty"],
            rejected_request_ids=with_rejected(load, request["request_id"])))
        if expired:
            add_notice(tx, load["volunteer_ref"], "PROPOSAL_EXPIRED",
                       {"load_id": load_id, "request_id": request["request_id"], "qty": stop["qty"]}, now)
        add_audit(tx, log_id, actor, "PROPOSAL_EXPIRED" if expired else "STOP_REJECTED", "stop", stop_id,
                  {"status": stop["status"]}, {"status": "CANCELLED"}, now)
        return tx

    run(db, log_id, build, lambda: None)
    offer_unassigned(db, load_id, (first["lat"], first["lng"]), now)
    return load_view(db, load_id)


def deliver(db, actor, key, stop_id, qty, now=None):
    """Fix 3: after a part delivery, the rest of the reservation is freed, the remainder becomes
    unassigned and is matched again, and this request is not offered to this load again."""
    now = now or utcnow()
    require_role(actor, "volunteer")
    check_qty(qty, "qty")
    log_id = idempotent_id(actor, key)
    first = must_get(db, "Stops", "stop", stop_id=stop_id)
    load_id = first["load_id"]

    def build(log_id):
        stop = must_get(db, "Stops", "stop", stop_id=stop_id)
        load = must_get(db, "Loads", "load", load_id=load_id)
        require_owner(actor, load)
        if load["status"] != "IN_TRANSIT" or stop["status"] != "CONFIRMED":
            raise wrong_status("This stop cannot be delivered now. Check your run for the latest stops.", stop)
        if qty > stop["qty"]:
            raise wrong_status(f"This stop now needs only {stop['qty']}. Deliver {stop['qty']} or fewer.", stop)
        request = must_get(db, "Requests", "request", request_id=stop["request_id"])
        remainder = stop["qty"] - qty
        rejected = with_rejected(load, request["request_id"]) if remainder else load["rejected_request_ids"]
        tx = Tx(db)
        tx.versioned("Stops", {"stop_id": stop_id}, stop, {"status": "DELIVERED", "delivered_qty": qty})
        tx.versioned("Requests", {"request_id": request["request_id"]}, request,
                     request_changes(request, reserved=-stop["qty"], delivered=qty))
        changes = load_changes(load, delivered=qty, assigned=-stop["qty"], unassigned=remainder,
                               rejected_request_ids=rejected)
        if changes["assigned"] == 0 and changes["unassigned"] == 0:
            changes["status"] = "CLOSED"
            clear_volunteer(db, tx, actor, load)
        tx.versioned("Loads", {"load_id": load_id}, load, changes)
        add_audit(tx, log_id, actor, "STOP_DELIVERED", "stop", stop_id, {"qty": stop["qty"]},
                  {"delivered_qty": qty}, now)
        return tx

    run(db, log_id, build, lambda: None)
    offer_unassigned(db, load_id, (first["lat"], first["lng"]), now)
    return load_view(db, load_id)


def hold(db, actor, key, load_id, help=False, now=None):
    now = now or utcnow()
    require_role(actor, "volunteer")
    log_id = idempotent_id(actor, key)

    def build(log_id):
        load = must_get(db, "Loads", "load", load_id=load_id)
        require_owner(actor, load)
        if load["status"] != "IN_TRANSIT":
            raise wrong_status("Only a load on the road can be held.", load)
        tx = Tx(db)
        tx.versioned("Loads", {"load_id": load_id}, load, {"help_requested": True} if help else {})
        add_audit(tx, log_id, actor, "LOAD_HELD", "load", load_id, None, {"help": bool(help)}, now)
        return tx

    return run(db, log_id, build, lambda: load_view(db, load_id))


def request_return(db, actor, key, load_id, now=None):
    now = now or utcnow()
    require_role(actor, "volunteer")
    log_id = idempotent_id(actor, key)

    def build(log_id):
        load = must_get(db, "Loads", "load", load_id=load_id)
        require_owner(actor, load)
        if load["status"] != "IN_TRANSIT" or load["unassigned"] == 0 or load["return_requested"]:
            raise wrong_status("There are no unassigned items to return.", load)
        tx = Tx(db)
        tx.versioned("Loads", {"load_id": load_id}, load, {"return_requested": True})
        add_audit(tx, log_id, actor, "RETURN_REQUESTED", "load", load_id, None,
                  {"qty": load["unassigned"]}, now)
        return tx

    return run(db, log_id, build, lambda: load_view(db, load_id))


# ---------- admin ----------

def reassign(db, actor, key, load_id, request_id, qty, now=None):
    """Propose unassigned items to a request the admin picks. May be a request the volunteer rejected."""
    now = now or utcnow()
    require_role(actor, "admin")
    check_qty(qty, "qty")
    if not isinstance(request_id, str) or not request_id:
        raise RuleError("INVALID", "request_id is required.")
    log_id = idempotent_id(actor, key)

    def build(log_id):
        load = must_get(db, "Loads", "load", load_id=load_id)
        request = must_get(db, "Requests", "request", request_id=request_id)
        if must_get(db, "Organisations", "organisation", org_id=request["org_id"])["status"] != "APPROVED":
            raise wrong_status("This shelter is not approved, so it cannot receive items.", request)
        if load["status"] != "IN_TRANSIT" or load["return_requested"] or load["unassigned"] < qty:
            raise wrong_status("Only unassigned items on the road, with no return requested, can be reassigned.",
                               load)
        if (request["item"] != load["item"] or not matching.size_fits(request["size_label"], load["size_label"])
                or request["cancelled"] or ledger.request_open(request) < qty):
            raise wrong_status("This request does not need that many of this item.", request)
        active = active_stops(stops_of(db, load["stop_ids"]))
        if len(active) >= STOP_LIMIT:
            raise RuleError("TOO_MANY_STOPS", "This load already has 3 active stops.")
        if any(s["request_id"] == request_id for s in active):
            raise wrong_status("This load already has a stop for this request.", request)
        stop = new_stop(load, request, qty, "PROPOSED", now)
        tx = Tx(db)
        tx.put("Stops", stop)
        tx.versioned("Requests", {"request_id": request_id}, request,
                     request_changes(request, reserved=qty, add_stop=stop["stop_id"]))
        tx.versioned("Loads", {"load_id": load_id}, load, load_changes(
            load, assigned=qty, unassigned=-qty, stop_ids=load["stop_ids"] + [stop["stop_id"]]))
        add_notice(tx, load["volunteer_ref"], "STOP_PROPOSED", {"load_id": load_id, "stop_id": stop["stop_id"]}, now)
        add_audit(tx, log_id, actor, "LOAD_REASSIGNED", "load", load_id, None,
                  {"request_id": request_id, "qty": qty}, now)
        return tx

    return run(db, log_id, build, lambda: load_view(db, load_id))


# ---------- admin dashboard and audit ----------

LOAD_STATUSES = ("AVAILABLE", "CLAIMED", "IN_TRANSIT", "CLOSED")
LEDGER_FIELDS = ("load_id", "item", "size_label", "size", "delivered", "assigned", "unassigned", "returned",
                 "return_requested", "help_requested", "point_id")
AUDIT_FIELDS = ("actor_ref", "action", "entity", "entity_id", "before", "after", "at")
MAX_AUDIT = 100


def _all_requests(db):
    ids = [h["request_id"] for item in ITEMS for h in query_index(db, "Requests", "by_item", "item", item)]
    return list(batch_get(db, "Requests", "request_id", ids).values())


def dashboard(db, actor):
    """Admin only. Totals, the loads on the road (for the ledger), the loads asking for help, and the
    requests still open (for the reassign form). Indexes find candidates; the table rows decide."""
    require_role(actor, "admin")
    loads = [load for status in LOAD_STATUSES for load in _loads_with_status(db, status)]
    on_road = [l for l in loads if l["status"] == "IN_TRANSIT"]
    shelter = {o["org_id"]: o["name"] for o in list_orgs(db, actor, "APPROVED")}
    requests = [r for r in _all_requests(db)
                if not r["cancelled"] and ledger.request_open(r) > 0 and r["org_id"] in shelter]
    ledger_of = lambda load: {k: load[k] for k in LEDGER_FIELDS if k in load}  # noqa: E731
    return {
        "totals": {"delivered": sum(l["delivered"] for l in loads),
                   "on_the_road": sum(l["assigned"] + l["unassigned"] for l in on_road),
                   "still_needed": sum(ledger.request_open(r) for r in requests)},
        "pending_orgs": len(list_orgs(db, actor, "PENDING")),
        "loads_on_the_road": sorted((ledger_of(l) for l in on_road), key=lambda l: l["load_id"]),
        "loads_needing_help": sorted((ledger_of(l) for l in on_road if l["help_requested"]),
                                     key=lambda l: l["load_id"]),
        "open_requests": sorted(({"request_id": r["request_id"], "shelter": shelter.get(r["org_id"], "?"),
                                  "item": r["item"], "size_label": r["size_label"], "urgency": r["urgency"],
                                  "open": ledger.request_open(r)} for r in requests),
                                key=lambda r: (URGENCIES.index(r["urgency"]), r["request_id"])),
    }


def list_audit(db, actor, entity_id=None, limit=50, after=None):
    """Admin only. Newest first. Only the fields in AUDIT_FIELDS leave the server: people appear as their
    random `ref`, never an email or a sign-in id. `after` is the `next` value of the page before."""
    require_role(actor, "admin")
    if isinstance(limit, str) and limit.isdigit():
        limit = int(limit)
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_AUDIT:
        raise RuleError("INVALID", f"The limit must be a whole number from 1 to {MAX_AUDIT}.")
    entries, kwargs = [], {"ConsistentRead": True}
    while True:
        reply = db.table("AuditLog").scan(**kwargs)
        entries.extend(plain(e) for e in reply["Items"])
        if "LastEvaluatedKey" not in reply:
            break
        kwargs["ExclusiveStartKey"] = reply["LastEvaluatedKey"]
    entries = [e for e in entries if entity_id in (None, e.get("entity_id"))]
    entries.sort(key=lambda e: (e["at"], e["log_id"]), reverse=True)
    if after:
        entries = [e for e in entries if f"{e['at']}|{e['log_id']}" < after]
    page = entries[:limit]
    more = len(entries) > limit
    return {"entries": [{k: e.get(k) for k in AUDIT_FIELDS} for e in page],
            "next": f"{page[-1]['at']}|{page[-1]['log_id']}" if more else None}


# ---------- matching unassigned items again ----------

def offer_unassigned(db, load_id, origin=None, now=None, notify=True):
    """Match a load's unassigned items. Safe to call at any time; it does nothing if nothing is unassigned.

    Before pickup, new stops are CONFIRMED. Items still unmatched go back to stock, or, if no stop
    is left at all, the whole load goes back on the shelf and the claim is released.
    After pickup, new stops are PROPOSED and the volunteer must accept within 15 minutes.
    """
    now = now or utcnow()

    def build(_):
        load = must_get(db, "Loads", "load", load_id=load_id)
        before_pickup = load["status"] == "CLAIMED"
        in_transit = load["status"] == "IN_TRANSIT" and not load["return_requested"]
        if load["unassigned"] == 0 or not (before_pickup or in_transit):
            return None
        # Only the load's version condition may stop a match. A NOTHING_MATCHES entry has its own id
        # below, so it can never block a later match at the same version.
        log_id = audit_id("system", f"offer:{load_id}:{load['version']}")
        stops = stops_of(db, load["stop_ids"])
        active = active_stops(stops)
        exclude = set(load["rejected_request_ids"]) | {s["request_id"] for s in active}
        start = origin or default_origin(load, stops)
        plan = matching.plan_stops(load["unassigned"], candidates(db, load, start, exclude),
                                   STOP_LIMIT - len(active))
        if not plan and in_transit:
            notice_id = audit_id("system", f"nothing-matches:{load_id}:{load['version']}")
            if not notify or get(db, "AuditLog", log_id=notice_id):
                return None  # this id only stops the same notice being sent twice
            tx = Tx(db)
            add_notice(tx, load["volunteer_ref"], "NOTHING_MATCHES",
                       {"load_id": load_id, "qty": load["unassigned"]}, now)
            add_audit(tx, notice_id, SYSTEM, "NOTHING_MATCHES", "load", load_id, None,
                      {"unassigned": load["unassigned"]}, now)
            return tx

        tx = Tx(db)
        new = [new_stop(load, r, q, "CONFIRMED" if before_pickup else "PROPOSED", now) for r, q in plan]
        for stop, (request, qty) in zip(new, plan):
            tx.put("Stops", stop)
            tx.versioned("Requests", {"request_id": request["request_id"]}, request,
                         request_changes(request, reserved=qty, add_stop=stop["stop_id"]))
        placed = sum(q for _, q in plan)
        stop_ids = load["stop_ids"] + [s["stop_id"] for s in new]
        leftover = load["unassigned"] - placed
        remove, action = [], "LOAD_REMATCHED"
        if not before_pickup:
            changes = load_changes(load, assigned=placed, unassigned=-placed, stop_ids=stop_ids)
            add_notice(tx, load["volunteer_ref"], "STOP_PROPOSED",
                       {"load_id": load_id, "stop_ids": [s["stop_id"] for s in new]}, now)
        elif active or new:
            if leftover:
                change_stock(tx, load["point_id"], load["item"], load["size_label"], leftover)
            changes = load_changes(load, size=-leftover, assigned=placed, unassigned=-load["unassigned"],
                                   stop_ids=stop_ids)
        else:
            changes = load_changes(load, status="AVAILABLE")
            remove, action = ["volunteer_ref", "claimed_at"], "CLAIM_RELEASED"
            clear_volunteer(db, tx, SYSTEM, load)
            add_notice(tx, load["volunteer_ref"], "CLAIM_RELEASED", {"load_id": load_id}, now)
        tx.versioned("Loads", {"load_id": load_id}, load, changes, remove=remove)
        add_audit(tx, log_id, SYSTEM, action, "load", load_id, {"unassigned": load["unassigned"]},
                  {"placed": placed}, now)
        return tx

    return run(db, None, build, lambda: load_view(db, load_id))


def offer_held_items(db, request, now):
    """A new or bigger need: match items already on the road before loads on the shelf."""
    if ledger.request_open(request) <= 0 or request["cancelled"]:
        return
    for hit in query_index(db, "Loads", "by_status", "status", "IN_TRANSIT"):
        load = get(db, "Loads", load_id=hit["load_id"])
        if (load and load["status"] == "IN_TRANSIT" and load["item"] == request["item"]
                and load["unassigned"] > 0 and not load["return_requested"]
                and request["request_id"] not in load["rejected_request_ids"]):
            offer_unassigned(db, load["load_id"], None, now, notify=False)


# ---------- sweeper ----------

def sweep(db, now=None):
    """Release old claims, expire old proposals, retry unmatched items, flag stuck loads.
    Never releases a picked-up load. A load that fails is logged (its id and the error type only)
    and the sweep goes on with the next one."""
    now = now or utcnow()
    done = {"released": 0, "expired": 0, "flagged": 0, "failed": 0}
    for status, one_load in (("CLAIMED", _sweep_claimed), ("IN_TRANSIT", _sweep_in_transit)):
        for load in _loads_with_status(db, status):
            try:
                one_load(db, load, now, done)
            except Exception as error:  # a RuleError means someone changed the load meanwhile; the next sweep looks again
                done["failed"] += 1
                log.warning("sweep skipped load %s: %s", load["load_id"], type(error).__name__)
    return done


def _sweep_claimed(db, load, now, done):
    if parse_time(load["claimed_at"]) + CLAIM_TIMEOUT < now:
        release(db, SYSTEM, f"sweep-release:{load['load_id']}:{load['version']}", load["load_id"], now)
        done["released"] += 1
    elif load["unassigned"]:
        offer_unassigned(db, load["load_id"], None, now)


def _sweep_in_transit(db, load, now, done):
    for stop in active_stops(stops_of(db, load["stop_ids"])):
        if stop["status"] == "PROPOSED" and parse_time(stop["expires_at"]) <= now:
            log_id = audit_id("system", f"sweep-expire:{stop['stop_id']}:{stop['version']}")
            _drop_stop(db, SYSTEM, log_id, stop["stop_id"], now, expired=True)
            done["expired"] += 1
    offer_unassigned(db, load["load_id"], None, now, notify=False)
    if parse_time(load["picked_up_at"]) + STUCK_AFTER < now and not load["help_requested"]:
        _flag_stuck(db, load["load_id"], now)
        done["flagged"] += 1


def _loads_with_status(db, status):
    hits = query_index(db, "Loads", "by_status", "status", status)
    loads = batch_get(db, "Loads", "load_id", [h["load_id"] for h in hits]).values()
    return [load for load in loads if load["status"] == status]  # the index may lag


def _flag_stuck(db, load_id, now):
    def build(log_id):
        load = must_get(db, "Loads", "load", load_id=load_id)
        if load["status"] != "IN_TRANSIT" or load["help_requested"]:
            return None
        tx = Tx(db)
        tx.versioned("Loads", {"load_id": load_id}, load, {"help_requested": True})
        add_audit(tx, log_id, SYSTEM, "LOAD_STUCK", "load", load_id, None, {"help_requested": True}, now)
        return tx

    run(db, audit_id("system", f"sweep-stuck:{load_id}"), build, lambda: None)


# ---------- organisations and admin ----------

def clean_name(value):
    if type(value) is not str or not 2 <= len(value.strip()) <= 80 or not value.isprintable():
        raise RuleError("INVALID", "The name must be 2 to 80 letters or digits.")
    return " ".join(value.split())


def org_key(name, area):
    plain_name = " ".join("".join(c if c.isalnum() else " " for c in name.lower()).split())
    return f"{ORG_KEY_PREFIX}{plain_name}#{area}"


def org_view(org):
    fields = ("org_id", "type", "name", "area", "lat", "lng", "status", "verified_how", "applicant_ref")
    return {field: org.get(field) for field in fields}


def apply_org(db, actor, key, org_type, name, area, now=None):
    """A volunteer applies for a shelter or collection point. The role changes only when an admin approves."""
    now = now or utcnow()
    require_role(actor, "volunteer")
    if not is_one_of(org_type, ORG_TYPES):
        raise RuleError("INVALID", "Type must be shelter or collection_point.")
    if not is_one_of(area, AREAS):
        raise RuleError("INVALID", f"Area must be one of: {', '.join(AREAS)}.")
    name = clean_name(name)
    log_id = idempotent_id(actor, key)
    org_id = new_id("org")

    def build(log_id):
        profile = must_get(db, "Profiles", "profile", user_id=actor.user_id)
        if profile.get("application_org_id"):
            raise RuleError("DUPLICATE_ORG", "You have already applied. Wait for an admin to answer.")
        if get(db, "Organisations", org_id=org_key(name, area)):
            raise RuleError("DUPLICATE_ORG", "This organisation has already applied. Ask the admin.")
        lat, lng = AREAS[area]
        tx = Tx(db)
        tx.put("Organisations", {"org_id": org_id, "type": org_type, "name": name, "area": area, "lat": lat,
                                 "lng": lng, "status": "PENDING", "verified_how": None,
                                 "applicant_ref": actor.ref, "created_at": iso(now)})
        tx.put("Organisations", {"org_id": org_key(name, area), "is_key": True, "org_ref": org_id})
        tx.update("Profiles", {"user_id": actor.user_id}, "SET #app = :org",
                  {"#app": "application_org_id", "#role": "role", "#st": "status"},
                  {":org": org_id, ":vol": "volunteer", ":active": "ACTIVE"},
                  condition="attribute_not_exists(#app) AND #role = :vol AND #st = :active")
        add_audit(tx, log_id, actor, "ORG_APPLIED", "org", org_id, None, {"type": org_type, "area": area}, now)
        return tx

    run(db, log_id, build, lambda: None)
    return org_view(must_get(db, "Organisations", "organisation", org_id=_applied_org(db, log_id, org_id)))


def _applied_org(db, log_id, org_id):
    """On a repeated key, the first call's organisation is named in the audit entry."""
    entry = get(db, "AuditLog", log_id=log_id)
    return entry["entity_id"] if entry else org_id


def list_orgs(db, actor, status=None):
    """Admin only. A scan is fine here: there are few organisations."""
    require_role(actor, "admin")
    if status is not None and not is_one_of(status, ORG_STATUSES):
        raise RuleError("INVALID", "Status must be PENDING, APPROVED, REJECTED or SUSPENDED.")
    kwargs = {"ConsistentRead": True, "FilterExpression": "attribute_not_exists(is_key)"}
    orgs = []
    while True:
        reply = db.table("Organisations").scan(**kwargs)
        orgs.extend(org_view(plain(o)) for o in reply["Items"])
        if "LastEvaluatedKey" not in reply:
            break
        kwargs["ExclusiveStartKey"] = reply["LastEvaluatedKey"]
    orgs = [o for o in orgs if status in (None, o["status"])]
    return sorted(orgs, key=lambda o: (o["status"] != "PENDING", o["name"]))


def set_org_status(db, actor, key, org_id, status, verified_how=None, now=None):
    """Approve, reject, suspend or reactivate. Approving also gives the applicant the role and org_id,
    in the same transaction as the status and the audit entry."""
    now = now or utcnow()
    require_role(actor, "admin")
    if verified_how is not None:
        verified_how = clean_name(verified_how)
    if not is_one_of(status, ORG_STATUSES):
        raise RuleError("INVALID", "Status must be PENDING, APPROVED, REJECTED or SUSPENDED.")
    log_id = idempotent_id(actor, key)

    def build(log_id):
        org = get(db, "Organisations", org_id=org_id) if not org_id.startswith(ORG_KEY_PREFIX) else None
        if org is None:
            raise RuleError("NOT_FOUND", "This organisation does not exist. Refresh the page.")
        if (org["status"], status) not in ORG_TRANSITIONS:
            raise wrong_status(f"An organisation that is {org['status']} cannot become {status}.", org_view(org))
        tx = Tx(db)
        values = {":new": status, ":old": org["status"]}
        sets = "SET #s = :new"
        if verified_how:
            sets += ", verified_how = :how"
            values[":how"] = verified_how
        tx.update("Organisations", {"org_id": org_id}, sets, {"#s": "status"}, values, condition="#s = :old")
        if status == "APPROVED" and org["status"] == "PENDING":
            _promote_applicant(db, tx, org)
        add_audit(tx, log_id, actor, f"ORG_{status}", "org", org_id, {"status": org["status"]},
                  {"status": status}, now)
        return tx

    run(db, log_id, build, lambda: None)
    return org_view(must_get(db, "Organisations", "organisation", org_id=org_id))


def _promote_applicant(db, tx, org):
    profile = profile_by_ref(db, org["applicant_ref"])
    if profile is None:
        raise RuleError("APPLICANT_GONE", "The person who applied no longer has an account.")
    if profile["status"] != "ACTIVE" or profile["role"] != "volunteer":
        raise wrong_status("The applicant is suspended or already has another role.")
    if profile.get("active_load_id"):
        raise RuleError("HAS_ACTIVE_LOAD", "This person is carrying a load. Approve after they finish or return it.")
    # The condition repeats the checks, so a claim made after our read makes the transaction fail and be read again.
    tx.update("Profiles", {"user_id": profile["user_id"]}, "SET #role = :role, org_id = :org",
              {"#role": "role", "#a": "active_load_id", "#st": "status"},
              {":role": ORG_TYPES[org["type"]], ":org": org["org_id"], ":vol": "volunteer", ":active": "ACTIVE"},
              condition="#role = :vol AND #st = :active AND attribute_not_exists(#a)")


def set_user_status(db, actor, key, ref, status, now=None):
    """Suspend or reactivate one account. Only status changes here, so no call can make an admin."""
    now = now or utcnow()
    require_role(actor, "admin")
    if not is_one_of(status, ("ACTIVE", "SUSPENDED")):
        raise RuleError("INVALID", "Status must be ACTIVE or SUSPENDED.")
    if ref == actor.ref:
        raise RuleError("FORBIDDEN", "You cannot change your own account.")
    log_id = idempotent_id(actor, key)

    def build(log_id):
        profile = profile_by_ref(db, ref)
        if profile is None:
            raise RuleError("NOT_FOUND", "This account does not exist. Refresh the page.")
        if profile["status"] == status:
            raise wrong_status(f"This account is already {status}.", public_profile(profile))
        tx = Tx(db)
        tx.update("Profiles", {"user_id": profile["user_id"]}, "SET #st = :new", {"#st": "status"},
                  {":new": status, ":old": profile["status"]}, condition="#st = :old")
        add_audit(tx, log_id, actor, f"USER_{status}", "user", ref, {"status": profile["status"]},
                  {"status": status}, now)
        return tx

    run(db, log_id, build, lambda: None)
    return public_profile(profile_by_ref(db, ref))


# ---------- lists for the keeper and shelter screens ----------

def list_stock(db, actor):
    require_role(actor, "keeper")
    org = require_org(db, actor, "collection_point")
    rows, kwargs = [], {"ConsistentRead": True, "KeyConditionExpression": Key("point_id").eq(org["org_id"])}
    while True:
        reply = db.table("Stock").query(**kwargs)
        rows.extend(plain(r) for r in reply["Items"])
        if "LastEvaluatedKey" not in reply:
            break
        kwargs["ExclusiveStartKey"] = reply["LastEvaluatedKey"]
    return sorted(({"item": r["item"], "size_label": r["size_label"], "qty": r["qty"]} for r in rows),
                  key=lambda r: (r["item"], r["size_label"]))


def list_loads_of_point(db, actor):
    """The keeper's own loads. Indexes only find candidates; the table read decides."""
    require_role(actor, "keeper")
    org = require_org(db, actor, "collection_point")
    ids = [h["load_id"] for status in ("AVAILABLE", "CLAIMED", "IN_TRANSIT", "CLOSED")
           for h in query_index(db, "Loads", "by_status", "status", status)]
    loads = batch_get(db, "Loads", "load_id", ids).values()
    mine = [{k: v for k, v in load.items() if k != "stop_ids"} for load in loads if load["point_id"] == org["org_id"]]
    return sorted(mine, key=lambda load: load["created_at"], reverse=True)


def list_requests_of_shelter(db, actor):
    require_role(actor, "shelter")
    org = require_org(db, actor, "shelter")
    ids = [h["request_id"] for item in ITEMS for h in query_index(db, "Requests", "by_item", "item", item)]
    found = batch_get(db, "Requests", "request_id", ids).values()
    mine = [{**r, "open": ledger.request_open(r)} for r in found if r["org_id"] == org["org_id"]]
    return sorted(mine, key=lambda r: r["created_at"], reverse=True)


def idempotent_id(actor, key):
    if not key:
        raise RuleError("NO_IDEMPOTENCY_KEY", "Send an Idempotency-Key header with every change.")
    return audit_id(actor.ref, key)
