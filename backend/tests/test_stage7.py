"""Stage 7, the security pass: DELETE /me, the security headers, the error alarm, logs without personal data,
and every row of PLAN.md section 7 over HTTP (scripts/local.py serving the real handlers on DynamoDB Local)."""

import json
import logging
import re
import threading
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest
import yaml

from calls import call
from core.db import get
from handlers import http, loads, me, requests
from world import scan

from test_local_mode import api, server  # noqa: F401  (server is a fixture; this import also puts scripts/ on the path)
from test_local_mode import test_full_demo_story_over_http as full_story  # renamed so pytest does not run it twice
import local  # noqa: E402
import seed  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


class FakeCognito:
    """There is no Cognito Local, so this stands in for the client and remembers each delete."""

    class exceptions:
        class UserNotFoundException(Exception):
            pass

    def __init__(self, fail_first=False):
        self.deleted, self.fail_first = [], fail_first

    def admin_delete_user(self, UserPoolId, Username):
        if self.fail_first:
            self.fail_first = False
            raise RuntimeError("Cognito is having a bad moment")
        self.deleted.append((UserPoolId, Username))


@pytest.fixture
def cognito(db, monkeypatch):
    monkeypatch.setattr(http, "_db", db)
    monkeypatch.setenv("USER_POOL_ID", "ap-south-1_test")
    fake = FakeCognito()
    monkeypatch.setattr(me, "_cognito", fake)
    return fake


# ---------------------------------------------------------------- DELETE /me

def test_a_volunteer_deletes_their_account_and_the_history_keeps_only_the_ref(world, cognito):
    volunteer = world.volunteer()
    assert call(me.handler, volunteer.user_id, "DELETE /me") == (204, None)
    assert get(world.db, "Profiles", user_id=volunteer.user_id) is None
    assert cognito.deleted == [("ap-south-1_test", volunteer.user_id)]
    entry, = [e for e in scan(world.db, "AuditLog") if e["action"] == "ACCOUNT_DELETED"]
    assert entry["actor_ref"] == volunteer.ref and entry["entity_id"] == volunteer.ref
    assert volunteer.user_id not in json.dumps(entry, default=str)   # the Cognito id is nowhere in the history


def test_deletion_is_refused_while_the_volunteer_holds_a_load(world, cognito):
    keeper, shelter, volunteer = world.point(), world.shelter("Kankarbagh"), world.volunteer()
    load = world.make_load(keeper, 10)
    world.ask(shelter, 10)
    assert call(loads.handler, volunteer.user_id, "POST /loads/{id}/claim", path={"id": load})[0] == 200
    status, body = call(me.handler, volunteer.user_id, "DELETE /me")
    assert status == 409 and body["error"]["code"] == "ITEMS_IN_TRANSIT"           # claimed, not yet picked up
    assert call(loads.handler, volunteer.user_id, "POST /loads/{id}/pickup", path={"id": load})[0] == 200
    status, body = call(me.handler, volunteer.user_id, "DELETE /me")
    assert status == 409 and body["error"]["code"] == "ITEMS_IN_TRANSIT"           # in transit
    assert get(world.db, "Profiles", user_id=volunteer.user_id) is not None and cognito.deleted == []


def test_only_volunteers_may_delete_others_are_told_to_ask_the_admin(world, cognito):
    for person in (world.shelter("Danapur"), world.point(), world.admin()):
        status, body = call(me.handler, person.user_id, "DELETE /me")
        assert status == 403 and "admin" in body["error"]["message"], person.role
        assert get(world.db, "Profiles", user_id=person.user_id) is not None
    assert cognito.deleted == []


def test_a_suspended_volunteer_cannot_delete_and_a_missing_key_is_400(world, cognito):
    suspended, volunteer = world.volunteer(), world.volunteer()
    world.db.table("Profiles").update_item(Key={"user_id": suspended.user_id}, UpdateExpression="SET #s = :s",
                                           ExpressionAttributeNames={"#s": "status"},
                                           ExpressionAttributeValues={":s": "SUSPENDED"})
    assert call(me.handler, suspended.user_id, "DELETE /me")[0] == 403
    status, body = call(me.handler, volunteer.user_id, "DELETE /me", key=False)
    assert status == 400 and body["error"]["code"] == "NO_IDEMPOTENCY_KEY"
    assert call(me.handler, volunteer.user_id, "DELETE /me", {"role": "admin"})[0] == 400   # no body fields at all


