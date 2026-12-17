"""The volunteer's POST /stops/{id}/deliver. Accept and reject come in Stage 5."""

from core import rules
from core.errors import RuleError
from handlers.http import body_of, idempotency_key, path_id, serve


def _deliver(event, db, actor):
    data = body_of(event, ("qty",))
    return rules.deliver(db, actor, idempotency_key(event), path_id(event), data.get("qty"))


ROUTES = {"POST /stops/{id}/deliver": _deliver}


def handler(event, context):
    def work(db, user_id):
        route = ROUTES.get(event.get("routeKey"))
        if route is None:
            raise RuleError("NOT_FOUND", "This address does not exist.")
        return route(event, db, rules.load_actor(db, user_id))
    return serve(event, work)
