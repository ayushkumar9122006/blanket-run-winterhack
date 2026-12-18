"""PLAN.md section 8: behaviour tests. All run on DynamoDB Local."""

import os
import random
from collections import Counter
from datetime import timedelta
from functools import partial
from types import SimpleNamespace

import pytest

from core import rules
from core.errors import RuleError
from world import check_all, race, scan


def claim_and_pickup(world, volunteer, load_id, now=None):
    rules.claim(world.db, volunteer, world.key(), load_id, now)
    return rules.pickup(world.db, volunteer, world.key(), load_id, now)


def test_1_twenty_volunteers_claim_one_load(world):
    keeper, shelter = world.point(), world.shelter("Kankarbagh", "Lantern House")
    tally = Counter()
    for _ in range(20):
        world.ask(shelter, 20)
        load_id = world.make_load(keeper, 20)
        volunteers = [world.volunteer() for _ in range(20)]
        results = race([partial(rules.claim, world.db, v, world.key(), load_id) for v in volunteers])

        winners = [v for v, r in zip(volunteers, results) if r[0] == "ok"]
        assert len(winners) == 1, results
        assert all(r in ((409, "ALREADY_CLAIMED"), (409, "CONFLICT")) for r in results if r[0] != "ok"), results
        tally.update("200" if r[0] == "ok" else f"409 {r[1]}" for r in results)
        load = world.load(load_id)
        assert load["volunteer_ref"] == winners[0].ref
        stops = [s for s in scan(world.db, "Stops") if s["load_id"] == load_id]
        assert len(stops) == len(load["stop_ids"]) == 1  # one set of stops
        assert world.profile(winners[0])["active_load_id"] == load_id
        check_all(world)
    print(f"RACE RESULT (20 rounds x 20 volunteers): {dict(tally)}")


def test_2_two_loads_race_for_the_last_need(world):
    keeper, shelter = world.point(), world.shelter("Kankarbagh")
    for _ in range(20):
        request_id = world.ask(shelter, 10)
        first, second = world.make_load(keeper, 10), world.make_load(keeper, 10)
        results = race([partial(rules.claim, world.db, world.volunteer(), world.key(), first),
                        partial(rules.claim, world.db, world.volunteer(), world.key(), second)])
        assert sorted(r[0] == "ok" for r in results) == [False, True], results
        assert [r for r in results if r[0] != "ok"][0] in ((409, "NOTHING_MATCHES"), (409, "CONFLICT"))
        request = world.request(request_id)
        assert request["reserved"] == request["needed"] == 10  # never promised twice
        check_all(world)


def _demo_start(world, second_need=None, third_need=None):
    """The demo story: 20 blankets for Lantern House, claimed and picked up.
    Warm Hands Home and Sahara Night Shelter ask for less urgent help, if given a need."""
    d = SimpleNamespace(rb=None, rc=None)
    d.keeper = world.point(name="Gandhi Maidan Point")
    d.lantern = world.shelter("Kankarbagh", "Lantern House")
    d.ra = world.ask(d.lantern, 20, "tonight")
    if second_need:
        d.rb = world.ask(world.shelter("Rajendra Nagar", "Warm Hands Home"), second_need, "this_week")
    if third_need:
        d.rc = world.ask(world.shelter("Boring Road", "Sahara Night Shelter"), third_need, "this_week")
    d.load_id = world.make_load(d.keeper, 20)
    d.volunteer = world.volunteer()
    load = rules.claim(world.db, d.volunteer, world.key(), d.load_id)
    assert [(s["request_id"], s["qty"], s["status"]) for s in load["stops"]] == [(d.ra, 20, "CONFIRMED")]
    rules.pickup(world.db, d.volunteer, world.key(), d.load_id)
    return d


def test_3_need_drops_from_20_to_8_in_transit(world):
    d = _demo_start(world, second_need=30)
    rules.update_request(world.db, d.lantern, world.key(), d.ra, needed=8)

    stops = world.active_stops(d.load_id)
    assert (stops[d.ra]["qty"], stops[d.ra]["status"]) == (8, "CONFIRMED")
    assert (stops[d.rb]["qty"], stops[d.rb]["status"]) == (12, "PROPOSED")
    load = world.load(d.load_id)
    assert (load["status"], load["assigned"], load["unassigned"]) == ("IN_TRANSIT", 20, 0)
    assert {"ROUTE_CHANGED", "STOP_PROPOSED"} <= set(world.notices(d.volunteer))
    check_all(world)

    rules.accept(world.db, d.volunteer, world.key(), stops[d.rb]["stop_id"])
    rules.deliver(world.db, d.volunteer, world.key(), stops[d.ra]["stop_id"], 8)
    load = rules.deliver(world.db, d.volunteer, world.key(), stops[d.rb]["stop_id"], 12)
    assert (load["status"], load["delivered"]) == ("CLOSED", 20)
    assert world.request(d.ra)["delivered"] + world.request(d.rb)["delivered"] == 8 + 12
    assert world.request(d.ra)["status"] == "MET"
    assert "active_load_id" not in world.profile(d.volunteer)
    check_all(world)


