"""The volunteer's POST /stops/{id}/accept, /reject and /deliver."""

from core import rules
from core.errors import RuleError
from handlers.http import body_of, idempotency_key, path_id, serve


def _deliver(event, db, actor):
    data = body_of(event, ("qty",))
    return rules.deliver(db, actor, idempotency_key(event), path_id(event), data.get("qty"))


def _answer(rule):
    """accept and reject take no body, so nothing from the browser is silently ignored."""
    def route(event, db, actor):
        body_of(event, ())
        return rule(db, actor, idempotency_key(event), path_id(event))
    return route


ROUTES = {
    "POST /stops/{id}/accept": _answer(rules.accept),
    "POST /stops/{id}/reject": _answer(rules.reject),
    "POST /stops/{id}/deliver": _deliver,
}


def handler(event, context):
    def work(db, user_id):
        route = ROUTES.get(event.get("routeKey"))
        if route is None:
            raise RuleError("NOT_FOUND", "This address does not exist.")
        return route(event, db, rules.load_actor(db, user_id))
    return serve(event, work)
