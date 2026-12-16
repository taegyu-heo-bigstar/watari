import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from runtime_controller.service import Runtime,create_app
from watari_common.common import now,sign

KEY="s"*48
TOKENS={"core":"core-token","light":"light-token","ryuzaki":"ryuzaki-token"}

def auth(role):
    return {"Authorization":"Bearer "+TOKENS[role]}

class Fake:
    def __init__(self):
        self.items={}
        self.calls=[]
        self.fail=False
        self.networks={"net":{"id":"net","dedicated":True}}

    def add(self,sid,kind,status="running"):
        did="docker-"+sid
        self.items[did]={"id":did,"managed":True,"service_id":sid,"service_type":kind,
                         "status":status,"health":"healthy","restart_policy":"no",
                         "started_at":"0","networks":["net"]}
        return did

    def inspect(self,did):
        return dict(self.items[did])

    def operate(self,did,op):
        self.calls.append((did,op))
        if self.fail:
            raise RuntimeError("simulated failure")
        self.items[did]["status"]="exited" if op=="stop" else "running"
        self.items[did]["started_at"]=str(len(self.calls))

    def observe(self,did):
        return {"status":self.items[did]["status"],"process_count":1}

    def verify_connection(self,did,cfg):
        return self.items[did]["status"]=="running"

    def network(self,n):
        return self.networks[n]

    def disconnect(self,did,n):
        self.items[did]["networks"].remove(n)

    def reconnect(self,did,n):
        self.items[did]["networks"].append(n)

@pytest.fixture
def env(tmp_path):
    a=Fake()
    r=Runtime(tmp_path/"runtime.db",a,KEY,tmp_path/"configs")
    c=TestClient(create_app(r,TOKENS))
    return r,a,c

def register(c,a,sid,kind,status="running"):
    did=a.add(sid,kind,status)
    res=c.post("/instances",headers=auth("core"),json={"service_id":sid,"docker_id":did,
               "service_type":kind,"command_id":"reg-"+sid})
    assert res.status_code==200,res.text
    return did

def claim(sid,did,op="quarantine",cid="sec",networks=None,affected=None):
    b={"command_id":cid,"action_id":"action-"+cid,"target_id":sid,"docker_id":did,
       "registry_version":1,"operation":op,"networks":networks or [],"approver":"admin",
       "approved_at":now(),"expires_at":now()+300,"affected":affected or []}
    b["signature"]=sign(b,KEY)
    return b

def test_register_and_stop_idempotent(env):
    r,a,c=env
    did=register(c,a,"r","ringo")
    for _ in range(2):
        res=c.post("/instances/r/stop",headers=auth("core"),json={"command_id":"stop"})
        assert res.json()["status"]=="SUCCEEDED",res.text
    assert a.calls==[(did,"stop")]
    assert c.post("/instances/r/start",headers=auth("core"),json={"command_id":"stop"}).status_code==409

def test_access_control(env):
    r,a,c=env
    did=register(c,a,"r","ringo")
    assert c.get("/instances").status_code==403
    assert c.post("/instances/r/stop",headers=auth("light"),json={"command_id":"x"}).status_code==403
    assert c.post("/security/quarantine",headers=auth("core"),json=claim("r",did)).status_code==403
    assert c.post("/instances/r/stop",headers=auth("ryuzaki"),json={"command_id":"x"}).status_code==403
    assert c.get("/observations/r",headers=auth("ryuzaki")).status_code==200

def test_quarantine_precedence_and_release(env):
    r,a,c=env
    did=register(c,a,"r","ringo")
    b=claim("r",did)
    for _ in range(2):
        response=c.post("/security/quarantine",headers=auth("light"),json=b)
        assert response.json()["status"]=="SUCCEEDED",response.text
    assert a.calls==[(did,"stop")]
    assert c.post("/instances/r/start",headers=auth("core"),json={"command_id":"start"}).status_code==409
    res=c.post("/security/release",headers=auth("light"),json=claim("r",did,"release","rel"))
    assert res.json()["status"]=="SUCCEEDED",res.text
    assert a.items[did]["status"]=="exited"
    assert c.post("/instances/r/start",headers=auth("core"),json={"command_id":"start"}).json()["status"]=="SUCCEEDED"

