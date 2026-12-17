"""Stage 3: organisations, admin approval, stock, loads and requests through the real handlers.

Every PLAN.md section 7 row that exists in Stage 3 is tested here. Two rows wait for later stages:
the dashboard (Stage 6) and the claim handler (Stage 4). Their rules are tested at rule level or noted below.
"""

import pytest

from core import rules
from core.errors import RuleError
from handlers import admin, http, loads, me, orgs, requests, stock
from calls import call
from world import check_all


@pytest.fixture(autouse=True)
def use_test_db(db, monkeypatch):
    monkeypatch.setattr(http, "_db", db)


APPLY = "POST /org-applications"


def new_user(world, name):
    """A signed-in person: the first /me call makes a volunteer, as in real life."""
    assert call(me.handler, name, "GET /me")[0] == 200
    return name


def approved(world, admin_actor, user, org_type, name, area):
    status, org = call(orgs.handler, user, APPLY, {"type": org_type, "name": name, "area": area})
    assert status == 201, org
    status, body = call(admin.handler, admin_actor.user_id, "PATCH /orgs/{id}",
                        {"status": "APPROVED", "verified_how": "called the shelter"}, {"id": org["org_id"]})
    assert status == 200, body
    return org["org_id"]


@pytest.fixture
def admin_actor(world):
    return world.admin()


# ---------- section 7 ----------

NO_TOKEN_CALLS = [
    (orgs, APPLY), (stock, "GET /stock"), (stock, "POST /stock"), (stock, "POST /loads"),
    (requests, "GET /requests"), (requests, "POST /requests"), (requests, "PATCH /requests/{id}"),
    (admin, "GET /orgs"), (admin, "PATCH /orgs/{id}"), (admin, "PATCH /users/{ref}/status"),
    (loads, "GET /loads"), (me, "GET /me"),
]


@pytest.mark.parametrize("module,route", NO_TOKEN_CALLS)
def test_no_token_is_401(module, route):
    assert call(module.handler, None, route, {})[0] == 401


def test_signing_up_and_sending_role_admin_stays_volunteer(world):
    user = new_user(world, "sneaky")
    status, body = call(orgs.handler, user, APPLY, {"type": "shelter", "name": "Lantern House", "area": "Kankarbagh",
                                                     "role": "admin"})
    assert (status, body["error"]["code"]) == (400, "INVALID")
    assert call(me.handler, user, "GET /me")[1]["role"] == "volunteer"


def test_pending_applicant_stays_an_active_volunteer_and_cannot_use_shelter_or_keeper_calls(world):
    user = new_user(world, "pending-person")
    assert call(orgs.handler, user, APPLY, {"type": "shelter", "name": "Lantern House", "area": "Kankarbagh"})[0] == 201
    profile = call(me.handler, user, "GET /me")[1]
    assert (profile["role"], profile["status"], profile["org"]["status"]) == ("volunteer", "ACTIVE", "PENDING")
    assert call(loads.handler, user, "GET /loads")[0] == 200  # still a working volunteer
    body = {"item": "blanket", "size_label": "any", "urgency": "tonight", "needed": 5}
    assert call(requests.handler, user, "POST /requests", body)[0] == 403
    assert call(stock.handler, user, "POST /stock", {"item": "blanket", "size_label": "double", "add": 5})[0] == 403
    assert call(stock.handler, user, "POST /loads", {"item": "blanket", "size_label": "double", "size": 5})[0] == 403


def test_shelter_a_cannot_edit_shelter_bs_request(world, admin_actor):
    a = approved(world, admin_actor, new_user(world, "a"), "shelter", "Shelter A", "Kankarbagh")
    b = approved(world, admin_actor, new_user(world, "b"), "shelter", "Shelter B", "Boring Road")
    status, request = call(requests.handler, "a", "POST /requests",
                           {"item": "blanket", "size_label": "any", "urgency": "tonight", "needed": 10})
    assert status == 201 and request["org_id"] == a != b
    for body in ({"needed": 3}, {"cancel": True}):
        assert call(requests.handler, "b", "PATCH /requests/{id}", body, {"id": request["request_id"]})[0] == 403
    assert call(requests.handler, "a", "GET /requests", key=False)[1]["requests"][0]["needed"] == 10
    assert call(requests.handler, "b", "GET /requests", key=False)[1]["requests"] == []
    check_all(world)


