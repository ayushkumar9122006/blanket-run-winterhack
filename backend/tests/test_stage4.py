"""Stage 4: three fixes, then claim, release, pickup, deliver and GET /my-runs through the real handlers."""

from functools import partial

import pytest

from core import rules
from core.errors import RuleError
from handlers import admin, http, loads, orgs, requests, stock, stops
from calls import call
from world import check_all, race


@pytest.fixture(autouse=True)
def use_test_db(db, monkeypatch):
    monkeypatch.setattr(http, "_db", db)


def suspend(world, admin_actor, shelter):
    rules.set_org_status(world.db, admin_actor, world.key(), shelter.org_id, "SUSPENDED")


# ---------- Fix 1: matching skips requests of organisations that are not APPROVED ----------

def test_fix1_claim_skips_a_suspended_shelter_and_serves_the_next(world):
    keeper, admin_actor = world.point(), world.admin()
    near, far = world.shelter("Gandhi Maidan"), world.shelter("Danapur")
    near_request, far_request = world.ask(near, 10), world.ask(far, 10)
    load = world.make_load(keeper, 10)
    suspend(world, admin_actor, near)  # the request still says OPEN: only the Organisations table knows
    volunteer = world.volunteer()
    result = rules.claim(world.db, volunteer, world.key(), load)
    assert [s["request_id"] for s in result["stops"]] == [far_request]
    assert world.request(near_request)["reserved"] == 0
    check_all(world)


def test_fix1_nothing_matches_when_the_only_shelter_is_suspended(world):
    keeper, admin_actor, shelter = world.point(), world.admin(), world.shelter("Kankarbagh")
    world.ask(shelter, 10)
    load = world.make_load(keeper, 10)
    suspend(world, admin_actor, shelter)
    assert call(loads.handler, world.volunteer().user_id, "GET /loads", key=False)[1]["loads"] == []
    with pytest.raises(RuleError) as refused:
        rules.claim(world.db, world.volunteer(), world.key(), load)
    assert refused.value.code == "NOTHING_MATCHES"


def test_fix1_a_reactivated_shelter_matches_again(world):
    keeper, admin_actor, shelter = world.point(), world.admin(), world.shelter("Kankarbagh")
    world.ask(shelter, 10)
    world.make_load(keeper, 10)
    suspend(world, admin_actor, shelter)
    rules.set_org_status(world.db, admin_actor, world.key(), shelter.org_id, "APPROVED")
    assert len(call(loads.handler, world.volunteer().user_id, "GET /loads", key=False)[1]["loads"]) == 1


def test_fix1_a_stop_already_in_transit_stays_as_it_is(world):
    keeper, admin_actor = world.point(), world.admin()
    shelter, other = world.shelter("Kankarbagh"), world.shelter("Danapur")
    request_id = world.ask(shelter, 10)
    load = world.make_load(keeper, 10)
    volunteer = world.volunteer()
    rules.claim(world.db, volunteer, world.key(), load)
    rules.pickup(world.db, volunteer, world.key(), load)
    suspend(world, admin_actor, shelter)
    stop = world.load(load)["stops"][0]
    assert stop["status"] == "CONFIRMED" and world.load(load)["status"] == "IN_TRANSIT"
    # a part delivery leaves 4 unassigned: they must not go back to the suspended shelter, only to another one
    other_request = world.ask(other, 4)
    rules.deliver(world.db, volunteer, world.key(), stop["stop_id"], 6)
    assert world.request(request_id)["delivered"] == 6
    proposed = [s for s in world.load(load)["stops"] if s["status"] == "PROPOSED"]
    assert [s["request_id"] for s in proposed] == [other_request]
    check_all(world)


# ---------- Fix 2: a list or object sent as type, area, item, size, urgency or status is 400, never 500 ----------

BAD = [["blanket"], {"a": 1}, [], {}, 5, True]


