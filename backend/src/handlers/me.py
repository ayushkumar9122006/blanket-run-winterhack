"""GET /me (the caller's profile, created on first use), PATCH /me (screen language only) and GET /notices
(the caller's own, last 7 days)."""

from core import rules
from core.errors import RuleError
from handlers.http import body_of, serve


def _me(event, db, user_id):
    return rules.profile_with_org(db, rules.get_or_create_profile(db, user_id))


def _language(event, db, user_id):
    return rules.set_language(db, user_id, body_of(event, ("language",)).get("language"))


def _notices(event, db, user_id):
    profile = rules.get_or_create_profile(db, user_id)
    actor = rules.Actor(user_id, profile["ref"], profile["role"], profile.get("org_id"))
    return {"notices": rules.notices_of(db, actor)}


ROUTES = {"GET /me": _me, "PATCH /me": _language, "GET /notices": _notices}


def handler(event, context):
    def work(db, user_id):
        route = ROUTES.get(event.get("routeKey"))
        if route is None:
            raise RuleError("NOT_FOUND", "This address does not exist.")
        return route(event, db, user_id)
    return serve(event, work)
