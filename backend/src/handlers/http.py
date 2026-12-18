"""Shared Lambda plumbing: read the verified token, run a rule, and turn errors into JSON."""

import json
import logging
import os
import traceback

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


def body_of(event, allowed):
    """The JSON body as a dict. Any field not in `allowed` is refused (400), so nothing is silently ignored."""
    raw = event.get("body")
    try:
        data = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        raise RuleError("INVALID", "The request body must be JSON.")
    if not isinstance(data, dict):
        raise RuleError("INVALID", "The request body must be a JSON object.")
    unknown = sorted(set(data) - set(allowed))
    if unknown:
        raise RuleError("INVALID", f"Unknown field: {unknown[0]}.")
    return data


def idempotency_key(event):
    return (event.get("headers") or {}).get("idempotency-key")


def path_id(event, name="id"):
    return (event.get("pathParameters") or {}).get(name, "")


def reply(status, body):
    if status == 204:
        return {"statusCode": 204, "headers": {}, "body": ""}
    return {"statusCode": status, "headers": {"Content-Type": "application/json"}, "body": json.dumps(body)}


def where(error):
    """The error's type and the innermost file, line and function. Never the message: it can hold data."""
    frames = traceback.extract_tb(error.__traceback__)
    if not frames:
        return type(error).__name__
    last = frames[-1]
    return "%s at %s:%d in %s" % (type(error).__name__, os.path.basename(last.filename), last.lineno, last.name)


def serve(event, work, success=200):
    """Run `work(db, user_id)`. Log only the error code, never names, emails or tokens."""
    try:
        return reply(success, work(database(), user_id_of(event)))
    except RuleError as error:
        log.info("rule error %s", error.code)
        return reply(error.status, error.body())
    except Exception as error:
        log.error("unexpected error %s", where(error))
        return reply(500, {"error": {"code": "SERVER_ERROR", "message": "Something went wrong. Try again.",
                                     "current": {}}})
