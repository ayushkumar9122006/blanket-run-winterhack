"""GET /me: the caller's profile. Creates a volunteer profile on first use."""

from core import rules
from handlers.http import serve


def handler(event, context):
    return serve(event, lambda db, user_id: rules.profile_with_org(db, rules.get_or_create_profile(db, user_id)))
