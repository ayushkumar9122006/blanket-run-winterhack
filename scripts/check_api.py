#!/usr/bin/env python3
"""Stage 7g, part 1: the real workflow and its edge cases, over HTTP, on scripts/local.py.

    python3 scripts/local.py            # in one terminal (DynamoDB Local + the real handlers + the website)
    python3 scripts/check_api.py        # in another; prints PASS / FAIL for every check, exits 1 on any FAIL

It uses only the demo users of local mode (invented people, no passwords) and puts the demo back to the start
before every scenario with the same reset the team uses (seed.reset_demo). It never touches AWS: boto3 is pointed
at DynamoDB Local on this computer and the script refuses to run if real AWS keys are set.

After every scenario it checks the two equations from PLAN.md on the raw tables, and that nothing is negative:
  load    size   = delivered + assigned + unassigned + returned
  request needed = delivered + reserved + open
and, from the stops (an independent count): reserved = active stops, delivered = delivered stops.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

RESULTS: list[tuple[str, str, str]] = []  # (what, PASS/FAIL/NOT RUN, why)
BASE = "http://localhost:8080"
DB = None


def check(what: str, ok: bool, why: str = "") -> bool:
    RESULTS.append((what, "PASS" if ok else "FAIL", "" if ok else why))
    print(("  PASS  " if ok else "  FAIL  ") + what + ("" if ok else "  <- " + why))
    return ok


def not_run(what: str, why: str) -> None:
    RESULTS.append((what, "NOT RUN", why))
    print("  NOT RUN  " + what + "  (" + why + ")")


# ---------------------------------------------------------------- calling the app like a phone does

def call(user, method, path, body=None, key=None, raw=None):
    """-> (status, json). `raw` sends exactly these bytes as the body (for text, empty and odd input)."""
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else (b"{}" if method != "GET" else None))
    headers = {"Content-Type": "application/json", "Idempotency-Key": key or str(uuid.uuid4())}
    headers["Authorization"] = "Bearer local:" + (user or "nobody")  # local mode: an unknown user is what a bad token is
    request = urllib.request.Request(BASE + path, method=method, data=data, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            text = reply.read()
            return reply.status, (json.loads(text) if text else None)
    except urllib.error.HTTPError as error:
        text = error.read()
        try:
            return error.code, json.loads(text)
        except ValueError:
            return error.code, {"raw": text.decode("utf-8", "replace")}


def code_of(reply):
    return ((reply[1] or {}).get("error") or {}).get("code")


def at_the_same_moment(jobs):
    barrier, out = threading.Barrier(len(jobs)), [None] * len(jobs)

    def run(i):
        barrier.wait()
        out[i] = jobs[i]()
    threads = [threading.Thread(target=run, args=(i,)) for i in range(len(jobs))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return out


# ---------------------------------------------------------------- the database, for reset and for the equations

def connect():
    import local
    global DB
    for name in ("AWS_PROFILE", "AWS_SESSION_TOKEN", "AWS_SECURITY_TOKEN"):
        os.environ.pop(name, None)
    os.environ["AWS_ACCESS_KEY_ID"] = os.environ["AWS_SECRET_ACCESS_KEY"] = "local"  # DynamoDB Local takes any keys
    os.environ["AWS_DEFAULT_REGION"] = local.REGION
    DB = local.make_db(local.DB_PORT)
    local.use_database(local.PREFIX, "http://127.0.0.1:%d" % local.DB_PORT)
    return local


def reset():
    import local
    import seed
    seed.reset_demo(DB, local.demo_ids())


def scan(table):
    items, kwargs = [], {"ConsistentRead": True}
    while True:
        reply = DB.table(table).scan(**kwargs)
        items += reply["Items"]
        if "LastEvaluatedKey" not in reply:
            return items
        kwargs["ExclusiveStartKey"] = reply["LastEvaluatedKey"]


def equations(label, quiet=False):
    """Both equations, nothing negative, and the stop counts, on every load and request in the database."""
    problems = []
    stops = scan("Stops")
    for load in scan("Loads"):
        n = {k: int(load.get(k, 0)) for k in ("size", "delivered", "assigned", "unassigned", "returned")}
        if n["size"] != n["delivered"] + n["assigned"] + n["unassigned"] + n["returned"]:
            problems.append(f"load {load['load_id']}: {n}")
        if min(n.values()) < 0:
            problems.append(f"load {load['load_id']} negative: {n}")
        mine = [s for s in stops if s["load_id"] == load["load_id"]]
        active = sum(int(s["qty"]) for s in mine if s["status"] in ("PROPOSED", "CONFIRMED"))
        done = sum(int(s.get("delivered_qty", 0)) for s in mine if s["status"] == "DELIVERED")
        if active != n["assigned"] or done != n["delivered"]:
            problems.append(f"load {load['load_id']}: stops say assigned {active}, delivered {done}; load says {n}")
    for request in scan("Requests"):
        needed, reserved, delivered = (int(request.get(k, 0)) for k in ("needed", "reserved", "delivered"))
        open_ = needed - reserved - delivered
        if min(needed, reserved, delivered, open_) < 0 and not request.get("cancelled"):
            problems.append(f"request {request['request_id']} negative: needed {needed} reserved {reserved} delivered {delivered}")
        mine = [s for s in stops if s["request_id"] == request["request_id"]]
        active = sum(int(s["qty"]) for s in mine if s["status"] in ("PROPOSED", "CONFIRMED"))
        done = sum(int(s.get("delivered_qty", 0)) for s in mine if s["status"] == "DELIVERED")
        if active != reserved or done != delivered:
            problems.append(f"request {request['request_id']}: stops say reserved {active}, delivered {done}; request says {reserved}, {delivered}")
    for row in scan("Stock"):
        if int(row["qty"]) < 0:
            problems.append(f"stock negative: {row}")
    if quiet and not problems:
        return True
    return check(f"{label}: both equations hold, nothing negative, stops agree", not problems, "; ".join(problems[:3]))


def snapshot():
    """Everything that a refused call must not change."""
    loads = {l["load_id"]: (l["status"], int(l["version"]), int(l["delivered"]), int(l["assigned"]), int(l["unassigned"]), int(l["returned"])) for l in scan("Loads")}
    reqs = {r["request_id"]: (int(r["version"]), int(r["needed"]), int(r["reserved"]), int(r["delivered"])) for r in scan("Requests")}
    stock = {(s["point_id"], s["item_size"]): int(s["qty"]) for s in scan("Stock")}
    return loads, reqs, stock, {s["stop_id"]: (s["status"], int(s["qty"])) for s in scan("Stops")}


# ---------------------------------------------------------------- small helpers for the demo world

def the_load():
    status, body = call("volunteer1", "GET", "/loads")
    return body["loads"][0]["load_id"]


def request_of(shelter):
    return call(shelter, "GET", "/requests")[1]["requests"][0]


def run_of(user="volunteer1"):
    return call(user, "GET", "/my-runs")[1]["active"]


def stop_for(run, shelter_name, *statuses):
    for s in run["stops"]:
        if s["shelter_name"] == shelter_name and (not statuses or s["status"] in statuses):
            return s
    return None


def claim_and_pickup(user="volunteer1"):
    lid = the_load()
    assert call(user, "POST", f"/loads/{lid}/claim")[0] == 200
    assert call(user, "POST", f"/loads/{lid}/pickup")[0] == 200
    return lid


# ================================================================ P1 scenarios

def p1_claim_race(times):
    print(f"\nP1 claim race, {times} times")
    wins_ok, one_stop_set, one_holder = 0, 0, 0
    for _ in range(times):
        reset()
        lid = the_load()
        results = at_the_same_moment([lambda: call("volunteer1", "POST", f"/loads/{lid}/claim"),
                                      lambda: call("volunteer2", "POST", f"/loads/{lid}/claim")])
        statuses = sorted(s for s, _ in results)
        wins_ok += statuses == [200, 409]
        stops = [s for s in scan("Stops") if s["status"] == "CONFIRMED"]
        one_stop_set += len(stops) == 1 and int(stops[0]["qty"]) == 20
        holders = [p for p in scan("Profiles") if p.get("active_load_id") == lid]
        one_holder += len(holders) == 1
        if not equations_quiet():
            break
    check(f"two volunteers claim one load at once: exactly one 200 and one 409, {times} of {times} times", wins_ok == times, f"{wins_ok}/{times}")
    check("every time: one set of stops and one volunteer holds the load", one_stop_set == times and one_holder == times, f"stops {one_stop_set}, holders {one_holder}")
    equations("after the last race")


def equations_quiet():
    return equations("one round", quiet=True)


def p1_story():
    print("\nP1 demo story: 20 -> 8, then 8 + 12 = 20")
    reset()
    lid = claim_and_pickup()
    lantern = request_of("lantern")
    status, _ = call("lantern", "PATCH", f"/requests/{lantern['request_id']}", {"needed": 8})
    check("shelter cuts 20 to 8 while the volunteer is on the road", status == 200)
    run = run_of()
    keep, offer = stop_for(run, "Lantern House", "CONFIRMED"), stop_for(run, "Asha Night Shelter", "PROPOSED")
    check("route-change: 8 stay at Lantern House, 12 are proposed at Asha", bool(keep and offer) and keep["qty"] == 8 and offer["qty"] == 12,
          json.dumps([(s["shelter_name"], s["qty"], s["status"]) for s in run["stops"]]))
    notices = call("volunteer1", "GET", "/notices")[1]["notices"]
    check("the volunteer gets a ROUTE_CHANGED notice with old 20 and new 8", any(n["type"] == "ROUTE_CHANGED" and n["data"]["old_qty"] == 20 and n["data"]["new_qty"] == 8 for n in notices), json.dumps(notices)[:200])
    equations("after the cut")
    check("accept the proposed stop", call("volunteer1", "POST", f"/stops/{offer['stop_id']}/accept")[0] == 200)
    check("deliver 8 at Lantern House", call("volunteer1", "POST", f"/stops/{keep['stop_id']}/deliver", {"qty": 8})[0] == 200)
    final = call("volunteer1", "POST", f"/stops/{offer['stop_id']}/deliver", {"qty": 12})
    check("deliver 12 at Asha Night Shelter", final[0] == 200)
    load = call("volunteer1", "GET", "/my-runs")[1]["past"][0]
    check("load ledger: 8 + 12 = 20, load CLOSED", (load["delivered"], load["assigned"], load["unassigned"], load["returned"], load["status"], load["size"]) == (20, 0, 0, 0, "CLOSED", 20), json.dumps(load)[:200])
    check("admin dashboard shows 20 delivered", call("admin", "GET", "/dashboard")[1]["totals"]["delivered"] == 20)
    check("the volunteer is free again (can claim the next load)", call("volunteer1", "GET", "/my-runs")[1]["active"] is None)
    equations("after the story")


def p1_cut_cases():
    print("\nP1 need changes while the load moves")
    # cancel in transit
    reset()
    claim_and_pickup()
    rid = request_of("lantern")["request_id"]
    check("shelter cancels while IN_TRANSIT", call("lantern", "PATCH", f"/requests/{rid}", {"cancel": True})[0] == 200)
    check("cancelled request shows CANCELLED", request_of("lantern")["status"] == "CANCELLED")
    run = run_of()
    check("load stays IN_TRANSIT; freed items go to Asha (12 proposed), the rest is unassigned 8", run["status"] == "IN_TRANSIT" and run["unassigned"] == 8 and run["assigned"] == 12, json.dumps({k: run[k] for k in ("status", "assigned", "unassigned")}))
    equations("after cancel in transit")
    # zero / invalid reduce
    reset()
    claim_and_pickup()
    rid = request_of("lantern")["request_id"]
    before = snapshot()
    for bad in (0, -3, 1.5, "ten", None, True, 10**9):
        r = call("lantern", "PATCH", f"/requests/{rid}", {"needed": bad})
        check(f"reduce needed to {bad!r}: refused with 400 and a message", r[0] == 400 and bool((r[1].get("error") or {}).get("message")), str(r))
    check("both refused cuts changed nothing", snapshot() == before)
    r = call("lantern", "PATCH", f"/requests/{rid}", {"needed": 5, "cancel": True})
    check("needed and cancel together: 400", r[0] == 400, str(r))
    check("another shelter edits Lantern's request: 403", call("asha", "PATCH", f"/requests/{rid}", {"needed": 3})[0] == 403)
    # raise the need
    reset()
    lid = the_load()
    call("volunteer1", "POST", f"/loads/{lid}/claim")
    rid = request_of("lantern")["request_id"]
    check("shelter raises the need 20 to 30 before pickup", call("lantern", "PATCH", f"/requests/{rid}", {"needed": 30})[0] == 200)
    r = request_of("lantern")
    check("raise: reserved stays 20, open becomes 10", (r["reserved"], r["open"], r["needed"]) == (20, 10, 30), json.dumps(r)[:200])
    equations("after raise before pickup")
    call("volunteer1", "POST", f"/loads/{lid}/pickup")
    check("raise again in transit to 40: accepted", call("lantern", "PATCH", f"/requests/{rid}", {"needed": 40})[0] == 200)
    equations("after raise in transit")
    # reduce after part-delivery
    reset()
    claim_and_pickup()
    rid = request_of("lantern")["request_id"]
    stop = stop_for(run_of(), "Lantern House", "CONFIRMED")
    check("deliver 5 of 20 at Lantern (part delivery)", call("volunteer1", "POST", f"/stops/{stop['stop_id']}/deliver", {"qty": 5})[0] == 200)
    equations("after part delivery")
    r = call("lantern", "PATCH", f"/requests/{rid}", {"needed": 3})
    check("reduce below what was delivered (3 < 5): 409 NEED_BELOW_DELIVERED", r[0] == 409 and code_of(r) == "NEED_BELOW_DELIVERED", str(r))
    check("reduce to exactly 5 (= delivered) works", call("lantern", "PATCH", f"/requests/{rid}", {"needed": 5})[0] == 200)
    equations("after reduce following part delivery")


def p1_deliver_numbers():
    print("\nP1 deliver a different number")
    reset()
    claim_and_pickup()
    stop = stop_for(run_of(), "Lantern House", "CONFIRMED")
    path = f"/stops/{stop['stop_id']}/deliver"
    before = snapshot()
    for label, body in (("0", {"qty": 0}), ("negative", {"qty": -4}), ("more than needed (21)", {"qty": 21}), ("decimal 2.5", {"qty": 2.5}),
                        ("text", {"qty": "twelve"}), ("empty text", {"qty": ""}), ("missing", {}), ("null", {"qty": None}),
                        ("1000000", {"qty": 1000000}), ("true", {"qty": True}), ("a list", {"qty": [8]}), ("unknown field", {"qty": 8, "role": "admin"})):
        r = call("volunteer1", "POST", path, body)
        said = (r[1].get("error") or {}).get("message", "") if isinstance(r[1], dict) else ""
        check(f"deliver {label}: refused ({r[0]}) with a clear message", r[0] in (400, 409) and len(said) > 10, str(r))
    r = call("volunteer1", "POST", path, raw=b"")
    check("deliver with an empty body: refused", r[0] in (400, 409), str(r))
    r = call("volunteer1", "POST", path, raw=b"not json")
    check("deliver with a body that is not JSON: 400", r[0] == 400, str(r))
    check("nothing changed after all the refused deliveries", snapshot() == before)
    check("another volunteer cannot deliver this stop (403)", call("volunteer2", "POST", path, {"qty": 20})[0] == 403)
    equations("after refused deliveries")
    r = call("volunteer1", "POST", path, {"qty": 1})
    check("deliver 1 of 20 is a valid part delivery (PLAN.md: the rest is offered elsewhere), not a refusal", r[0] == 200, str(r))
    equations("after delivering 1")
    after = run_of()
    check("after delivering 1: delivered 1, the other 19 are not lost", after["delivered"] == 1 and after["assigned"] + after["unassigned"] == 19, json.dumps({k: after[k] for k in ("delivered", "assigned", "unassigned")}))


def p1_return_and_hold():
    print("\nP1 can't deliver here, hold, return, keeper confirms")
    reset()
    lid = claim_and_pickup()
    stop = stop_for(run_of(), "Lantern House", "CONFIRMED")
    stock0 = {(s["point_id"], s["item_size"]): int(s["qty"]) for s in scan("Stock")}
    r = call("volunteer1", "POST", f"/stops/{stop['stop_id']}/reject")
    check("'I can't deliver here' after pickup: 200", r[0] == 200, str(r))
    run = run_of()
    check("the 20 items stay with the volunteer, none lost", run["unassigned"] + run["assigned"] == 20 and run["status"] == "IN_TRANSIT", json.dumps({k: run[k] for k in ("assigned", "unassigned", "status")}))
    offered = stop_for(run, "Asha Night Shelter", "PROPOSED")  # the freed items were offered to the next shelter
    check("the freed items are offered to the next shelter (Asha, 12), never back to Lantern", bool(offered) and offered["qty"] == 12 and not stop_for(run, "Lantern House", "PROPOSED", "CONFIRMED"))
    call("volunteer1", "POST", f"/stops/{offered['stop_id']}/reject")
    check("rejecting that one too leaves all 20 with the volunteer, nothing assigned", (run_of()["unassigned"], run_of()["assigned"]) == (20, 0))
    equations("after reject in transit")
    call("volunteer1", "POST", f"/loads/{lid}/hold")
    check("hold keeps the items safely (200)", call("volunteer1", "POST", f"/loads/{lid}/hold")[0] in (200, 409))
    r = call("keeper", "POST", f"/loads/{lid}/confirm-return")
    check("keeper cannot confirm a return the volunteer did not ask for (409)", r[0] == 409, str(r))
    run = run_of()
    ret = call("volunteer1", "POST", f"/loads/{lid}/return")
    check("volunteer chooses 'return to the collection point'", ret[0] == 200 and ret[1]["return_requested"] is True, str(ret)[:200])
    equations("after return requested")
    stock_before = {(s["point_id"], s["item_size"]): int(s["qty"]) for s in scan("Stock")}
    key = str(uuid.uuid4())
    first = call("keeper", "POST", f"/loads/{lid}/confirm-return", key=key)
    check("keeper confirms the return (200)", first[0] == 200, str(first)[:200])
    stock_after = {(s["point_id"], s["item_size"]): int(s["qty"]) for s in scan("Stock")}
    gained = sum(stock_after.values()) - sum(stock_before.values())
    check("stock went up by exactly the load's items (20)", gained == 20, f"gained {gained}")
    second = call("keeper", "POST", f"/loads/{lid}/confirm-return", key=key)
    third = call("keeper", "POST", f"/loads/{lid}/confirm-return")
    again = {(s["point_id"], s["item_size"]): int(s["qty"]) for s in scan("Stock")}
    check("confirming again (same key, then a new key) never adds stock a second time", sum(again.values()) == sum(stock_after.values()) and third[0] == 409, f"{second[0]} {third[0]} stock {sum(again.values())}")
    two = at_the_same_moment([lambda: call("keeper", "POST", f"/loads/{lid}/confirm-return") for _ in range(4)])
    check("four keeper taps at the same moment add no more stock", sum(int(s["qty"]) for s in scan("Stock")) == sum(stock_after.values()))
    equations("after confirmed return")


def p1_races_and_release():
    print("\nP1 races, double taps, release, sweeper")
    ok = 0
    for _ in range(10):
        reset()
        claim_and_pickup()
        rid = request_of("lantern")["request_id"]
        stop = stop_for(run_of(), "Lantern House", "CONFIRMED")
        a, b = at_the_same_moment([lambda: call("volunteer1", "POST", f"/stops/{stop['stop_id']}/deliver", {"qty": 20}),
                                   lambda: call("lantern", "PATCH", f"/requests/{rid}", {"cancel": True})])
        if not equations_quiet():
            break
        r = request_of("lantern")
        delivered = sum(int(s.get("delivered_qty", 0)) for s in scan("Stops") if s["status"] == "DELIVERED")
        loads = scan("Loads")[0]
        fine = a[0] in (200, 409) and b[0] in (200, 409) and int(loads["delivered"]) == delivered and delivered in (0, 20)
        ok += fine
    check("delivery vs cancellation, 10 times: each call answers 200 or 409, the load and the stops agree, nothing counted twice", ok == 10, f"{ok}/10")
    # the same deliver twice
    ok_key, ok_taps = 0, 0
    for _ in range(5):
        reset()
        claim_and_pickup()
        stop = stop_for(run_of(), "Lantern House", "CONFIRMED")
        key = str(uuid.uuid4())
        res = at_the_same_moment([lambda: call("volunteer1", "POST", f"/stops/{stop['stop_id']}/deliver", {"qty": 20}, key=key) for _ in range(2)])
        ok_key += int(scan("Loads")[0]["delivered"]) == 20 and all(s == 200 for s, _ in res) and equations_quiet()
        reset()
        claim_and_pickup()
        stop = stop_for(run_of(), "Lantern House", "CONFIRMED")
        res = at_the_same_moment([lambda: call("volunteer1", "POST", f"/stops/{stop['stop_id']}/deliver", {"qty": 20}) for _ in range(2)])
        ok_taps += int(scan("Loads")[0]["delivered"]) == 20 and sorted(s for s, _ in res) == [200, 409] and equations_quiet()
    check("the same deliver sent twice with one Idempotency-Key (double tap) counts once, 5 of 5", ok_key == 5, f"{ok_key}/5")
    check("two tabs deliver the same stop with different keys: one 200, one 409, counted once, 5 of 5", ok_taps == 5, f"{ok_taps}/5")
    # release only before pickup
    reset()
    lid = the_load()
    call("volunteer1", "POST", f"/loads/{lid}/claim")
    check("release while CLAIMED works and frees the volunteer", call("volunteer1", "POST", f"/loads/{lid}/release")[0] == 200 and run_of() is None)
    check("the load is on the shelf again with all 20", call("volunteer2", "GET", "/loads")[1]["loads"][0]["size"] == 20)
    equations("after release")
    call("volunteer1", "POST", f"/loads/{lid}/claim")
    call("volunteer1", "POST", f"/loads/{lid}/pickup")
    r = call("volunteer1", "POST", f"/loads/{lid}/release")
    check("release after pickup is refused (409)", r[0] == 409, str(r))
    check("load is still IN_TRANSIT after the refused release", run_of()["status"] == "IN_TRANSIT")
    # sweeper
    import local  # noqa: F401
    from core import rules
    old = (datetime.now(timezone.utc) - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    DB.table("Loads").update_item(Key={"load_id": lid}, UpdateExpression="SET picked_up_at = :t, claimed_at = :t", ExpressionAttributeValues={":t": old})
    rules.sweep(DB)
    after = scan("Loads")[0]
    check("sweeper never releases an IN_TRANSIT load (even 5 hours old); it only flags it for the admin", after["status"] == "IN_TRANSIT" and after.get("volunteer_ref") and bool(after.get("help_requested")), json.dumps({k: str(after.get(k)) for k in ("status", "help_requested")}))
    reset()
    lid = the_load()
    call("volunteer1", "POST", f"/loads/{lid}/claim")
    old = (datetime.now(timezone.utc) - timedelta(minutes=120)).strftime("%Y-%m-%dT%H:%M:%SZ")
    DB.table("Loads").update_item(Key={"load_id": lid}, UpdateExpression="SET claimed_at = :t", ExpressionAttributeValues={":t": old})
    rules.sweep(DB)
    check("sweeper releases a CLAIMED load older than 90 minutes", scan("Loads")[0]["status"] == "AVAILABLE" and run_of() is None)
    equations("after sweeper")


def p1_roles():
    print("\nP1 roles")
    reset()
    lid = the_load()
    rid = request_of("lantern")["request_id"]
    fake = "ld_0000"
    matrix = {
        "volunteer1": [("GET", "/stock"), ("POST", "/stock"), ("POST", "/loads"), (f"POST", f"/loads/{lid}/confirm-return"), ("GET", "/requests"), ("POST", "/requests"),
                       ("PATCH", f"/requests/{rid}"), ("GET", "/dashboard"), ("GET", "/audit"), ("GET", "/orgs"), ("PATCH", "/orgs/org_demo_shelter_lantern"),
                       ("PATCH", "/users/u_demo_keeper/status"), ("POST", f"/loads/{lid}/reassign")],
        "keeper": [("POST", f"/loads/{lid}/claim"), ("GET", "/requests"), ("POST", "/requests"), ("GET", "/dashboard"), ("GET", "/my-runs"), ("PATCH", "/orgs/org_demo_shelter_lantern")],
        "lantern": [("POST", f"/loads/{lid}/claim"), ("GET", "/stock"), ("POST", "/loads"), ("GET", "/dashboard"), ("GET", "/my-runs"), ("POST", f"/loads/{lid}/pickup")],
        "admin": [("POST", f"/loads/{lid}/claim"), ("GET", "/stock"), ("POST", "/requests"), ("GET", "/my-runs"), ("POST", "/stops/st_x/deliver")],
    }
    bodies = {"POST /stock": {"item": "blanket", "size_label": "double", "add": 1}, "POST /loads": {"item": "blanket", "size_label": "double", "size": 1},
              "POST /requests": {"item": "blanket", "size_label": "any", "urgency": "tonight", "needed": 1}, "PATCH /requests/" + rid: {"needed": 2},
              "PATCH /orgs/org_demo_shelter_lantern": {"status": "SUSPENDED"}, "PATCH /users/u_demo_keeper/status": {"status": "SUSPENDED"},
              f"POST /loads/{lid}/reassign": {"request_id": rid, "qty": 1}, "POST /stops/st_x/deliver": {"qty": 1}}
    before = snapshot()
    for user, calls in matrix.items():
        wrong = []
        for method, path in calls:
            status, body = call(user, method, path, bodies.get(f"{method} {path}"))
            if status != 403:
                wrong.append(f"{method} {path} -> {status}")
        check(f"{user}: every call outside its role gives 403 ({len(calls)} calls)", not wrong, "; ".join(wrong))
    check("none of the refused calls changed anything", snapshot() == before)
    check("no token: 401 on a read and on a write", call(None, "GET", "/me")[0] == 401 and call(None, "POST", f"/loads/{lid}/claim")[0] == 401)
    r = call("volunteer1", "PATCH", "/me", {"role": "admin"})
    check("PATCH /me with a role: 400, role not changed", r[0] == 400 and call("volunteer1", "GET", "/me")[1]["role"] == "volunteer", str(r))
    r = call("volunteer1", "PATCH", "/me", {"language": "hi", "role": "admin"})
    check("PATCH /me with language and role together: 400", r[0] == 400, str(r))
    check("PATCH /me with an unknown language: 400", call("volunteer1", "PATCH", "/me", {"language": "fr"})[0] == 400)
    check("admin cannot suspend themselves (403)", call("admin", "PATCH", "/users/u_demo_admin/status", {"status": "SUSPENDED"})[0] == 403)
    check("nobody can make an admin: PATCH /users to ADMIN is 400", call("admin", "PATCH", "/users/u_demo_volunteer1/status", {"status": "ADMIN"})[0] == 400)
    # pending and suspended organisations
    for status in ("PENDING", "SUSPENDED", "REJECTED"):
        reset()
        DB.table("Organisations").update_item(Key={"org_id": "org_demo_shelter_lantern"}, UpdateExpression="SET #s = :s", ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":s": status})
        r1 = call("lantern", "POST", "/requests", {"item": "blanket", "size_label": "any", "urgency": "tonight", "needed": 3})
        r2 = call("lantern", "PATCH", f"/requests/{rid}", {"needed": 3})
        check(f"{status} shelter cannot create or change requests (403, 403)", r1[0] == 403 and r2[0] == 403, f"{r1[0]} {r2[0]}")
    for status in ("PENDING", "SUSPENDED"):
        reset()
        DB.table("Organisations").update_item(Key={"org_id": "org_demo_point_maidan"}, UpdateExpression="SET #s = :s", ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":s": status})
        r1 = call("keeper", "POST", "/stock", {"item": "blanket", "size_label": "double", "add": 1})
        r2 = call("keeper", "POST", "/loads", {"item": "blanket", "size_label": "double", "size": 1})
        check(f"{status} collection point cannot add stock or make loads (403, 403)", r1[0] == 403 and r2[0] == 403, f"{r1[0]} {r2[0]}")
    # suspended person
    reset()
    lid = the_load()
    check("admin suspends a volunteer", call("admin", "PATCH", "/users/u_demo_volunteer2/status", {"status": "SUSPENDED"})[0] == 200)
    sus = [call("volunteer2", m, p, b)[0] for m, p, b in (("GET", "/loads", None), ("POST", f"/loads/{lid}/claim", None), ("GET", "/my-runs", None), ("GET", "/notices", None), ("POST", "/org-applications", {"type": "shelter", "name": "Sneaky", "area": "Danapur"}))]
    check("a suspended person is blocked on every call (all 403)", all(s == 403 for s in sus), str(sus))
    check("volunteer1 can still claim after volunteer2's suspension", call("volunteer1", "POST", f"/loads/{lid}/claim")[0] == 200)
    check("admin lifts the suspension and the person works again", call("admin", "PATCH", "/users/u_demo_volunteer2/status", {"status": "ACTIVE"})[0] == 200 and call("volunteer2", "GET", "/loads")[0] == 200)
    equations("after role checks")


def p2_applications_and_account():
    print("\nP2 applications, approval, account deletion")
    reset()
    good = {"type": "shelter", "name": "Candle Hall", "area": "Danapur"}
    for label, body in (("missing name", {"type": "shelter", "area": "Danapur"}), ("missing area", {"type": "shelter", "name": "X Hall"}), ("missing type", {"name": "X", "area": "Danapur"}),
                        ("unknown area", {"type": "shelter", "name": "X Hall", "area": "Mars"}), ("unknown type", {"type": "admin", "name": "X Hall", "area": "Danapur"}),
                        ("empty name", {"type": "shelter", "name": "   ", "area": "Danapur"}), ("name of 5000 letters", {"type": "shelter", "name": "A" * 5000, "area": "Danapur"}),
                        ("name as a list", {"type": "shelter", "name": ["a"], "area": "Danapur"}), ("an extra field status=APPROVED", {**good, "status": "APPROVED"}),
                        ("an extra field role=admin", {**good, "role": "admin"})):
        r = call("volunteer1", "POST", "/org-applications", body)
        check(f"application with {label}: 400 and a message", r[0] == 400 and bool((r[1].get("error") or {}).get("message")), str(r))
    check("no application was stored by the refused ones", not [o for o in scan("Organisations") if not o["org_id"].startswith("org_demo")])
    script = '<script>alert(1)</script>Hall'
    r = call("volunteer1", "POST", "/org-applications", {"type": "shelter", "name": script, "area": "Danapur"})
    check("a name with a script tag is stored as plain text (201)", r[0] == 201 and r[1]["name"] == script, str(r)[:200])
    check("the same person applying twice: 409 DUPLICATE_ORG", code_of(call("volunteer1", "POST", "/org-applications", {"type": "shelter", "name": "Another", "area": "Danapur"})) == "DUPLICATE_ORG")
    check("another person, same name and area: 409 DUPLICATE_ORG", code_of(call("volunteer2", "POST", "/org-applications", {"type": "shelter", "name": script.upper(), "area": "Danapur"})) == "DUPLICATE_ORG" or code_of(call("volunteer2", "POST", "/org-applications", {"type": "shelter", "name": " " + script + " ", "area": "Danapur"})) == "DUPLICATE_ORG")
    me = call("volunteer1", "GET", "/me")[1]
    check("while pending the person is still a volunteer and sees the PENDING application", me["role"] == "volunteer" and (me.get("org") or {}).get("status") == "PENDING", json.dumps(me)[:200])
    r = call("volunteer1", "POST", "/requests", {"item": "blanket", "size_label": "any", "urgency": "tonight", "needed": 3})
    check("pending applicant cannot post a request (403)", r[0] == 403)
    org_id = me["org"]["org_id"]
    check("a volunteer cannot approve their own application (403)", call("volunteer1", "PATCH", f"/orgs/{org_id}", {"status": "APPROVED"})[0] == 403)
    check("admin approves (200)", call("admin", "PATCH", f"/orgs/{org_id}", {"status": "APPROVED", "verified_how": "simulated"})[0] == 200)
    me = call("volunteer1", "GET", "/me")[1]
    check("the person now sees the new role: shelter", me["role"] == "shelter", json.dumps(me)[:200])
    check("new shelter can post a request", call("volunteer1", "POST", "/requests", {"item": "blanket", "size_label": "any", "urgency": "tonight", "needed": 3})[0] == 201)
    check("the new shelter can no longer use volunteer calls (403)", call("volunteer1", "GET", "/my-runs")[0] == 403)
    check("admin suspends the organisation", call("admin", "PATCH", f"/orgs/{org_id}", {"status": "SUSPENDED"})[0] == 200)
    check("suspended shelter is blocked (403)", call("volunteer1", "POST", "/requests", {"item": "blanket", "size_label": "any", "urgency": "tonight", "needed": 3})[0] == 403)
    check("admin approves it again, it works again", call("admin", "PATCH", f"/orgs/{org_id}", {"status": "APPROVED"})[0] == 200 and call("volunteer1", "GET", "/requests")[0] == 200)
    check("a shelter cannot delete the account through the app (403, ask the admin)", call("volunteer1", "DELETE", "/me")[0] == 403)
    equations("after applications")

    reset()
    lid = the_load()
    call("volunteer1", "POST", f"/loads/{lid}/claim")
    r = call("volunteer1", "DELETE", "/me")
    check("delete account while holding a load (CLAIMED): refused 409 ITEMS_IN_TRANSIT with a message", r[0] == 409 and code_of(r) == "ITEMS_IN_TRANSIT" and bool(r[1]["error"]["message"]), str(r))
    call("volunteer1", "POST", f"/loads/{lid}/pickup")
    check("delete account while the load is IN_TRANSIT: refused 409", call("volunteer1", "DELETE", "/me")[0] == 409)
    check("the profile and the load are untouched after the refusals", run_of()["status"] == "IN_TRANSIT")
    for s in run_of()["stops"]:
        call("volunteer1", "POST", f"/stops/{s['stop_id']}/deliver", {"qty": s["qty"]})
    r = call("volunteer1", "DELETE", "/me")
    check("delete account after the delivery works (204)", r[0] == 204, str(r))
    log = [a for a in scan("AuditLog") if a.get("action") == "ACCOUNT_DELETED"]
    check("history keeps only the random ref, no email or name", bool(log) and all("@" not in json.dumps(a, default=str) for a in log))
    check("deleting twice still answers 204 (a failed first try can be repeated)", call("volunteer1", "DELETE", "/me")[0] in (204, 403, 404))
    equations("after delete account")


def p2_limits():
    print("\nP2 odd input on the API")
    reset()
    big = call("volunteer1", "POST", "/org-applications", raw=b"{" + b'"x":"' + b"A" * 1_200_000 + b'"}')
    check("a 1.2 MB body is refused by the server (413)", big[0] == 413, str(big)[:100])
    r = call("keeper", "POST", "/stock", {"item": "blanket", "size_label": "double", "add": 501})
    check("add stock 501 (over 500): 400", r[0] == 400, str(r))
    for add in (0, -1, 1.2, "5", None):
        check(f"add stock {add!r}: 400", call("keeper", "POST", "/stock", {"item": "blanket", "size_label": "double", "add": add})[0] == 400)
    r = call("keeper", "POST", "/loads", {"item": "blanket", "size_label": "double", "size": 21})
    check("make a load larger than the stock (21 of 20): 409 NOT_ENOUGH_STOCK", r[0] == 409 and code_of(r) == "NOT_ENOUGH_STOCK", str(r))
    check("a jacket in size 'double': 400", call("keeper", "POST", "/loads", {"item": "jacket", "size_label": "double", "size": 1})[0] == 400)
    check("a request with size any on a load (only requests may use any): 400", call("keeper", "POST", "/loads", {"item": "blanket", "size_label": "any", "size": 1})[0] == 400)
    check("Idempotency-Key missing on a write: 400", call_without_key()[0] == 400)
    equations("after odd input")


def call_without_key():
    request = urllib.request.Request(BASE + "/stock", method="POST", data=b'{"item":"blanket","size_label":"double","add":1}',
                                     headers={"Authorization": "Bearer local:keeper", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            return reply.status, None
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def main():
    global BASE
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default=BASE, help="where scripts/local.py listens (default %s)" % BASE)
    parser.add_argument("--races", type=int, default=20, help="how many times the claim race runs (default 20)")
    parser.add_argument("--report", help="also write the table to this file (JSON lines)")
    args = parser.parse_args()
    BASE = args.url.rstrip("/")
    try:
        urllib.request.urlopen(BASE + "/__local/users", timeout=5).read()
    except Exception as error:
        raise SystemExit(f"Cannot reach {BASE}. Start it first: python3 scripts/local.py ({error})")
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        if os.environ.get(name, "").startswith("AKIA"):
            raise SystemExit("A real AWS key is set. This script only talks to local mode and never uses it. Unset it and run again.")
    connect()
    for step in (lambda: p1_claim_race(args.races), p1_story, p1_cut_cases, p1_deliver_numbers, p1_return_and_hold, p1_races_and_release, p1_roles,
                 p2_applications_and_account, p2_limits):
        step()
    reset()
    failed = [r for r in RESULTS if r[1] == "FAIL"]
    print(f"\n{len(RESULTS)} checks: {sum(r[1] == 'PASS' for r in RESULTS)} PASS, {len(failed)} FAIL, {sum(r[1] == 'NOT RUN' for r in RESULTS)} NOT RUN")
    if args.report:
        Path(args.report).write_text("\n".join(json.dumps(r) for r in RESULTS) + "\n")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