def test_a_failed_cognito_delete_can_be_repeated(world, cognito):
    volunteer = world.volunteer()
    cognito.fail_first = True
    assert call(me.handler, volunteer.user_id, "DELETE /me")[0] == 500    # the profile is gone, Cognito failed
    assert get(world.db, "Profiles", user_id=volunteer.user_id) is None
    assert call(me.handler, volunteer.user_id, "DELETE /me") == (204, None)  # the repeat removes the Cognito user
    assert cognito.deleted == [("ap-south-1_test", volunteer.user_id)]


def test_a_deleted_account_is_not_brought_back_by_any_call_but_get_me(world, cognito):
    volunteer = world.volunteer()
    assert call(me.handler, volunteer.user_id, "DELETE /me")[0] == 204
    # The access token stays valid for up to 15 minutes. These calls must not make a new profile.
    assert call(me.handler, volunteer.user_id, "GET /notices", key=False)[0] == 403
    assert call(me.handler, volunteer.user_id, "PATCH /me", {"language": "hi"})[0] == 403
    assert call(loads.handler, volunteer.user_id, "GET /loads", key=False)[0] == 403
    assert call(requests.handler, volunteer.user_id, "GET /requests", key=False)[0] == 403
    assert get(world.db, "Profiles", user_id=volunteer.user_id) is None
    # Only GET /me makes a profile, and it is a fresh one: a new random ref, not linked to the old history.
    status, fresh = call(me.handler, volunteer.user_id, "GET /me", key=False)
    assert status == 200 and fresh["role"] == "volunteer" and fresh["ref"] != volunteer.ref


def test_local_mode_skips_cognito(world, db, monkeypatch):
    monkeypatch.setattr(http, "_db", db)
    monkeypatch.delenv("USER_POOL_ID", raising=False)
    monkeypatch.setattr(me, "_cognito", None)
    monkeypatch.setattr(me.boto3, "client", lambda *a, **k: pytest.fail("no Cognito client in local mode"))
    volunteer = world.volunteer()
    assert call(me.handler, volunteer.user_id, "DELETE /me")[0] == 204


def test_delete_and_claim_at_the_same_moment_never_both_win(world, cognito):
    keeper, shelter = world.point(), world.shelter("Kankarbagh")
    for _ in range(10):
        volunteer = world.volunteer()
        load = world.make_load(keeper, 5)
        world.ask(shelter, 5)
        gate, results = threading.Barrier(2), {}

        def go(name, work):
            gate.wait()
            results[name] = work()[0]

        threads = [threading.Thread(target=go, args=("claim", lambda: call(loads.handler, volunteer.user_id,
                                                                            "POST /loads/{id}/claim", path={"id": load}))),
                   threading.Thread(target=go, args=("delete", lambda: call(me.handler, volunteer.user_id, "DELETE /me")))]
        [t.start() for t in threads]; [t.join() for t in threads]
        profile = get(world.db, "Profiles", user_id=volunteer.user_id)
        if results["delete"] == 204:
            assert profile is None and world.load(load)["status"] == "AVAILABLE", results
        else:
            assert results == {"claim": 200, "delete": 409} and profile["active_load_id"] == load
            call(loads.handler, volunteer.user_id, "POST /loads/{id}/release", path={"id": load})


# ---------------------------------------------------------------- logs

