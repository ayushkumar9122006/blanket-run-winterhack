"""Tests for the four fixes added to PLAN.md and docs/API.md in Stage 1. All on DynamoDB Local."""

from functools import partial

import pytest

from core import rules
from core.errors import RuleError
from world import check_all, race


def test_fix1_one_volunteer_cannot_claim_two_loads_at_once(world):
    keeper = world.point()
    shelters = [world.shelter("Kankarbagh"), world.shelter("Rajendra Nagar")]
    for _ in range(10):
        for shelter in shelters:
            world.ask(shelter, 10)
        first, second = world.make_load(keeper, 10), world.make_load(keeper, 10)
        volunteer = world.volunteer()
        results = race([partial(rules.claim, world.db, volunteer, world.key(), first),
                        partial(rules.claim, world.db, volunteer, world.key(), second)])
        assert sorted(r[0] == "ok" for r in results) == [False, True], results
        assert [r for r in results if r[0] != "ok"][0] in ((409, "ACTIVE_LOAD_EXISTS"), (409, "CONFLICT"))
        won = first if results[0][0] == "ok" else second
        assert world.profile(volunteer)["active_load_id"] == won
        check_all(world)


def test_fix1_release_and_close_clear_the_active_load(world):
    keeper, shelter = world.point(), world.shelter("Kankarbagh")
    request_id = world.ask(shelter, 20)
    first, second = world.make_load(keeper, 10), world.make_load(keeper, 10)
    volunteer = world.volunteer()

    rules.claim(world.db, volunteer, world.key(), first)
    with pytest.raises(RuleError) as busy:
        rules.claim(world.db, volunteer, world.key(), second)
    assert busy.value.code == "ACTIVE_LOAD_EXISTS"

    rules.release(world.db, volunteer, world.key(), first)
    assert "active_load_id" not in world.profile(volunteer)

    load = rules.claim(world.db, volunteer, world.key(), second)
    assert world.profile(volunteer)["active_load_id"] == second
    rules.pickup(world.db, volunteer, world.key(), second)
    load = rules.deliver(world.db, volunteer, world.key(), load["stops"][0]["stop_id"], 10)
    assert load["status"] == "CLOSED" and "active_load_id" not in world.profile(volunteer)
    assert world.request(request_id)["delivered"] == 10
    rules.claim(world.db, volunteer, world.key(), first)  # free to claim again
    check_all(world)


def test_fix2_reject_a_confirmed_stop_after_pickup(world):
    keeper = world.point()
    lantern, warm = world.shelter("Kankarbagh", "Lantern House"), world.shelter("Rajendra Nagar", "Warm Hands Home")
    ra, rb = world.ask(lantern, 10, "tonight"), world.ask(warm, 10, "later")
    load_id = world.make_load(keeper, 10)
    volunteer = world.volunteer()
    stop_id = rules.claim(world.db, volunteer, world.key(), load_id)["stops"][0]["stop_id"]

    with pytest.raises(RuleError) as before_pickup:
        rules.reject(world.db, volunteer, world.key(), stop_id)
    assert before_pickup.value.code == "WRONG_STATUS"

    rules.pickup(world.db, volunteer, world.key(), load_id)
    load = rules.reject(world.db, volunteer, world.key(), stop_id)
    assert world.request(ra)["reserved"] == 0 and world.request(ra)["open"] == 10
    assert load["rejected_request_ids"] == [ra]
    stops = world.active_stops(load_id)
    assert list(stops) == [rb] and (stops[rb]["qty"], stops[rb]["status"]) == (10, "PROPOSED")
    check_all(world)

    rules.reject(world.db, volunteer, world.key(), stops[rb]["stop_id"])
    load = world.load(load_id)
    assert load["unassigned"] == 10 and world.active_stops(load_id) == {}  # ra is not offered again
    check_all(world)


