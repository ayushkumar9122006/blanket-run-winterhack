"""The sweeper: runs every 5 minutes from EventBridge Scheduler, not through the API."""

from core import rules
from handlers.http import database, log


def handler(event, context):
    done = rules.sweep(database())
    log.info("sweep %s", done)  # only counts, never names
    return done