def test_volunteer_cannot_use_admin_calls(world):
    user = new_user(world, "volunteer")
    assert call(admin.handler, user, "GET /orgs")[0] == 403
    assert call(admin.handler, user, "PATCH /orgs/{id}", {"status": "APPROVED"}, {"id": "org_1"})[0] == 403
    assert call(admin.handler, user, "PATCH /users/{ref}/status", {"status": "SUSPENDED"}, {"ref": "u_1"})[0] == 403


def test_shelter_cannot_claim_a_load(world):
    # The claim handler comes in Stage 4. The rule behind it already refuses a shelter.
    shelter = world.shelter("Kankarbagh")
    load_id = world.make_load(world.point(), 5)
    with pytest.raises(RuleError) as refused:
        rules.claim(world.db, shelter, world.key(), load_id)
    assert (refused.value.status, refused.value.code) == (403, "FORBIDDEN")


def test_suspended_user_with_a_live_session_gets_403_everywhere(world, admin_actor):
    keeper_id, shelter_id = new_user(world, "k"), new_user(world, "s")
    approved(world, admin_actor, keeper_id, "collection_point", "Maidan Corner", "Gandhi Maidan")
    approved(world, admin_actor, shelter_id, "shelter", "Lantern House", "Kankarbagh")
    keeper_ref = call(me.handler, keeper_id, "GET /me")[1]["ref"]
    shelter_ref = call(me.handler, shelter_id, "GET /me")[1]["ref"]
    for ref in (keeper_ref, shelter_ref):
        assert call(admin.handler, admin_actor.user_id, "PATCH /users/{ref}/status", {"status": "SUSPENDED"},
                    {"ref": ref})[0] == 200
    assert call(stock.handler, keeper_id, "GET /stock", key=False)[0] == 403
    assert call(stock.handler, keeper_id, "POST /stock", {"item": "blanket", "size_label": "double", "add": 5})[0] == 403
    assert call(requests.handler, shelter_id, "GET /requests", key=False)[0] == 403
    assert call(me.handler, shelter_id, "GET /me")[0] == 403
    assert call(admin.handler, shelter_id, "GET /orgs")[0] == 403
    # Reactivating works.
    assert call(admin.handler, admin_actor.user_id, "PATCH /users/{ref}/status", {"status": "ACTIVE"},
                {"ref": shelter_ref})[0] == 200
    assert call(requests.handler, shelter_id, "GET /requests", key=False)[0] == 200


def test_same_organisation_applying_twice_is_409(world):
    first, second = new_user(world, "p1"), new_user(world, "p2")
    assert call(orgs.handler, first, APPLY, {"type": "shelter", "name": "Lantern House", "area": "Kankarbagh"})[0] == 201
    # Another person, same organisation (different spelling, same area).
    status, body = call(orgs.handler, second, APPLY, {"type": "shelter", "name": " lantern  HOUSE! ", "area": "Kankarbagh"})
    assert (status, body["error"]["code"]) == (409, "DUPLICATE_ORG")
    # The same person, a different organisation.
    status, body = call(orgs.handler, first, APPLY, {"type": "shelter", "name": "Other House", "area": "Danapur"})
    assert (status, body["error"]["code"]) == (409, "DUPLICATE_ORG")
    # Same name in another area is a different organisation.
    assert call(orgs.handler, second, APPLY, {"type": "shelter", "name": "Lantern House", "area": "Danapur"})[0] == 201


def test_the_same_application_key_twice_makes_one_organisation(world, admin_actor):
    user = new_user(world, "p")
    body = {"type": "shelter", "name": "Lantern House", "area": "Kankarbagh"}
    first = call(orgs.handler, user, APPLY, body, key="same-key")[1]
    again = call(orgs.handler, user, APPLY, body, key="same-key")
    assert again[0] == 201 and again[1]["org_id"] == first["org_id"]
    assert len(call(admin.handler, admin_actor.user_id, "GET /orgs", key=False)[1]["orgs"]) == 1