def test_fix3_part_delivery_frees_the_rest_and_moves_on(world):
    keeper = world.point()
    lantern, warm = world.shelter("Kankarbagh", "Lantern House"), world.shelter("Rajendra Nagar", "Warm Hands Home")
    ra, rb = world.ask(lantern, 8, "tonight"), world.ask(warm, 10, "later")
    load_id = world.make_load(keeper, 8)
    volunteer = world.volunteer()
    stop_id = rules.claim(world.db, volunteer, world.key(), load_id)["stops"][0]["stop_id"]
    rules.pickup(world.db, volunteer, world.key(), load_id)

    load = rules.deliver(world.db, volunteer, world.key(), stop_id, 5)
    request = world.request(ra)
    assert (request["delivered"], request["reserved"], request["open"]) == (5, 0, 3)
    assert load["delivered"] == 5 and load["rejected_request_ids"] == [ra]
    stops = world.active_stops(load_id)
    assert list(stops) == [rb] and stops[rb]["qty"] == 3  # offered elsewhere, not back to ra
    check_all(world)

    rules.reject(world.db, volunteer, world.key(), stops[rb]["stop_id"])
    assert world.active_stops(load_id) == {}  # ra still not offered to this load

    other = world.make_load(keeper, 3)  # but another load may still serve ra's open need
    load = rules.claim(world.db, world.volunteer(), world.key(), other)
    assert [(s["request_id"], s["qty"]) for s in load["stops"]] == [(ra, 3)]
    check_all(world)


def test_admin_may_reassign_a_rejected_request(world):
    keeper, lantern = world.point(), world.shelter("Kankarbagh", "Lantern House")
    ra = world.ask(lantern, 10)
    load_id = world.make_load(keeper, 10)
    volunteer = world.volunteer()
    stop_id = rules.claim(world.db, volunteer, world.key(), load_id)["stops"][0]["stop_id"]
    rules.pickup(world.db, volunteer, world.key(), load_id)
    rules.reject(world.db, volunteer, world.key(), stop_id)

    load = rules.reassign(world.db, world.admin(), world.key(), load_id, ra, 10)
    stops = world.active_stops(load_id)
    assert (stops[ra]["qty"], stops[ra]["status"]) == (10, "PROPOSED") and load["unassigned"] == 0
    check_all(world)


def _stuck_load(world):
    """20 on the road, Lantern House cuts to 8, nothing else matches, and the volunteer does not hold."""
    keeper, lantern = world.point(), world.shelter("Kankarbagh", "Lantern House")
    ra = world.ask(lantern, 20)
    load_id = world.make_load(keeper, 20)
    volunteer = world.volunteer()
    rules.claim(world.db, volunteer, world.key(), load_id)
    rules.pickup(world.db, volunteer, world.key(), load_id)
    rules.update_request(world.db, lantern, world.key(), ra, needed=8)
    assert world.load(load_id)["unassigned"] == 12
    rules.offer_unassigned(world.db, load_id)  # a second try at the same version sends no new notice
    assert world.notices(volunteer).count("NOTHING_MATCHES") == 1
    return load_id


def test_nothing_matches_then_a_new_request_gets_the_items(world):
    load_id = _stuck_load(world)
    new = world.ask(world.shelter("Danapur"), 6, "later")
    stops = world.active_stops(load_id)
    assert (stops[new]["qty"], stops[new]["status"]) == (6, "PROPOSED")
    check_all(world)


def test_nothing_matches_then_the_sweeper_alone_offers_the_items(world, monkeypatch):
    load_id = _stuck_load(world)
    # As if the follow-up match after creating the request had failed: only the sweeper is left.
    monkeypatch.setattr(rules, "offer_held_items", lambda *args: None)
    new = world.ask(world.shelter("Danapur"), 6, "later")
    assert new not in world.active_stops(load_id)
    monkeypatch.undo()

    rules.sweep(world.db)
    stops = world.active_stops(load_id)
    assert (stops[new]["qty"], stops[new]["status"]) == (6, "PROPOSED")
    check_all(world)


def test_suspended_shelter_cannot_change_its_request(world):
    shelter = world.shelter("Kankarbagh", "Lantern House")
    request_id = world.ask(shelter, 10)
    world.db.table("Organisations").update_item(
        Key={"org_id": shelter.org_id}, UpdateExpression="SET #s = :s",
        ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":s": "SUSPENDED"})
    for change in ({"needed": 5}, {"cancel": True}):
        with pytest.raises(RuleError) as blocked:
            rules.update_request(world.db, shelter, world.key(), request_id, **change)
        assert (blocked.value.status, blocked.value.code) == (403, "FORBIDDEN")
    assert world.request(request_id)["needed"] == 10
    check_all(world)
