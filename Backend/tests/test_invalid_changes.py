"""Values that used to reach the database and come back as a 500, or were silently changed."""
import uuid
from datetime import date

import pytest

from tests.test_api import TIKTOK, register

DAY = date.today().isoformat()


@pytest.mark.parametrize("field", ["tracked_packages", "auto_added_packages", "trusted_packages",
                                   "focus_mode", "gaming_mode_next", "wake_mode", "theme"])
def test_device_field_cannot_be_null(client, field):
    _, h = register(client)
    r = client.patch("/api/v1/devices/me", headers=h, json={field: None})
    assert r.status_code == 422 and list(r.json()["error"]["fields"]) == [field]
    assert client.get("/api/v1/devices/me", headers=h).json()["tracked_packages"] == [TIKTOK]


def test_wake_and_sleep_times_can_be_cleared(client):
    _, h = register(client)
    client.patch("/api/v1/devices/me", headers=h, json={"wake_fixed": "07:00", "sleep_fixed": "23:00"})
    me = client.patch("/api/v1/devices/me", headers=h, json={"wake_fixed": None, "sleep_fixed": None}).json()
    assert me["wake_fixed"] is None and me["sleep_fixed"] is None


@pytest.mark.parametrize("change", [
    {"title": None}, {"duration_min": None}, {"priority": None}, {"sort_order": None}, {"status": None}, {"source": None},
    {"priority": 7}, {"sort_order": 10**30},
], ids=str)
def test_invalid_task_change(client, change):
    _, h = register(client)
    task = {"id": str(uuid.uuid4()), "date": DAY, "title": "Report", "priority": "high"}
    client.post("/api/v1/tasks", headers=h, json=task)
    r = client.patch(f"/api/v1/tasks/{task['id']}", headers=h, json=change)
    assert r.status_code == 422, r.text
    stored = client.get("/api/v1/tasks", headers=h).json()["items"][0]
    assert (stored["title"], stored["priority"]) == ("Report", "high")


def test_task_start_time_can_be_cleared(client):
    _, h = register(client)
    task = {"id": str(uuid.uuid4()), "date": DAY, "title": "Report", "start_time": "09:00"}
    client.post("/api/v1/tasks", headers=h, json=task)
    assert client.patch(f"/api/v1/tasks/{task['id']}", headers=h, json={"start_time": None}).json()["start_time"] is None


@pytest.mark.parametrize("device_id", ["12345678", "my-phone-1", "00000000-0000-0000-0000-000000000001"])
def test_a_device_id_must_be_a_random_uuid(client, device_id):
    """The id is the only thing that proves who is calling, so it has to be impossible to guess."""
    r = client.post("/api/v1/devices/register", json={"device_id": device_id})
    assert r.status_code == 422 and "device_id" in r.json()["error"]["fields"]
