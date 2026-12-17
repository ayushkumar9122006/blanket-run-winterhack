"""Stage 5: mid-route changes through the real handlers on DynamoDB Local.

The demo story: a shelter cuts its need from 20 to 8, 12 go to the next shelter, the volunteer accepts,
delivers both, and the ledger shows 8 + 12 = 20. Also hold, return, confirm-return, notices and the sweeper.
"""

import logging
from datetime import timedelta

import pytest

from core import rules
from handlers import http, loads, me, requests, stock, stops, sweeper
from calls import call
from world import check_all


@pytest.fixture(autouse=True)
def use_test_db(db, monkeypatch):
    monkeypatch.setattr(http, "_db", db)


def make_request(shelter, needed, size_label="double"):
    status, body = call(requests.handler, shelter.user_id, "POST /requests",
                        {"item": "blanket", "size_label": size_label, "urgency": "tonight", "needed": needed})
    assert status == 201, body
    return body["request_id"]


def keeper_makes_load(world, keeper, size):
    world.total_added += size
    assert call(stock.handler, keeper.user_id, "POST /stock",
                {"item": "blanket", "size_label": "double", "add": size})[0] == 200
    status, body = call(stock.handler, keeper.user_id, "POST /loads",
                        {"item": "blanket", "size_label": "double", "size": size})
    assert status == 201, body
    return body["load_id"]


def volunteer_takes(volunteer, load_id):
    for action in ("claim", "pickup"):
        status, body = call(loads.handler, volunteer.user_id, f"POST /loads/{{id}}/{action}", path={"id": load_id})
        assert status == 200, body


def my_run(volunteer):
    return call(loads.handler, volunteer.user_id, "GET /my-runs", key=False)[1]["active"]


def stop_for(run, request_id):
    return next(s for s in run["stops"] if s["request_id"] == request_id and s["status"] != "CANCELLED")


def story(world):
    """Asha (20) is nearest, Lantern House (12) is next. The volunteer has picked up all 20."""
    keeper = world.point("Gandhi Maidan")
    asha, lantern = world.shelter("Rajendra Nagar", "Asha Night Shelter"), world.shelter("Kankarbagh", "Lantern House")
    volunteer = world.volunteer()
    load_id = keeper_makes_load(world, keeper, 20)
    asha_request = make_request(asha, 20)
    lantern_request = make_request(lantern, 12)
    volunteer_takes(volunteer, load_id)
    return keeper, asha, lantern, volunteer, load_id, asha_request, lantern_request


def deliver(volunteer, stop, qty):
    return call(stops.handler, volunteer.user_id, "POST /stops/{id}/deliver", {"qty": qty}, {"id": stop["stop_id"]})


# ---------- the demo story ----------

def test_need_drops_20_to_8_twelve_go_to_the_next_shelter_both_delivered_ledger_8_plus_12(world):
    keeper, asha, lantern, volunteer, load_id, asha_request, lantern_request = story(world)
    run = my_run(volunteer)
    assert [(s["shelter_name"], s["qty"], s["status"]) for s in run["stops"]] == [("Asha Night Shelter", 20, "CONFIRMED")]

    assert call(requests.handler, asha.user_id, "PATCH /requests/{id}", {"needed": 8}, {"id": asha_request})[0] == 200
    run = my_run(volunteer)
    assert (run["status"], run["delivered"], run["assigned"], run["unassigned"]) == ("IN_TRANSIT", 0, 20, 0)
    asha_stop, offered = stop_for(run, asha_request), stop_for(run, lantern_request)
    assert (asha_stop["qty"], asha_stop["status"]) == (8, "CONFIRMED")
    assert (offered["qty"], offered["status"], offered["shelter_name"]) == (12, "PROPOSED", "Lantern House")
    assert offered["expires_at"]

    # The notice says what changed, in numbers the screen can show.
    notices = call(me.handler, volunteer.user_id, "GET /notices", key=False)[1]["notices"]
    changed = next(n for n in notices if n["type"] == "ROUTE_CHANGED")
    assert changed["data"]["shelter_name"] == "Asha Night Shelter"
    assert (changed["data"]["old_qty"], changed["data"]["new_qty"], changed["data"]["new_needed"]) == (20, 8, 8)
    assert "STOP_PROPOSED" in [n["type"] for n in notices]

    assert call(stops.handler, volunteer.user_id, "POST /stops/{id}/accept", None, {"id": offered["stop_id"]})[0] == 200
    assert deliver(volunteer, asha_stop, 8)[0] == 200
    status, closed = deliver(volunteer, offered, 12)
    assert status == 200
    assert (closed["status"], closed["delivered"], closed["assigned"], closed["unassigned"], closed["returned"]) == \
           ("CLOSED", 20, 0, 0, 0)
    assert sum(s["delivered_qty"] for s in closed["stops"]) == 8 + 12 == closed["size"]
    assert world.request(asha_request)["delivered"] == 8 and world.request(lantern_request)["delivered"] == 12
    check_all(world)