@pytest.mark.parametrize("bad", [-5, 0, "ten", "10", 501, 99999999, 2.5, True, None, [5]])
def test_bad_quantities_are_400(world, admin_actor, bad):
    keeper, shelter = new_user(world, "k"), new_user(world, "s")
    approved(world, admin_actor, keeper, "collection_point", "Maidan Corner", "Gandhi Maidan")
    approved(world, admin_actor, shelter, "shelter", "Lantern House", "Kankarbagh")
    assert call(stock.handler, keeper, "POST /stock", {"item": "blanket", "size_label": "double", "add": bad})[0] == 400
    assert call(stock.handler, keeper, "POST /loads", {"item": "blanket", "size_label": "double", "size": bad})[0] == 400
    request = {"item": "blanket", "size_label": "any", "urgency": "tonight", "needed": bad}
    assert call(requests.handler, shelter, "POST /requests", request)[0] == 400
    ok = call(requests.handler, shelter, "POST /requests", {**request, "needed": 10})[1]
    assert call(requests.handler, shelter, "PATCH /requests/{id}", {"needed": bad}, {"id": ok["request_id"]})[0] == 400
    check_all(world)


def test_unknown_fields_and_bad_values_are_400(world, admin_actor):
    keeper, shelter = new_user(world, "k"), new_user(world, "s")
    approved(world, admin_actor, keeper, "collection_point", "Maidan Corner", "Gandhi Maidan")
    approved(world, admin_actor, shelter, "shelter", "Lantern House", "Kankarbagh")
    assert call(stock.handler, keeper, "POST /stock", {"item": "blanket", "size_label": "double", "add": 5, "qty": 1})[0] == 400
    assert call(stock.handler, keeper, "POST /stock", {"item": "coat", "size_label": "double", "add": 5})[0] == 400
    assert call(stock.handler, keeper, "POST /stock", {"item": "blanket", "size_label": "any", "add": 5})[0] == 400
    assert call(stock.handler, keeper, "POST /stock", "not json")[0] == 400
    assert call(stock.handler, keeper, "POST /stock", [1, 2])[0] == 400
    assert call(stock.handler, keeper, "POST /stock", {"item": "blanket", "size_label": "double", "add": 5}, key=False)[0] == 400
    request = {"item": "blanket", "size_label": "any", "urgency": "whenever", "needed": 5}
    assert call(requests.handler, shelter, "POST /requests", request)[0] == 400
    good = call(requests.handler, shelter, "POST /requests", {**request, "urgency": "tonight"})[1]
    path = {"id": good["request_id"]}
    assert call(requests.handler, shelter, "PATCH /requests/{id}", {"needed": 3, "cancel": True}, path)[0] == 400
    assert call(requests.handler, shelter, "PATCH /requests/{id}", {}, path)[0] == 400
    assert call(requests.handler, shelter, "PATCH /requests/{id}", {"cancel": "yes"}, path)[0] == 400
    assert call(requests.handler, shelter, "PATCH /requests/{id}", {"needed": 3, "status": "MET"}, path)[0] == 400
    for bad in ({"type": "admin", "name": "X Y", "area": "Danapur"}, {"type": "shelter", "name": "", "area": "Danapur"},
                {"type": "shelter", "name": "Good Name", "area": "Mars"},
                {"type": "shelter", "name": "Good Name", "area": "Danapur", "lat": 1, "lng": 2}):
        assert call(orgs.handler, new_user(world, "x" + str(len(str(bad)))), APPLY, bad)[0] == 400


# ---------- admin rules ----------

def test_approving_changes_role_org_and_status_together(world, admin_actor):
    user = new_user(world, "p")
    org = call(orgs.handler, user, APPLY, {"type": "collection_point", "name": "Maidan Corner", "area": "Gandhi Maidan"})[1]
    assert org["lat"] == 25.617 and org["status"] == "PENDING"  # the server picked the coordinates
    status, done = call(admin.handler, admin_actor.user_id, "PATCH /orgs/{id}", {"status": "APPROVED"}, {"id": org["org_id"]})
    assert (status, done["status"]) == (200, "APPROVED")
    profile = call(me.handler, user, "GET /me")[1]
    assert (profile["role"], profile["org_id"]) == ("keeper", org["org_id"])
    entry = [e for e in scan_audit(world) if e["action"] == "ORG_APPROVED"]
    assert len(entry) == 1 and entry[0]["before"] == {"status": "PENDING"}
    # Approving twice is refused.
    assert call(admin.handler, admin_actor.user_id, "PATCH /orgs/{id}", {"status": "APPROVED"}, {"id": org["org_id"]})[0] == 409


def scan_audit(world):
    from world import scan
    return scan(world.db, "AuditLog")