@pytest.mark.parametrize("bad", BAD)
def test_fix2_bad_types_are_400(world, bad):
    keeper, shelter, admin_actor = world.point(), world.shelter("Kankarbagh"), world.admin()
    applicant = world.volunteer()
    call(orgs.handler, applicant.user_id, "POST /org-applications", {"type": "shelter", "name": "X Home", "area": "Danapur"})
    org_id = next(o["org_id"] for o in rules.list_orgs(world.db, admin_actor))
    attempts = [
        (orgs.handler, applicant, "POST /org-applications", {"type": bad, "name": "Y Home", "area": "Danapur"}, None),
        (orgs.handler, applicant, "POST /org-applications", {"type": "shelter", "name": "Y Home", "area": bad}, None),
        (stock.handler, keeper, "POST /stock", {"item": bad, "size_label": "double", "add": 5}, None),
        (stock.handler, keeper, "POST /stock", {"item": "blanket", "size_label": bad, "add": 5}, None),
        (stock.handler, keeper, "POST /loads", {"item": bad, "size_label": "double", "size": 5}, None),
        (requests.handler, shelter, "POST /requests", {"item": bad, "size_label": "any", "urgency": "tonight", "needed": 5}, None),
        (requests.handler, shelter, "POST /requests", {"item": "blanket", "size_label": bad, "urgency": "tonight", "needed": 5}, None),
        (requests.handler, shelter, "POST /requests", {"item": "blanket", "size_label": "any", "urgency": bad, "needed": 5}, None),
        (admin.handler, admin_actor, "PATCH /orgs/{id}", {"status": bad}, {"id": org_id}),
        (admin.handler, admin_actor, "PATCH /users/{ref}/status", {"status": bad}, {"ref": shelter.ref}),
    ]
    for handler, who, route, body, path in attempts:
        status, reply = call(handler, who.user_id, route, body, path)
        assert status == 400, (route, body, status, reply)
        assert reply["error"]["code"] == "INVALID"
    assert call(admin.handler, admin_actor.user_id, "GET /orgs", query={"status": "X"}, key=False)[0] == 400


# ---------- the volunteer's endpoints ----------

def ready(world, load_size=20, needed=20):
    keeper, shelter = world.point(), world.shelter("Kankarbagh")
    request_id = world.ask(shelter, needed)
    return keeper, shelter, request_id, world.make_load(keeper, load_size)


def post(who, route, load_id=None, body=None, handler=loads, path_name="id"):
    return call(handler.handler, who.user_id, route, body, {path_name: load_id} if load_id else None)


def test_the_whole_run_through_the_handlers(world):
    keeper, shelter, request_id, load = ready(world)
    volunteer = world.volunteer()
    assert call(loads.handler, volunteer.user_id, "GET /my-runs", key=False)[1] == {"active": None, "past": []}

    status, claimed = post(volunteer, "POST /loads/{id}/claim", load)
    assert status == 200 and claimed["status"] == "CLAIMED" and claimed["stops"][0]["status"] == "CONFIRMED"
    assert call(loads.handler, volunteer.user_id, "GET /my-runs", key=False)[1]["active"]["load_id"] == load
    assert post(volunteer, "POST /loads/{id}/pickup", load)[1]["status"] == "IN_TRANSIT"

    stop_id = world.load(load)["stops"][0]["stop_id"]
    status, done = post(volunteer, "POST /stops/{id}/deliver", stop_id, {"qty": 20}, stops)
    assert status == 200 and done["status"] == "CLOSED" and done["delivered"] == 20

    runs = call(loads.handler, volunteer.user_id, "GET /my-runs", key=False)[1]
    assert runs["active"] is None and [l["load_id"] for l in runs["past"]] == [load]
    assert world.profile(volunteer).get("active_load_id") is None
    check_all(world)


def test_release_before_pickup_only(world):
    keeper, shelter, request_id, load = ready(world)
    volunteer = world.volunteer()
    post(volunteer, "POST /loads/{id}/claim", load)
    assert post(volunteer, "POST /loads/{id}/release", load)[1]["status"] == "AVAILABLE"
    assert world.request(request_id)["reserved"] == 0
    post(volunteer, "POST /loads/{id}/claim", load)
    post(volunteer, "POST /loads/{id}/pickup", load)
    status, reply = post(volunteer, "POST /loads/{id}/release", load)
    assert status == 409 and world.load(load)["status"] == "IN_TRANSIT"
    check_all(world)


