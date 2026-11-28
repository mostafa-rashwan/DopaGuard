# DopaGuard

An Android app for people who lose hours to endless feeds. It watches how you use your phone for three days, then sets a daily limit for the apps you chose and lowers it a little at a time. A machine learning model estimates how likely each phone session was a "rabbit hole": scrolling that went on longer than you meant.

It is a university course project. The Focus Score describes phone usage patterns. It is not a medical or psychological assessment.

<p>
  <img src="UI/Screens/06%20Dashboard%20normal%20%C2%B7%20Light.png" width="200" alt="Dashboard with the Focus Score, today's limit and the weekly chart">
  <img src="UI/Screens/08%20Lock%20morning%20%C2%B7%20Light.png" width="200" alt="Morning Lock asking for three tasks before the apps open">
  <img src="UI/Screens/07%20Tasks%20timeline%20%C2%B7%20Light.png" width="200" alt="Tasks laid out over the day by Smart order">
</p>

These are the design screens from `UI/`, not photos of a running phone.

## What it does

- **Days 1 to 3:** counts usage and shows it. No limits and no locks.
- **From day 4:** gives a daily limit for all chosen apps together, starting from your own average. The limit goes down 5 to 15% after a day with a low Focus Score, stays the same after a healthy one, and never goes below 30 minutes. It goes down more slowly when you struggle, and three good days in a row give 5% back.
- **Morning Lock:** the chosen apps open after you write three tasks, or after three hours.
- **Tasks:** Smart order places them between your wake and sleep times with fixed rules.
- **Also:** daily challenges, a stricter Focus Mode, a Gaming Mode that keeps a quarter of the time for other apps, and a short evening survey.

The app sends package names, times, and counts of scrolls, taps, unlocks and notifications. It also sends the tasks you write and your survey answers. It does not send screen content or messages.

## How it is built

```
Flutter + Kotlin app  -- HTTPS /api/v1 -->  FastAPI server  -- joblib -->  ML/final_model.joblib
tracks, locks, syncs  <-- plan, scores ---  SQLite, rules
every 30 minutes
```

The server decides and the phone enforces. The phone keeps the last plan, so locks work offline, and uploads its queue when the server is back.

| Folder | Content |
| --- | --- |
| [`Backend/`](Backend/) | REST API: stores the data, scores sessions, builds each day's plan. Python 3.12, FastAPI, SQLAlchemy, SQLite |
| [`ML/`](ML/) | Dataset, training notebooks and the trained model |
| [`Flutter/`](Flutter/) | The Android app: Flutter screens, Kotlin tracking and locks |
| [`UI/`](UI/) | Screen designs and design system |

A day's score comes from two parts: 60% is the session risk, weighted by the time spent in the chosen apps, and 40% is the total time in them (three hours or more counts as the maximum). The Focus Score is 100 minus that. Session risk is the model's probability. If the model file is missing, a rule-based score is used.

## Run the server

Needs Python 3.12.

```powershell
cd Backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --port 8000
```

On macOS or Linux, activate with `source .venv/bin/activate`. Then open <http://localhost:8000/docs> to try the endpoints. The database file is created on the first start.

Run the tests from `Backend/`:

```powershell
python -m pytest -q
```

Settings, endpoints and the CSV export are described in [`Backend/README.md`](Backend/README.md).

## Run the app

Needs the Flutter SDK (Dart 3.13.7 or newer) and an Android phone or emulator.

```powershell
cd Flutter
flutter pub get
flutter run --dart-define=API_URL=https://<your-server>/api/v1
```

Without `API_URL` the app uses the address in `app_config.dart`, which is the team's original deployment. Android blocks plain HTTP, so a server on your computer needs an HTTPS tunnel such as `cloudflared tunnel --url http://localhost:8000`. On Android 13 and newer, turn on App info → ⋮ → Allow restricted settings before granting the Accessibility permission. More in [`Flutter/README.md`](Flutter/README.md).

## The model

A calibrated average of logistic regression, extra trees and LightGBM. It was trained on 1,647 labelled sessions from 21 people, split by person so that nobody is in both training and test data. The sessions come from the study by Terzimehić et al., [A Mixed-Method Exploration into the Mobile Phone Rabbit Hole](https://doi.org/10.1145/3604241) (MobileHCI 2023).

| Evaluation of the shipped settings | ROC-AUC | F1 (rabbit hole) | Accuracy |
| --- | --- | --- | --- |
| Held-out test: 3 people, 170 sessions | 0.82 | 0.60 | 75% |
| 7-fold by person over all 21 people | 0.67 | 0.47 | 72% |

Read the second row as the realistic one. It was computed for this README with the notebook's own functions; the notebook only prints the first. One person provides 157 of the 170 test sessions, so the first row mostly describes that person. Always answering "not a rabbit hole" would be right 71% of the time on the test set and 74% overall. The signal is there, but it is weak.

## Limits

- The training data was recorded in 2022 and contains no sessions from this app's users. Phone sessions are measured slightly differently from the study.
- The device id, a random UUID, is the only credential. There are no accounts, so whoever has the id can read that device's data.
- All timestamps are the phone's local time. On a Linux host, set `TZ` to the users' time zone, for example `TZ=Africa/Cairo`.
- The server has been tested with SQLite only.
- The app was not rebuilt after the latest server changes. `Backend/tests/test_app_contract.py` checks the requests and responses that its code uses.

## Team

- **[Mostafa Rashwan](https://github.com/mostafa-rashwan):** machine learning and backend
- **[Farouk Ahmed](https://github.com/faroukahmed2005):** Flutter and Kotlin app

Farouk joined the parts together and published the first version in [faroukahmed2005/DopaGuard](https://github.com/faroukahmed2005/DopaGuard). This repository continues the backend work. The app in `Flutter/` is his code, unchanged.
