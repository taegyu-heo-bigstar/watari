#!/usr/bin/env bash
# Local Linux Docker only. Existing external networks must meet the same policy.
set -euo pipefail
cd "$(dirname "$0")/.."
if ! docker network inspect watari-media >/dev/null 2>&1; then
  docker network create --internal --driver bridge --label watari.security_isolatable=true watari-media >/dev/null ||
    docker network inspect watari-media >/dev/null
fi
policy=$(docker network inspect --format '{{.Name}} {{.Driver}} {{.Internal}} {{.Scope}}' watari-media)
if [[ $policy != "watari-media bridge true local" ]]; then
  echo "Refusing to use watari-media. A private internal Docker bridge is required." >&2
  exit 1
fi
exec docker compose -f compose.yaml -f compose.discovery.yaml "$@"
