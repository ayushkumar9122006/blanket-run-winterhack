"""seed.py --reset: back to the start of the demo story, only for the named stack's tables."""

import os
import sys
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))

import seed  # noqa: E402
from core import rules  # noqa: E402
from core.db import Db  # noqa: E402
from core.tables import create_tables, delete_tables  # noqa: E402
from world import scan  # noqa: E402


def ids():
    return {key: f"sub-{key}" for key in seed.PEOPLE}


def actor(db, key):
    return rules.load_actor(db, ids()[key])


def test_reset_in_the_middle_of_a_run_returns_to_the_start(db):
    seed.seed_data(db, ids())
    volunteer, shelter = actor(db, "volunteer1"), actor(db, "asha")
    load_id = scan(db, "Loads")[0]["load_id"]
    rules.claim(db, volunteer, "k1", load_id)
    rules.pickup(db, volunteer, "k2", load_id)               # on the road, a stop is open
    lantern_request = next(r for r in scan(db, "Requests") if r["org_id"] == "org_demo_shelter_lantern")  # scan order is random
    rules.update_request(db, actor(db, "lantern"), "k3", lantern_request["request_id"], needed=8)
    assert get_profile(db, "volunteer1").get("active_load_id") == load_id
    seed.reset_demo(db, ids())
    loads, requests = scan(db, "Loads"), scan(db, "Requests")
    assert [(l["size"], l["status"], l["assigned"]) for l in loads] == [(20, "AVAILABLE", 0)]
    wanted = sorted((r["needed"], r["urgency"], r["status"]) for r in requests)
    assert wanted == [(12, "this_week", "OPEN"), (20, "tonight", "OPEN")]
    assert scan(db, "Stops") == [] and scan(db, "Notices") == []
    assert [row["qty"] for row in scan(db, "Stock")] == [0] or sum(r["qty"] for r in scan(db, "Stock")) == 0
    assert all("active_load_id" not in p for p in scan(db, "Profiles"))
    assert len(scan(db, "Profiles")) == len(seed.PEOPLE) and len(scan(db, "Organisations")) == len(seed.ORGS)
    # The story works again: the volunteer can claim the fresh load.
    assert rules.claim(db, volunteer, "k9", loads[0]["load_id"])["status"] == "CLAIMED"
    # and a reset right after a reset gives the same start
    seed.reset_demo(db, ids())
    assert len(scan(db, "Loads")) == 1 and len(scan(db, "Requests")) == 2
    assert shelter.role == "shelter"


def get_profile(db, key):
    return next(p for p in scan(db, "Profiles") if p["user_id"] == ids()[key])


def test_reset_clears_every_volunteers_active_load_and_fixes_demo_profiles(db):
    seed.seed_data(db, ids())
    db.table("Profiles").update_item(Key={"user_id": ids()["volunteer2"]}, UpdateExpression="SET active_load_id = :x, #s = :s",
                                     ExpressionAttributeNames={"#s": "status"},
                                     ExpressionAttributeValues={":x": "ld_gone", ":s": "SUSPENDED"})
    seed.reset_demo(db, ids())
    assert get_profile(db, "volunteer2")["status"] == "ACTIVE" and "active_load_id" not in get_profile(db, "volunteer2")


def test_reset_touches_only_the_database_it_is_given(db, endpoint):
    other = Db(prefix=f"t{uuid.uuid4().hex[:8]}_", endpoint_url=endpoint)
    create_tables(other)
    try:
        seed.seed_data(other, ids())
        seed.seed_data(db, ids())
        seed.reset_demo(db, ids())
        assert len(scan(other, "AuditLog")) > 0 and len(scan(other, "Requests")) == 2
        other_load = scan(other, "Loads")[0]["load_id"]
        assert other_load in [l["load_id"] for l in scan(other, "Loads")]
    finally:
        delete_tables(other)


def test_the_confirmation_needs_the_exact_stack_name_and_shows_it():
    shown = []
    assert seed.ask_to_confirm("blanket-run", "ap-south-1", read=lambda prompt: "blanket-run", show=shown.append)
    assert any("blanket-run" in line for line in shown)
    for typed in ("", "yes", "blanket", "Blanket-Run", "blanket-run-2"):
        assert not seed.ask_to_confirm("blanket-run", "ap-south-1", read=lambda prompt, t=typed: t, show=lambda *_: None)


def test_reset_removes_non_demo_organisations_and_lets_volunteers_apply_again(db):
    seed.seed_data(db, ids())
    admin = actor(db, "admin")
    # volunteer1 applies and is approved (becomes a shelter); volunteer2 applies and waits
    for key, name in (("volunteer1", "Test Shelter One"), ("volunteer2", "Test Shelter Two")):
        rules.apply_org(db, actor(db, key), f"apply-{key}", "shelter", name, "Boring Road")
    first = next(o for o in scan(db, "Organisations") if o.get("name") == "Test Shelter One")
    rules.set_org_status(db, admin, "approve-1", first["org_id"], "APPROVED", "called the shelter")
    assert get_profile(db, "volunteer1")["role"] == "shelter"
    removed = seed.reset_demo(db, ids())
    assert removed["Organisations (not demo)"] >= 4          # two applications and their two lock items
    assert sorted(o["org_id"] for o in scan(db, "Organisations")) == sorted(seed.ORGS)
    for key in ("volunteer1", "volunteer2"):
        profile = get_profile(db, key)
        assert profile["role"] == "volunteer" and "org_id" not in profile and "application_org_id" not in profile
    # both can apply again, even with the same name and area
    rules.apply_org(db, actor(db, "volunteer1"), "apply-again-1", "shelter", "Test Shelter One", "Boring Road")
    rules.apply_org(db, actor(db, "volunteer2"), "apply-again-2", "shelter", "Test Shelter Two", "Boring Road")


def test_reset_clears_applications_of_non_demo_people_too(db):
    seed.seed_data(db, ids())
    db.table("Profiles").put_item(Item={"user_id": "sub-stranger", "ref": "u_x1", "role": "volunteer", "status": "ACTIVE",
                                        "display_name": "Stranger", "language": "en", "application_org_id": "org_gone"})
    db.table("Profiles").put_item(Item={"user_id": "sub-owner", "ref": "u_x2", "role": "shelter", "status": "ACTIVE",
                                        "display_name": "Owner", "language": "en", "org_id": "org_gone"})
    seed.reset_demo(db, ids())
    stranger = next(p for p in scan(db, "Profiles") if p["user_id"] == "sub-stranger")
    owner = next(p for p in scan(db, "Profiles") if p["user_id"] == "sub-owner")
    assert "application_org_id" not in stranger
    assert owner["role"] == "volunteer" and "org_id" not in owner