def test_security_failure_is_not_success(env):
    r,a,c=env
    did=register(c,a,"r","ringo")
    a.fail=True
    res=c.post("/security/quarantine",headers=auth("light"),json=claim("r",did))
    assert res.json()["status"]=="UNKNOWN",res.text
    assert r.quarantine("r")
    assert c.post("/instances/r/start",headers=auth("core"),json={"command_id":"s"}).status_code==409

def test_invalid_signature(env):
    r,a,c=env
    did=register(c,a,"r","ringo")
    b=claim("r",did)
    b["signature"]="invalid"
    assert c.post("/security/quarantine",headers=auth("light"),json=b).status_code==403
    assert not a.calls

def test_network_scoped_quarantine(env):
    r,a,c=env
    did=register(c,a,"r","ringo")
    res=c.post("/security/disconnect",headers=auth("light"),json=claim("r",did,"disconnect",networks=["net"]))
    assert res.json()["status"]=="SUCCEEDED",res.text
    assert a.items[did]["networks"]==[]
    res=c.post("/security/release",headers=auth("light"),json=claim("r",did,"release","rel",["net"]))
    assert res.json()["status"]=="SUCCEEDED",res.text
    assert a.items[did]["networks"]==["net"]

def test_connection_and_eyes_dependency(env):
    r,a,c=env
    register(c,a,"e","eyes")
    register(c,a,"m","misa","exited")
    (r.root/"m.json").write_text("{}")
    res=c.put("/connections/m",headers=auth("core"),json={"command_id":"con","eyes_id":"e","video_url":"rtsp://source:8554/input"})
    assert res.json()["status"]=="SUCCEEDED",res.text
    assert c.post("/instances/e/stop",headers=auth("core"),json={"command_id":"stop-e"}).status_code==409
    res=c.request("DELETE","/connections/m",headers=auth("core"),json={"command_id":"dis"})
    assert res.json()["status"]=="SUCCEEDED",res.text
    assert json.loads((r.root/"m.json").read_text())=={}
    assert c.post("/instances/m/start",headers=auth("core"),json={"command_id":"start"}).status_code==409
    assert c.post("/instances/e/stop",headers=auth("core"),json={"command_id":"stop-e"}).json()["status"]=="SUCCEEDED"

def test_recovery_persists_quarantine(env,tmp_path):
    r,a,c=env
    did=register(c,a,"r","ringo")
    c.post("/security/quarantine",headers=auth("light"),json=claim("r",did))
    restarted=Runtime(tmp_path/"runtime.db",a,KEY,r.root)
    assert restarted.quarantine("r")
    assert restarted.view("r")["actual"]["status"]=="exited"

def test_changed_dependents_reject_approval(env):
    r,a,c=env
    did=register(c,a,"e","eyes")
    register(c,a,"m","misa","exited")
    (r.root/"m.json").write_text("{}")
    assert c.put("/connections/m",headers=auth("core"),json={"command_id":"con","eyes_id":"e","video_url":"rtsp://source:8554/input"}).json()["status"]=="SUCCEEDED"
    assert c.post("/security/quarantine",headers=auth("light"),json=claim("e",did)).status_code==409

def test_credential_url_refused(env):
    r,a,c=env
    register(c,a,"e","eyes")
    register(c,a,"m","misa","exited")
    (r.root/"m.json").write_text("{}")
    assert c.put("/connections/m",headers=auth("core"),json={"command_id":"con","eyes_id":"e","video_url":"rtsp://user:secret@source/input"}).status_code==422


@pytest.mark.parametrize("field,alias", [
    ("eyes_id", "eyes_01"), ("ringo_id", "ringo.01"), ("eyes_id", "e"*64)
])
def test_media_alias_rejected_before_stopping_misa(env, field, alias):
    runtime, adapter, client = env
    register(client, adapter, "m", "misa")
    # Logical IDs remain valid for registration. Only media aliases are stricter.
    config = {"eyes_id":"eyes-01", "ringo_id":"ringo-01", field:alias}
    register(client, adapter, config["eyes_id"], "eyes")
    register(client, adapter, config["ringo_id"], "ringo")
    path = runtime.root / "m.json"
    path.write_text("{}")
    response = client.put("/connections/m", headers=auth("core"),
                          json={"command_id":"invalid-alias", **config})
    assert response.status_code == 422
    assert field in response.json()["detail"]
    assert not adapter.calls and path.read_text() == "{}"
    assert not runtime.db.one("SELECT * FROM connections WHERE misa_id='m'")
