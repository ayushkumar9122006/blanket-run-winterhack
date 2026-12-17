"""Every database test runs on DynamoDB Local, never a mock. Each test gets its own fresh tables."""

import os
import subprocess
import time
import uuid

import boto3
import pytest

# Tests must never use real AWS credentials. DynamoDB Local accepts these dummy ones.
os.environ["AWS_ACCESS_KEY_ID"] = "local"
os.environ["AWS_SECRET_ACCESS_KEY"] = "local"
os.environ.pop("AWS_SESSION_TOKEN", None)
os.environ["AWS_DEFAULT_REGION"] = "ap-south-1"

from core.db import Db  # noqa: E402
from core.tables import create_tables, delete_tables  # noqa: E402
from world import World  # noqa: E402

ENDPOINT = os.environ.get("DYNAMODB_ENDPOINT", "http://localhost:8000")


def _local_is_up():
    try:
        boto3.client("dynamodb", endpoint_url=ENDPOINT, region_name="ap-south-1").list_tables(Limit=1)
        return True
    except Exception:
        return False


@pytest.fixture(scope="session")
def endpoint():
    if not _local_is_up():
        subprocess.run(["docker", "run", "-d", "--rm", "-p", "127.0.0.1:8000:8000", "amazon/dynamodb-local"],
                       capture_output=True)
        for _ in range(30):
            if _local_is_up():
                break
            time.sleep(1)
        else:
            pytest.exit("DynamoDB Local is not running and could not be started. "
                        "Run: docker run -p 127.0.0.1:8000:8000 amazon/dynamodb-local", returncode=2)
    return ENDPOINT


@pytest.fixture
def db(endpoint):
    database = Db(prefix=f"t{uuid.uuid4().hex[:8]}_", endpoint_url=endpoint)
    create_tables(database)
    yield database
    delete_tables(database)


@pytest.fixture
def world(db):
    return World(db)
