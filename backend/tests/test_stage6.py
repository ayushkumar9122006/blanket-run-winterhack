"""Stage 6: the admin dashboard, the audit list and reassign (PLAN.md sections 3 and 9)."""

import json

import pytest

from core import rules
from handlers import admin, http, loads, me, requests, stops
from calls import call
from test_iam import stuck_load_with_open_need
from world import check_all

ADMIN_ROUTES = [
    ("GET /dashboard", None, None),
    ("GET /audit", None, None),
    ("POST /loads/{id}/reassign", {"request_id": "rq_x", "qty": 1}, {"id": "ld_x"}),
]


@pytest.fixture
def stage(world, db, monkeypatch):
    monkeypatch.setattr(http, "_db", db)
    keeper = world.point()
    boss = world.admin()
    load, request = stuck_load_with_open_need(world, keeper)
    return world, keeper, boss, load, request


@pytest.mark.parametrize("role", ["volunteer", "shelter", "keeper"])
@pytest.mark.parametrize("route,body,path", ADMIN_ROUTES)
def test_only_an_admin_can_use_admin_calls(world, db, monkeypatch, role, route, body, path):
    monkeypatch.setattr(http, "_db", db)
    person = {"volunteer": world.volunteer, "shelter": lambda: world.shelter("Kankarbagh"),
              "keeper": world.point}[role]()
    status, reply = call(admin.handler, person.user_id, route, body, path, key=bool(body))
    assert status == 403, reply
    assert reply["error"]["code"] == "FORBIDDEN"


def test_no_token_is_refused(world, db, monkeypatch):
    monkeypatch.setattr(http, "_db", db)
    assert call(admin.handler, None, "GET /dashboard", key=False)[0] == 401


def test_the_dashboard_counts_what_is_delivered_on_the_road_and_needed(stage):
    world, keeper, boss, load, request = stage
    status, board = call(admin.handler, boss.user_id, "GET /dashboard", key=False)
    assert status == 200
    # 4 delivered, 6 left over on the road, and the shelter's need is open again for those 6.
    assert board["totals"] == {"delivered": 4, "on_the_road": 6, "still_needed": 6}
    assert [l["load_id"] for l in board["loads_needing_help"]] == [load]
    assert board["loads_on_the_road"][0]["unassigned"] == 6
    assert board["open_requests"][0]["request_id"] == request and board["open_requests"][0]["open"] == 6
    assert board["pending_orgs"] == 0


def test_reassign_proposes_a_stop_and_the_volunteer_must_accept(stage):
    world, keeper, boss, load, request = stage
    volunteer_id = world.db.table("Loads").get_item(Key={"load_id": load})["Item"]["volunteer_ref"]
    status, reply = call(admin.handler, boss.user_id, "POST /loads/{id}/reassign",
                         {"request_id": request, "qty": 6}, {"id": load})
    assert status == 200, reply
    proposed = [s for s in reply["stops"] if s["status"] == "PROPOSED"]
    assert len(proposed) == 1 and proposed[0]["qty"] == 6 and proposed[0]["request_id"] == request
    assert "expires_at" in proposed[0]
    assert reply["unassigned"] == 0 and reply["assigned"] == 6
    assert "STOP_PROPOSED" in [n["type"] for n in world.db.table("Notices").scan()["Items"]]
    check_all(world, "after reassign")
    # The volunteer accepts: only then is it CONFIRMED.
    volunteer = next(p for p in world.db.table("Profiles").scan()["Items"] if p["ref"] == volunteer_id)
    status, accepted = call(stops.handler, volunteer["user_id"], "POST /stops/{id}/accept", None,
                            {"id": proposed[0]["stop_id"]})
    assert status == 200
    assert {s["status"] for s in accepted["stops"] if s["stop_id"] == proposed[0]["stop_id"]} == {"CONFIRMED"}
    check_all(world, "after accept")


def test_reassign_is_refused_when_it_does_not_fit(stage):
    world, keeper, boss, load, request = stage
    reassign = lambda body: call(admin.handler, boss.user_id, "POST /loads/{id}/reassign", body, {"id": load})
    assert reassign({"request_id": request, "qty": 7})[0] == 409      # only 6 are unassigned
    assert reassign({"request_id": request, "qty": 0})[0] == 400
    assert reassign({"request_id": request})[0] == 400
    assert reassign({"request_id": "rq_nope", "qty": 1})[0] == 404
    assert reassign({"request_id": request, "qty": 1, "role": "admin"})[0] == 400
    assert reassign({"request_id": request, "qty": 6})[0] == 200
    check_all(world, "after refusals")


