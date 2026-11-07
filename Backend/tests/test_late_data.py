"""The phone works offline, so rows can arrive after the day they belong to was closed."""
from datetime import date, timedelta

from app.db import SessionLocal
from app.models import AppSession
from tests.test_api import plan, register, session
from tests.test_ownership import survey, sync

TODAY = date.today()
YESTERDAY = TODAY - timedelta(days=1)


def focus_on(client, h, day):
    days = client.get("/api/v1/dashboard", headers=h).json()["days"]
    return next(d["focus_score"] for d in days if d["date"] == day.isoformat())


def heavy_day(day):
    return {"sessions": [session(day, minutes=59, hour=hour) for hour in (10, 13, 16, 19)],
            "daily_usage": [{"date": day.isoformat(), "fast_content_min": 236}]}


def test_a_closed_day_is_scored_again_when_its_sessions_arrive_late(client):
    _, on_time = register(client)
    plan(client, on_time, YESTERDAY)
    sync(client, on_time, **heavy_day(YESTERDAY))
    plan(client, on_time, TODAY)

    _, late = register(client)
    plan(client, late, YESTERDAY)
    before = plan(client, late, TODAY)  # opening the app closes yesterday before the upload
    assert focus_on(client, late, YESTERDAY) == 100
    sync(client, late, **heavy_day(YESTERDAY))

    assert focus_on(client, late, YESTERDAY) == focus_on(client, on_time, YESTERDAY) < 61
    after = plan(client, late, TODAY)
    assert after["yesterday"]["focus_level"] != "healthy"
    assert after["limit_min"] == before["limit_min"]  # today's limit doesn't move during the day


def test_sessions_that_arrive_after_the_survey_still_get_its_label(client):
    """The app sends the survey at once, the sessions follow with the next 30-minute sync."""
    _, h = register(client)
    sync(client, h, surveys=[survey("wasted")])
    s = session(TODAY)
    sync(client, h, sessions=[s])
    with SessionLocal() as db:
        row = db.get(AppSession, s["session_id"])
        assert (row.label, row.label_source) == ("mindless", "survey_wasted")
