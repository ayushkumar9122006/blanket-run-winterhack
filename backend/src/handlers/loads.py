"""GET /loads. Volunteers see AVAILABLE loads that match an open request. A keeper sees the point's own with ?mine=1."""

from core import rules
from handlers.http import serve


def handler(event, context):
    mine = (event.get("queryStringParameters") or {}).get("mine") == "1"

    def work(db, user_id):
        actor = rules.load_actor(db, user_id)
        if mine:
            return {"loads": rules.list_loads_of_point(db, actor)}
        rules.require_role(actor, "volunteer")
        return {"loads": rules.open_loads_with_matches(db)}

    return serve(event, work)