def test_4_split_continues_to_a_third_shelter(world):
    d = _demo_start(world, second_need=5, third_need=10)
    rules.update_request(world.db, d.lantern, world.key(), d.ra, needed=8)
    stops = world.active_stops(d.load_id)
    assert {r: s["qty"] for r, s in stops.items()} == {d.ra: 8, d.rb: 5, d.rc: 7}
    check_all(world)
    for request_id in (d.rb, d.rc):
        rules.accept(world.db, d.volunteer, world.key(), stops[request_id]["stop_id"])
    for request_id, qty in ((d.ra, 8), (d.rb, 5), (d.rc, 7)):
        load = rules.deliver(world.db, d.volunteer, world.key(), stops[request_id]["stop_id"], qty)
    assert (load["status"], load["delivered"]) == ("CLOSED", 20)
    check_all(world)


def test_5_nothing_matches_hold_return_confirm(world):
    d = _demo_start(world)
    rules.update_request(world.db, d.lantern, world.key(), d.ra, needed=8)
    load = world.load(d.load_id)
    assert (load["assigned"], load["unassigned"]) == (8, 12)
    assert "NOTHING_MATCHES" in world.notices(d.volunteer)

    load = rules.hold(world.db, d.volunteer, world.key(), d.load_id, help=True)
    assert load["help_requested"] is True
    load = rules.request_return(world.db, d.volunteer, world.key(), d.load_id)
    assert load["return_requested"] is True
    check_all(world)

    stock_before = rules.stock_view(world.db, d.keeper.org_id, "blanket", "double")["qty"]
    key = world.key()
    rules.confirm_return(world.db, d.keeper, key, d.load_id)
    rules.confirm_return(world.db, d.keeper, key, d.load_id)  # same key again: no change
    with pytest.raises(RuleError) as again:
        rules.confirm_return(world.db, d.keeper, world.key(), d.load_id)
    assert again.value.code == "WRONG_STATUS"
    assert rules.stock_view(world.db, d.keeper.org_id, "blanket", "double")["qty"] == stock_before + 12
    load = world.load(d.load_id)
    assert (load["returned"], load["unassigned"], load["status"]) == (12, 0, "IN_TRANSIT")
    check_all(world)

    stop_id = world.active_stops(d.load_id)[d.ra]["stop_id"]
    load = rules.deliver(world.db, d.volunteer, world.key(), stop_id, 8)
    assert load["status"] == "CLOSED" and load["size"] == 8 + 12
    assert "active_load_id" not in world.profile(d.volunteer)
    check_all(world)


def test_5b_new_request_takes_held_items_before_the_shelf(world):
    d = _demo_start(world)
    rules.update_request(world.db, d.lantern, world.key(), d.ra, needed=8)
    rules.hold(world.db, d.volunteer, world.key(), d.load_id)
    world.make_load(d.keeper, 20)  # a load on the shelf that could also serve the new need
    new = world.ask(world.shelter("Danapur"), 6, "later")
    stops = world.active_stops(d.load_id)
    assert (stops[new]["qty"], stops[new]["status"]) == (6, "PROPOSED")
    check_all(world)


def test_6_reject_and_expiry_free_the_reservation(world):
    d = _demo_start(world, second_need=12, third_need=12)
    rules.update_request(world.db, d.lantern, world.key(), d.ra, needed=8)
    stops = world.active_stops(d.load_id)
    assert stops[d.rb]["qty"] == 12 and d.rc not in stops

    rules.reject(world.db, d.volunteer, world.key(), stops[d.rb]["stop_id"])
    assert world.request(d.rb)["reserved"] == 0 and world.request(d.rb)["open"] == 12
    stops = world.active_stops(d.load_id)
    assert d.rb not in stops and stops[d.rc]["qty"] == 12  # the next match, never the same request
    check_all(world)

    swept = rules.sweep(world.db, rules.utcnow() + timedelta(minutes=16))
    assert swept["expired"] == 1
    assert world.request(d.rc)["reserved"] == 0 and world.request(d.rc)["open"] == 12
    load = world.load(d.load_id)
    assert set(load["rejected_request_ids"]) == {d.rb, d.rc}
    assert load["unassigned"] == 12 and set(world.active_stops(d.load_id)) == {d.ra}
    assert "PROPOSAL_EXPIRED" in world.notices(d.volunteer)

    rules.sweep(world.db, rules.utcnow() + timedelta(minutes=40))  # still never offered again
    assert set(world.active_stops(d.load_id)) == {d.ra}
    check_all(world)


