"""GET /me (the caller's profile, created on first use), PATCH /me (screen language only), DELETE /me (a volunteer
deletes their own account) and GET /notices (the caller's own, last 7 days). Only GET /me creates a profile."""

import os

import boto3

from core import rules
from core.errors import RuleError
from handlers.http import body_of, idempotency_key, serve

_cognito = None


def cognito():
    global _cognito
    if _cognito is None:
        _cognito = boto3.client("cognito-idp")
    return _cognito


def delete_sign_in(user_id):
    """Remove the Cognito user. Local mode has no user pool (USER_POOL_ID is not set), so there is nothing to do.
    A user who is already gone is fine: that is how a failed first try is repeated."""
    pool = os.environ.get("USER_POOL_ID")
    if not pool:
        return
    client = cognito()
    try:
        client.admin_delete_user(UserPoolId=pool, Username=user_id)  # the sub works as the username
    except client.exceptions.UserNotFoundException:
        pass


def _me(event, db, user_id):
    return rules.profile_with_org(db, rules.get_or_create_profile(db, user_id))


def _language(event, db, user_id):
    return rules.set_language(db, user_id, body_of(event, ("language",)).get("language"))


def _delete(event, db, user_id):
    body_of(event, ())
    rules.delete_account(db, user_id, idempotency_key(event))
    delete_sign_in(user_id)
    return None


def _notices(event, db, user_id):
    profile = rules.existing_profile(db, user_id)
    actor = rules.Actor(user_id, profile["ref"], profile["role"], profile.get("org_id"))
    return {"notices": rules.notices_of(db, actor)}


ROUTES = {"GET /me": _me, "PATCH /me": _language, "DELETE /me": _delete, "GET /notices": _notices}


def handler(event, context):
    def work(db, user_id):
        route = ROUTES.get(event.get("routeKey"))
        if route is None:
            raise RuleError("NOT_FOUND", "This address does not exist.")
        return route(event, db, user_id)
    return serve(event, work, success=204 if event.get("routeKey") == "DELETE /me" else 200)
