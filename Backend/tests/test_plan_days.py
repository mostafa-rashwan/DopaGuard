"""Which day a plan is for, and what the first limit is made of."""
from datetime import date, timedelta

import pytest

from tests.test_api import plan, register, session
from tests.test_ownership import sync

START = date(2026, 11, 1)


def first_limit(client, usage_by_day):
    _, h = register(client)
    for i, minutes in enumerate(usage_by_day):
        day = START + timedelta(days=i)
        plan(client, h, day)
        if minutes is not None:
            sync(client, h, daily_usage=[{"date": day.isoformat(), "fast_content_min": minutes}])
    return plan(client, h, START + timedelta(days=3))["limit_min"]


@pytest.mark.parametrize("usage, limit", [
    ((None, None, None), 120),  # DECISIONS.md F-4: nothing reached the server
    ((None, 90, 110), 100),     # a day without an upload is unknown, not zero
    ((0, 0, 0), 30),            # the phone did report, and it was zero: the floor
])
def test_baseline_only_counts_days_with_data(client, usage, limit):
    assert first_limit(client, usage) == limit
