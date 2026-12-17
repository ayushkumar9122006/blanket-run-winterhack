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
    """Write organisations, profiles, one load and two requests. `user_ids` maps PEOPLE keys to Cognito ids."""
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
    for key, urgency, needed in (("lantern", "tonight", 20), ("asha", "this_week", 12)):
        rules.create_request(db, actor(key), f"seed-request-{key}", "blanket", "any", urgency, needed)


# Cleared by --reset. The demo organisations and profiles stay (the sign-in accounts stay); other organisations go.
RESET_TABLES = ("Loads", "Requests", "Stops", "Stock", "Notices", "AuditLog")


def _scan_keys(db, table):
    from core.db import KEYS
    kwargs = {"ConsistentRead": True, "ProjectionExpression": ", ".join(f"#k{i}" for i in range(len(KEYS[table]))),
              "ExpressionAttributeNames": {f"#k{i}": k for i, k in enumerate(KEYS[table])}}
    while True:
        reply = db.table(table).scan(**kwargs)
        yield from reply["Items"]
        if "LastEvaluatedKey" not in reply:
            return
        kwargs["ExclusiveStartKey"] = reply["LastEvaluatedKey"]


def clear_demo_data(db):
    """Empty the run tables of this one database (its own table-name prefix) and free every volunteer's
    active load. Returns how many items were removed per table."""
    removed = {}
    for table in RESET_TABLES:
        keys = list(_scan_keys(db, table))
        with db.table(table).batch_writer() as batch:
            for key in keys:
                batch.delete_item(Key=key)
        removed[table] = len(keys)
    for key in _scan_keys(db, "Profiles"):
        db.table("Profiles").update_item(Key=key, UpdateExpression="REMOVE active_load_id")
    return removed


def remove_other_orgs(db):
    """Delete every organisation that is not one of the demo ones (applications, approved, rejected, and the
    name-and-area lock items that stop duplicates). Returns how many items were removed."""
    keys = [k for k in _scan_keys(db, "Organisations") if k["org_id"] not in ORGS]
    with db.table("Organisations").batch_writer() as batch:
        for key in keys:
            batch.delete_item(Key=key)
    return len(keys)


def free_applicants(db):
    """Let volunteers apply again. A person whose organisation was removed goes back to being a plain volunteer,
    and the 'already applied' mark is cleared. Admins and the demo profiles are not touched here."""
    changed = 0
    kwargs = {"ConsistentRead": True, "ProjectionExpression": "user_id, org_id, application_org_id"}
    for profile in db.table("Profiles").scan(**kwargs)["Items"]:
        org_id, applied = profile.get("org_id"), profile.get("application_org_id")
        if org_id and org_id not in ORGS:
            expression = "SET #role = :vol REMOVE org_id, application_org_id"
            db.table("Profiles").update_item(Key={"user_id": profile["user_id"]}, UpdateExpression=expression,
                                             ExpressionAttributeNames={"#role": "role"},
                                             ExpressionAttributeValues={":vol": "volunteer"})
        elif applied:
            db.table("Profiles").update_item(Key={"user_id": profile["user_id"]},
                                             UpdateExpression="REMOVE application_org_id")
        else:
            continue
        changed += 1
    return changed


def reset_demo(db, user_ids):
    """Back to the start of the demo story. The people stay; the demo organisations and profiles are put right,
    organisations that are not demo ones are removed, and volunteers can apply again."""
    removed = clear_demo_data(db)
    removed["Organisations (not demo)"] = remove_other_orgs(db)
    removed["Profiles (applications cleared)"] = free_applicants(db)
    for key, (role, org_id, name) in PEOPLE.items():  # a suspended or edited demo profile starts fresh too
        db.table("Profiles").delete_item(Key={"user_id": user_ids[key]})
    seed_data(db, user_ids)
    return removed


def ask_to_confirm(stack, region, read=input, show=print):
    """Show the stack name and make the person type it. Anything else cancels before a single item is deleted."""
    show(f"Stack:  {stack}")
    show(f"Region: {region}")
    show("This deletes every load, request, stop, stock count, notice and audit entry in that stack,")
    show("and every organisation that is not a demo one (volunteers can apply again),")
    show("and puts the demo story back at the start. Sign-in accounts are kept.")
    return read(f"Type the stack name ({stack}) to continue, or press Enter to cancel: ").strip() == stack


def stack_tables(session, stack):
    """The DynamoDB tables that belong to this CloudFormation stack, by their real names."""
    cloudformation = session.client("cloudformation", region_name=REGION)
    names, token = set(), None
    while True:
        reply = cloudformation.list_stack_resources(StackName=stack, **({"NextToken": token} if token else {}))
        names.update(r["PhysicalResourceId"] for r in reply["StackResourceSummaries"]
                     if r["ResourceType"] == "AWS::DynamoDB::Table")
        token = reply.get("NextToken")
        if not token:
            return names


def existing_cognito_ids(session, pool_id):
    cognito = session.client("cognito-idp", region_name=REGION)
    ids = {}
    for key in PEOPLE:
        try:
            user = cognito.admin_get_user(UserPoolId=pool_id, Username=demo_email(key))
        except cognito.exceptions.UserNotFoundException:
            raise SystemExit("The demo users do not exist yet. Run the seed without --reset first.")
        ids[key] = next(a["Value"] for a in user["UserAttributes"] if a["Name"] == "sub")
    return ids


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


def reset_main(args):
    if not ask_to_confirm(args.stack, REGION):
        raise SystemExit("Cancelled. Nothing was changed.")
    import boto3
    profile = None if args.profile == "none" else args.profile
    if profile:
        os.environ["AWS_PROFILE"] = profile
    session = boto3.session.Session(profile_name=profile, region_name=REGION)
    outputs = stack_outputs(session, args.stack)
    db = Db(prefix=outputs["TablePrefix"], region=REGION)
    owned = stack_tables(session, args.stack)
    from core.db import KEYS
    outside = [db.name(t) for t in KEYS if db.name(t) not in owned]
    if outside:  # never touch a table the named stack does not own
        raise SystemExit(f"These tables are not part of stack {args.stack}, so nothing was changed: {outside}")
    removed = reset_demo(db, existing_cognito_ids(session, outputs["UserPoolId"]))
    print("Done. Removed: " + ", ".join(f"{n} {t}" for t, n in removed.items()) + ".")
    print("Now: one load of 20 blankets, Lantern House needs 20 tonight, Asha Night Shelter needs 12.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--stack", default="blanket-run", help="CloudFormation stack name")
    parser.add_argument("--profile", default="blanket-tools",
                        help="AWS CLI profile to use. Use 'none' inside CloudShell, which already has credentials")
    parser.add_argument("--reset", action="store_true",
                        help="Put the demo story back at the start. Asks you to type the stack name first")
    args = parser.parse_args()

    if args.reset:
        return reset_main(args)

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
