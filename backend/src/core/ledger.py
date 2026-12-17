"""The two equations that must always hold, and the request status rule."""

from .errors import StaleRead


def request_open(request):
    return request["needed"] - request["delivered"] - request["reserved"]


def request_status(needed, reserved, delivered, cancelled):
    # Order matters: CANCELLED is checked before MET (PLAN.md section 3).
    if cancelled:
        return "CANCELLED"
    if delivered == needed:
        return "MET"
    if needed - delivered - reserved == 0:
        return "COVERED"
    if reserved + delivered > 0:
        return "PARTLY_COVERED"
    return "OPEN"


def load_problems(load):
    parts = ("delivered", "assigned", "unassigned", "returned")
    problems = [f"{p} is negative" for p in parts + ("size",) if load[p] < 0]
    if load["size"] != sum(load[p] for p in parts):
        problems.append("size != delivered + assigned + unassigned + returned")
    return problems


def request_problems(request):
    problems = [f"{p} is negative" for p in ("needed", "reserved", "delivered") if request[p] < 0]
    if request_open(request) < 0:
        problems.append("open is negative")
    return problems


def check_load(load):
    problems = load_problems(load)
    if problems:
        raise StaleRead(f"load {load.get('load_id')}: {problems}")


def check_request(request):
    problems = request_problems(request)
    if problems:
        raise StaleRead(f"request {request.get('request_id')}: {problems}")
