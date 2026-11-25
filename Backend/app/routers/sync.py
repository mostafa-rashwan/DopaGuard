"""Endpoint 6: one upload for everything the phone collected (idempotent: same ids twice = no duplicates).

Every row is checked and saved on its own. A bad one is listed in `rejected` and the rest still go in:
the phone sends the same batch again until it gets a 2xx, so one bad row must not fail the request.
"""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Rules as R
from ..db import get_db
from ..deps import current_device
from ..models import (AppSession, AppSuggestion, DailyChallenge, DailyPlan, DailySurvey, DailyUsage, Device, LockEvent,
                      PhoneSession)
from ..schemas import (ChallengeDoneIn, DailyUsageIn, LockEventIn, PhoneSessionIn, SessionIn, SuggestionResponseIn,
                       SurveyIn, SyncIn)
from ..services import rules
from ..services.planner import day_of, day_scores, device_today, locked_packages, refresh_days
from ..services.scoring import estimated_by, score_phone_sessions, score_sessions

router = APIRouter(tags=["sync"])


class RowRejected(Exception):
    """The row is well formed but can't be stored. The message goes to the phone."""


# --- one function per kind of row: store it and return the database row -------------------------

def _own_row(db: Session, d: Device, model, row_id: str):
    """The stored row with this id, or None if the id is new. Ids of other devices are refused."""
    row = db.get(model, row_id)
    if row and row.device_id != d.id:
        raise RowRejected("id belongs to another device")
    return row


def _row_of_day(db: Session, d: Device, model, day: date):
    return db.scalars(select(model).where(model.device_id == d.id, model.date == day)).first()


def _set(row, values: dict):
    for k, v in values.items():
        setattr(row, k, v)
    return row


def _is_final(db: Session, d: Device, row) -> bool:
    """A session that is already stored for a closed day. The phone counts from its last 26 hours of
    events, so it sends old sessions again without what happened just before them."""
    if row is None:
        return False
    plan = _row_of_day(db, d, DailyPlan, row.day)
    return plan is not None and plan.closed


def save_usage(db: Session, d: Device, u: DailyUsageIn) -> DailyUsage:
    row = _row_of_day(db, d, DailyUsage, u.date)
    values = u.model_dump()
    if row is None:
        return DailyUsage(device_id=d.id, **values)
    # For the same reason yesterday is uploaded again with fewer and fewer minutes. A day's counters only go up.
    for counter in ("total_screen_min", "fast_content_min", "gaming_min", "pickups", "night_use_min", "bypass_count"):
        values[counter] = max(values[counter], getattr(row, counter))
    return _set(row, values)


def save_session(db: Session, d: Device, s: SessionIn) -> AppSession:
    if s.end_ts < s.start_ts:
        raise RowRejected("end_ts before start_ts")
    row = _own_row(db, d, AppSession, s.session_id)
    if _is_final(db, d, row):
        return row
    row = row or AppSession(id=s.session_id, device_id=d.id)
    row.day = day_of(db, d.id, s.start_ts)
    return _set(row, s.model_dump(exclude={"session_id"}))


def save_phone_session(db: Session, d: Device, p: PhoneSessionIn) -> PhoneSession:
    if p.end_ts < p.start_ts:
        raise RowRejected("end_ts before start_ts")
    row = _own_row(db, d, PhoneSession, p.id)
    if _is_final(db, d, row):
        return row
    row = row or PhoneSession(id=p.id, device_id=d.id)
    row.day = day_of(db, d.id, p.start_ts)
    return _set(row, p.model_dump(exclude={"id"}))


def save_survey(db: Session, d: Device, s: SurveyIn) -> DailySurvey:
    """One survey per day: a second one for the same date replaces the answers."""
    row = (_row_of_day(db, d, DailySurvey, s.date) or _own_row(db, d, DailySurvey, s.survey_id)
           or DailySurvey(id=s.survey_id, device_id=d.id))
    return _set(row, s.model_dump(exclude={"survey_id"}))


def save_lock_event(db: Session, d: Device, e: LockEventIn) -> LockEvent:
    return _own_row(db, d, LockEvent, e.id) or LockEvent(device_id=d.id, **e.model_dump())


