"""Test helpers: a small simulated world, the full invariant check, and a race runner.

All names are invented. Coordinates are approximate area centres in Patna (PLAN.md section 10).
"""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

from core import ledger, rules
from core.db import get, plain, to_db
from core.errors import RuleError

PLACES = {
    "Gandhi Maidan": (25.617, 85.145),
    "Kankarbagh": (25.594, 85.160),
    "Rajendra Nagar": (25.603, 85.165),
    "Boring Road": (25.615, 85.115),
    "Danapur": (25.630, 85.045),
}


class World:
    def __init__(self, db):
        self.db = db
        self.total_added = 0  # every item ever added to stock
        self.count = 0

    def _next(self):
        self.count += 1
        return self.count

    @staticmethod
    def key():
        return uuid.uuid4().hex

    # ----- people and organisations, written directly (their API comes in Stage 3) -----

    def _org(self, org_type, name, area):
        org_id = f"org_{self._next()}"
        lat, lng = PLACES[area]
        self.db.table("Organisations").put_item(Item=to_db({
            "org_id": org_id, "type": org_type, "name": name, "area": area, "lat": lat, "lng": lng,
            "status": "APPROVED", "verified_how": "test"}))
        return org_id

    def person(self, role, org_id=None):
        n = self._next()
        item = {"user_id": f"user-{n}", "ref": f"u_{n}", "role": role, "status": "ACTIVE",
                "display_name": f"Test {role} {n}", "language": "en"}
        if org_id:
            item["org_id"] = org_id
        self.db.table("Profiles").put_item(Item=item)
        return rules.load_actor(self.db, item["user_id"])

    def point(self, area="Gandhi Maidan", name=None):
        return self.person("keeper", self._org("collection_point", name or f"{area} Point", area))

    def shelter(self, area, name=None):
        return self.person("shelter", self._org("shelter", name or f"{area} Night Shelter", area))

    def volunteer(self):
        return self.person("volunteer")

    def admin(self):
        return self.person("admin")

    # ----- stock, loads and requests through the rules -----

    def add_stock(self, keeper, qty, size_label="double", now=None):
        rules.add_stock(self.db, keeper, self.key(), "blanket", size_label, qty, now)
        self.total_added += qty

    def make_load(self, keeper, size, size_label="double", now=None):
        self.add_stock(keeper, size, size_label, now)
        return rules.create_load(self.db, keeper, self.key(), "blanket", size_label, size, now)["load_id"]

    def ask(self, shelter, needed, urgency="tonight", size_label="any", now=None):
        return rules.create_request(self.db, shelter, self.key(), "blanket", size_label, urgency, needed,
                                    now)["request_id"]

    # ----- reading -----

    def load(self, load_id):
        return rules.load_view(self.db, load_id)

    def request(self, request_id):
        return rules.request_view(self.db, request_id)

    def profile(self, actor):
        return get(self.db, "Profiles", user_id=actor.user_id)

    def active_stops(self, load_id):
        return {s["request_id"]: s for s in self.load(load_id)["stops"] if s["status"] in rules.ACTIVE}

    def notices(self, actor):
        return [n["type"] for n in scan(self.db, "Notices") if n["user_ref"] == actor.ref]


def scan(db, table):
    items, kwargs = [], {"ConsistentRead": True}
    while True:
        reply = db.table(table).scan(**kwargs)
        items.extend(plain(i) for i in reply["Items"])
        if "LastEvaluatedKey" not in reply:
            return items
        kwargs["ExclusiveStartKey"] = reply["LastEvaluatedKey"]


def check_all(world, where=""):
    """Both equations, stops agree with loads and requests, one active load per volunteer,
    and no items appear or disappear."""
    db = world.db
    loads, requests = scan(db, "Loads"), scan(db, "Requests")
    stops, stock, profiles = scan(db, "Stops"), scan(db, "Stock"), scan(db, "Profiles")
    active = [s for s in stops if s["status"] in rules.ACTIVE]
    profile_of = {p["ref"]: p for p in profiles}

    for load in loads:
        name = f"{where} load {load['load_id']}"
        assert not ledger.load_problems(load), (name, ledger.load_problems(load), load)
        mine = [s for s in active if s["load_id"] == load["load_id"]]
        assert sum(s["qty"] for s in mine) == load["assigned"], (name, "assigned != active stops")
        assert all(s["qty"] > 0 for s in mine), name
        assert len(mine) <= rules.STOP_LIMIT, (name, "too many stops")
        assert len({s["request_id"] for s in mine}) == len(mine), (name, "two stops for one request")
        if load["status"] == "AVAILABLE":
            assert load["assigned"] == load["delivered"] == 0 and "volunteer_ref" not in load, name
        if load["status"] == "CLOSED":
            assert load["assigned"] == load["unassigned"] == 0, name
        if load["status"] in ("CLAIMED", "IN_TRANSIT"):
            owner = profile_of[load["volunteer_ref"]]
            assert owner.get("active_load_id") == load["load_id"], (name, "profile does not hold this load")

    for profile in profiles:
        if profile.get("active_load_id"):
            load = next(x for x in loads if x["load_id"] == profile["active_load_id"])
            assert load["status"] in ("CLAIMED", "IN_TRANSIT") and load["volunteer_ref"] == profile["ref"], \
                (where, "stale active_load_id", profile)

    for request in requests:
        name = f"{where} request {request['request_id']}"
        assert not ledger.request_problems(request), (name, ledger.request_problems(request), request)
        mine = [s for s in active if s["request_id"] == request["request_id"]]
        assert sum(s["qty"] for s in mine) == request["reserved"], (name, "reserved != active stops")
        delivered = sum(s["delivered_qty"] for s in stops
                        if s["request_id"] == request["request_id"] and s["status"] == "DELIVERED")
        assert delivered == request["delivered"], (name, "delivered != delivered stops")
        expected = ledger.request_status(request["needed"], request["reserved"], request["delivered"],
                                         request["cancelled"])
        assert request["status"] == expected, (name, request["status"], expected)

    assert all(row["qty"] >= 0 for row in stock), (where, "negative stock")
    on_shelf = sum(row["qty"] for row in stock)
    in_loads = sum(load["assigned"] + load["unassigned"] for load in loads)
    delivered = sum(load["delivered"] for load in loads)
    assert on_shelf + in_loads + delivered == world.total_added, \
        (where, "items appeared or disappeared", on_shelf, in_loads, delivered, world.total_added)
    assert delivered == sum(r["delivered"] for r in requests), (where, "load and request totals differ")


def race(calls):
    """Start all calls at the same moment. Returns ("ok", result) or (http_status, code) for each."""
    barrier = threading.Barrier(len(calls))

    def go(call):
        barrier.wait()
        try:
            return ("ok", call())
        except RuleError as error:
            return (error.status, error.code)

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(go, calls))
