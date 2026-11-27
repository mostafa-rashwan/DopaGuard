# DopaGuard API (FastAPI)

The server decides, the phone enforces (file 03). Python 3.12 + FastAPI + SQLAlchemy.
SQLite by default (one file, nothing to install). MySQL should work by changing `DATABASE_URL`, but it has not been tested.

## Run

```bash
cd Backend
python -m venv .venv                       # once
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\uvicorn app.main:app --host 0.0.0.0 --port 8000
```

- Docs + try every endpoint: <http://localhost:8000/docs>
- Base URL for the app: `http://<pc-ip>:8000/api/v1` on the same Wi-Fi, or the tunnel URL
  (`cloudflared tunnel --url http://localhost:8000` / ngrok) → build the app with `--dart-define=API_URL=<that URL>/api/v1`.
- Tests: `.venv\Scripts\python -m pytest -q` (the worked examples of file 04, every endpoint, the app's requests, and what a second device may not do).
- ML export: `.venv\Scripts\python scripts\export.py --from 2026-11-01 --out exports` → CSVs with file 01 columns.
  Device ids are replaced by a hash, because the real id gives access to that person's data.

Settings go in `.env` (see `.env.example`): `DATABASE_URL`, `MODEL_PATH`, `S_REF`. All are optional.

The server uses its own clock for "today" and for the 24 hours before Focus Mode ends. On a host that runs in UTC,
set the environment variable `TZ` to the users' time zone, for example `TZ=Africa/Cairo` (Linux and macOS only).

The ML model is `../ML/final_model.joblib` (the ML team's file, used as is). `app/services/ml_model.py`
copies `add_features` / `predict_blend` from their notebook, so a screen session is scored exactly like in training.

## Structure

```
app/
├── main.py            # FastAPI app, error format, creates tables + seeds challenges
├── config.py          # env + every constant of file 04 §12
├── models.py          # the 10 tables of file 02
├── schemas.py         # request bodies (pydantic) of file 03
├── deps.py / errors.py# X-Device-Id auth · {"error": {code, message, fields}}
├── routers/           # plan (health, plan/today, dashboard, suggestions) · devices · sync · tasks
└── services/
    ├── rules.py       # rule score, daily score, Focus Score, tapering, gaming split, Smart order (pure, tested)
    ├── ml_model.py    # loads ML/final_model.joblib + the notebook's add_features / predict_blend
    ├── scoring.py     # rule score for per-app sessions, ML probability for phone sessions
    └── planner.py     # closes yesterday + builds today's plan: baseline, tapering, reward,
                       # Focus Mode auto-add, app/gamer suggestions, challenge rotation, weak labels
scripts/export.py      # CSV export for the ML team
tests/                 # pytest
```

## Endpoints (file 03)

| # | Method | Path |
|---|---|---|
| 1 | GET | `/health` |
| 2 | POST | `/devices/register` (201 new · 200 existing) |
| 3 | GET / PATCH | `/devices/me` (Focus Mode rules enforced) |
| 4 | DELETE | `/devices/me` |
| 5 | GET | `/plan/today?date=&wake_ts=` (closes yesterday on the first call of the day) |
| 6 | POST | `/sync` (idempotent, every row accepted or `rejected` on its own) |
| 7 | GET | `/dashboard?days=7` |
| 8 | GET / POST / PATCH / DELETE | `/tasks`, `/tasks/{id}` (priority `high/medium/low`, status `todo/done/skipped`) |
| 9 | POST | `/tasks/smart-order` |
| 10 | GET | `/suggestions/pending` |
| + | GET | `/challenges/history?days=7` |

## Rules worth knowing

- **Sync:** the phone repeats a batch until it gets a 2xx, so one bad row never fails the request. It is listed in
  `rejected` with its id and reason.
- **Old data:** the phone counts from its last 26 hours of events and uploads yesterday again with parts missing. So a day's
  counters only go up, and a stored session of a closed day is final. New sessions for a closed day do count, and its score is
  calculated again. The limit already given for today never changes.
- **Access:** `X-Device-Id` is the only credential. Every query is limited to that device, and ids of another device's rows are
  refused. `DELETE /devices/me` empties every table that has a `device_id`.
- **Errors:** always `{"error": {code, message, fields}}`. 401 unknown device (the app registers again), 404, 409 two requests
  changed the same rows, 422 invalid input, 500.

## Differences from file 03 (written for Laravel)

- Python instead of Laravel; the ML model file is loaded directly (**no m2cgen / PHP**).
- `/sync` also takes `phone_sessions` (screen on → off, the 17 inputs of the ML model). The Focus Score uses
  their rabbit-hole probability, weighted by the time spent in limited apps; without it, the rule score.
- No "raise today's limit": the limit is fixed by the rules.
- `lock_events.reason`: the phone's `limit_reached` is stored as `daily_limit` (file 02 name).
- `GET /tasks` returns `{ "items": [...] }`.
- See `DECISIONS.md` for what's still open and who decides it.
