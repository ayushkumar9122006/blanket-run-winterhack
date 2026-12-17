"""Shared Lambda plumbing: read the verified token, run a rule, and turn errors into JSON."""

import json
import logging
import os

from core.db import Db
from core.errors import RuleError

log = logging.getLogger()
log.setLevel(logging.INFO)

_db = None


def database():
    global _db
    if _db is None:
        _db = Db(prefix=os.environ.get("TABLE_PREFIX", ""), endpoint_url=os.environ.get("DYNAMODB_ENDPOINT"))
    return _db


def user_id_of(event):
    """The Cognito id that API Gateway already checked. Without it the call is refused."""
    claims = (event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}) or {}).get("claims", {})
    if not claims.get("sub"):
        raise RuleError("NO_TOKEN", "Sign in again.")
    return claims["sub"]


def reply(status, body):
    return {"statusCode": status, "headers": {"Content-Type": "application/json"}, "body": json.dumps(body)}


def serve(event, work):
    """Run `work(db, user_id)`. Log only the error code, never names, emails or tokens."""
    try:
        return reply(200, work(database(), user_id_of(event)))
    except RuleError as error:
        log.info("rule error %s", error.code)
        return reply(error.status, error.body())
    except Exception:
        log.exception("unexpected error")
        return reply(500, {"error": {"code": "SERVER_ERROR", "message": "Something went wrong. Try again.",
                                     "current": {}}})
