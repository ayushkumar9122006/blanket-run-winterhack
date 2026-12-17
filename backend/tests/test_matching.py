"""Pure rules with no database: ranking, splitting, request status and input checks."""

import pytest

from core import ledger, matching, rules
from core.errors import RuleError

GANDHI_MAIDAN = (25.617, 85.145)


def req(rid, urgency="tonight", lat=25.594, lng=85.160, needed=10, size="any", created="2026-12-18T09:00:00Z",
        reserved=0, delivered=0, cancelled=False):
    return {"request_id": rid, "item": "blanket", "size_label": size, "urgency": urgency, "lat": lat, "lng": lng,
            "needed": needed, "reserved": reserved, "delivered": delivered, "cancelled": cancelled,
            "created_at": created}


def test_rank_by_urgency_then_distance_then_age():
    near_later = req("near_later", urgency="later", lat=25.616, lng=85.146)
    far_tonight = req("far_tonight", lat=25.630, lng=85.045)
    near_tonight_new = req("near_new", lat=25.603, lng=85.165, created="2026-12-18T10:00:00Z")
    near_tonight_old = req("near_old", lat=25.603, lng=85.165, created="2026-12-18T08:00:00Z")
    ranked = matching.rank_requests([near_later, far_tonight, near_tonight_new, near_tonight_old],
                                    "blanket", "double", GANDHI_MAIDAN)
    assert [r["request_id"] for r in ranked] == ["near_old", "near_new", "far_tonight", "near_later"]


def test_rank_skips_wrong_size_covered_cancelled_and_excluded():
    requests = [req("single", size="single"), req("covered", reserved=10), req("cancelled", cancelled=True),
                req("rejected"), req("ok", size="double")]
    ranked = matching.rank_requests(requests, "blanket", "double", GANDHI_MAIDAN, exclude={"rejected"})
    assert [r["request_id"] for r in ranked] == ["ok"]


def test_plan_fills_first_request_then_next_up_to_three_stops():
    ranked = [req("a", needed=8), req("b", needed=5), req("c", needed=4), req("d", needed=10)]
    plan = matching.plan_stops(20, ranked, slots=3)
    assert [(r["request_id"], q) for r, q in plan] == [("a", 8), ("b", 5), ("c", 4)]
    assert matching.plan_stops(20, ranked, slots=1)[0][1] == 8


def test_haversine_is_about_right():
    # Gandhi Maidan to Danapur is roughly 10 km in a straight line.
    assert 9 < matching.haversine_km(GANDHI_MAIDAN, (25.630, 85.045)) < 11


def test_request_status_order():
    assert ledger.request_status(10, 0, 10, cancelled=True) == "CANCELLED"
    assert ledger.request_status(10, 0, 10, cancelled=False) == "MET"
    assert ledger.request_status(10, 6, 4, cancelled=False) == "COVERED"
    assert ledger.request_status(10, 2, 0, cancelled=False) == "PARTLY_COVERED"
    assert ledger.request_status(10, 0, 0, cancelled=False) == "OPEN"


@pytest.mark.parametrize("bad", [0, -1, 501, "5", 2.5, True, None])
def test_bad_quantities_are_invalid(bad):
    with pytest.raises(RuleError) as caught:
        rules.check_qty(bad, "qty")
    assert caught.value.status == 400


def test_only_requests_may_use_size_any():
    rules.check_item("blanket", "any", allow_any=True)
    for item, size in (("blanket", "any"), ("blanket", "XL"), ("tent", "double")):
        with pytest.raises(RuleError):
            rules.check_item(item, size)
