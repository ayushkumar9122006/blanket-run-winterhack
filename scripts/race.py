#!/usr/bin/env python3
"""Two volunteers claim the same load at the same moment. Prints both results.

Without AWS, on DynamoDB Local (docker run -p 8000:8000 amazon/dynamodb-local):

    python3 scripts/race.py --local

Against the live API, with two demo volunteers' access tokens in environment variables, never in the
command line, and never printed:

    RACE_API_URL=https://xxxx.execute-api.ap-south-1.amazonaws.com \\
    RACE_TOKEN_A=... RACE_TOKEN_B=... RACE_LOAD_ID=ld_... python3 scripts/race.py

Both volunteers must have no active load, and the load must be AVAILABLE (run seed.py --reset first).
Exactly one of the two should get 200. The other gets 409.
"""

import argparse
import json
import os
import sys
import threading
import urllib.error
import urllib.request
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend", "src"))


def race(claims):
    """Run every claim function at the same moment. Returns [(status, body)] in the same order."""
    barrier, results = threading.Barrier(len(claims)), [None] * len(claims)

    def go(i):
        barrier.wait()
        results[i] = claims[i]()

    threads = [threading.Thread(target=go, args=(i,)) for i in range(len(claims))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def claim_live(api_url, token, load_id):
    request = urllib.request.Request(
        f"{api_url.rstrip('/')}/loads/{load_id}/claim", data=b"{}", method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                 "Idempotency-Key": str(uuid.uuid4())})
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            return reply.status, json.load(reply)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def describe(name, status, body):
    if status == 200:
        stops = [s for s in body.get("stops", []) if s["status"] != "CANCELLED"]
        return f"{name}: {status} claimed. Load is {body['status']} with {len(stops)} stop(s): " + \
            ", ".join(f"{s['qty']} to {s['shelter_name']}" for s in stops)
    error = body.get("error", {})
    return f"{name}: {status} {error.get('code', '?')}: {error.get('message', '')}"


def run_local(endpoint):
    """Make a tiny world on DynamoDB Local, send the two claims through the real Lambda handler, check the result."""
    for name, value in (("AWS_ACCESS_KEY_ID", "local"), ("AWS_SECRET_ACCESS_KEY", "local")):
        os.environ[name] = value  # DynamoDB Local accepts any keys. Real keys are never used or sent here.
    os.environ.pop("AWS_SESSION_TOKEN", None)
    from core import rules
    from core.db import Db, get, to_db
    from core.tables import create_tables, delete_tables
    from handlers import http, loads

    db = Db(prefix=f"race{uuid.uuid4().hex[:6]}_", endpoint_url=endpoint)
    try:
        create_tables(db)
    except Exception as error:
        raise SystemExit(f"Cannot reach DynamoDB Local at {endpoint}: {error}\n"
                         "Start it with: docker run -p 8000:8000 amazon/dynamodb-local")
    http._db = db
    try:
        def person(user_id, role, org_id=None):
            item = {"user_id": user_id, "ref": f"u_{user_id}", "role": role, "status": "ACTIVE",
                    "display_name": f"Race {user_id}", "language": "en"}
            if org_id:
                item["org_id"] = org_id
            db.table("Profiles").put_item(Item=item)
            return rules.load_actor(db, user_id)

        def org(org_id, kind, name, area, lat, lng):
            db.table("Organisations").put_item(Item=to_db({
                "org_id": org_id, "type": kind, "name": name, "area": area, "lat": lat, "lng": lng,
                "status": "APPROVED", "verified_how": "simulated"}))

        org("point", "collection_point", "Maidan Blanket Corner", "Gandhi Maidan", 25.617, 85.145)
        org("shelter", "shelter", "Asha Night Shelter", "Rajendra Nagar", 25.603, 85.165)
        keeper, shelter = person("keeper", "keeper", "point"), person("shelter", "shelter", "shelter")
        person("alice", "volunteer"), person("bala", "volunteer")
        rules.add_stock(db, keeper, "k1", "blanket", "double", 20)
        load_id = rules.create_load(db, keeper, "k2", "blanket", "double", 20)["load_id"]
        rules.create_request(db, shelter, "k3", "blanket", "any", "tonight", 20)

        def claim(user_id):
            event = {"routeKey": "POST /loads/{id}/claim", "pathParameters": {"id": load_id},
                     "requestContext": {"authorizer": {"jwt": {"claims": {"sub": user_id}}}},
                     "headers": {"idempotency-key": str(uuid.uuid4())}, "body": None}
            reply = loads.handler(event, None)
            return reply["statusCode"], json.loads(reply["body"])

        results = race([lambda: claim("alice"), lambda: claim("bala")])
        for name, (status, body) in zip(("Volunteer A", "Volunteer B"), results):
            print(describe(name, status, body))
        final = rules.load_view(db, load_id)
        holders = [u for u in ("alice", "bala") if (get(db, "Profiles", user_id=u) or {}).get("active_load_id") == load_id]
        print(f"Result: {sum(s == 200 for s, _ in results)} winner(s), {len([s for s in final['stops'] if s['status'] == 'CONFIRMED'])} "
              f"stop(s), load {final['status']}, held by {holders}.")
        return sorted(s for s, _ in results) == [200, 409] and len(holders) == 1
    finally:
        delete_tables(db)


def run_live():
    names = ("RACE_API_URL", "RACE_TOKEN_A", "RACE_TOKEN_B", "RACE_LOAD_ID")
    missing = [n for n in names if not os.environ.get(n)]
    if missing:
        raise SystemExit("Set these environment variables: " + ", ".join(missing) + ". Or use --local.")
    api, token_a, token_b, load_id = (os.environ[n] for n in names)
    results = race([lambda: claim_live(api, token_a, load_id), lambda: claim_live(api, token_b, load_id)])
    for name, (status, body) in zip(("Volunteer A", "Volunteer B"), results):
        print(describe(name, status, body))
    return sorted(s for s, _ in results) == [200, 409]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--local", action="store_true", help="run on DynamoDB Local, no AWS")
    parser.add_argument("--endpoint", default=os.environ.get("DYNAMODB_ENDPOINT", "http://localhost:8000"),
                        help="DynamoDB Local address (with --local)")
    args = parser.parse_args()
    ok = run_local(args.endpoint) if args.local else run_live()
    print("OK: one winner, one 409." if ok else "UNEXPECTED: expected one 200 and one 409.")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
