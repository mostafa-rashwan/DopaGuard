"""What the installed app sends and reads. If one of these fails, the app on people's phones breaks.

Taken from the client code: Flutter/lib/core/network/api_client.dart, the repositories under
Flutter/lib/features/*/data, and the Kotlin sync (Sync.kt, Engine.kt, PhoneSessions.kt, Limits.kt).
The app is not changed together with the server, so these bodies are copied, not generated.
"""
import uuid
from datetime import date, timedelta

TODAY = date.today().isoformat()
TIKTOK = "com.zhiliaoapp.musically"
WHOLE_OR_NONE = (int, type(None))


def register_like_the_app(client) -> dict:
    device_id = str(uuid.uuid4())
    r = client.post("/api/v1/devices/register", json={
        "device_id": device_id, "app_version": "6.5.0", "consent_at": "2026-12-16T09:00:00.123456",
        "tracked_packages": [TIKTOK], "wake_mode": "auto", "wake_fixed": None, "sleep_fixed": "23:30",
    })
    assert r.status_code == 201
    return {"X-Device-Id": device_id}


def assert_types(body: dict, expected: dict) -> None:
    """Dart casts with `as int?`, `as String`…, so 5.0 instead of 5 is a crash, not a detail."""
    for key, types in expected.items():
        assert key in body, f"missing {key}"
        types = types if isinstance(types, tuple) else (types,)
        assert type(body[key]) in types, f"{key} is {body[key]!r}"


DEVICE = {
    "tracked_packages": list, "auto_added_packages": list, "trusted_packages": list,
    "focus_mode": bool, "focus_mode_off_at": (str, type(None)), "gaming_mode": bool, "gaming_mode_next": bool,
    "wake_mode": str, "wake_fixed": (str, type(None)), "sleep_fixed": (str, type(None)),
    "baseline_min": WHOLE_OR_NONE, "theme": str,
}


def test_health(client):
    assert client.get("/api/v1/health").json()["status"] == "ok"


def test_unknown_device_is_401_so_the_app_registers_again(client):
    r = client.get("/api/v1/devices/me", headers={"X-Device-Id": str(uuid.uuid4())})
    assert r.status_code == 401


def test_device_settings(client):
    h = register_like_the_app(client)
    me = client.get("/api/v1/devices/me", headers=h).json()
    assert_types(me, DEVICE)
    assert me["sleep_fixed"] == "23:30"

    # DeviceSettings.toApi() always sends every server field, nulls included.
    r = client.patch("/api/v1/devices/me", headers=h, json={
        "tracked_packages": [TIKTOK, "com.duolingo"], "trusted_packages": ["com.duolingo"], "auto_added_packages": [],
        "focus_mode": False, "gaming_mode_next": True, "wake_mode": "fixed", "wake_fixed": "07:15",
        "sleep_fixed": None, "theme": "dark",
    })
    assert r.status_code == 200
    assert_types(r.json(), DEVICE)
    assert r.json()["wake_fixed"] == "07:15" and r.json()["sleep_fixed"] is None
    assert r.json()["tracked_packages"] == [TIKTOK]  # trusting an app takes it off the limited list


def test_delete_device(client):
    h = register_like_the_app(client)
    r = client.delete("/api/v1/devices/me", headers=h)
    assert r.status_code == 204 and r.content == b""


def test_plan_today(client):
    h = register_like_the_app(client)
    # Dart sends a local time without offset, Kotlin one with an offset.
    for wake_ts in (f"{TODAY}T07:30:00.000", f"{TODAY}T07:30:00+02:00"):
        r = client.get("/api/v1/plan/today", headers=h, params={"date": TODAY, "wake_ts": wake_ts})
        assert r.status_code == 200
        plan = r.json()
        assert_types(plan, {
            "date": str, "is_baseline": bool, "baseline_day": WHOLE_OR_NONE, "limit_min": WHOLE_OR_NONE,
            "taper_pct": (float, int, type(None)), "taper_reason": (str, type(None)), "gaming_mode": bool,
            "games_cap_min": WHOLE_OR_NONE, "others_reserved_min": WHOLE_OR_NONE, "locked_packages": list,
            "focus_mode": bool, "bypass_max": int, "morning_lock": dict, "yesterday": (dict, type(None)),
            "today": dict, "challenge": (dict, type(None)),
        })
        assert_types(plan["morning_lock"], {"enabled": bool, "tasks_required": int, "max_hours": int})
        assert_types(plan["today"], {"focus_score": int, "focus_level": str, "estimated_by": str})
        assert_types(plan["challenge"], {"code": str, "title": str, "description": str, "duration_min": WHOLE_OR_NONE, "done": bool})
        assert plan["date"] == TODAY and plan["baseline_day"] == 1


