"""GET /loads, GET /my-runs and POST /loads/{id}/claim, /release, /pickup, /hold, /return and /confirm-return.

A volunteer sees AVAILABLE loads that match an open request. A keeper sees the point's own with ?mine=1
and confirms returned items.
"""

from core import rules
from core.errors import RuleError
from handlers.http import body_of, idempotency_key, path_id, serve


def _list(event, db, actor):
    if (event.get("queryStringParameters") or {}).get("mine") == "1":
        return {"loads": rules.list_loads_of_point(db, actor)}
    rules.require_role(actor, "volunteer")
    return {"loads": rules.open_loads_with_matches(db)}


def _change(rule):
    """POST /loads/{id}/<action>: no body is accepted, so nothing from the browser is silently ignored."""
    def route(event, db, actor):
        body_of(event, ())
        return rule(db, actor, idempotency_key(event), path_id(event))
    return route


def _hold(event, db, actor):
    data = body_of(event, ("help",))
    help_wanted = data.get("help", False)
    if help_wanted is not False and help_wanted is not True:
        raise RuleError("INVALID", "help must be true or false.")
    return rules.hold(db, actor, idempotency_key(event), path_id(event), help_wanted)


ROUTES = {
    "GET /loads": _list,
    "GET /my-runs": lambda event, db, actor: rules.my_runs(db, actor),
    "POST /loads/{id}/claim": _change(rules.claim),
    "POST /loads/{id}/release": _change(rules.release),
    "POST /loads/{id}/pickup": _change(rules.pickup),
    "POST /loads/{id}/hold": _hold,
    "POST /loads/{id}/return": _change(rules.request_return),
    "POST /loads/{id}/confirm-return": _change(rules.confirm_return),
}


def handler(event, context):
    def work(db, user_id):
        route = ROUTES.get(event.get("routeKey"))
        if route is None:
            raise RuleError("NOT_FOUND", "This address does not exist.")
        return route(event, db, rules.load_actor(db, user_id))
    return serve(event, work)