def test_an_unexpected_error_logs_its_type_and_place_never_its_message(caplog):
    def boom(db, user_id):
        raise ValueError("asha.volunteer@example.com sent Bearer eyJsecret")

    event = {"requestContext": {"authorizer": {"jwt": {"claims": {"sub": "user-1"}}}}}
    http._db = object()  # never touched: the work fails first
    try:
        with caplog.at_level(logging.DEBUG):
            reply = http.serve(event, boom)
    finally:
        http._db = None
    assert reply["statusCode"] == 500 and "example.com" not in reply["body"]
    logged = caplog.text
    assert "ValueError at test_stage7.py:" in logged and "in boom" in logged
    assert "example.com" not in logged and "eyJ" not in logged and "Bearer" not in logged
    assert all(record.exc_info is None for record in caplog.records)   # no traceback, which would print the message


def personal_words():
    """Everything about a person that must never reach a log: names, emails, user ids and tokens."""
    words = [name for _, _, name in seed.PEOPLE.values()] + list(local.demo_ids().values())
    words += [seed.demo_email(key) for key in seed.PEOPLE] + ["local:", "Bearer", "eyJ", "@"]
    return words


def test_the_full_story_logs_no_names_emails_ids_or_tokens(server, db, caplog, capfd):
    with caplog.at_level(logging.DEBUG, logger="handlers"), caplog.at_level(logging.INFO):
        full_story(server, db)
        api(server, "lantern", "POST", "/requests", {"item": "blanket", "size_label": "any", "urgency": "tonight",
                                                      "needed": -1, "note": "Demo Volunteer One"})  # a rule error
        api(server, "volunteer2", "DELETE", "/me")
        api(server, "volunteer2", "GET", "/notices")
    out, err = capfd.readouterr()
    text = caplog.text + out + err
    assert "POST /loads/" in err                       # local.py did log each call (method and path only)
    found = [word for word in personal_words() if word in text]
    assert found == [], f"logs hold {found}"


# ---------------------------------------------------------------- headers

def amplify_headers():
    config = yaml.safe_load((ROOT / "customHttp.yml").read_text())
    app, = config["applications"]
    assert app["appRoot"] == "frontend"
    rule, = app["customHeaders"]
    assert rule["pattern"] == "**"
    return {h["key"]: h["value"] for h in rule["headers"]}


def test_customhttp_is_strict():
    headers = amplify_headers()
    csp = dict(part.strip().split(" ", 1) for part in headers["Content-Security-Policy"].split(";"))
    assert csp["default-src"] == "'none'" and csp["script-src"] == "'self'" and csp["style-src"] == "'self'"
    assert csp["frame-ancestors"] == "'none'" and csp["object-src"] == "'none'" and csp["base-uri"] == "'none'"
    assert set(csp["connect-src"].split()) == {"'self'", "https://cognito-idp.ap-south-1.amazonaws.com",
                                               "https://*.execute-api.ap-south-1.amazonaws.com"}
    assert "unsafe" not in headers["Content-Security-Policy"] and "data:" not in headers["Content-Security-Policy"]
    assert int(re.search(r"max-age=(\d+)", headers["Strict-Transport-Security"]).group(1)) >= 31536000
    assert headers["X-Content-Type-Options"] == "nosniff" and headers["X-Frame-Options"] == "DENY"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert not (ROOT / "frontend" / "customHttp.yml").exists()   # monorepo: the file lives at the repo root


def test_local_mode_sends_the_same_headers_without_hsts(server):
    want = {k: v for k, v in amplify_headers().items() if k != "Strict-Transport-Security"}
    assert local.security_headers() == want
    replies = []
    for path, token in (("/", None), ("/me", "local:volunteer1"), ("/me", "wrong"), ("/nothing", "local:admin")):
        request = urllib.request.Request(server + path, headers={"Authorization": "Bearer " + token} if token else {})
        try:
            with urllib.request.urlopen(request, timeout=10) as reply:
                replies.append(reply.headers)
        except urllib.error.HTTPError as error:
            replies.append(error.headers)
    request = urllib.request.Request(server + "/me", method="DELETE", headers={
        "Authorization": "Bearer local:volunteer2", "Idempotency-Key": uuid.uuid4().hex})
    with urllib.request.urlopen(request, timeout=10) as reply:
        assert reply.status == 204
        replies.append(reply.headers)
    for headers in replies:
        for key, value in want.items():
            assert headers[key] == value, key
        assert headers["Strict-Transport-Security"] is None


