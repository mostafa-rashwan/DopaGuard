"""/sync checks every row on its own.

Sync.kt marks a batch as sent only after a 2xx, so one row that fails the whole request
would make the phone send the same batch again every 30 minutes, forever.
"""
import json
from datetime import date

import pytest

from tests.test_api import TIKTOK, register, session
from tests.test_ml_model import phone_session
from tests.test_ownership import lock_event, survey, sync

TODAY = date.today()
DAY = TODAY.isoformat()

BAD_ROWS = {
    "unknown wake source": ("daily_usage", {"date": DAY, "wake_source": "guess"}),
    "negative minutes": ("daily_usage", {"date": DAY, "fast_content_min": -500}),
    "number too big for the database": ("daily_usage", {"date": DAY, "pickups": 10**30}),
    "not an object": ("daily_usage", "2026-12-29"),
    "unknown rating": ("surveys", survey("great")),
    "lock event without a time": ("lock_events", {"id": "e1", "package": TIKTOK, "reason": "x", "action": "y"}),
    "id longer than the column": ("lock_events", lock_event("x" * 37)),
    "unknown answer": ("suggestion_responses", {"suggestion_id": 1, "response": "maybe"}),
    "challenge without a date": ("challenge_done", {"done": True}),
    "session without a package": ("sessions", {k: v for k, v in session(TODAY).items() if k != "package"}),
    "infinite duration": ("phone_sessions", phone_session(TODAY) | {"duration_sec": float("inf")}),
    "negative gap": ("phone_sessions", phone_session(TODAY) | {"time_since_last_session_sec": -1}),
}


@pytest.mark.parametrize("kind, bad", BAD_ROWS.values(), ids=BAD_ROWS.keys())
def test_a_bad_row_does_not_block_the_rest(client, kind, bad):
    _, h = register(client)
    good = session(TODAY)
    body = {"sessions": [good]}
    body[kind] = [*body.get(kind, []), bad]
    # json.dumps, because httpx refuses to send the Infinity that Python's parser accepts.
    r = client.post("/api/v1/sync", headers=h | {"Content-Type": "application/json"}, content=json.dumps(body))
    assert r.status_code == 200, r.text
    assert r.json()["accepted"]["sessions"] == 1
    assert [x["type"] for x in r.json()["rejected"]] == [kind]


def test_the_same_id_twice_in_one_batch_is_stored_once(client):
    _, h = register(client)
    s, p, e = session(TODAY, minutes=20), phone_session(TODAY), lock_event()
    r = sync(client, h, sessions=[s, s | {"duration_sec": 1500}], phone_sessions=[p, p], lock_events=[e, e],
             daily_usage=[{"date": DAY, "pickups": 1}, {"date": DAY, "pickups": 2}])
    assert r["rejected"] == []
    from app.db import SessionLocal
    from app.models import AppSession, DailyUsage
    with SessionLocal() as db:
        assert db.query(AppSession).one().duration_sec == 1500  # the last one wins
        assert db.query(DailyUsage).one().pickups == 2


def test_rejected_row_carries_its_id_and_the_field(client):
    _, h = register(client)
    bad = session(TODAY) | {"hour_of_day": 24}
    r = sync(client, h, sessions=[bad])
    assert r["rejected"][0]["id"] == bad["session_id"]
    assert r["rejected"][0]["reason"].startswith("hour_of_day: ")


def test_more_than_500_rows_of_a_kind_is_refused(client):
    _, h = register(client)
    r = client.post("/api/v1/sync", headers=h, json={"lock_events": [lock_event() for _ in range(501)]})
    assert r.status_code == 422