def test_reject_suspend_and_reactivate_an_organisation(world, admin_actor):
    user = new_user(world, "p")
    org_id = approved(world, admin_actor, user, "shelter", "Lantern House", "Kankarbagh")
    admin_call = lambda status: call(admin.handler, admin_actor.user_id, "PATCH /orgs/{id}", {"status": status}, {"id": org_id})
    body = {"item": "blanket", "size_label": "any", "urgency": "tonight", "needed": 4}
    assert call(requests.handler, user, "POST /requests", body)[0] == 201
    assert admin_call("SUSPENDED")[0] == 200
    assert call(requests.handler, user, "POST /requests", body)[0] == 403      # members are blocked
    assert call(requests.handler, user, "GET /requests", key=False)[0] == 403
    assert admin_call("SUSPENDED")[0] == 409                                    # already suspended
    assert admin_call("PENDING")[0] == 409 and admin_call("REJECTED")[0] == 409
    assert admin_call("APPROVED")[0] == 200                                     # reactivated
    assert call(requests.handler, user, "POST /requests", body)[0] == 201
    other = new_user(world, "q")
    org = call(orgs.handler, other, APPLY, {"type": "shelter", "name": "Asha Night Shelter", "area": "Danapur"})[1]
    assert call(admin.handler, admin_actor.user_id, "PATCH /orgs/{id}", {"status": "REJECTED"}, {"id": org["org_id"]})[1]["status"] == "REJECTED"
    assert call(me.handler, other, "GET /me")[1]["role"] == "volunteer"
    assert call(admin.handler, admin_actor.user_id, "PATCH /orgs/{id}", {"status": "APPROVED"}, {"id": org["org_id"]})[0] == 409
    assert call(admin.handler, admin_actor.user_id, "PATCH /orgs/{id}", {"status": "APPROVED"}, {"id": "key#nothing"})[0] == 404
    check_all(world)


def test_approving_someone_who_holds_a_load_is_409_and_changes_nothing(world, admin_actor):
    holder = world.volunteer()
    shelter = world.shelter("Kankarbagh")
    load_id = world.make_load(world.point(), 10)
    world.ask(shelter, 10)
    rules.claim(world.db, holder, world.key(), load_id)
    org = call(orgs.handler, holder.user_id, APPLY, {"type": "shelter", "name": "Lantern House", "area": "Danapur"})[1]
    status, body = call(admin.handler, admin_actor.user_id, "PATCH /orgs/{id}", {"status": "APPROVED"}, {"id": org["org_id"]})
    assert (status, body["error"]["code"]) == (409, "HAS_ACTIVE_LOAD")
    assert world.profile(holder)["role"] == "volunteer" and "org_id" not in world.profile(holder)
    listed = call(admin.handler, admin_actor.user_id, "GET /orgs", query={"status": "PENDING"}, key=False)[1]["orgs"]
    assert [o["org_id"] for o in listed] == [org["org_id"]]
    check_all(world)


def test_admin_cannot_suspend_themselves_and_no_call_makes_an_admin(world, admin_actor):
    status, body = call(admin.handler, admin_actor.user_id, "PATCH /users/{ref}/status", {"status": "SUSPENDED"},
                        {"ref": admin_actor.ref})
    assert (status, body["error"]["code"]) == (403, "FORBIDDEN")
    assert world.profile(admin_actor)["status"] == "ACTIVE"
    user = new_user(world, "p")
    ref = call(me.handler, user, "GET /me")[1]["ref"]
    for bad in ({"status": "SUSPENDED", "role": "admin"}, {"role": "admin"}, {"status": "ADMIN"}):
        assert call(admin.handler, admin_actor.user_id, "PATCH /users/{ref}/status", bad, {"ref": ref})[0] == 400
    org = call(orgs.handler, user, APPLY, {"type": "shelter", "name": "Lantern House", "area": "Danapur"})[1]
    for bad in ({"status": "APPROVED", "role": "admin"}, {"status": "APPROVED", "type": "admin"}):
        assert call(admin.handler, admin_actor.user_id, "PATCH /orgs/{id}", bad, {"id": org["org_id"]})[0] == 400
    assert call(me.handler, user, "GET /me")[1]["role"] == "volunteer"
    assert call(admin.handler, admin_actor.user_id, "PATCH /users/{ref}/status", {"status": "SUSPENDED"}, {"ref": "u_nobody"})[0] == 404


# ---------- keeper and shelter flows ----------

