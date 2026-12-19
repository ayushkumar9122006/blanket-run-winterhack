"""Stage 7g: one bug found by scripts/check_api.py. All on DynamoDB Local."""

from functools import partial

from core import rules
from core.db import run, to_db
from core.errors import RuleError
from world import check_all, race


def test_a_repeated_key_is_a_repeat_even_when_the_first_call_finishes_in_between(db):
    """The first call writes its AuditLog entry after the repeat looked, but before the repeat read the data.
    The repeat must then return the current state (PLAN.md: a repeated key changes nothing), not an error."""
    def build(log_id):
        db.table("AuditLog").put_item(Item=to_db({"log_id": log_id, "action": "TEST"}))  # the other call just finished
        raise RuleError("WRONG_STATUS", "This stop cannot be delivered now.")

    assert run(db, "a_same_key", build, lambda: "current state") == "current state"


def test_a_real_error_with_a_new_key_is_still_an_error(db):
    def build(log_id):
        raise RuleError("WRONG_STATUS", "This stop cannot be delivered now.")

    try:
        run(db, "a_new_key", build, lambda: "current state")
    except RuleError as error:
        assert error.code == "WRONG_STATUS"
    else:
        raise AssertionError("a first call that breaks a rule must still be refused")


def test_the_same_deliver_key_sent_twice_at_once_answers_200_both_times_and_counts_once(world):
    keeper = world.point()
    for _ in range(12):
        shelter = world.shelter("Kankarbagh")
        request_id = world.ask(shelter, 20)
        load_id = world.make_load(keeper, 20)
        volunteer = world.volunteer()
        rules.claim(world.db, volunteer, world.key(), load_id)
        rules.pickup(world.db, volunteer, world.key(), load_id)
        stop = [s for s in rules.load_view(world.db, load_id)["stops"] if s["status"] == "CONFIRMED"][0]
        key = world.key()
        results = race([partial(rules.deliver, world.db, volunteer, key, stop["stop_id"], 20) for _ in range(2)])
        assert [r[0] for r in results] == ["ok", "ok"], results
        assert world.load(load_id)["delivered"] == 20
        assert world.request(request_id)["delivered"] == 20
        check_all(world)
