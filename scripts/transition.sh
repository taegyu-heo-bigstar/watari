#!/usr/bin/env bash
# Offline, local Docker daemon only. Never creates or removes a source volume.
set -euo pipefail
project=${COMPOSE_PROJECT_NAME:-watari}
[[ $# == 3 && $project =~ ^[a-z0-9][a-z0-9_-]*$ && $1 =~ ^(classic|governed)$ && $2 =~ ^(snapshot|compare)$ ]] || {
  echo "Usage: bash scripts/transition.sh classic|governed snapshot|compare PATH" >&2
  exit 2
}
roles=(runtime core ryuzaki light)
if [[ $1 == governed ]]; then roles+=(mikami matsuda); fi
mounts=()
for role in "${roles[@]}"; do
  volume="${project}_${role}-db"
  docker volume inspect "$volume" >/dev/null
  running=$(docker ps -q --filter "volume=$volume")
  if [[ -n $running ]]; then echo "$volume is in use" >&2; exit 1; fi
  mounts+=(--mount "type=volume,src=$volume,dst=/volumes/$role,readonly,volume-nocopy")
done
parent=$(cd "$(dirname "$3")" && pwd -P)
name=$(basename "$3")
[[ $name =~ ^[a-zA-Z0-9_-][a-zA-Z0-9_.-]*$ && $parent != / ]]
if [[ $2 == compare ]]; then
  mounts+=(--mount "type=bind,src=$parent/$name,dst=/backup,readonly")
  destination=/backup
else
  [[ ! -e $parent/$name ]]
  mounts+=(--mount "type=bind,src=$parent,dst=/backup")
  destination="/backup/$name"
fi
docker run --rm --network none "${mounts[@]}" "${WATARI_TRANSITION_IMAGE:-watari-runtime:local}" \
  python -m watari_common.transition "$1" "$2" "$destination"
