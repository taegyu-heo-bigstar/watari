"""Entrypoint used exclusively by fixed-spec optional containers."""
import json
import os
import sys
from pathlib import Path

import uvicorn

if __name__ == "__main__":
    role = sys.argv[1]
    if role not in {"light", "mikami", "ryuzaki", "matsuda"}:
        raise SystemExit("unknown role")
    config = Path("/run/watari-role.json")
    os.environ.update(json.loads(config.read_text()))
    config.unlink()
    uvicorn.run(role + ".main:app", host="0.0.0.0", port=8000, access_log=False)