def test_7_delivery_races_cancellation(world):
    keeper, shelter = world.point(), world.shelter("Kankarbagh")
    outcomes = Counter()
    for _ in range(20):
        request_id = world.ask(shelter, 10)
        load_id = world.make_load(keeper, 10)
        volunteer = world.volunteer()
        load = claim_and_pickup(world, volunteer, load_id)
        stop_id = load["stops"][0]["stop_id"]
        deliver, cancel = race([
            partial(rules.deliver, world.db, volunteer, world.key(), stop_id, 10),
            partial(rules.update_request, world.db, shelter, world.key(), request_id, cancel=True)])
        request, load = world.request(request_id), world.load(load_id)
        assert cancel[0] == "ok" and request["status"] == "CANCELLED"
        if deliver[0] == "ok":
            outcomes["delivery first"] += 1
            assert request["delivered"] == load["delivered"] == 10 and load["status"] == "CLOSED"
        else:
            outcomes["cancel first"] += 1
            assert deliver == (409, "WRONG_STATUS")
            assert request["delivered"] == load["delivered"] == 0 and load["unassigned"] == 10
            rules.request_return(world.db, volunteer, world.key(), load_id)
            rules.confirm_return(world.db, keeper, world.key(), load_id)
        check_all(world)
    print(f"DELIVERY vs CANCEL: {dict(outcomes)}")


def test_8_same_deliver_call_twice_counts_once(world):
    keeper, shelter = world.point(), world.shelter("Kankarbagh")
    request_id = world.ask(shelter, 10)
    load_id = world.make_load(keeper, 10)
    volunteer = world.volunteer()
    stop_id = claim_and_pickup(world, volunteer, load_id)["stops"][0]["stop_id"]
    key = world.key()
    first = rules.deliver(world.db, volunteer, key, stop_id, 10)
    second = rules.deliver(world.db, volunteer, key, stop_id, 10)
    assert first == second
    with pytest.raises(RuleError) as other_key:
        rules.deliver(world.db, volunteer, world.key(), stop_id, 10)
    assert other_key.value.code == "WRONG_STATUS"
    assert world.load(load_id)["delivered"] == world.request(request_id)["delivered"] == 10
    check_all(world)


def test_9_sweeper_releases_old_claims_never_loads_in_transit(world):
    keeper, shelter = world.point(), world.shelter("Kankarbagh")
    ra, rb = world.ask(shelter, 10), world.ask(shelter, 10)
    claimed, picked = world.make_load(keeper, 10), world.make_load(keeper, 10)
    late, driver = world.volunteer(), world.volunteer()
    t0 = rules.utcnow()
    rules.claim(world.db, late, world.key(), claimed, t0)
    claim_and_pickup(world, driver, picked, t0)

    assert rules.sweep(world.db, t0 + timedelta(minutes=89))["released"] == 0
    assert world.load(claimed)["status"] == "CLAIMED"

    assert rules.sweep(world.db, t0 + timedelta(minutes=91))["released"] == 1
    assert world.load(claimed)["status"] == "AVAILABLE"
    assert "active_load_id" not in world.profile(late) and "CLAIM_RELEASED" in world.notices(late)
    assert world.request(ra)["reserved"] + world.request(rb)["reserved"] == 10
    assert world.load(picked)["status"] == "IN_TRANSIT"
    check_all(world)

    assert rules.sweep(world.db, t0 + timedelta(hours=5))["flagged"] == 1
    load = world.load(picked)
    assert load["status"] == "IN_TRANSIT" and load["help_requested"] is True
    check_all(world)


# BLANKET_SEEDS="4,5,6" runs other random sequences (docs/SECURITY.md repeats this test with new seeds).
SEEDS = [int(n) for n in os.environ.get("BLANKET_SEEDS", "1,2,3").split(",")]


