"""Rows that arrive after the day they belong to: late ones, and shorter versions of old ones.

Engine.kt works from the last 26 hours of events. As that window moves on, it uploads yesterday
again with the oldest sessions missing, and the oldest session without the one before it.
"""
from datetime import date, timedelta

from app.db import SessionLocal
from app.models import AppSession, PhoneSession
from tests.test_api import plan, register, session
from tests.test_ml_model import phone_session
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


def test_minutes_of_a_day_never_go_down(client):
    _, h = register(client)
    day = YESTERDAY.isoformat()
    plan(client, h, YESTERDAY)
    sync(client, h, daily_usage=[{"date": day, "fast_content_min": 150, "total_screen_min": 200, "pickups": 40}])
    plan(client, h, TODAY)
    before = focus_on(client, h, YESTERDAY)
    sync(client, h, daily_usage=[{"date": day, "fast_content_min": 20, "total_screen_min": 30, "pickups": 5}])

    shown = client.get("/api/v1/dashboard", headers=h).json()["days"][0]
    assert shown["fast_content_min"] == 150 and shown["focus_score"] == before


def test_a_stored_session_of_a_closed_day_is_final(client):
    _, h = register(client)
    p, s = phone_session(YESTERDAY), session(YESTERDAY)
    plan(client, h, YESTERDAY)
    sync(client, h, phone_sessions=[p], sessions=[s])

    def stored():
        with SessionLocal() as db:
            return db.get(PhoneSession, p["id"]).p_rabbit_hole, db.get(AppSession, s["session_id"]).rule_score

    first = stored()
    longer = {"duration_sec": 1600.0}  # the day is still open: a correction counts
    sync(client, h, phone_sessions=[p | longer])
    corrected = stored()
    assert corrected != first

    plan(client, h, TODAY)
    r = sync(client, h, sessions=[s | {"app_switches_15min": 0, "unlocks_60min": 0}], phone_sessions=[
        p | {"time_since_last_session_sec": None, "glances_since_last_session": 0, "sessions_last_1h": 0}])
    assert r["rejected"] == [] and stored() == corrected