def kotlin_sync_body(day: str) -> dict:
    """One row of every queue in Store.kt, as Sync.run() sends them."""
    return {
        "phone_sessions": [{
            "id": str(uuid.uuid4()), "start_ts": f"{day}T10:00:00+02:00", "end_ts": f"{day}T10:20:00+02:00",
            "limited_sec": 900, "duration_sec": 1200.0, "click_per_min": 3.2, "scroll_per_min": 25.5,
            "social_media_ratio": 0.75, "visual_entertainment_ratio": 0.0, "communication_ratio": 0.1,
            "gaming_ratio": 0.0, "internet_ratio": 0.0, "app_switches_session": 3, "time_since_last_session_sec": None,
            "glances_since_last_session": 0, "hour_of_day": 10, "is_night": 0, "weekday": 2, "sessions_last_1h": 0,
            "notif_posted": 1, "app_opened_after_notif": 0,
        }],
        "sessions": [{
            "session_id": str(uuid.uuid4()), "package": TIKTOK, "is_fast_app": True, "is_game": False,
            "start_ts": f"{day}T10:00:00+02:00", "end_ts": f"{day}T10:15:00+02:00", "duration_sec": 900,
            "scroll_count": 380, "scroll_per_min": 25.3, "app_switches_15min": 2, "fast_ratio_60min": 0.75,
            "unlocks_60min": 1, "minutes_since_wake": None, "hour_of_day": 10, "day_of_week": 2, "is_night": False,
            "opened_from_notification": False, "app_version": "6.5.0",
        }],
        "daily_usage": [{
            "date": day, "wake_ts": f"{day}T07:30:00+02:00", "wake_source": "detected", "sleep_ts": None,
            "total_screen_min": 20, "fast_content_min": 15, "gaming_min": 0, "pickups": 1, "night_use_min": 0,
            "bypass_count": 0, "limit_reached_at": None,
        }],
        "lock_events": [{
            "id": str(uuid.uuid4()), "ts": f"{day}T10:15:00+02:00", "package": TIKTOK,
            "reason": "limit_reached", "action": "blocked",
        }],
        "suggestion_responses": [],
    }


def test_sync_from_the_tracking_service(client):
    h = register_like_the_app(client)
    client.get("/api/v1/plan/today", headers=h, params={"date": TODAY})
    r = client.post("/api/v1/sync", headers=h, json=kotlin_sync_body(TODAY))
    assert r.status_code == 200
    body = r.json()
    assert body["rejected"] == []
    assert body["accepted"] == {"phone_sessions": 1, "sessions": 1, "daily_usage": 1, "surveys": 0,
                                "lock_events": 1, "suggestion_responses": 0, "challenge_done": 0}
    assert_types(body["today"], {"focus_score": int, "focus_level": str, "estimated_by": str})
    assert type(body["plan_changed"]) is bool