def test_reassign_with_the_same_key_changes_nothing_twice(stage):
    world, keeper, boss, load, request = stage
    first = call(admin.handler, boss.user_id, "POST /loads/{id}/reassign",
                 {"request_id": request, "qty": 3}, {"id": load}, key="same-key")
    again = call(admin.handler, boss.user_id, "POST /loads/{id}/reassign",
                 {"request_id": request, "qty": 3}, {"id": load}, key="same-key")
    assert first[0] == again[0] == 200 and again[1]["assigned"] == 3 and again[1]["unassigned"] == 3
    check_all(world, "repeat")


def test_reassign_is_refused_for_a_suspended_shelter(stage):
    world, keeper, boss, load, request = stage
    org = world.db.table("Requests").get_item(Key={"request_id": request})["Item"]["org_id"]
    rules.set_org_status(world.db, boss, world.key(), org, "SUSPENDED")
    status, reply = call(admin.handler, boss.user_id, "POST /loads/{id}/reassign",
                         {"request_id": request, "qty": 6}, {"id": load})
    assert status == 409
    assert call(admin.handler, boss.user_id, "GET /dashboard", key=False)[1]["open_requests"] == []


def test_the_audit_shows_refs_only_never_an_email_or_a_sign_in_id(stage):
    world, keeper, boss, load, request = stage
    world.db.table("Profiles").update_item(  # even if a profile held an email, no audit entry may carry one
        Key={"user_id": keeper.user_id}, UpdateExpression="SET email = :e", ExpressionAttributeValues={":e": "x@example.com"})
    call(admin.handler, boss.user_id, "POST /loads/{id}/reassign", {"request_id": request, "qty": 6}, {"id": load})
    status, reply = call(admin.handler, boss.user_id, "GET /audit", key=False)
    assert status == 200 and reply["entries"]
    text = json.dumps(reply)
    assert "@" not in text
    for user in world.db.table("Profiles").scan()["Items"]:
        assert user["user_id"] not in text
    assert all(set(e) == set(rules.AUDIT_FIELDS) for e in reply["entries"])
    assert "LOAD_REASSIGNED" in [e["action"] for e in reply["entries"]]
    assert [e["at"] for e in reply["entries"]] == sorted((e["at"] for e in reply["entries"]), reverse=True)  # newest first
    assert all(e["actor_ref"].startswith("u_") or e["actor_ref"] == "system" for e in reply["entries"])


def test_the_audit_pages_and_filters(stage):
    world, keeper, boss, load, request = stage
    everything = call(admin.handler, boss.user_id, "GET /audit", query={"limit": "100"}, key=False)[1]
    first = call(admin.handler, boss.user_id, "GET /audit", query={"limit": "3"}, key=False)[1]
    assert len(first["entries"]) == 3 and first["next"]
    second = call(admin.handler, boss.user_id, "GET /audit", query={"limit": "3", "next": first["next"]},
                  key=False)[1]
    assert first["entries"] + second["entries"] == everything["entries"][:6]
    only = call(admin.handler, boss.user_id, "GET /audit", query={"entity_id": load}, key=False)[1]
    assert only["entries"] and {e["entity_id"] for e in only["entries"]} == {load}
    assert call(admin.handler, boss.user_id, "GET /audit", query={"limit": "0"}, key=False)[0] == 400
    assert call(admin.handler, boss.user_id, "GET /audit", query={"limit": "abc"}, key=False)[0] == 400


def test_an_admin_cannot_use_other_roles_calls_either(stage):
    world, keeper, boss, load, request = stage
    assert call(loads.handler, boss.user_id, "POST /loads/{id}/claim", None, {"id": load})[0] == 403


def test_language_is_saved_in_the_profile_and_nothing_else_can_change(world, db, monkeypatch):
    monkeypatch.setattr(http, "_db", db)
    person = world.volunteer()
    assert call(me.handler, person.user_id, "PATCH /me", {"language": "hi"})[1]["language"] == "hi"
    assert call(me.handler, person.user_id, "GET /me", key=False)[1]["language"] == "hi"
    for bad in ({"language": "fr"}, {"language": 5}, {"role": "admin"}, {"language": "en", "status": "ACTIVE"}):
        assert call(me.handler, person.user_id, "PATCH /me", bad)[0] == 400, bad
    assert world.profile(person)["role"] == "volunteer"
