"""GET /me (the caller's profile, created on first use) and GET /notices (the caller's own, last 7 days)."""

from core import rules
from core.errors import RuleError
from handlers.http import serve


def _me(db, user_id):
    return rules.profile_with_org(db, rules.get_or_create_profile(db, user_id))


def _notices(db, user_id):
    profile = rules.get_or_create_profile(db, user_id)
    actor = rules.Actor(user_id, profile["ref"], profile["role"], profile.get("org_id"))
    return {"notices": rules.notices_of(db, actor)}


ROUTES = {"GET /me": _me, "GET /notices": _notices}


def handler(event, context):
    def work(db, user_id):
        route = ROUTES.get(event.get("routeKey"))
        if route is None:
            raise RuleError("NOT_FOUND", "This address does not exist.")
        return route(db, user_id)
    return serve(event, work)