def save_suggestion_response(db: Session, d: Device, r: SuggestionResponseIn) -> AppSuggestion:
    sug = db.get(AppSuggestion, r.suggestion_id)
    if sug is None or sug.device_id != d.id:
        raise RowRejected("unknown suggestion")
    sug.response = r.response
    if r.response == "dismissed":
        days = R.GAMER_SUGGEST_SNOOZE_DAYS if sug.kind == "gaming_mode" else R.SUGGEST_SNOOZE_DAYS
        sug.snooze_until = datetime.now() + timedelta(days=days)
    elif r.response == "added" and sug.package:
        d.tracked_packages = list(dict.fromkeys([*(d.tracked_packages or []), sug.package]))
    elif r.response == "trusted" and sug.package:
        d.trusted_packages = list(dict.fromkeys([*(d.trusted_packages or []), sug.package]))
        d.tracked_packages = [p for p in d.tracked_packages or [] if p != sug.package]
        d.auto_added_packages = [p for p in d.auto_added_packages or [] if p != sug.package]
    elif r.response == "accepted" and sug.kind == "gaming_mode":
        d.gaming_mode_next = True
    return sug


def save_challenge_done(db: Session, d: Device, c: ChallengeDoneIn) -> DailyChallenge:
    row = _row_of_day(db, d, DailyChallenge, c.date)
    if row is None:
        raise RowRejected("no challenge that day")
    row.done, row.done_at = c.done, c.done_at if c.done else None
    return row


# (list in the body, row schema, the field that identifies a row, how to store it).
# daily_usage goes first: its wake_ts decides which day each session belongs to.
KINDS = [
    ("daily_usage", DailyUsageIn, "date", save_usage),
    ("sessions", SessionIn, "session_id", save_session),
    ("phone_sessions", PhoneSessionIn, "id", save_phone_session),
    ("surveys", SurveyIn, "survey_id", save_survey),
    ("lock_events", LockEventIn, "id", save_lock_event),
    ("suggestion_responses", SuggestionResponseIn, "suggestion_id", save_suggestion_response),
    ("challenge_done", ChallengeDoneIn, "date", save_challenge_done),
]


def _reason(e: ValidationError) -> str:
    first = e.errors()[0]
    field = ".".join(str(p) for p in first["loc"])
    return f"{field}: {first['msg']}" if field else first["msg"]


@router.post("/sync")
def sync(body: SyncIn, d: Device = Depends(current_device), db: Session = Depends(get_db)):
    saved: dict[str, list] = {kind: [] for kind, *_ in KINDS}
    rejected: list[dict] = []
    for kind, schema, id_field, save in KINDS:
        for raw in getattr(body, kind):
            try:
                row = save(db, d, schema.model_validate(raw))
            except (ValidationError, RowRejected) as e:
                rejected.append({
                    "type": kind,
                    "id": raw.get(id_field) if isinstance(raw, dict) else None,
                    "reason": _reason(e) if isinstance(e, ValidationError) else str(e),
                })
                continue
            db.add(row)
            db.flush()  # so the same id later in this batch finds this row
            saved[kind].append(row)

    score_sessions(saved["sessions"])
    score_phone_sessions(saved["phone_sessions"])
    db.flush()
    days = {row.day for row in saved["sessions"] + saved["phone_sessions"]}
    days |= {row.date for row in saved["daily_usage"] + saved["surveys"]}
    refresh_days(db, d.id, days)
    db.flush()

    # Keep today's plan in line with the device's app lists.
    today = device_today(db, d.id)
    plan = _row_of_day(db, d, DailyPlan, today)
    plan_changed = plan is None or plan.locked_packages != locked_packages(d)
    if plan and plan_changed:
        plan.locked_packages = locked_packages(d)

    _, focus = day_scores(db, d.id, today)
    db.commit()
    return {
        "accepted": {kind: len(rows) for kind, rows in saved.items()},
        "rejected": rejected,
        "today": {"focus_score": focus, "focus_level": rules.focus_level(focus), "estimated_by": estimated_by()},
        "plan_changed": plan_changed,
    }