@pytest.mark.parametrize("seed", SEEDS)
def test_10_random_actions_keep_both_equations(world, seed):
    rnd = random.Random(seed)
    db = world.db
    keepers = [world.point("Gandhi Maidan"), world.point("Boring Road")]
    shelters = [world.shelter(area) for area in ("Kankarbagh", "Rajendra Nagar", "Danapur")]
    volunteers = [world.volunteer() for _ in range(5)]
    admin = world.admin()
    by_ref = {v.ref: v for v in volunteers}
    by_org = {a.org_id: a for a in keepers + shelters}
    clock = [rules.utcnow()]

    def now():
        return clock[0]

    def pick(items):
        return rnd.choice(items) if items else None

    def loads(*statuses):
        return [x for x in scan(db, "Loads") if x["status"] in statuses]

    def stops(*statuses):
        return [s for s in scan(db, "Stops") if s["status"] in statuses]

    def add_stock():
        world.add_stock(pick(keepers), rnd.randint(1, 30), pick(["single", "double"]), now())

    def create_load():
        rules.create_load(db, pick(keepers), world.key(), "blanket", pick(["single", "double"]),
                          rnd.randint(1, 25), now())

    def create_request():
        rules.create_request(db, pick(shelters), world.key(), "blanket", pick(["single", "double", "any"]),
                             pick(list(rules.URGENCIES)), rnd.randint(1, 30), now())

    def claim():
        load = pick(loads("AVAILABLE"))
        if load:
            rules.claim(db, pick(volunteers), world.key(), load["load_id"], now())

    def with_load(action, *statuses):
        load = pick(loads(*statuses))
        if load:
            action(db, by_ref[load["volunteer_ref"]], world.key(), load["load_id"], now=now())

    def release():
        with_load(rules.release, "CLAIMED")

    def pickup():
        with_load(rules.pickup, "CLAIMED")

    def hold():
        load = pick(loads("IN_TRANSIT"))
        if load:
            rules.hold(db, by_ref[load["volunteer_ref"]], world.key(), load["load_id"], rnd.random() < 0.3, now())

    def give_back():
        with_load(rules.request_return, "IN_TRANSIT")

    def confirm_return():
        load = pick([x for x in loads("IN_TRANSIT") if x["return_requested"]])
        if load:
            rules.confirm_return(db, by_org[load["point_id"]], world.key(), load["load_id"], now())

    def on_stop(action, *statuses, qty=False):
        stop = pick(stops(*statuses))
        if stop:
            owner = by_ref[world.load(stop["load_id"])["volunteer_ref"]]
            extra = (rnd.randint(1, stop["qty"]),) if qty else ()
            action(db, owner, world.key(), stop["stop_id"], *extra, now=now())

    def accept():
        on_stop(rules.accept, "PROPOSED")

    def reject():
        on_stop(rules.reject, "PROPOSED", "CONFIRMED")

    def deliver():
        on_stop(rules.deliver, "CONFIRMED", qty=True)

    def change_need():
        request = pick([r for r in scan(db, "Requests") if not r["cancelled"]])
        if request:
            shelter = by_org[request["org_id"]]
            if rnd.random() < 0.25:
                rules.update_request(db, shelter, world.key(), request["request_id"], cancel=True, now=now())
            else:
                rules.update_request(db, shelter, world.key(), request["request_id"],
                                     needed=rnd.randint(1, request["needed"] + 5), now=now())

    def reassign():
        load = pick([x for x in loads("IN_TRANSIT") if x["unassigned"] and not x["return_requested"]])
        request = pick([r for r in scan(db, "Requests") if r["needed"] - r["delivered"] - r["reserved"] > 0])
        if load and request:
            rules.reassign(db, admin, world.key(), load["load_id"], request["request_id"],
                           rnd.randint(1, load["unassigned"]), now())

    def sweep():
        rules.sweep(db, now())

    actions = ([add_stock, create_load, create_request, claim, pickup, deliver, accept] * 3
               + [release, hold, give_back, confirm_return, reject, change_need, reassign, sweep])
    tally = Counter()
    for step in range(200):
        clock[0] += timedelta(minutes=rnd.choice([0, 1, 5, 20, 60]))
        action = pick(actions)
        try:
            action()
            tally["ok"] += 1
        except RuleError as error:
            assert error.status in (400, 403, 404, 409), error
            tally[error.code] += 1
        check_all(world, f"seed {seed} step {step} {action.__name__}")
    assert tally["ok"] > 100, tally
