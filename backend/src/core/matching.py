"""Which requests a load should serve, and how much each gets. Pure functions, no database."""

import math

from .ledger import request_open

URGENCY_RANK = {"tonight": 0, "this_week": 1, "later": 2}
EARTH_RADIUS_KM = 6371.0


def haversine_km(a, b):
    """Straight-line distance between two (lat, lng) points."""
    lat1, lng1, lat2, lng2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))


def size_fits(request_size, load_size):
    return request_size == "any" or request_size == load_size


def rank_requests(requests, item, size_label, origin, exclude=()):
    """Usable requests, best first: urgency, then distance from origin, then oldest."""
    usable = [
        r for r in requests
        if r["item"] == item
        and size_fits(r["size_label"], size_label)
        and r["request_id"] not in exclude
        and not r.get("cancelled")
        and request_open(r) > 0
    ]
    return sorted(usable, key=lambda r: (
        URGENCY_RANK[r["urgency"]],
        haversine_km(origin, (r["lat"], r["lng"])),
        r["created_at"],
        r["request_id"],
    ))


def plan_stops(qty, ranked, slots):
    """Fill the first request, then the next, using at most `slots` stops. Returns [(request, qty)]."""
    plan = []
    for request in ranked:
        if qty == 0 or len(plan) >= slots:
            break
        take = min(qty, request_open(request))
        plan.append((request, take))
        qty -= take
    return plan
