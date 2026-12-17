"""The admin: GET /orgs, PATCH /orgs/{id} and PATCH /users/{ref}/status.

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


ROUTES = {"GET /orgs": _list, "PATCH /orgs/{id}": _org, "PATCH /users/{ref}/status": _user}


def handler(event, context):
    def work(db, user_id):
        route = ROUTES.get(event.get("routeKey"))
        if route is None:
            raise RuleError("NOT_FOUND", "This address does not exist.")
        return route(event, db, rules.load_actor(db, user_id))
    return serve(event, work)
