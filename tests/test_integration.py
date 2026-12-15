from fastapi import HTTPException
from fastapi.testclient import TestClient
from core.service import create_app as core_app
from light.service import create_app as light_app
from ryuzaki.service import Investigator,create_app as ryuzaki_app
from ryuzaki.rules import RuleDetector
from runtime_controller.service import Runtime,create_app
from test_runtime import Fake,KEY,TOKENS,auth,register

class LocalClient:
    def __init__(self,app,token):
        self.c=TestClient(app)
        self.token=token
    def call(self,method,path,body=None):
        r=self.c.request(method,path,json=body,headers={"Authorization":"Bearer "+self.token})
        if r.status_code>=400:
            raise HTTPException(r.status_code,r.text)
        return r.json()

ADMIN={"Authorization":"Bearer admin"}
def setup(tmp_path):
    fake=Fake()
    runtime=Runtime(tmp_path/"runtime.db",fake,KEY,tmp_path/"configs")
    rt=create_app(runtime,TOKENS)
    light=light_app(tmp_path/"light.db",LocalClient(rt,TOKENS["light"]),
                    {"admin":"admin","ryuzaki_rule":"rule-report","ryuzaki_agent":"agent-report"},KEY)
    core=core_app(tmp_path/"core.db",LocalClient(rt,TOKENS["core"]),
                  {"admin":"admin","misa":"ingest"},tmp_path/"models")
    return fake,rt,light,core

def test_light_executes_without_core(tmp_path):
    fake,rt,light,core=setup(tmp_path)
    did=register(TestClient(rt),fake,"r","ringo")
    # No Core instance is running/used in this flow.
    l=TestClient(light)
    report=l.post("/threats",headers={"Authorization":"Bearer agent-report"},
        json={"event_id":"event","target_id":"r","docker_id":did,"severity":"high","evidence":"fixture","uncertainty":"reviewed"})
    assert report.status_code==200,report.text
    iid=report.json()["incident_id"]
    p=l.post(f"/incidents/{iid}/actions",headers=ADMIN,json={"operation":"quarantine"})
    assert p.status_code==200,p.text
    aid=p.json()["action_id"]
    assert l.post(f"/actions/{aid}/execute",headers=ADMIN).status_code==409
    assert l.post(f"/actions/{aid}/approve",headers=ADMIN,json={"confirm":True}).status_code==200
    res=l.post(f"/actions/{aid}/execute",headers=ADMIN)
    assert res.json()["status"]=="SUCCEEDED",res.text
    assert fake.items[did]["status"]=="exited"
    assert TestClient(core).post("/instances/r/start",headers=ADMIN,json={"command_id":"s"}).status_code==409

def test_rule_monitor_and_agent(tmp_path):
    fake,rt,light,core=setup(tmp_path)
    did=register(TestClient(rt),fake,"r","ringo","dead")
    rules=RuleDetector(tmp_path/"ryuzaki.db",LocalClient(rt,TOKENS["ryuzaki"]),LocalClient(light,"rule-report"))
    assert TestClient(core).post("/monitor/poll",headers=ADMIN).status_code==404
    assert rules.poll()["delivered"]==1
    inv=Investigator(LocalClient(rt,TOKENS["ryuzaki"]),LocalClient(light,"agent-report"))
    assert inv.investigate("r")["report"]
    l=TestClient(light)
    incidents=l.get("/incidents",headers=ADMIN).json()
    assert len(incidents)==1
    details=l.get("/incidents/"+incidents[0]["id"],headers=ADMIN).json()
    assert {r["source"] for r in details["reports"]}=={"ryuzaki_rule","ryuzaki_agent"}
    assert not fake.calls

def test_analysis_deletion(tmp_path):
    fake,rt,light,core=setup(tmp_path)
    c=TestClient(core)
    b={"event_id":"1","camera_id":"cam","summary":"object"}
    for _ in range(2):
        assert c.post("/events/analysis",headers={"Authorization":"Bearer ingest"},json=b).status_code==200
    assert c.post("/events/analysis/delete",headers=ADMIN,json={"all":True}).json()["count"]==1
    assert c.post("/events/analysis/delete",headers=ADMIN,json={"all":True,"confirm":True,"expected_count":0}).status_code==409
    assert c.post("/events/analysis/delete",headers=ADMIN,json={"all":True,"confirm":True,"expected_count":1}).json()["deleted"]==1
    assert c.get("/events/analysis",headers=ADMIN).json()==[]
    assert c.get("/audit",headers=ADMIN).json()["data"]

def test_rule_loop_independent_of_agent_failure(tmp_path):
    fake,rt,light,core=setup(tmp_path)
    did=register(TestClient(rt),fake,"r","ringo","dead")
    runtime=LocalClient(rt,TOKENS["ryuzaki"])
    def failed_model(*args):
        raise HTTPException(503,"model offline")
    agent=Investigator(runtime,LocalClient(light,"agent-report"),failed_model)
    rules=RuleDetector(tmp_path/"ryuzaki.db",runtime,LocalClient(light,"rule-report"))
    client=TestClient(ryuzaki_app(agent,"admin",rules))
    assert client.post("/investigate/r",headers=ADMIN).status_code==503
    assert client.post("/monitor/poll",headers=ADMIN).json()["delivered"]==1
    assert client.post("/monitor/poll").status_code==403
    assert TestClient(light).post("/threats",headers={"Authorization":"Bearer core-report"},
        json={"event_id":"old","target_id":"r","docker_id":did,"severity":"medium","evidence":"old","uncertainty":"test"}).status_code==403

def test_rule_reports_survive_restart(tmp_path):
    fake,rt,light,core=setup(tmp_path)
    register(TestClient(rt),fake,"r","ringo","dead")
    runtime=LocalClient(rt,TOKENS["ryuzaki"])
    class Offline:
        def call(self,*args):
            raise HTTPException(503,"offline")
    path=tmp_path/"ryuzaki.db"
    assert RuleDetector(path,runtime,Offline()).poll()["pending"]==1
    assert RuleDetector(path,runtime,LocalClient(light,"rule-report")).poll()["pending"]==0