def test_the_volunteer_can_say_no_to_the_offer_and_it_is_not_offered_again(world):
    keeper, asha, lantern, volunteer, load_id, asha_request, lantern_request = story(world)
    call(requests.handler, asha.user_id, "PATCH /requests/{id}", {"needed": 8}, {"id": asha_request})
    offered = stop_for(my_run(volunteer), lantern_request)
    assert call(stops.handler, volunteer.user_id, "POST /stops/{id}/reject", None, {"id": offered["stop_id"]})[0] == 200
    run = my_run(volunteer)
    assert (run["unassigned"], run["assigned"]) == (12, 8)
    assert lantern_request in run["rejected_request_ids"]
    assert world.request(lantern_request)["reserved"] == 0
    check_all(world)


def test_i_cannot_deliver_here_rejects_a_confirmed_stop_after_pickup(world):
    keeper, asha, lantern, volunteer, load_id, asha_request, lantern_request = story(world)
    stop = stop_for(my_run(volunteer), asha_request)
    status, run = call(stops.handler, volunteer.user_id, "POST /stops/{id}/reject", None, {"id": stop["stop_id"]})
    assert status == 200
    assert run["unassigned"] + run["assigned"] == 20 and asha_request in run["rejected_request_ids"]
    check_all(world)


# ---------- nothing matches: hold, return, confirm ----------

def nothing_matches(world):
    keeper = world.point("Gandhi Maidan")
    asha, volunteer = world.shelter("Rajendra Nagar", "Asha Night Shelter"), world.volunteer()
    load_id = keeper_makes_load(world, keeper, 20)
    request_id = make_request(asha, 20)
    volunteer_takes(volunteer, load_id)
    call(requests.handler, asha.user_id, "PATCH /requests/{id}", {"needed": 8}, {"id": request_id})
    return keeper, asha, volunteer, load_id, request_id


def test_nothing_matches_says_what_changed_and_holding_keeps_the_items_safe(world):
    keeper, asha, volunteer, load_id, request_id = nothing_matches(world)
    run = my_run(volunteer)
    assert (run["unassigned"], run["assigned"]) == (12, 8)
    notices = call(me.handler, volunteer.user_id, "GET /notices", key=False)[1]["notices"]
    assert {"ROUTE_CHANGED", "NOTHING_MATCHES"} <= {n["type"] for n in notices}
    status, held = call(loads.handler, volunteer.user_id, "POST /loads/{id}/hold", {}, {"id": load_id})
    assert status == 200 and held["unassigned"] == 12 and held["help_requested"] is False
    status, asked = call(loads.handler, volunteer.user_id, "POST /loads/{id}/hold", {"help": True}, {"id": load_id})
    assert status == 200 and asked["help_requested"] is True and asked["unassigned"] == 12
    check_all(world)


def test_a_new_request_takes_the_held_items_before_anything_else(world):
    keeper, asha, volunteer, load_id, request_id = nothing_matches(world)
    call(loads.handler, volunteer.user_id, "POST /loads/{id}/hold", {}, {"id": load_id})
    make_request(world.shelter("Kankarbagh", "Lantern House"), 12)
    run = my_run(volunteer)
    assert [(s["qty"], s["status"]) for s in run["stops"] if s["status"] == "PROPOSED"] == [(12, "PROPOSED")]
    check_all(world)


def test_return_then_the_keeper_confirms_and_stock_goes_up_once(world):
    keeper, asha, volunteer, load_id, request_id = nothing_matches(world)
    status, asked = call(loads.handler, volunteer.user_id, "POST /loads/{id}/return", None, {"id": load_id})
    assert status == 200 and asked["return_requested"] is True
    stock_before = rules.stock_view(world.db, keeper.org_id, "blanket", "double")["qty"]
    status, confirmed = call(loads.handler, keeper.user_id, "POST /loads/{id}/confirm-return", None, {"id": load_id},
                             key="same-key")
    assert status == 200 and (confirmed["returned"], confirmed["unassigned"]) == (12, 0)
    # The same call sent again, and a new call: stock still goes up only once.
    assert call(loads.handler, keeper.user_id, "POST /loads/{id}/confirm-return", None, {"id": load_id},
                key="same-key")[0] == 200
    assert call(loads.handler, keeper.user_id, "POST /loads/{id}/confirm-return", None, {"id": load_id})[0] == 409
    assert rules.stock_view(world.db, keeper.org_id, "blanket", "double")["qty"] == stock_before + 12
    assert "RETURN_CONFIRMED" in [n["type"] for n in call(me.handler, volunteer.user_id, "GET /notices", key=False)[1]["notices"]]
    check_all(world)
    # The 8 for Asha are still on the road; delivering them closes the load: 8 delivered + 12 returned = 20.
    stop = stop_for(my_run(volunteer), request_id)
    status, closed = deliver(volunteer, stop, 8)
    assert status == 200 and (closed["status"], closed["delivered"], closed["returned"], closed["size"]) == ("CLOSED", 8, 12, 20)
    check_all(world)


