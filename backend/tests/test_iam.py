"""Each Lambda role in template.yaml must match what its code really does on DynamoDB.

The test runs every code path of a function on DynamoDB Local and records each call (table, index,
action). The role must allow exactly that: a missing permission would fail on AWS, and an extra one
breaks least privilege. A transaction needs a permission per item (Put, Update, Delete, ConditionCheck).
Roles are checked as sets of (table, index or None, action). Log permissions are not compared.
"""

import os
import re
from contextlib import contextmanager

import pytest
import yaml

from core import rules
from datetime import timedelta

from handlers import admin, http, loads, me, orgs, requests, stock, stops, sweeper
from calls import call

TEMPLATE = os.path.join(os.path.dirname(__file__), "..", "..", "template.yaml")
FUNCTIONS = {  # logical function name -> (handler module, scenario below)
    "Me": me, "Orgs": orgs, "Stock": stock, "Requests": requests, "Loads": loads, "Stops": stops,
    "Admin": admin, "Sweeper": sweeper,
}


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_multi_constructor("!", lambda loader, tag, node: {tag: loader.construct_scalar(node)
                                                               if isinstance(node, yaml.ScalarNode)
                                                               else loader.construct_sequence(node)})


@pytest.fixture(scope="module")
def template():
    with open(TEMPLATE) as handle:
        return yaml.load(handle, Loader=_Loader)["Resources"]


