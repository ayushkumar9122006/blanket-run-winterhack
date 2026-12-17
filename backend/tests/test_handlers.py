"""Stage 2: GET /me and GET /loads through the real Lambda handlers, on DynamoDB Local."""

import json

import pytest

from handlers import http, loads, me


@pytest.fixture(autouse=True)
def use_test_db(db, monkeypatch):
    monkeypatch.setattr(http, "_db", db)


def call(handler, user_id=None):
    claims = {"sub": user_id} if user_id else {}
    route = "GET /me" if handler is me.handler else "GET /loads"  # API Gateway always sends the route key
    event = {"requestContext": {"authorizer": {"jwt": {"claims": claims}}}, "routeKey": route}
    reply = handler(event, None)
    return reply["statusCode"], json.loads(reply["body"])


def test_me_without_a_token_is_401():
    assert call(me.handler)[0] == 401
    assert call(loads.handler)[0] == 401


def test_me_creates_a_volunteer_once(world):
    status, first = call(me.handler, "cognito-new")
    assert status == 200 and first["role"] == "volunteer" and first["status"] == "ACTIVE"
    assert call(me.handler, "cognito-new")[1]["ref"] == first["ref"]
    assert "user_id" not in first and "active_load_id" not in first


def test_me_ignores_a_role_sent_by_the_browser(world):
    event = {"requestContext": {"authorizer": {"jwt": {"claims": {"sub": "cognito-sneaky", "custom:role": "admin"}}}},
             "routeKey": "GET /me", "queryStringParameters": {"role": "admin"}, "body": json.dumps({"role": "admin"})}
    assert json.loads(me.handler(event, None)["body"])["role"] == "volunteer"


def test_me_for_a_suspended_user_is_403(world):
    volunteer = world.volunteer()
    world.db.table("Profiles").update_item(
        Key={"user_id": volunteer.user_id}, UpdateExpression="SET #s = :s",
        ExpressionAttributeNames={"#s": "status"}, ExpressionAttributeValues={":s": "SUSPENDED"})
    assert call(me.handler, volunteer.user_id)[0] == 403


def test_loads_is_for_volunteers_only(world):
    shelter = world.shelter("Kankarbagh")
    assert call(loads.handler, shelter.user_id)[0] == 403


def test_loads_shows_only_loads_with_a_matching_request(world):
    keeper = world.point()
    shelter = world.shelter("Kankarbagh")
    volunteer = world.volunteer()
    matching_load = world.make_load(keeper, 20)
    world.make_load(keeper, 5, size_label="single")  # no request yet: must not appear
    assert call(loads.handler, volunteer.user_id)[1]["loads"] == []
    world.ask(shelter, 8, urgency="this_week")
    status, body = call(loads.handler, volunteer.user_id)
    assert status == 200
    shown = {l["load_id"]: l for l in body["loads"]}
    assert matching_load in shown
    assert shown[matching_load]["match_qty"] == 8
    assert shown[matching_load]["distance_km"] > 0
    assert "stop_ids" not in shown[matching_load]


def test_loads_hides_a_claimed_load(world):
    from core import rules
    keeper, shelter = world.point(), world.shelter("Kankarbagh")
    first, second = world.volunteer(), world.volunteer()
    load_id = world.make_load(keeper, 10)
    world.ask(shelter, 10)
    assert len(call(loads.handler, first.user_id)[1]["loads"]) == 1
    rules.claim(world.db, first, world.key(), load_id)
    assert call(loads.handler, second.user_id)[1]["loads"] == []


def test_seed_data_gives_the_demo_story_and_can_run_twice(db):
    import os
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))
    import seed
    from world import scan
    ids = {key: f"seed-sub-{key}" for key in seed.PEOPLE}
    seed.seed_data(db, ids)
    seed.seed_data(db, ids)  # a second run changes nothing
    assert len(scan(db, "Loads")) == 1 and len(scan(db, "Requests")) == 2
    status, body = call(loads.handler, ids["volunteer1"])
    assert status == 200 and [l["match_qty"] for l in body["loads"]] == [20]
    assert call(me.handler, ids["admin"])[1]["role"] == "admin"


def test_template_defines_the_same_tables_and_indexes_as_the_tests():
    import os
    import re
    from core.db import KEYS
    from core.tables import INDEXES
    text = open(os.path.join(os.path.dirname(__file__), "..", "..", "template.yaml")).read()
    assert sorted(re.findall(r'TableName: !Sub "\$\{AWS::StackName\}-(\w+)"', text)) == sorted(KEYS)
    for indexes in INDEXES.values():
        for name, *_ in indexes:
            assert f"IndexName: {name}" in text
    assert "AttributeName: ttl" in text