# ---------- who may do what ----------

def test_wrong_people_and_wrong_bodies_are_refused(world):
    keeper, asha, volunteer, load_id, request_id = nothing_matches(world)
    other_keeper = world.point("Danapur", "Danapur Point")
    stop = stop_for(my_run(volunteer), request_id)
    assert call(loads.handler, asha.user_id, "POST /loads/{id}/hold", {}, {"id": load_id})[0] == 403
    assert call(loads.handler, volunteer.user_id, "POST /loads/{id}/confirm-return", None, {"id": load_id})[0] == 403
    call(loads.handler, volunteer.user_id, "POST /loads/{id}/return", None, {"id": load_id})
    assert call(loads.handler, other_keeper.user_id, "POST /loads/{id}/confirm-return", None, {"id": load_id})[0] == 403
    assert call(loads.handler, world.volunteer().user_id, "POST /loads/{id}/hold", {}, {"id": load_id})[0] == 403
    assert call(stops.handler, world.volunteer().user_id, "POST /stops/{id}/reject", None, {"id": stop["stop_id"]})[0] == 403
    assert call(stops.handler, asha.user_id, "POST /stops/{id}/accept", None, {"id": stop["stop_id"]})[0] == 403
    assert call(stops.handler, volunteer.user_id, "POST /stops/{id}/accept", {"qty": 5}, {"id": stop["stop_id"]})[0] == 400
    assert call(loads.handler, volunteer.user_id, "POST /loads/{id}/hold", {"help": "yes"}, {"id": load_id})[0] == 400
    assert call(loads.handler, volunteer.user_id, "POST /loads/{id}/hold", {"role": "admin"}, {"id": load_id})[0] == 400
    assert call(me.handler, None, "GET /notices", key=False)[0] == 401


def test_notices_are_private_and_the_last_seven_days_only(world):
    keeper, asha, volunteer, load_id, request_id = nothing_matches(world)
    stranger = world.volunteer()
    assert call(me.handler, stranger.user_id, "GET /notices", key=False)[1] == {"notices": []}
    tx = rules.Tx(world.db)
    rules.add_notice(tx, volunteer.ref, "OLD_NEWS", {}, rules.utcnow() - timedelta(days=8))
    tx.commit()
    types = [n["type"] for n in call(me.handler, volunteer.user_id, "GET /notices", key=False)[1]["notices"]]
    assert "OLD_NEWS" not in types and "ROUTE_CHANGED" in types
    shown = call(me.handler, volunteer.user_id, "GET /notices", key=False)[1]["notices"][0]
    assert set(shown) == {"notice_id", "type", "data", "read", "created_at"}  # no user_ref, no ttl


# ---------- the sweeper ----------

def old_claims(world, how_many):
    """Several claimed loads, all older than 90 minutes."""
    t0 = rules.utcnow() - timedelta(hours=3)
    keeper = world.point("Gandhi Maidan")
    made = []
    for n in range(how_many):
        shelter, volunteer = world.shelter("Kankarbagh", f"Shelter {n}"), world.volunteer()
        load_id = world.make_load(keeper, 5, now=t0)
        world.ask(shelter, 5, now=t0)
        rules.claim(world.db, volunteer, world.key(), load_id, t0)
        made.append(load_id)
    return made


def test_one_failing_load_does_not_stop_the_others_and_only_the_id_and_error_type_are_logged(world, monkeypatch, caplog):
    made = old_claims(world, 3)
    broken = made[1]
    real_release = rules.release

    def release(db, actor, key, load_id, now=None):
        if load_id == broken:
            raise RuntimeError("secret detail: Asha Night Shelter")
        return real_release(db, actor, key, load_id, now)

    monkeypatch.setattr(rules, "release", release)
    with caplog.at_level(logging.INFO):
        done = sweeper.handler({}, None)
    assert (done["released"], done["failed"]) == (2, 1)
    assert [world.load(i)["status"] for i in made] == [
        "AVAILABLE" if i != broken else "CLAIMED" for i in made]
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert broken in text and "RuntimeError" in text
    assert "secret detail" not in text and "Asha" not in text and "Shelter" not in text
    assert "Traceback" not in caplog.text
    check_all(world)


def test_the_sweeper_never_releases_a_picked_up_load(world):
    t0 = rules.utcnow() - timedelta(hours=3)
    keeper, shelter, volunteer = world.point(), world.shelter("Kankarbagh"), world.volunteer()
    load_id = world.make_load(keeper, 5, now=t0)
    world.ask(shelter, 5, now=t0)
    rules.claim(world.db, volunteer, world.key(), load_id, t0)
    rules.pickup(world.db, volunteer, world.key(), load_id, t0)
    done = sweeper.handler({}, None)
    assert done["released"] == 0 and world.load(load_id)["status"] == "IN_TRANSIT"
    check_all(world)
