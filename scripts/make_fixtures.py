"""F3: write fixture files with exactly the API's shapes, from a real engine run.
The dashboard uses them when VITE_USE_FIXTURES=true (no backend needed).

python scripts/make_fixtures.py            (run from the repo root or frontend/)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from api.main import app  # noqa: E402

c = TestClient(app)
c.post("/run/reset", json={"seed": 42, "mode": "rules", "scenario": "earthquake_day3"})
for _ in range(9):
    c.post("/day/next")

out = {
    "run": c.get("/run").json(),
    "state": c.get("/state").json(),
    "town": c.get("/town").json(),
    "metrics": c.get("/metrics").json(),
    "history": c.get("/history").json(),
    "events": c.get("/events?limit=600").json(),
    "ledger": c.get("/ledger?limit=400").json(),
    "requests": c.get("/requests").json(),
    "agents": {str(i): c.get(f"/agents/{i}").json() for i in range(1, 21)},
}
dest = ROOT / "frontend" / "src" / "api" / "fixtures.json"
dest.write_text(json.dumps(out), encoding="utf-8")
print(f"wrote {dest} ({dest.stat().st_size // 1024} KB)")
