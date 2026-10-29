"""One device can't touch another one's rows, and "delete everything" means everything."""
import uuid
from datetime import date

from app.db import Base, SessionLocal
from tests.test_api import TIKTOK, plan, register, session
from tests.test_ml_model import phone_session

TODAY = date.today()


def survey(rating="useful", survey_id=None):
    return {"survey_id": survey_id or str(uuid.uuid4()), "date": TODAY.isoformat(), "trigger": "evening",
            "app1_pkg": TIKTOK, "app1_minutes": 40, "app1_rating": rating}


def lock_event(event_id=None):
    return {"id": event_id or str(uuid.uuid4()), "ts": f"{TODAY}T18:00:00", "package": TIKTOK,
            "reason": "limit_reached", "action": "blocked"}


def sync(client, headers, **rows):
    r = client.post("/api/v1/sync", headers=headers, json=rows)
    assert r.status_code == 200, r.text
    return r.json()


def test_delete_everything_leaves_no_row_in_any_table(client):
    _, h = register(client)
    plan(client, h, TODAY)
    sync(client, h, sessions=[session(TODAY)], phone_sessions=[phone_session(TODAY)], surveys=[survey()],
         lock_events=[lock_event()], daily_usage=[{"date": TODAY.isoformat(), "fast_content_min": 30}])
    client.post("/api/v1/tasks", headers=h, json={"id": str(uuid.uuid4()), "date": TODAY.isoformat(), "title": "Gym"})

    assert client.delete("/api/v1/devices/me", headers=h).status_code == 204
    with SessionLocal() as db:
        left = {t.name: db.query(t).count() for t in Base.metadata.sorted_tables if t.name != "challenges"}
    assert set(left.values()) == {0}, left


def test_deleting_one_device_keeps_the_other(client):
    _, mine = register(client)
    _, other = register(client)
    for h in (mine, other):
        sync(client, h, phone_sessions=[phone_session(TODAY)], sessions=[session(TODAY)])
    client.delete("/api/v1/devices/me", headers=mine)
    assert client.get("/api/v1/dashboard", headers=other).json()["days"][-1]["focus_score"] < 100
