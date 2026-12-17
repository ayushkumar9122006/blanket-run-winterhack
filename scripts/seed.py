#!/usr/bin/env python3
"""Put simulated Patna demo data into the deployed stack. All names are invented.

Run it with the blanket-tools profile (see docs/DEPLOY.md):

    python3 scripts/seed.py --stack blanket-run --profile blanket-tools

It asks for the demo password at run time. The password is never printed, saved or put in a file.
Running it twice is safe: existing users are kept and the same stock, load and requests are not repeated.
"""

import argparse
import getpass
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend", "src"))

from core import rules  # noqa: E402
from core.db import Db  # noqa: E402

REGION = "ap-south-1"
# Coordinates are approximate area centres (PLAN.md section 10).
ORGS = {
    "org_demo_point_maidan": ("collection_point", "Maidan Blanket Corner", "Gandhi Maidan", 25.617, 85.145),
    "org_demo_point_danapur": ("collection_point", "Danapur Coat Corner", "Danapur", 25.630, 85.045),
    "org_demo_shelter_lantern": ("shelter", "Lantern House", "Kankarbagh", 25.594, 85.160),
    "org_demo_shelter_asha": ("shelter", "Asha Night Shelter", "Rajendra Nagar", 25.603, 85.165),
    "org_demo_shelter_riverside": ("shelter", "Riverside Warm Home", "Boring Road", 25.615, 85.115),
}
# key -> (role, organisation, display name). The demo emails are example.com, which cannot receive mail.
PEOPLE = {
    "admin": ("admin", None, "Demo Admin"),
    "keeper": ("keeper", "org_demo_point_maidan", "Demo Keeper"),
    "lantern": ("shelter", "org_demo_shelter_lantern", "Lantern House"),
    "asha": ("shelter", "org_demo_shelter_asha", "Asha Night Shelter"),
    "riverside": ("shelter", "org_demo_shelter_riverside", "Riverside Warm Home"),
    "volunteer1": ("volunteer", None, "Demo Volunteer One"),
    "volunteer2": ("volunteer", None, "Demo Volunteer Two"),
}


def demo_email(key):
    return f"demo.{key}@example.com"


def check_password(password):
    if len(password) < 10 or not re.search(r"[a-z]", password) or not re.search(r"[A-Z]", password) \
            or not re.search(r"\d", password):
        raise SystemExit("The password needs 10 or more characters with a lower case letter, "
                         "an upper case letter and a number.")


def seed_data(db, user_ids):
    """Write organisations, profiles, one load and three requests. `user_ids` maps PEOPLE keys to Cognito ids."""
    for org_id, (kind, name, area, lat, lng) in ORGS.items():
        db.table("Organisations").put_item(Item=_to_db({
            "org_id": org_id, "type": kind, "name": name, "area": area, "lat": lat, "lng": lng,
            "status": "APPROVED", "verified_how": "simulated demo data"}))
    for key, (role, org_id, name) in PEOPLE.items():
        item = {"user_id": user_ids[key], "ref": f"u_demo_{key}", "role": role, "status": "ACTIVE",
                "display_name": name, "language": "en"}
        if org_id:
            item["org_id"] = org_id
        try:
            db.table("Profiles").put_item(Item=item, ConditionExpression="attribute_not_exists(user_id)")
        except db.client.exceptions.ConditionalCheckFailedException:
            pass  # keep the profile, and any active load, as it is
    actor = lambda key: rules.load_actor(db, user_ids[key])  # noqa: E731
    keeper = actor("keeper")
    # Fixed idempotency keys: a second run finds the same audit entries and changes nothing.
    rules.add_stock(db, keeper, "seed-stock", "blanket", "double", 20)
    rules.create_load(db, keeper, "seed-load", "blanket", "double", 20)
    for key, urgency, needed in (("lantern", "tonight", 20), ("asha", "this_week", 12), ("riverside", "later", 5)):
        rules.create_request(db, actor(key), f"seed-request-{key}", "blanket", "any", urgency, needed)


def _to_db(value):
    from core.db import to_db
    return to_db(value)


def make_cognito_users(session, pool_id, password):
    cognito = session.client("cognito-idp", region_name=REGION)
    ids = {}
    for key in PEOPLE:
        email = demo_email(key)
        try:
            cognito.admin_create_user(
                UserPoolId=pool_id, Username=email, MessageAction="SUPPRESS",
                UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}])
        except cognito.exceptions.UsernameExistsException:
            pass
        cognito.admin_set_user_password(UserPoolId=pool_id, Username=email, Password=password, Permanent=True)
        user = cognito.admin_get_user(UserPoolId=pool_id, Username=email)
        ids[key] = next(a["Value"] for a in user["UserAttributes"] if a["Name"] == "sub")
    return ids


def stack_outputs(session, stack):
    reply = session.client("cloudformation", region_name=REGION).describe_stacks(StackName=stack)
    return {o["OutputKey"]: o["OutputValue"] for o in reply["Stacks"][0].get("Outputs", [])}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--stack", default="blanket-run", help="CloudFormation stack name")
    parser.add_argument("--profile", default="blanket-tools",
                        help="AWS CLI profile to use. Use 'none' inside CloudShell, which already has credentials")
    args = parser.parse_args()

    password = getpass.getpass("Demo password for all demo users (not shown): ")
    check_password(password)
    if getpass.getpass("Type it again: ") != password:
        raise SystemExit("The two passwords are different. Nothing was changed.")

    import boto3
    profile = None if args.profile == "none" else args.profile
    if profile:
        os.environ["AWS_PROFILE"] = profile  # core.db makes its own boto3 session; it reads this
    session = boto3.session.Session(profile_name=profile, region_name=REGION)
    outputs = stack_outputs(session, args.stack)
    user_ids = make_cognito_users(session, outputs["UserPoolId"], password)
    seed_data(Db(prefix=outputs["TablePrefix"], region=REGION), user_ids)
    print(f"Done. Demo sign-in emails: demo.<name>@example.com for {', '.join(PEOPLE)}.")


if __name__ == "__main__":
    main()