def test_survey_and_challenge_from_dart(client):
    h = register_like_the_app(client)
    client.get("/api/v1/plan/today", headers=h, params={"date": TODAY})
    r = client.post("/api/v1/sync", headers=h, json={"surveys": [{
        "survey_id": str(uuid.uuid4()), "date": TODAY, "trigger": "evening", "shown_ts": f"{TODAY}T21:30:00.000",
        "answered_ts": None, "app1_pkg": TIKTOK, "app1_minutes": 40, "app1_rating": None,
        "app2_pkg": None, "app2_minutes": None, "app2_rating": None, "q_app_helpful": "a_bit",
    }]}).json()
    assert r["accepted"]["surveys"] == 1 and r["rejected"] == []
    for done in (True, False):
        r = client.post("/api/v1/sync", headers=h, json={
            "challenge_done": [{"date": TODAY, "done_at": f"{TODAY}T18:00:00.000", "done": done}]}).json()
        assert r["accepted"]["challenge_done"] == 1
        item = client.get("/api/v1/challenges/history", headers=h, params={"days": 7}).json()["items"][0]
        assert_types(item, {"date": str, "code": str, "title": str, "description": str, "duration_min": WHOLE_OR_NONE, "done": bool})
        assert item["done"] is done


def test_dashboard(client):
    h = register_like_the_app(client)
    client.get("/api/v1/plan/today", headers=h, params={"date": TODAY})
    r = client.get("/api/v1/dashboard", headers=h, params={"days": 7}).json()
    assert_types(r, {"days": list, "three_day_avg": WHOLE_OR_NONE, "points_to_healthy": int})
    assert_types(r["days"][-1], {"date": str, "focus_score": int, "fast_content_min": int, "gaming_min": int,
                                 "limit_min": WHOLE_OR_NONE, "tasks_done": int, "tasks_planned": int})
    assert r["days"][-1]["date"] == TODAY  # the app labels the last one "Today"


def test_tasks_and_smart_order(client):
    h = register_like_the_app(client)
    task = {"id": str(uuid.uuid4()), "date": TODAY, "title": "Report", "duration_min": 60, "priority": "high",
            "start_time": None, "sort_order": 0, "status": "pending", "source": "manual"}
    assert client.post("/api/v1/tasks", headers=h, json=task).status_code == 201
    # The app sends every edit as the same POST.
    r = client.post("/api/v1/tasks", headers=h, json=task | {"status": "done", "start_time": "09:05", "source": "smart"})
    assert r.status_code == 200
    assert_types(r.json(), {"id": str, "date": str, "title": str, "duration_min": int, "priority": str,
                            "start_time": str, "sort_order": int, "status": str, "source": str})
    assert r.json()["start_time"] == "09:05"

    r = client.post("/api/v1/tasks/smart-order", headers=h, json={
        "date": TODAY, "wake_time": "07:30", "sleep_time": "23:30", "task_ids": [task["id"]]}).json()
    assert r["source"] == "smart" and r["unscheduled"] == []
    assert r["schedule"] == [{"task_id": task["id"], "start_time": "08:00", "end_time": "09:00", "order": 1}]
    r = client.delete(f"/api/v1/tasks/{task['id']}", headers=h)
    assert r.status_code == 204 and r.content == b""


def test_pending_suggestion_for_the_notification(client):
    h = register_like_the_app(client)
    instagram = "com.instagram.android"
    start = date.today() - timedelta(days=2)
    for i in range(2):
        day = (start + timedelta(days=i)).isoformat()
        client.get("/api/v1/plan/today", headers=h, params={"date": day})
        body = kotlin_sync_body(day)
        body["sessions"][0] |= {"package": instagram, "is_fast_app": False, "duration_sec": 4200}
        client.post("/api/v1/sync", headers=h, json=body)
    client.get("/api/v1/plan/today", headers=h, params={"date": TODAY})
    items = client.get("/api/v1/suggestions/pending", headers=h).json()["items"]
    assert [(i["kind"], i["package"], i["minutes_today"]) for i in items] == [("add_app", instagram, 70)]
    assert type(items[0]["id"]) is int  # Kotlin reads getInt("id")
    # Receivers.kt answers with the same id.
    r = client.post("/api/v1/sync", headers=h, json={"suggestion_responses": [{"suggestion_id": items[0]["id"], "response": "added"}]}).json()
    assert r["accepted"]["suggestion_responses"] == 1
    assert client.get("/api/v1/suggestions/pending", headers=h).json() == {"items": []}
