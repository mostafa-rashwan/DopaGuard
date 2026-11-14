"""Request bodies (file 03). Responses are plain dicts shaped exactly like the contract."""
from datetime import date, datetime, time
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator


def naive(dt: datetime | None) -> datetime | None:
    """Keep the phone's wall-clock time, drop the offset (all of one device's data shares it)."""
    return dt.replace(tzinfo=None) if dt and dt.tzinfo else dt


# Limits of the database columns: a value past them is an error in MySQL, and SQLite fails above 64 bits.
MAX_INT = 2_147_483_647
RowId = Annotated[str, Field(min_length=1, max_length=36)]
Package = Annotated[str, Field(max_length=200)]
Count = Annotated[int, Field(ge=0, le=MAX_INT)]
Amount = Annotated[float, Field(ge=0, le=MAX_INT)]
Ratio = Annotated[float, Field(ge=0, le=1)]
LocalTime = Annotated[datetime, AfterValidator(naive)]
Packages = Annotated[list[Package], Field(max_length=1000)]


def _random_uuid(v: str) -> str:
    if UUID(v).version != 4:
        raise ValueError("Must be a random (version 4) UUID")
    return v


def _not_null(*fields: str):
    """For PATCH bodies: leaving the field out means "keep it", but null has no meaning for these."""
    def check(v):
        if v is None:
            raise ValueError("Can't be null")
        return v
    return field_validator(*fields, mode="before")(check)


class _In(BaseModel):
    model_config = ConfigDict(extra="ignore")


class RegisterIn(_In):
    # The id is also the credential (X-Device-Id), so it must be impossible to guess. The app sends Uuid().v4().
    device_id: Annotated[str, Field(min_length=36, max_length=36), AfterValidator(_random_uuid)]
    app_version: str | None = Field(None, max_length=20)
    consent_at: LocalTime | None = None
    tracked_packages: Packages = []
    wake_mode: Literal["auto", "fixed"] = "auto"
    wake_fixed: time | None = None
    sleep_fixed: time | None = None


class DevicePatch(_In):
    tracked_packages: Packages | None = None
    auto_added_packages: Packages | None = None
    trusted_packages: Packages | None = None
    focus_mode: bool | None = None
    gaming_mode_next: bool | None = None
    wake_mode: Literal["auto", "fixed"] | None = None
    wake_fixed: time | None = None
    sleep_fixed: time | None = None
    theme: Literal["light", "dark", "system"] | None = None

    _nulls = _not_null("tracked_packages", "auto_added_packages", "trusted_packages",
                       "focus_mode", "gaming_mode_next", "wake_mode", "theme")


class SessionIn(_In):
    session_id: RowId
    package: Package
    is_fast_app: bool = False
    is_game: bool = False
    start_ts: LocalTime
    end_ts: LocalTime
    duration_sec: Count
    scroll_count: Count = 0
    scroll_per_min: Amount = 0
    app_switches_15min: Count = 0
    fast_ratio_60min: Ratio = 0
    unlocks_60min: Count = 0
    minutes_since_wake: Count | None = None
    hour_of_day: int = Field(ge=0, le=23)
    day_of_week: int = Field(ge=0, le=6)
    is_night: bool = False
    opened_from_notification: bool = False
    app_version: str | None = Field(None, max_length=20)


class PhoneSessionIn(_In):
    """Screen session (unlock → screen off) with the 17 inputs of the ML model."""
    id: RowId
    start_ts: LocalTime
    end_ts: LocalTime
    limited_sec: Count = 0
    duration_sec: Amount
    click_per_min: Amount = 0
    scroll_per_min: Amount = 0
    social_media_ratio: Ratio = 0
    visual_entertainment_ratio: Ratio = 0
    communication_ratio: Ratio = 0
    gaming_ratio: Ratio = 0
    internet_ratio: Ratio = 0
    app_switches_session: Count = 0
    time_since_last_session_sec: Amount | None = None
    glances_since_last_session: Count = 0
    hour_of_day: int = Field(ge=0, le=23)
    is_night: int = Field(0, ge=0, le=1)
    weekday: int = Field(ge=0, le=6)
    sessions_last_1h: Count = 0
    notif_posted: Count = 0
    app_opened_after_notif: Count = 0