# ---------------------------------------------------------------- the error alarm

def test_one_alarm_watches_api_5xx_and_the_sweeper(request):
    from test_iam import _Loader
    resources = yaml.load((ROOT / "template.yaml").read_text(), Loader=_Loader)["Resources"]
    alarms = [r for r in resources.values() if r["Type"] == "AWS::CloudWatch::Alarm"]
    assert len(alarms) == 1
    metrics = {m["Id"]: m for m in alarms[0]["Properties"]["Metrics"]}
    api5xx = metrics["api5xx"]["MetricStat"]["Metric"]
    assert (api5xx["Namespace"], api5xx["MetricName"]) == ("AWS/ApiGateway", "5xx")
    assert api5xx["Dimensions"] == [{"Name": "ApiId", "Value": {"Ref": "Api"}}]
    sweeper = metrics["sweeper"]["MetricStat"]["Metric"]
    assert (sweeper["Namespace"], sweeper["MetricName"]) == ("AWS/Lambda", "Errors")
    assert sweeper["Dimensions"] == [{"Name": "FunctionName", "Value": {"Ref": "SweeperFunction"}}]
    assert [m["Id"] for m in metrics.values() if m["ReturnData"]] == ["errors"]
    assert alarms[0]["Properties"]["Threshold"] == 1


# ---------------------------------------------------------------- PLAN.md section 7, every row, over HTTP

def request_id_of(base, shelter):
    return api(base, shelter, "GET", "/requests")[1]["requests"][0]["request_id"]


def test_s7_no_token_is_401(server):
    for method, path in (("POST", "/requests"), ("PATCH", "/me"), ("DELETE", "/me"), ("POST", "/loads/ld_1/claim")):
        assert api(server, None, method, path)[0] == 401, path              # no Authorization header at all
    # A GET with no Authorization header is a browser opening a page, so local mode serves the website there.
    # An API call always carries the header; with no valid token in it the answer is 401.
    for path in ("/me", "/loads", "/dashboard", "/notices", "/requests"):
        for token in ("", "not-a-jwt", "eyJhbGciOiJub25lIn0.e30."):
            request = urllib.request.Request(server + path, headers={"Authorization": f"Bearer {token}".strip()})
            with pytest.raises(urllib.error.HTTPError) as refused:
                urllib.request.urlopen(request, timeout=10)
            assert refused.value.code == 401, (path, token)


def test_s7_signing_up_with_role_admin_still_makes_a_volunteer(server, db):
    db.table("Profiles").delete_item(Key={"user_id": local.demo_ids()["volunteer2"]})   # first sign-in again
    raw = urllib.request.Request(server + "/me?role=admin", data=json.dumps({"role": "admin"}).encode(), method="GET",
                                 headers={"Authorization": "Bearer local:volunteer2"})
    with urllib.request.urlopen(raw, timeout=10) as reply:
        assert json.loads(reply.read())["role"] == "volunteer"
    assert api(server, "volunteer2", "PATCH", "/me", {"role": "admin"})[0] == 400
    assert api(server, "volunteer2", "GET", "/me")[1]["role"] == "volunteer"
    assert api(server, "volunteer2", "GET", "/dashboard")[0] == 403


def test_s7_pending_shelter_posts_a_request_is_403(server):
    body = {"item": "blanket", "size_label": "any", "urgency": "tonight", "needed": 5}
    assert api(server, "volunteer1", "POST", "/org-applications",
               {"type": "shelter", "name": "Hope Corner", "area": "Danapur"})[0] == 201
    status, reply = api(server, "volunteer1", "POST", "/requests", body)   # applied, still PENDING
    assert status == 403 and reply["error"]["code"] == "FORBIDDEN"
    # A shelter whose organisation is suspended is blocked the same way.
    org_id = api(server, "lantern", "GET", "/me")[1]["org_id"]
    assert api(server, "admin", "PATCH", f"/orgs/{org_id}", {"status": "SUSPENDED"})[0] == 200
    assert api(server, "lantern", "POST", "/requests", body)[0] == 403


