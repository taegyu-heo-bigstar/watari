"""Verify unprivileged UDP broadcast on an isolated bridge, including first setup."""
import os
import time

from compose_smoke import call, ready

ready(8100)
token = os.environ["CORE_ADMIN_TOKEN"]
for _ in range(4):
    result = call(8100, token, "POST", "/system/discovery")
    if len(result["items"]) == 2:
        break
    time.sleep(1)
assert result["state"] == "ok"
entries = {item["id"]: item for item in result["items"]}
assert entries["eyes-ci"]["status"] == "running"
assert entries["misa-ci"]["status"] == "created"
for item in entries.values():
    assert item["reason"] == "candidate"
    assert len(item["registration"]["docker_id"]) == 64
assert not call(8100, token, "GET", "/instances")
print("PASS discovery and registration preview without automatic mutations")
