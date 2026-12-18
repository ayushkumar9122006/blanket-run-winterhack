"""Call the real Lambda handlers the way API Gateway would, on DynamoDB Local."""

import json
import uuid


def call(handler, user_id, route, body=None, path=None, query=None, key=True):
    claims = {"sub": user_id} if user_id else {}
    event = {"routeKey": route, "requestContext": {"authorizer": {"jwt": {"claims": claims}}},
             "headers": {"idempotency-key": key if isinstance(key, str) else uuid.uuid4().hex} if key else {},
             "pathParameters": path or {}, "queryStringParameters": query}
    if body is not None:
        event["body"] = body if isinstance(body, str) else json.dumps(body)
    reply = handler(event, None)
    return reply["statusCode"], json.loads(reply["body"]) if reply["body"] else None