def test_s7_shelter_a_edits_shelter_b_request_is_403(server):
    lantern_request = request_id_of(server, "lantern")
    status, reply = api(server, "asha", "PATCH", f"/requests/{lantern_request}", {"needed": 1})
    assert status == 403 and reply["error"]["code"] == "FORBIDDEN"
    assert api(server, "lantern", "GET", "/requests")[1]["requests"][0]["needed"] == 20


def test_s7_volunteer_opens_the_dashboard_is_403(server):
    for path in ("/dashboard", "/audit", "/orgs"):
        assert api(server, "volunteer1", "GET", path)[0] == 403, path


def test_s7_shelter_claims_a_load_is_403(server):
    load_id = api(server, "volunteer1", "GET", "/loads")[1]["loads"][0]["load_id"]
    status, reply = api(server, "lantern", "POST", f"/loads/{load_id}/claim")
    assert status == 403 and reply["error"]["code"] == "FORBIDDEN"
    assert api(server, "lantern", "GET", "/loads")[0] == 403


def test_s7_suspended_user_with_a_live_session_is_403(server):
    ref = api(server, "volunteer1", "GET", "/me")[1]["ref"]
    assert api(server, "admin", "PATCH", f"/users/{ref}/status", {"status": "SUSPENDED"})[0] == 200
    for method, path in (("GET", "/me"), ("GET", "/loads"), ("GET", "/notices"), ("DELETE", "/me")):
        status, reply = api(server, "volunteer1", method, path)   # the same token still passes the gateway
        assert status == 403 and reply["error"]["code"] == "SUSPENDED", path


def test_s7_same_organisation_applying_twice_is_409(server):
    first = {"type": "shelter", "name": "Hope Corner", "area": "Danapur"}
    assert api(server, "volunteer1", "POST", "/org-applications", first)[0] == 201
    status, reply = api(server, "volunteer2", "POST", "/org-applications", {**first, "name": "  hope   CORNER "})
    assert status == 409 and reply["error"]["code"] == "DUPLICATE_ORG"
    assert api(server, "volunteer1", "POST", "/org-applications", {**first, "name": "Other Place"})[0] == 409


@pytest.mark.parametrize("bad", [-1, 0, "ten", "5", 501, 10 ** 12, 1.5, True, None, [5], {"n": 5}])
def test_s7_bad_quantities_are_400(server, bad):
    request = {"item": "blanket", "size_label": "any", "urgency": "tonight", "needed": bad}
    assert api(server, "lantern", "POST", "/requests", request)[0] == 400
    assert api(server, "keeper", "POST", "/stock", {"item": "blanket", "size_label": "double", "add": bad})[0] == 400
    assert api(server, "keeper", "POST", "/loads", {"item": "blanket", "size_label": "double", "size": bad})[0] == 400
    assert api(server, "lantern", "PATCH", f"/requests/{request_id_of(server, 'lantern')}", {"needed": bad})[0] == 400


def test_s7_unknown_fields_are_400(server):
    load_id = api(server, "volunteer1", "GET", "/loads")[1]["loads"][0]["load_id"]
    for user, method, path, body in (
            ("lantern", "POST", "/requests", {"item": "blanket", "size_label": "any", "urgency": "tonight",
                                              "needed": 5, "org_id": "org_demo_shelter_asha"}),
            ("keeper", "POST", "/stock", {"item": "blanket", "size_label": "double", "add": 5, "point_id": "x"}),
            ("volunteer1", "PATCH", "/me", {"language": "hi", "role": "admin"}),
            ("volunteer1", "POST", "/org-applications", {"type": "shelter", "name": "A", "area": "Danapur",
                                                         "status": "APPROVED"}),
            ("volunteer1", "POST", f"/loads/{load_id}/claim", {"volunteer_ref": "u_x"}),
            ("admin", "PATCH", "/users/u_x/status", {"status": "ACTIVE", "role": "admin"})):
        assert api(server, user, method, path, body)[0] == 400, (method, path)
