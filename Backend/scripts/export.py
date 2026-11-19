"""ML data export (file 02 §2): one CSV per table, with file 01 columns.

`device_id` is replaced by a hash: the real one is the key to that person's data in the API.

Usage:  .venv\\Scripts\\python scripts\\export.py --from 2026-11-01 --out exports
"""
import argparse
import csv
import hashlib
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.models import AppSession, DailyPlan, DailySurvey, DailyUsage, PhoneSession  # noqa: E402

SESSION_COLS = [
    "session_id", "device_id", "package", "is_fast_app", "is_game", "start_ts", "end_ts", "duration_sec",
    "scroll_count", "scroll_per_min", "app_switches_15min", "fast_ratio_60min", "unlocks_60min",
    "minutes_since_wake", "hour_of_day", "day_of_week", "is_night", "opened_from_notification",
    "rule_score", "model_score", "label", "label_source", "app_version",
]


def _v(row, column: str):
    x = getattr(row, column)
    if column == "device_id":
        return hashlib.sha256(x.encode()).hexdigest()[:16]
    if isinstance(x, bool):
        return int(x)
    if x is None:
        return ""
    return x.isoformat() if hasattr(x, "isoformat") else x


def _write(path: Path, columns: dict[str, str], rows) -> None:
    """columns: name in the CSV → attribute of the row."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(columns)
        for row in rows:
            w.writerow([_v(row, attr) for attr in columns.values()])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="since", type=date.fromisoformat, default=date(2000, 1, 1))
    ap.add_argument("--out", default="exports")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        _write(out / "sessions.csv", {c: "id" if c == "session_id" else c for c in SESSION_COLS},
               db.scalars(select(AppSession).where(AppSession.day >= a.since).order_by(AppSession.start_ts)))
        _write(out / "phone_sessions.csv", {c.name: c.name for c in PhoneSession.__table__.columns},
               db.scalars(select(PhoneSession).where(PhoneSession.day >= a.since).order_by(PhoneSession.start_ts)))
        for model in (DailyUsage, DailyPlan, DailySurvey):
            _write(out / f"{model.__tablename__}.csv", {c.name: c.name for c in model.__table__.columns},
                   db.scalars(select(model).where(model.date >= a.since)))
    print(f"Wrote CSVs to {out.resolve()}")


if __name__ == "__main__":
    main()
