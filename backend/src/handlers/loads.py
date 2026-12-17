"""GET /loads: for volunteers, AVAILABLE loads that match an open request."""

from core import rules
from handlers.http import serve


def _list(db, user_id):
    actor = rules.load_actor(db, user_id)
    rules.require_role(actor, "volunteer")
    return {"loads": rules.open_loads_with_matches(db)}


def handler(event, context):
    return serve(event, _list)
