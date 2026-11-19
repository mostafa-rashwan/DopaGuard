"""scripts/export.py: the CSVs that leave the server for training."""
import csv
import subprocess
import sys
from datetime import date
from pathlib import Path

from tests.test_api import register, session
from tests.test_ml_model import phone_session
from tests.test_ownership import survey, sync

BACKEND = Path(__file__).resolve().parent.parent
TODAY = date.today()


def export(out: Path) -> dict[str, list[dict]]:
    # A separate process like the real command. It inherits DATABASE_URL from conftest.py.
    subprocess.run([sys.executable, str(BACKEND / "scripts" / "export.py"), "--from", TODAY.isoformat(), "--out", str(out)],
                   check=True, cwd=out, capture_output=True)
    return {f.stem: list(csv.DictReader(f.open(encoding="utf-8"))) for f in out.glob("*.csv")}


def test_export_groups_by_device_without_giving_away_its_id(client, tmp_path):
    ids = []
    for _ in range(2):
        device_id, h = register(client)
        ids.append(device_id)
        client.get("/api/v1/plan/today", headers=h, params={"date": TODAY.isoformat()})
        sync(client, h, sessions=[session(TODAY), session(TODAY, hour=9)], phone_sessions=[phone_session(TODAY)],
             surveys=[survey()], daily_usage=[{"date": TODAY.isoformat(), "fast_content_min": 30}])

    tables = export(tmp_path)
    assert {name: len(rows) for name, rows in tables.items()} == {
        "sessions": 4, "phone_sessions": 2, "daily_usage": 2, "daily_plans": 2, "daily_surveys": 2}
    # Whoever has the device id can read and delete that person's data through the API.
    everything = "".join(f.read_text(encoding="utf-8") for f in tmp_path.glob("*.csv"))
    assert not any(device_id in everything for device_id in ids)
    # Training splits by person, so each device keeps one name across the files.
    names = [{row["device_id"] for row in rows} for rows in tables.values()]
    assert len(names[0]) == 2 and all(n == names[0] for n in names)
    assert tables["sessions"][0]["is_fast_app"] == "1"
