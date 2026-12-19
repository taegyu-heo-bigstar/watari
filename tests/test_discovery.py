from ipaddress import IPv4Interface
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from core import discovery
from core.service import create_app as core_app
from runtime_controller.docker_adapter import DockerRuntime
from runtime_controller.service import Runtime, create_app
from test_integration import LocalClient
from test_runtime import Fake, KEY, TOKENS, auth
from watari_common import discovery as d


def test_broadcast_and_conflict(monkeypatch):
    import json
    from socket import timeout

    local = IPv4Interface("172.22.0.3/24")
    class UDP:
        count = 0
        def sendto(self, packet, addr):
            assert addr == ("172.22.0.255", 45871)
            self.count += 1
            self.nonce = json.loads(packet)["nonce"]
            self.done = False

        def settimeout(self, deadline):
            assert 0 < deadline <= 0.46

        def recvfrom(self, limit):
            if self.done:
                raise timeout()
            self.done = True
            row = dict(protocol="watari.discovery/1", kind="offer", nonce=self.nonce, id="eyes-01",
                       role="eyes", name="Eyes", version="0.0.1", contract="1", status="running")
            return d._encode(row), ("172.22.0." + str(self.count), d.PORT)

    result = d._collect(UDP(), local, "all")
    assert len(result) == 1 and result[0]["conflict"] and not result[0]["compatible"]
    monkeypatch.delenv("WATARI_DISCOVERY", raising=False)
    assert d.discover("all") == {"state": "disabled", "items": []}


def test_inventory_requires_internal_bridge():
    attrs = dict(Name="watari-media", Driver="bridge", Internal=False, Containers={})
    client = SimpleNamespace(networks=SimpleNamespace(get=lambda _: SimpleNamespace(attrs=attrs)))
    with pytest.raises(ValueError):
        DockerRuntime(client).discovery_inventory()


def test_admin_scan_requires_docker_evidence(tmp_path, monkeypatch):
    fake = Fake()
    rt = Runtime(tmp_path/"runtime.db", fake, KEY, tmp_path/"config")
    api = create_app(rt, TOKENS)
    core = core_app(tmp_path/"core.db", LocalClient(api, TOKENS["core"]),
                    {"admin":"admin","viewer":"viewer","misa":"ingest"}, optional=True)
    c = TestClient(core, headers={"Authorization": "Bearer admin"})
    path = "/system/discovery"
    assert c.post(path, headers={"Authorization": "Bearer viewer"}).status_code == 403
    assert TestClient(api).get(path, headers=auth("ryuzaki")).status_code == 403
    item = dict(id="cam", role="ringo", status="running", address="172.22.0.2", conflict=False, compatible=True)
    monkeypatch.setattr(discovery, "discover", lambda target: {"state":"ok", "items":[item.copy()]})
    records = []
    fake.discovery_inventory = lambda: [r.copy() for r in records]
    def candidate():
        return c.post(path).json()["items"][0]
    assert candidate()["reason"] == "unmanaged"
    did = fake.add("cam", "ringo")
    records.append(dict(service_id="cam", service_type="ringo", docker_id=did, address="172.22.0.8"))
    assert candidate()["reason"] == "mismatch"
    records[0]["address"] = item["address"]
    details = candidate()["registration"]
    assert details["docker_id"] == did
    assert c.get("/instances").json() == []
    assert c.post("/instances", json={**details, "command_id":"manual"}).status_code == 200
    assert candidate()["reason"] == "known"
    monkeypatch.setattr(discovery, "discover", lambda target: {"state":"ok", "items":[]})
    records.append(dict(service_id="misa-01", service_type="misa", docker_id="misa-new", address=None))
    assert candidate()["status"] == "created"
    assert candidate()["registration"]["docker_id"] == "misa-new"
    # An unmanaged GUI claiming a created container's ID cannot be distinguished by name.
    clash = dict(item, role="misa", id="MISA-01")
    monkeypatch.setattr(discovery, "discover", lambda target: {"state":"ok", "items":[clash.copy()]})
    rows = c.post(path).json()["items"]
    assert len(rows) == 2
    assert all(r["reason"] == "duplicate" and r["registration"] is None for r in rows)
    assert not fake.calls
