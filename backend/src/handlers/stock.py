"""The collection point keeper: GET /stock, POST /stock and POST /loads."""

from core import rules
from core.errors import RuleError
from handlers.http import body_of, idempotency_key, serve


def _add_stock(event, db, actor):
    data = body_of(event, ("item", "size_label", "add"))
    return rules.add_stock(db, actor, idempotency_key(event), data.get("item"), data.get("size_label"),
                           data.get("add"))


def _make_load(event, db, actor):
    data = body_of(event, ("item", "size_label", "size"))
    return rules.create_load(db, actor, idempotency_key(event), data.get("item"), data.get("size_label"),
                             data.get("size"))


ROUTES = {
    "GET /stock": lambda event, db, actor: {"stock": rules.list_stock(db, actor)},
    "POST /stock": _add_stock,
    "POST /loads": _make_load,
}


def handler(event, context):
    def work(db, user_id):
        route = ROUTES.get(event.get("routeKey"))
        if route is None:
            raise RuleError("NOT_FOUND", "This address does not exist.")
        return route(event, db, rules.load_actor(db, user_id))
    return serve(event, work, success=201 if event.get("routeKey") == "POST /loads" else 200)
