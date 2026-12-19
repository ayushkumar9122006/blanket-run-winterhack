"""DynamoDB access: table names, consistent reads, and the transaction runner with retries."""

import hashlib
import random
import re
import threading
import time
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

from .errors import RuleError, StaleRead

KEYS = {
    "Profiles": ("user_id",),
    "Organisations": ("org_id",),
    "Stock": ("point_id", "item_size"),
    "Loads": ("load_id",),
    "Requests": ("request_id",),
    "Stops": ("stop_id",),
    "Notices": ("user_ref", "notice_id"),
    "AuditLog": ("log_id",),
}

MAX_ATTEMPTS = 5  # the first try plus 4 retries (PLAN.md, "Transaction rules")
RETRY_REASONS = {"None", "ConditionalCheckFailed", "TransactionConflict"}
RETRY_CODES = {"TransactionConflictException", "TransactionInProgressException",
               "ThrottlingException", "ProvisionedThroughputExceededException"}


class Db:
    """Table names plus one boto3 resource per thread (resources are not thread-safe)."""

    def __init__(self, prefix="", endpoint_url=None, region="ap-south-1"):
        self.prefix = prefix
        self.endpoint_url = endpoint_url
        self.region = region
        self._local = threading.local()

    @property
    def resource(self):
        if not hasattr(self._local, "resource"):
            session = boto3.session.Session()
            self._local.resource = session.resource(
                "dynamodb", region_name=self.region, endpoint_url=self.endpoint_url)
        return self._local.resource

    @property
    def client(self):
        # The resource's client accepts plain Python values, also in transactions.
        return self.resource.meta.client

    def name(self, table):
        return self.prefix + table

    def table(self, table):
        return self.resource.Table(self.name(table))


def plain(value):
    """DynamoDB gives numbers back as Decimal. Turn them into int or float."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [plain(v) for v in value]
    return value


def to_db(value):
    """boto3 refuses float. Send it as Decimal."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: to_db(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_db(v) for v in value]
    return value


def get(db, table, **key):
    item = db.table(table).get_item(Key=key, ConsistentRead=True).get("Item")
    return plain(item) if item else None


def batch_get(db, table, key_name, ids):
    """Consistent reads of many items. Returns {id: item}."""
    found = {}
    ids = list(dict.fromkeys(ids))
    for start in range(0, len(ids), 100):
        request = {db.name(table): {"Keys": [{key_name: i} for i in ids[start:start + 100]],
                                    "ConsistentRead": True}}
        while request:
            reply = db.resource.batch_get_item(RequestItems=request)
            for item in reply["Responses"].get(db.name(table), []):
                found[item[key_name]] = plain(item)
            request = reply.get("UnprocessedKeys") or None
    return found


def query_index(db, table, index, key_name, value):
    """Index reads may lag the table. Use them only to find candidates, then read the table."""
    items, kwargs = [], {"IndexName": index, "KeyConditionExpression": f"#k = :v",
                         "ExpressionAttributeNames": {"#k": key_name},
                         "ExpressionAttributeValues": {":v": value}}
    while True:
        reply = db.table(table).query(**kwargs)
        items.extend(plain(i) for i in reply["Items"])
        if "LastEvaluatedKey" not in reply:
            return items
        kwargs["ExclusiveStartKey"] = reply["LastEvaluatedKey"]


class Tx:
    """Collects the items of one TransactWriteItems call."""

    def __init__(self, db):
        self.db = db
        self.items = []

    def put(self, table, item):
        self.items.append({"Put": {
            "TableName": self.db.name(table), "Item": to_db(item),
            "ConditionExpression": "attribute_not_exists(#k)",
            "ExpressionAttributeNames": {"#k": KEYS[table][0]},
        }})

    def update(self, table, key, expression, names, values=None, condition=None):
        op = {"TableName": self.db.name(table), "Key": key, "UpdateExpression": expression,
              "ExpressionAttributeNames": names}
        if values:
            op["ExpressionAttributeValues"] = to_db(values)
        if condition:
            op["ConditionExpression"] = condition
        self.items.append({"Update": op})

    def delete(self, table, key, condition, names, values=None):
        op = {"TableName": self.db.name(table), "Key": key, "ConditionExpression": condition,
              "ExpressionAttributeNames": names}
        if values:
            op["ExpressionAttributeValues"] = to_db(values)
        self.items.append({"Delete": op})

    def versioned(self, table, key, old, changes, remove=()):
        """Set new values only if nobody changed the item since we read it."""
        names = {"#version": "version"}
        values = {":ver": old["version"], ":next": old["version"] + 1}
        sets = ["#version = :next"]
        for i, (field, value) in enumerate(changes.items()):
            names[f"#s{i}"], values[f":s{i}"] = field, value
            sets.append(f"#s{i} = :s{i}")
        expression = "SET " + ", ".join(sets)
        if remove:
            for i, field in enumerate(remove):
                names[f"#r{i}"] = field
            expression += " REMOVE " + ", ".join(f"#r{i}" for i in range(len(remove)))
        self.update(table, key, expression, names, values, condition="#version = :ver")

    def commit(self):
        self.db.client.transact_write_items(TransactItems=self.items)


def audit_id(actor_ref, idempotency_key):
    """The same user sending the same key always gets the same AuditLog id."""
    return "a_" + hashlib.sha256(f"{actor_ref}|{idempotency_key}".encode()).hexdigest()[:32]


def _cancel_reasons(error):
    reasons = error.response.get("CancellationReasons")
    if reasons:
        return [r.get("Code", "None") for r in reasons]
    found = re.search(r"\[(.*)\]", error.response["Error"].get("Message", ""))
    return [r.strip() for r in found.group(1).split(",")] if found else []


def _retryable(error):
    code = error.response["Error"]["Code"]
    if code in RETRY_CODES:
        return True
    if code == "TransactionCanceledException":
        return all(r in RETRY_REASONS for r in _cancel_reasons(error))
    return False


def run(db, log_id, build, view):
    """Read, check the rules and write in one transaction; retry when someone else got there first.

    build(log_id) re-reads the data, raises RuleError if a rule says no, and returns a Tx
    (or None when there is nothing to write). A failed condition is retried too, because the
    re-read then shows the true state and build raises the right error (for example ALREADY_CLAIMED).
    If log_id is already in AuditLog, this call is a repeat: change nothing, return the current state.
    """
    for attempt in range(MAX_ATTEMPTS):
        if log_id and get(db, "AuditLog", log_id=log_id):
            return view()
        try:
            try:
                tx = build(log_id)
            except RuleError:
                # The first call with this key may have finished after the check above and before build read the data.
                # Then the rule fails only because that call already did the work: this is a repeat, not an error.
                if log_id and get(db, "AuditLog", log_id=log_id):
                    return view()
                raise
            if tx is None:
                return view()
            tx.commit()
            return view()
        except StaleRead:
            pass
        except ClientError as error:
            if not _retryable(error):
                raise
        if attempt < MAX_ATTEMPTS - 1:
            time.sleep(random.uniform(0.02, 0.15))
    raise RuleError("CONFLICT", "Many people are changing this right now. Wait a moment and try again.")
