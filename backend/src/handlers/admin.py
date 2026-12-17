"""The admin: GET /orgs, PATCH /orgs/{id}, PATCH /users/{ref}/status, GET /dashboard, GET /audit and
POST /loads/{id}/reassign.

Admin accounts are made by script only. Nothing here can create or promote an admin.
"""

from core import rules
from core.errors import RuleError
from handlers.http import body_of, idempotency_key, path_id, serve


def _list(event, db, actor):
    status = (event.get("queryStringParameters") or {}).get("status")
    return {"orgs": rules.list_orgs(db, actor, status)}


def _org(event, db, actor):
    data = body_of(event, ("status", "verified_how"))
    return rules.set_org_status(db, actor, idempotency_key(event), path_id(event), data.get("status"),
                                data.get("verified_how"))


def _user(event, db, actor):
    data = body_of(event, ("status",))
    return rules.set_user_status(db, actor, idempotency_key(event), path_id(event, "ref"), data.get("status"))


def _dashboard(event, db, actor):
    return rules.dashboard(db, actor)


def _audit(event, db, actor):
    query = event.get("queryStringParameters") or {}
    return rules.list_audit(db, actor, query.get("entity_id"), query.get("limit", 50), query.get("next"))


def _reassign(event, db, actor):
    data = body_of(event, ("request_id", "qty"))
    return rules.reassign(db, actor, idempotency_key(event), path_id(event), data.get("request_id"), data.get("qty"))


ROUTES = {"GET /orgs": _list, "PATCH /orgs/{id}": _org, "PATCH /users/{ref}/status": _user,
          "GET /dashboard": _dashboard, "GET /audit": _audit, "POST /loads/{id}/reassign": _reassign}


def handler(event, context):
    def work(db, user_id):
        route = ROUTES.get(event.get("routeKey"))
        if route is None:
            raise RuleError("NOT_FOUND", "This address does not exist.")
        return route(event, db, rules.load_actor(db, user_id))
    return serve(event, work)