def test_keeper_stock_and_loads_and_shelter_requests(world, admin_actor):
    keeper, shelter = new_user(world, "k"), new_user(world, "s")
    approved(world, admin_actor, keeper, "collection_point", "Maidan Corner", "Gandhi Maidan")
    approved(world, admin_actor, shelter, "shelter", "Lantern House", "Kankarbagh")
    add = {"item": "blanket", "size_label": "double", "add": 30}
    assert call(stock.handler, keeper, "POST /stock", add)[1]["qty"] == 30
    world.total_added = 30
    assert call(stock.handler, keeper, "POST /stock", add, key="k1")[1]["qty"] == 60
    assert call(stock.handler, keeper, "POST /stock", add, key="k1")[1]["qty"] == 60  # repeated key: counted once
    world.total_added = 60
    too_big = call(stock.handler, keeper, "POST /loads", {"item": "blanket", "size_label": "double", "size": 61})
    assert (too_big[0], too_big[1]["error"]["code"]) == (409, "NOT_ENOUGH_STOCK")
    status, load = call(stock.handler, keeper, "POST /loads", {"item": "blanket", "size_label": "double", "size": 20})
    assert status == 201 and load["status"] == "AVAILABLE" and load["unassigned"] == 20
    assert call(stock.handler, keeper, "GET /stock", key=False)[1]["stock"] == [
        {"item": "blanket", "size_label": "double", "qty": 40}]
    mine = call(loads.handler, keeper, "GET /loads", query={"mine": "1"}, key=False)[1]["loads"]
    assert [l["load_id"] for l in mine] == [load["load_id"]]
    # A keeper does not see the volunteer list, and a volunteer cannot see ?mine=1.
    assert call(loads.handler, keeper, "GET /loads", key=False)[0] == 403
    assert call(loads.handler, new_user(world, "v"), "GET /loads", query={"mine": "1"}, key=False)[0] == 403
    # The shelter asks, reduces, then cancels.
    request = {"item": "blanket", "size_label": "any", "urgency": "tonight", "needed": 20}
    made = call(requests.handler, shelter, "POST /requests", request)[1]
    assert (made["needed"], made["open"], made["status"]) == (20, 20, "OPEN")
    reduced = call(requests.handler, shelter, "PATCH /requests/{id}", {"needed": 8}, {"id": made["request_id"]})[1]
    assert (reduced["needed"], reduced["open"]) == (8, 8)
    cancelled = call(requests.handler, shelter, "PATCH /requests/{id}", {"cancel": True}, {"id": made["request_id"]})[1]
    assert cancelled["status"] == "CANCELLED" and cancelled["open"] == 0
    assert call(requests.handler, shelter, "PATCH /requests/{id}", {"needed": 5}, {"id": made["request_id"]})[0] == 409
    assert call(requests.handler, shelter, "PATCH /requests/{id}", {"needed": 5}, {"id": "rq_missing"})[0] == 404
    # A keeper cannot use shelter calls, and the other way round.
    assert call(requests.handler, keeper, "POST /requests", request)[0] == 403
    assert call(stock.handler, shelter, "POST /stock", add)[0] == 403
    check_all(world)


def test_shelter_cuts_a_request_that_a_volunteer_already_holds(world, admin_actor):
    """The handler path of the demo story: 20 becomes 8 and the volunteer is told."""
    keeper, shelter = new_user(world, "k"), new_user(world, "s")
    approved(world, admin_actor, keeper, "collection_point", "Maidan Corner", "Gandhi Maidan")
    approved(world, admin_actor, shelter, "shelter", "Lantern House", "Kankarbagh")
    call(stock.handler, keeper, "POST /stock", {"item": "blanket", "size_label": "double", "add": 20})
    world.total_added = 20
    load_id = call(stock.handler, keeper, "POST /loads", {"item": "blanket", "size_label": "double", "size": 20})[1]["load_id"]
    request_id = call(requests.handler, shelter, "POST /requests",
                      {"item": "blanket", "size_label": "any", "urgency": "tonight", "needed": 20})[1]["request_id"]
    volunteer = world.volunteer()
    rules.claim(world.db, volunteer, world.key(), load_id)
    call(requests.handler, shelter, "PATCH /requests/{id}", {"needed": 8}, {"id": request_id})
    load = world.load(load_id)
    assert (load["assigned"], load["size"], load["status"]) == (8, 8, "CLAIMED")
    assert world.db.table("Stock")  # the other 12 went back to stock
    assert call(stock.handler, keeper, "GET /stock", key=False)[1]["stock"][0]["qty"] == 12
    assert "ROUTE_CHANGED" in world.notices(volunteer)
    check_all(world)
