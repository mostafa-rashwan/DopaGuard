"""Two requests at the same moment, and what the client sees when the server fails."""
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal
from app.main import app
from app.models import DailyChallenge, DailyPlan, Device, Task
from app.routers import devices, plan as plan_router
from tests.test_api import register

DAY = date.today().isoformat()


def at_the_same_time(n, call):
    with ThreadPoolExecutor(n) as pool:
        return [f.result() for f in [pool.submit(call) for _ in range(n)]]


def test_two_first_requests_of_the_day_get_the_same_plan(client, monkeypatch):
    """The dashboard and the tracking service both ask for the plan when the app opens."""
    _, h = register(client)
    lose_the_race_once(monkeypatch, plan_router, "get_today_plan", client, h)
    r = client.get("/api/v1/plan/today", headers=h, params={"date": DAY})
    assert r.status_code == 200 and r.json()["baseline_day"] == 1
    with SessionLocal() as db:
        assert db.query(DailyPlan).count() == 1 and db.query(DailyChallenge).count() == 1


def lose_the_race_once(monkeypatch, module, name, client, headers):
    """Makes the other request finish between our read ("no plan yet") and our insert."""
    real = getattr(module, name)

    def slow(db, device, day):
        monkeypatch.setattr(module, name, real)
        flush = db.flush

        def flush_after_the_other(*args):
            db.flush = flush
            assert client.get("/api/v1/plan/today", headers=headers, params={"date": DAY}).status_code == 200
            flush(*args)

        db.flush = flush_after_the_other
        return real(db, device, day)

    monkeypatch.setattr(module, name, slow)


def test_registering_twice_at_the_same_time(client):
    for _ in range(5):
        body = {"device_id": str(uuid.uuid4())}
        codes = at_the_same_time(6, lambda: client.post("/api/v1/devices/register", json=body).status_code)
        assert sorted(codes) == [200] * 5 + [201]


def test_rows_cannot_be_stored_for_a_deleted_device(client):
    """A sync that is still running while the user deletes everything must not bring data back."""
    with SessionLocal() as db:
        db.add(Task(id=str(uuid.uuid4()), device_id=str(uuid.uuid4()), date=date.today(), title="Ghost"))
        with pytest.raises(IntegrityError):
            db.commit()


def test_other_websites_cannot_call_the_api_from_a_browser(client):
    r = client.get("/api/v1/health", headers={"Origin": "https://example.com"})
    assert r.status_code == 200 and "access-control-allow-origin" not in r.headers


def test_a_conflict_is_409_and_a_crash_is_500_in_the_usual_error_format(client, monkeypatch):
    _, h = register(client)
    quiet = TestClient(app, raise_server_exceptions=False)

    def fail_with(error):
        def device_json(_):
            raise error
        monkeypatch.setattr(devices, "device_json", device_json)
        return quiet.get("/api/v1/devices/me", headers=h)

    r = fail_with(IntegrityError("INSERT INTO secret_table", {}, Exception("UNIQUE")))
    assert (r.status_code, r.json()["error"]["code"]) == (409, "conflict")

    r = fail_with(RuntimeError("password in a stack trace"))
    assert (r.status_code, r.json()["error"]["code"]) == (500, "server_error")
    assert "password" not in r.text
