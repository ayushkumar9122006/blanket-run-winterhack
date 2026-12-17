"""The shelter: GET /requests, POST /requests and PATCH /requests/{id} (reduce or cancel)."""

from core import rules
from core.errors import RuleError
from handlers.http import body_of, idempotency_key, path_id, serve


def _create(event, db, actor):
    data = body_of(event, ("item", "size_label", "urgency", "needed"))
    return rules.create_request(db, actor, idempotency_key(event), data.get("item"), data.get("size_label"),
                                data.get("urgency"), data.get("needed"))


def _change(event, db, actor):
    data = body_of(event, ("needed", "cancel"))
    cancel = data.get("cancel", False)
    if cancel is not False and cancel is not True:
        raise RuleError("INVALID", "cancel must be true.")
    return rules.update_request(db, actor, idempotency_key(event), path_id(event), data.get("needed"), cancel)


ROUTES = {
    "GET /requests": lambda event, db, actor: {"requests": rules.list_requests_of_shelter(db, actor)},
    "POST /requests": _create,
    "PATCH /requests/{id}": _change,
}


def handler(event, context):
    def work(db, user_id):
        route = ROUTES.get(event.get("routeKey"))
        if route is None:
            raise RuleError("NOT_FOUND", "This address does not exist.")
        return route(event, db, rules.load_actor(db, user_id))
    return serve(event, work, success=201 if event.get("routeKey") == "POST /requests" else 200)
