"""Write the FastAPI OpenAPI schema to a file (used by `npm run gen:types`, task S4/F2)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.main import app  # noqa: E402

out = sys.argv[1] if len(sys.argv) > 1 else "openapi.json"
Path(out).write_text(json.dumps(app.openapi(), indent=2), encoding="utf-8")
print(f"wrote {out}")
