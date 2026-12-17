"""POST /org-applications: a signed-in volunteer applies for a shelter or collection point."""

from core import rules
from handlers.http import body_of, idempotency_key, serve


def _apply(event):
    def work(db, user_id):
        data = body_of(event, ("type", "name", "area"))
        actor = rules.load_actor(db, user_id)
        return rules.apply_org(db, actor, idempotency_key(event), data.get("type"), data.get("name"), data.get("area"))
    return work


def handler(event, context):
    return serve(event, _apply(event), success=201)
