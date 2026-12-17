"""Table definitions for DynamoDB Local tests. template.yaml (Stage 2) must define the same."""

from .db import KEYS

INDEXES = {
    "Profiles": [("by_ref", "ref", None)],
    "Requests": [("by_item", "item", "created_at")],
    "Loads": [("by_status", "status", "load_id")],
}


def _schema(hash_key, range_key):
    schema = [{"AttributeName": hash_key, "KeyType": "HASH"}]
    if range_key:
        schema.append({"AttributeName": range_key, "KeyType": "RANGE"})
    return schema


def create_tables(db):
    for table, key in KEYS.items():
        attributes = set(key)
        indexes = []
        for name, hash_key, range_key in INDEXES.get(table, []):
            attributes.update(a for a in (hash_key, range_key) if a)
            indexes.append({"IndexName": name, "KeySchema": _schema(hash_key, range_key),
                            "Projection": {"ProjectionType": "KEYS_ONLY"}})
        args = {
            "TableName": db.name(table),
            "KeySchema": _schema(key[0], key[1] if len(key) > 1 else None),
            "AttributeDefinitions": [{"AttributeName": a, "AttributeType": "S"} for a in sorted(attributes)],
            "BillingMode": "PAY_PER_REQUEST",
        }
        if indexes:
            args["GlobalSecondaryIndexes"] = indexes
        db.client.create_table(**args)
    for table in KEYS:
        db.client.get_waiter("table_exists").wait(TableName=db.name(table))


def delete_tables(db):
    for table in KEYS:
        db.client.delete_table(TableName=db.name(table))
