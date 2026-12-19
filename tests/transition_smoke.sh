#!/usr/bin/env bash
# Run only after the matching disposable legacy Compose smoke test.
set -euo pipefail
mode=$1
old=$COMPOSE_FILE
docker compose down
export COMPOSE_FILE=compose.yaml
if [[ $mode == classic ]]; then
  docker compose build --build-arg VCS_REVISION="$GITHUB_SHA" --build-arg VCS_DIRTY=false kira-task-force
fi
mkdir -p data/checks
bash scripts/transition.sh "$mode" snapshot "data/checks/$mode"
docker compose up -d --no-build
PYTHONPATH=tests python - <<'PY'
import optional_smoke as test
test.ready(8100)
assert not test.get()["authorized"]
PY
docker compose down
bash scripts/transition.sh "$mode" compare "data/checks/$mode"
export COMPOSE_FILE=$old
docker compose up -d --no-build
PYTHONPATH=tests python - <<'PY'
import os
from compose_smoke import ready, call
for port in (8100, 8101, 8102, 8103, 8104) if "governance" in os.environ["COMPOSE_FILE"] else (8100, 8101, 8102):
    ready(port)
assert any(row["quarantined"] for row in call(8100, os.environ["CORE_ADMIN_TOKEN"], "GET", "/instances"))
PY
docker compose down
