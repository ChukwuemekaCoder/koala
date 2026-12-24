"""
Pure-Python checks of the integration test's stale-user sweep filter —
the safety property that matters for parallel runs: only test-prefixed
users older than an hour are ever swept; a concurrent run's fresh user,
and any non-test user, are never touched.
"""

from datetime import UTC, datetime, timedelta

from tests.test_integration import (
    TEST_EMAIL,
    TEST_EMAIL_DOMAIN,
    TEST_EMAIL_PREFIX,
    _is_stale_test_user,
)

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)


def _user(email: str, age: timedelta) -> dict:
    return {"email": email, "created_at": (NOW - age).isoformat().replace("+00:00", "Z")}


def test_old_test_prefixed_user_is_stale():
    email = f"{TEST_EMAIL_PREFIX}abc123{TEST_EMAIL_DOMAIN}"
    assert _is_stale_test_user(_user(email, timedelta(hours=2)), NOW)


def test_recent_test_user_is_not_stale():
    email = f"{TEST_EMAIL_PREFIX}abc123{TEST_EMAIL_DOMAIN}"
    assert not _is_stale_test_user(_user(email, timedelta(minutes=59)), NOW)


def test_non_test_user_is_never_stale_however_old():
    assert not _is_stale_test_user(_user("real.student@oru.edu", timedelta(days=90)), NOW)
    assert not _is_stale_test_user(
        _user(f"{TEST_EMAIL_PREFIX}abc@example.com", timedelta(days=90)), NOW
    )
    assert not _is_stale_test_user({"email": None, "created_at": NOW.isoformat()}, NOW)


def test_this_runs_email_is_unique_and_prefixed():
    assert TEST_EMAIL.startswith(TEST_EMAIL_PREFIX)
    assert TEST_EMAIL.endswith(TEST_EMAIL_DOMAIN)
    assert TEST_EMAIL != f"{TEST_EMAIL_PREFIX.rstrip('-')}{TEST_EMAIL_DOMAIN}"
