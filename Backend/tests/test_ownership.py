"""One device can't touch another one's rows, and "delete everything" means everything."""
import uuid
from datetime import date

from app.db import Base, SessionLocal
from app.models import DailySurvey, LockEvent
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


def test_another_device_cannot_overwrite_a_survey(client):
    owner, h_owner = register(client)
    _, h_other = register(client)
    s = survey("useful")
    sync(client, h_owner, surveys=[s])

    r = sync(client, h_other, surveys=[survey("wasted", survey_id=s["survey_id"])])
    assert r["accepted"]["surveys"] == 0
    assert r["rejected"] == [{"type": "surveys", "id": s["survey_id"], "reason": "id belongs to another device"}]
    with SessionLocal() as db:
        row = db.get(DailySurvey, s["survey_id"])
        assert (row.device_id, row.app1_rating) == (owner, "useful")


def test_a_taken_lock_event_id_is_reported_not_silently_dropped(client):
    owner, h_owner = register(client)
    _, h_other = register(client)
    e = lock_event()
    sync(client, h_owner, lock_events=[e])
    assert sync(client, h_owner, lock_events=[e])["accepted"]["lock_events"] == 1  # a re-send is fine

    r = sync(client, h_other, lock_events=[e])
    assert r["accepted"]["lock_events"] == 0 and r["rejected"][0]["reason"] == "id belongs to another device"
    with SessionLocal() as db:
        assert db.get(LockEvent, e["id"]).device_id == owner


def test_tasks_and_suggestions_of_another_device(client):
    _, h_owner = register(client)
    _, h_other = register(client)
    task_id = str(uuid.uuid4())
    task = {"id": task_id, "date": TODAY.isoformat(), "title": "Private"}
    client.post("/api/v1/tasks", headers=h_owner, json=task)

    assert client.get("/api/v1/tasks", headers=h_other).json() == {"items": []}
    assert client.post("/api/v1/tasks", headers=h_other, json=task | {"title": "Taken"}).status_code == 422
    assert client.patch(f"/api/v1/tasks/{task_id}", headers=h_other, json={"title": "Taken"}).status_code == 404
    assert client.delete(f"/api/v1/tasks/{task_id}", headers=h_other).status_code == 404
    assert client.post("/api/v1/tasks/smart-order", headers=h_other,
                       json={"date": TODAY.isoformat(), "task_ids": [task_id]}).status_code == 404
    assert client.get("/api/v1/tasks", headers=h_owner).json()["items"][0]["title"] == "Private"
