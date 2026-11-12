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


@pytest.mark.parametrize("day", ["0001-01-01", "9999-12-31", (date.today() + timedelta(days=2)).isoformat()])
def test_a_plan_for_an_impossible_day_is_refused(client, day):
    """A phone with a wrong clock would close real days early. The app keeps its cached plan on an error."""
    _, h = register(client)
    r = client.get("/api/v1/plan/today", headers=h, params={"date": day})
    assert r.status_code == 422 and "date" in r.json()["error"]["fields"]


def test_a_phone_ahead_of_the_server_sees_its_own_day_as_today(client):
    """The server runs in UTC. In Cairo the next day starts two or three hours earlier."""
    _, h = register(client)
    phone_day = date.today() + timedelta(days=1)
    plan(client, h, phone_day)
    r = sync(client, h, sessions=[session(phone_day, minutes=59, hour=0)])
    assert r["today"]["focus_score"] < 100
    last = client.get("/api/v1/dashboard", headers=h).json()["days"][-1]
    assert last["date"] == phone_day.isoformat() and last["focus_score"] == r["today"]["focus_score"]