def granted(template, function):
    role = template[function + "Role"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    found = set()
    for statement in role:
        resources = statement["Resource"] if isinstance(statement["Resource"], list) else [statement["Resource"]]
        for resource in resources:
            text = resource.get("GetAtt") or resource.get("Sub")
            if text == "UserPool.Arn":
                found.update(("UserPool", None, action) for action in statement["Action"])
                continue
            table = re.match(r"\$?\{?(\w+?)Table\.Arn", text)
            if not table:  # the function's own log group
                continue
            index = re.search(r"/index/(\w+)", text)
            for action in statement["Action"]:
                found.add((table.group(1), index.group(1) if index else None, action.replace("dynamodb:", "")))
    return found


class Recorder:
    """Records every DynamoDB call of the database it is attached to while `active` is on."""

    TX_ACTIONS = {"Put": "PutItem", "Update": "UpdateItem", "Delete": "DeleteItem",
                  "ConditionCheck": "ConditionCheckItem"}

    def __init__(self, db):
        self.prefix, self.seen, self.on = db.prefix, set(), False
        db.client.meta.events.register("before-parameter-build.dynamodb", self._record)

    def _table(self, name):
        assert name.startswith(self.prefix), name
        return name[len(self.prefix):]

    def _record(self, model, params, **_):
        if not self.on:
            return
        operation = model.name
        if operation == "BatchGetItem":
            self.seen.update((self._table(t), None, "BatchGetItem") for t in params["RequestItems"])
        elif operation == "TransactWriteItems":
            for item in params["TransactItems"]:
                (kind, body), = item.items()
                self.seen.add((self._table(body["TableName"]), None, self.TX_ACTIONS[kind]))
        else:
            self.seen.add((self._table(params["TableName"]), params.get("IndexName"), operation))

    @contextmanager
    def watching(self):
        self.on = True
        try:
            yield
        finally:
            self.on = False


class FakeCognito:
    """Stands in for the Cognito client (there is no Cognito Local) and records each call as an IAM action."""

    class exceptions:
        class UserNotFoundException(Exception):
            pass

    def __init__(self, recorder):
        self.recorder = recorder
        self.deleted = []

    def admin_delete_user(self, UserPoolId, Username):
        if self.recorder.on:
            self.recorder.seen.add(("UserPool", None, "cognito-idp:AdminDeleteUser"))
        self.deleted.append((UserPoolId, Username))


@pytest.fixture
def rec(db, monkeypatch):
    monkeypatch.setattr(http, "_db", db)
    recorder = Recorder(db)
    monkeypatch.setenv("USER_POOL_ID", "ap-south-1_test")
    monkeypatch.setattr(me, "_cognito", FakeCognito(recorder))
    return recorder


def shelter_request(shelter, needed, urgency="tonight"):
    return call(requests.handler, shelter.user_id, "POST /requests",
                {"item": "blanket", "size_label": "any", "urgency": urgency, "needed": needed})[1]["request_id"]


def run_scenario(name, world, rec):
    keeper = world.point()
    if name == "Me":
        shelter = world.shelter("Kankarbagh")
        with rec.watching():
            assert call(me.handler, "brand-new-user", "GET /me")[0] == 200
            assert call(me.handler, shelter.user_id, "PATCH /me", {"language": "hi"})[0] == 200
            assert call(me.handler, shelter.user_id, "GET /me")[0] == 200
            assert call(me.handler, "brand-new-user", "GET /me")[0] == 200
            assert call(me.handler, shelter.user_id, "GET /notices", key=False)[0] == 200
            leaving = world.volunteer()
            assert call(me.handler, leaving.user_id, "DELETE /me")[0] == 204
            assert call(me.handler, leaving.user_id, "DELETE /me")[0] == 204  # already gone: Cognito is tried again
        assert me._cognito.deleted == [("ap-south-1_test", leaving.user_id)] * 2
    elif name == "Orgs":
        world.admin()
        applicant = call(me.handler, "applicant", "GET /me")
        with rec.watching():
            assert call(orgs.handler, "applicant", "POST /org-applications",
                        {"type": "shelter", "name": "Lantern House", "area": "Kankarbagh"})[0] == 201
    elif name == "Stock":
        with rec.watching():
            assert call(stock.handler, keeper.user_id, "POST /stock",
                        {"item": "blanket", "size_label": "double", "add": 30})[0] == 200
            assert call(stock.handler, keeper.user_id, "GET /stock", key=False)[0] == 200
            assert call(stock.handler, keeper.user_id, "POST /loads",
                        {"item": "blanket", "size_label": "double", "size": 10})[0] == 201
    elif name == "Loads":
        loads_scenario(world, rec, keeper)
    elif name == "Stops":
        stops_scenario(world, rec, keeper)
    elif name == "Admin":
        admin_actor = world.admin()
        call(me.handler, "applicant", "GET /me")
        org = call(orgs.handler, "applicant", "POST /org-applications",
                   {"type": "shelter", "name": "Lantern House", "area": "Kankarbagh"})[1]
        load, request = stuck_load_with_open_need(world, keeper)
        with rec.watching():
            assert call(admin.handler, admin_actor.user_id, "GET /dashboard", key=False)[0] == 200
            assert call(admin.handler, admin_actor.user_id, "GET /audit", key=False)[0] == 200
            assert call(admin.handler, admin_actor.user_id, "POST /loads/{id}/reassign",
                        {"request_id": request, "qty": 6}, {"id": load})[0] == 200
            assert call(admin.handler, admin_actor.user_id, "GET /orgs", key=False)[0] == 200
            assert call(admin.handler, admin_actor.user_id, "PATCH /orgs/{id}", {"status": "APPROVED"},
                        {"id": org["org_id"]})[0] == 200
            ref = call(me.handler, "applicant", "GET /me")[1]["ref"]
            assert call(admin.handler, admin_actor.user_id, "PATCH /users/{ref}/status", {"status": "SUSPENDED"},
                        {"ref": ref})[0] == 200
    elif name == "Requests":
        requests_scenario(world, rec, keeper)
    elif name == "Sweeper":
        sweeper_scenario(world, rec, keeper)
    else:
        raise AssertionError(name)


def stuck_load_with_open_need(world, keeper):
    """A load on the road with 6 items left over (the shelter took only 4) and a volunteer asking for help.
    The shelter's request is open again but it is on the load's rejected list, so only an admin can send the
    items back to it."""
    shelter, volunteer = world.shelter("Kankarbagh"), world.volunteer()
    load = world.make_load(keeper, 10)
    request = world.ask(shelter, 10)
    rules.claim(world.db, volunteer, world.key(), load)
    rules.pickup(world.db, volunteer, world.key(), load)
    rules.deliver(world.db, volunteer, world.key(), world.load(load)["stop_ids"][0], 4)
    rules.hold(world.db, volunteer, world.key(), load, help=True)
    return load, request


def loads_scenario(world, rec, keeper):
    """List, claim (part of the load goes back to stock), release, claim again, pick up, my runs."""
    shelter, volunteer = world.shelter("Kankarbagh"), world.volunteer()
    load = world.make_load(keeper, 14)
    world.ask(shelter, 10)
    done = world.volunteer()  # a volunteer with a finished load, so "past" has something to read
    finished = world.make_load(keeper, 5)
    world.ask(shelter, 5)
    rules.claim(world.db, done, world.key(), finished)
    rules.pickup(world.db, done, world.key(), finished)
    rules.deliver(world.db, done, world.key(), world.load(finished)["stop_ids"][0], 5)
    claim = lambda who, route, load_id: call(loads.handler, who.user_id, route, path={"id": load_id})[0]
    with rec.watching():
        assert call(loads.handler, volunteer.user_id, "GET /loads", key=False)[0] == 200
        assert call(loads.handler, keeper.user_id, "GET /loads", query={"mine": "1"}, key=False)[0] == 200
        assert claim(volunteer, "POST /loads/{id}/claim", load) == 200
        assert claim(volunteer, "POST /loads/{id}/release", load) == 200
        assert claim(volunteer, "POST /loads/{id}/claim", load) == 200
        assert claim(volunteer, "POST /loads/{id}/pickup", load) == 200
        assert call(loads.handler, volunteer.user_id, "GET /my-runs", key=False)[0] == 200
        assert call(loads.handler, done.user_id, "GET /my-runs", key=False)[0] == 200
    assert world.load(load)["status"] == "IN_TRANSIT" and world.load(load)["size"] == 10
    # The shelter cancels while she is on the road and nothing else matches: hold, return, the keeper confirms.
    for request_id in world.active_stops(load):
        rules.update_request(world.db, shelter, world.key(), request_id, cancel=True)
    assert world.load(load)["unassigned"] == 10
    act = lambda who, action, body=None: call(loads.handler, who.user_id, f"POST /loads/{{id}}/{action}", body,
                                              {"id": load})[0]
    with rec.watching():
        assert act(volunteer, "hold", {"help": True}) == 200
        assert act(volunteer, "return") == 200
        assert act(keeper, "confirm-return") == 200
    assert world.load(load)["returned"] == 10 and world.load(load)["status"] == "CLOSED"


def stops_scenario(world, rec, keeper):
    """Deliver in full (closes the load), and part of a stop (the rest is offered to another shelter)."""
    shelter_a, shelter_b = world.shelter("Kankarbagh"), world.shelter("Rajendra Nagar")
    first, second = world.volunteer(), world.volunteer()
    load_a, load_b = world.make_load(keeper, 10), world.make_load(keeper, 10, size_label="single")
    world.ask(shelter_a, 10, size_label="double")
    world.ask(shelter_b, 10, size_label="single")
    for volunteer, load_id in ((first, load_a), (second, load_b)):
        rules.claim(world.db, volunteer, world.key(), load_id)
        rules.pickup(world.db, volunteer, world.key(), load_id)
    world.ask(shelter_a, 4, urgency="later", size_label="single")  # takes the leftover of the second load
    deliver = lambda who, load_id, qty: call(stops.handler, who.user_id, "POST /stops/{id}/deliver", {"qty": qty},
                                             {"id": world.load(load_id)["stop_ids"][0]})[0]
    with rec.watching():
        assert deliver(first, load_a, 10) == 200
        assert deliver(second, load_b, 6) == 200
    assert world.load(load_a)["status"] == "CLOSED"
    offered = [s for s in world.load(load_b)["stops"] if s["status"] == "PROPOSED"]
    assert offered
    answer = lambda who, action, stop_id: call(stops.handler, who.user_id, f"POST /stops/{{id}}/{action}", None,
                                               {"id": stop_id})[0]
    with rec.watching():
        assert answer(second, "accept", offered[0]["stop_id"]) == 200
        assert answer(second, "reject", offered[0]["stop_id"]) == 200  # a CONFIRMED stop after pickup
    assert world.load(load_b)["unassigned"] == 4


def requests_scenario(world, rec, keeper):
    """Every re-matching path a shelter's change can reach."""
    # A: a claimed load whose only stop is cancelled goes back on the shelf and the claim is released.
    shelter_a, volunteer_a = world.shelter("Kankarbagh"), world.volunteer()
    load_a = world.make_load(keeper, 10)
    request_a = world.ask(shelter_a, 10)
    rules.claim(world.db, volunteer_a, world.key(), load_a)
    # B: a claimed load whose need is cut: the extra goes back to stock and the load shrinks.
    shelter_b, volunteer_b = world.shelter("Rajendra Nagar"), world.volunteer()
    load_b = world.make_load(keeper, 20)
    request_b = world.ask(shelter_b, 20, size_label="double")
    rules.claim(world.db, volunteer_b, world.key(), load_b)
    # C: a load on the road whose only stop is cancelled: nothing matches, then a new request gets it proposed.
    shelter_c, volunteer_c = world.shelter("Boring Road"), world.volunteer()
    load_c = world.make_load(keeper, 12, size_label="single")
    request_c = world.ask(shelter_c, 12, size_label="single")
    rules.claim(world.db, volunteer_c, world.key(), load_c)
    rules.pickup(world.db, volunteer_c, world.key(), load_c)
    shelter_d = world.shelter("Danapur")
    patch = lambda shelter, request_id, body: call(requests.handler, shelter.user_id, "PATCH /requests/{id}",
                                                   body, {"id": request_id})[0]
    with rec.watching():
        assert call(requests.handler, shelter_a.user_id, "GET /requests", key=False)[0] == 200
        assert patch(shelter_a, request_a, {"cancel": True}) == 200
        assert patch(shelter_b, request_b, {"needed": 8}) == 200
        assert patch(shelter_c, request_c, {"cancel": True}) == 200
        assert call(requests.handler, shelter_d.user_id, "POST /requests",
                    {"item": "blanket", "size_label": "single", "urgency": "tonight", "needed": 12})[0] == 201
    assert world.load(load_a)["status"] == "AVAILABLE"
    assert world.load(load_b)["size"] == 8
    assert any(s["status"] == "PROPOSED" for s in world.load(load_c)["stops"])


def sweeper_scenario(world, rec, keeper):
    """Every path of the sweep, with the data made old on purpose: an old claim, a picked-up load that is
    stuck, an expired offer that is matched again, and a claim that was left with unassigned items."""
    t0 = rules.utcnow() - timedelta(hours=6)
    # A: an old claim is released.
    shelter_a, volunteer_a = world.shelter("Kankarbagh"), world.volunteer()
    load_a = world.make_load(keeper, 10, size_label="single", now=t0)
    world.ask(shelter_a, 10, size_label="single", now=t0)
    rules.claim(world.db, volunteer_a, world.key(), load_a, t0)
    # B: picked up long ago, its first offer has expired, another shelter can take the items.
    shelter_b, shelter_c, volunteer_b = world.shelter("Rajendra Nagar"), world.shelter("Boring Road"), world.volunteer()
    load_b = world.make_load(keeper, 12, size_label="double", now=t0)
    request_b = world.ask(shelter_b, 12, size_label="double", now=t0)
    rules.claim(world.db, volunteer_b, world.key(), load_b, t0)
    rules.pickup(world.db, volunteer_b, world.key(), load_b, t0)
    world.ask(shelter_c, 12, size_label="double", now=t0 + timedelta(minutes=1))
    rules.update_request(world.db, shelter_b, world.key(), request_b, cancel=True, now=t0 + timedelta(minutes=2))
    world.ask(world.shelter("Danapur"), 12, size_label="double")  # takes the items after the offer to C expires
    # C: the second step of a cut failed earlier, so a fresh claim holds unassigned items.
    shelter_e, volunteer_c = world.shelter("Gandhi Maidan"), world.volunteer()
    load_c = world.make_load(keeper, 20, size_label="single")
    request_c = world.ask(shelter_e, 20, size_label="single")
    rules.claim(world.db, volunteer_c, world.key(), load_c)
    real_offer, rules.offer_unassigned = rules.offer_unassigned, lambda *args, **kwargs: None
    try:
        rules.update_request(world.db, shelter_e, world.key(), request_c, needed=8)
    finally:
        rules.offer_unassigned = real_offer
    assert world.load(load_c)["unassigned"] == 12
    with rec.watching():
        done = sweeper.handler({}, None)
    assert done["released"] == 1 and done["flagged"] == 1 and done["expired"] == 1 and done["failed"] == 0, done
    assert world.load(load_a)["status"] == "AVAILABLE"
    assert world.load(load_b)["help_requested"] is True
    assert any(s["status"] == "PROPOSED" for s in world.load(load_b)["stops"])
    assert world.load(load_c)["unassigned"] == 0 and world.load(load_c)["size"] < 20


@pytest.mark.parametrize("name", list(FUNCTIONS))
def test_role_matches_what_the_code_uses(name, world, rec, template):
    run_scenario(name, world, rec)
    allowed = granted(template, name)
    assert rec.seen - allowed == set(), f"{name}Role is missing: {sorted(rec.seen - allowed)}"
    assert allowed - rec.seen == set(), f"{name}Role allows more than the code uses: {sorted(allowed - rec.seen)}"


def test_requests_role_covers_the_rematching_path(template):
    """The reason this role is wide: reducing or cancelling can re-match loads. Written out so nobody trims it."""
    allowed = granted(template, "Requests")
    for needed in [("Stops", None, "PutItem"), ("Loads", "by_status", "Query"), ("Notices", None, "PutItem"),
                   ("Profiles", "by_ref", "Query"), ("Stock", None, "UpdateItem"), ("Requests", "by_item", "Query")]:
        assert needed in allowed, needed


def test_the_audit_log_can_only_be_read_and_added_to(template):
    for name in FUNCTIONS:
        for table, _, action in granted(template, name):
            if table == "AuditLog":
                # Only the admin function may list the log (Scan). Nobody can change or delete an entry.
                assert action in ("GetItem", "PutItem") or (name == "Admin" and action == "Scan"), (name, action)


def test_each_function_has_its_own_role_and_the_routes_match_the_code(template):
    roles = set()
    for name, module in FUNCTIONS.items():
        function = template[name + "Function"]["Properties"]
        assert function["Role"] == {"GetAtt": f"{name}Role.Arn"}
        assert function["Handler"] == f"handlers.{module.__name__.split('.')[-1]}.handler"
        roles.add(function["Role"]["GetAtt"])
        if name == "Sweeper":  # not behind the API: it runs on a schedule
            assert [e["Type"] for e in function["Events"].values()] == ["ScheduleV2"]
            assert [e["Properties"]["ScheduleExpression"] for e in function["Events"].values()] == ["rate(5 minutes)"]
            continue
        routes = {f"{e['Properties']['Method']} {e['Properties']['Path']}" for e in function["Events"].values()}
        in_code = getattr(module, "ROUTES", None)
        if in_code is not None:
            assert routes == set(in_code) or routes == set(in_code) - {"POST /loads"}, (name, routes)
    assert len(roles) == len(FUNCTIONS)


def test_only_the_me_function_may_touch_cognito_and_only_to_delete_a_user(template):
    for name in FUNCTIONS:
        cognito = {action for table, _, action in granted(template, name) if table == "UserPool"}
        assert cognito == ({"cognito-idp:AdminDeleteUser"} if name == "Me" else set()), (name, cognito)
    assert template["MeFunction"]["Properties"]["Environment"]["Variables"]["USER_POOL_ID"] == {"Ref": "UserPool"}