class DailyUsageIn(_In):
    date: date
    wake_ts: LocalTime | None = None
    wake_source: Literal["detected", "confirmed", "user", "manual"] | None = None
    sleep_ts: LocalTime | None = None
    total_screen_min: Count = 0
    fast_content_min: Count = 0
    gaming_min: Count = 0
    pickups: Count = 0
    night_use_min: Count = 0
    bypass_count: Count = 0
    limit_reached_at: LocalTime | None = None


Rating = Literal["useful", "mixed", "wasted"]


class SurveyIn(_In):
    survey_id: RowId
    date: date
    trigger: Literal["limit_reached", "evening"]
    shown_ts: LocalTime | None = None
    answered_ts: LocalTime | None = None
    app1_pkg: Package | None = None
    app1_minutes: Count | None = None
    app1_rating: Rating | None = None
    app2_pkg: Package | None = None
    app2_minutes: Count | None = None
    app2_rating: Rating | None = None
    q_app_helpful: Literal["yes", "a_bit", "no"] | None = None


def _daily_limit(reason: str) -> str:
    """The phone sends limit_reached; file 02 calls it daily_limit."""
    return "daily_limit" if reason == "limit_reached" else reason


class LockEventIn(_In):
    id: RowId
    ts: LocalTime
    package: Package
    reason: Annotated[str, Field(max_length=30), AfterValidator(_daily_limit)]
    action: str = Field(max_length=30)


class SuggestionResponseIn(_In):
    suggestion_id: Count
    response: Literal["added", "dismissed", "trusted", "accepted"]


class ChallengeDoneIn(_In):
    date: date
    done_at: LocalTime | None = None
    done: bool = True


# The rows stay raw here: routers/sync.py checks them one by one with the schemas above.
Rows = Annotated[list[Any], Field(max_length=500)]


class SyncIn(_In):
    sessions: Rows = []
    phone_sessions: Rows = []
    daily_usage: Rows = []
    surveys: Rows = []
    lock_events: Rows = []
    suggestion_responses: Rows = []
    challenge_done: Rows = []


Priority = Literal["high", "medium", "low", 1, 2, 3]
SortOrder = Annotated[int, Field(ge=-MAX_INT, le=MAX_INT)]
PRIORITY_TO_INT = {"high": 1, "medium": 2, "low": 3}
INT_TO_PRIORITY = {v: k for k, v in PRIORITY_TO_INT.items()}


class TaskIn(_In):
    id: RowId
    date: date
    title: str = Field(min_length=1, max_length=200)
    duration_min: int = Field(30, ge=1, le=24 * 60)
    priority: Priority = "medium"
    start_time: time | None = None
    sort_order: SortOrder = 0
    status: Literal["todo", "pending", "done", "skipped"] = "todo"
    source: Literal["manual", "smart", "rule"] = "manual"


class TaskPatch(_In):
    title: str | None = Field(None, min_length=1, max_length=200)
    duration_min: int | None = Field(None, ge=1, le=24 * 60)
    priority: Priority | None = None
    start_time: time | None = None
    sort_order: SortOrder | None = None
    status: Literal["todo", "pending", "done", "skipped"] | None = None
    source: Literal["manual", "smart", "rule"] | None = None

    _nulls = _not_null("title", "duration_min", "priority", "sort_order", "status", "source")


class SmartOrderIn(_In):
    date: date
    wake_time: time = time(7, 30)
    sleep_time: time = time(23, 30)
    task_ids: list[RowId] = Field(max_length=500)
