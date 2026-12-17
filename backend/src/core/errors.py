"""The one error type the rules raise. Handlers turn it into the JSON error of docs/API.md."""

HTTP_STATUS = {
    "INVALID": 400,
    "NO_IDEMPOTENCY_KEY": 400,
    "NO_TOKEN": 401,
    "FORBIDDEN": 403,
    "SUSPENDED": 403,
    "NOT_FOUND": 404,
}


class StaleRead(Exception):
    """Items were read at slightly different moments and do not fit together. Read again.

    A transaction would fail on its version conditions anyway; this stops the maths earlier.
    """


class RuleError(Exception):
    def __init__(self, code, message, current=None):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.current = current
        self.status = HTTP_STATUS.get(code, 409)

    def body(self):
        return {"error": {"code": self.code, "message": self.message, "current": self.current or {}}}