def test_a_part_delivery_over_the_handler_offers_the_rest_elsewhere(world):
    keeper, shelter, request_id, load = ready(world)
    volunteer, other = world.volunteer(), world.shelter("Danapur")
    post(volunteer, "POST /loads/{id}/claim", load)
    post(volunteer, "POST /loads/{id}/pickup", load)
    world.ask(other, 12, urgency="later")
    status, view = post(volunteer, "POST /stops/{id}/deliver", world.load(load)["stops"][0]["stop_id"], {"qty": 8}, stops)
    assert status == 200 and view["delivered"] == 8 and view["assigned"] == 12 and view["unassigned"] == 0
    check_all(world)


def test_other_roles_and_other_volunteers_are_refused(world):
    keeper, shelter, request_id, load = ready(world)
    volunteer, stranger = world.volunteer(), world.volunteer()
    assert post(shelter, "POST /loads/{id}/claim", load)[0] == 403
    assert post(keeper, "POST /loads/{id}/claim", load)[0] == 403
    assert call(loads.handler, shelter.user_id, "GET /my-runs", key=False)[0] == 403
    post(volunteer, "POST /loads/{id}/claim", load)
    assert post(stranger, "POST /loads/{id}/pickup", load)[0] == 403
    assert post(stranger, "POST /loads/{id}/release", load)[0] == 403
    post(volunteer, "POST /loads/{id}/pickup", load)
    stop_id = world.load(load)["stops"][0]["stop_id"]
    assert post(stranger, "POST /stops/{id}/deliver", stop_id, {"qty": 1}, stops)[0] == 403
    assert post(shelter, "POST /stops/{id}/deliver", stop_id, {"qty": 1}, stops)[0] == 403
    check_all(world)


def test_bad_input_and_missing_things(world):
    keeper, shelter, request_id, load = ready(world)
    volunteer = world.volunteer()
    assert call(loads.handler, None, "POST /loads/{id}/claim", path={"id": load})[0] == 401
    assert post(volunteer, "POST /loads/{id}/claim", "ld_missing")[0] == 404
    assert post(volunteer, "POST /loads/{id}/claim", load, {"role": "admin"})[0] == 400  # no body is accepted
    assert call(loads.handler, volunteer.user_id, "POST /loads/{id}/claim", path={"id": load}, key=False)[0] == 400
    post(volunteer, "POST /loads/{id}/claim", load)
    post(volunteer, "POST /loads/{id}/pickup", load)
    stop_id = world.load(load)["stops"][0]["stop_id"]
    for body in ({}, {"qty": 0}, {"qty": -1}, {"qty": "5"}, {"qty": [5]}, {"qty": 501}, {"qty": 5, "extra": 1}):
        assert post(volunteer, "POST /stops/{id}/deliver", stop_id, body, stops)[0] == 400, body
    assert post(volunteer, "POST /stops/{id}/deliver", "st_missing", {"qty": 1}, stops)[0] == 404
    assert post(volunteer, "POST /stops/{id}/deliver", stop_id, {"qty": 21}, stops)[0] == 409
    check_all(world)


def test_the_same_deliver_call_twice_counts_once(world):
    keeper, shelter, request_id, load = ready(world)
    volunteer = world.volunteer()
    post(volunteer, "POST /loads/{id}/claim", load)
    post(volunteer, "POST /loads/{id}/pickup", load)
    stop_id = world.load(load)["stops"][0]["stop_id"]
    for _ in range(2):
        event = call(stops.handler, volunteer.user_id, "POST /stops/{id}/deliver", {"qty": 20}, {"id": stop_id}, key="same-key")
        assert event[0] == 200
    assert world.load(load)["delivered"] == 20
    check_all(world)


def test_two_claims_at_the_same_moment_one_wins(world):
    for _ in range(5):
        keeper, shelter, request_id, load = ready(world)
        first, second = world.volunteer(), world.volunteer()
        results = race([partial(rules.claim, world.db, first, world.key(), load),
                        partial(rules.claim, world.db, second, world.key(), load)])
        assert sorted(r[0] == "ok" for r in results) == [False, True], results
        assert [r for r in results if r[0] != "ok"][0][0] == 409
        check_all(world)
