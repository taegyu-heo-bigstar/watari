import json
import re
import sqlite3
import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException
from test_runtime import Fake,KEY,TOKENS,auth,register
from test_integration import setup,ADMIN,LocalClient
from runtime_controller.service import Runtime,create_app
from ryuzaki.rotation import Rotation
from ryuzaki.outbox import ReportOutbox
from watari_common.backup import snapshot,verify

def test_rotation_and_report_queue(tmp_path):
    r=Rotation(20)
    rows=[{"service_id":f"m{i:03}","quarantined":False} for i in range(51)]
    assert len({x["service_id"] for _ in range(3) for x in r.select(rows)})==51
    class Offline:
        def call(self,*_): raise HTTPException(503)
    path=tmp_path/"ryuzaki.db"
    event={"event_id":"a","target_id":"m","docker_id":"d"}
    q=ReportOutbox(path,Offline(),"agent_pending_reports",max_pending=1)
    q.enqueue(event);q.enqueue(event)
    assert q.flush()=={} and q.pending()==1
    with pytest.raises(HTTPException): q.enqueue({**event,"event_id":"b"})
    class Online:
        def call(self,*_): return {"case_id":"x"}
    q=ReportOutbox(path,Online(),"agent_pending_reports",max_pending=1)
    assert q.flush()=={"a":{"case_id":"x"}} and q.pending()==0

def test_recovery_interrupted_and_audit(tmp_path):
    fake=Fake();rt=Runtime(tmp_path/"rt.db",fake,KEY,tmp_path/"cfg")
    c=TestClient(create_app(rt,TOKENS));register(c,fake,"r","ringo")
    with rt.db.tx() as conn:rt.begin(conn,"interrupted","r","core","restart","fp")
    rt=Runtime(tmp_path/"rt.db",fake,KEY,tmp_path/"cfg")
    c=TestClient(create_app(rt,TOKENS))
    assert c.post("/instances/r/start",headers=auth("core"),json={"command_id":"new"}).status_code==409
    assert c.get("/instances/r",headers=auth("core")).json()["recovery_required"]
    assert c.post("/instances/r/reconcile",headers=auth("core"),json={"confirm":True}).json()["recovery_required"] is False
    assert c.get("/audit/runtime",headers=auth("core")).json()[1]["result"].startswith("DENIED")
    assert c.get("/commands/interrupted",headers=auth("core")).json()["status"]=="UNKNOWN"

def test_policy_snapshot_and_case_close(tmp_path):
    fake,rt,light,core=setup(tmp_path);did=register(TestClient(rt),fake,"r","ringo")
    c=TestClient(light)
    def report(e):
        return c.post("/reports",headers={"Authorization":"Bearer rule-report"},json={"event_id":e,"target_id":"r","docker_id":did,"severity":"medium","evidence":"fixture","uncertainty":"test"}).json()["case_id"]
    case=report("report1")
    def propose(op,**extra):
        return c.post(f"/cases/{case}/death-note",headers=ADMIN,json={"operation":op,**extra}).json()["entry_id"]
    first=propose("quarantine")
    assert c.post("/policies",headers=ADMIN,json={"allowed_operations":["quarantine","release"],"approval_seconds":120,"reason":"test"}).status_code==200
    assert c.post(f"/death-note/{first}/approve",headers=ADMIN,json={"confirm":True}).status_code==409
    assert c.post(f"/death-note/{first}/reject",headers=ADMIN).status_code==200
    aid=propose("quarantine")
    assert c.post(f"/death-note/{aid}/approve",headers=ADMIN,json={"confirm":True}).status_code==200
    assert c.post(f"/death-note/{aid}/execute",headers=ADMIN).json()["status"]=="SUCCEEDED"
    release=propose("release",recovery_reason="checked")
    assert c.post(f"/death-note/{release}/approve",headers=ADMIN,json={"confirm":True}).status_code==200
    assert c.post(f"/death-note/{release}/execute",headers=ADMIN).json()["status"]=="SUCCEEDED"
    assert c.post(f"/cases/{case}/close",headers=ADMIN,json={"confirm":True,"reason":"verified"}).json()["state"]=="CLOSED"
    # Historical replay must not reopen/regress a resolved case.
    assert c.post(f"/death-note/{aid}/execute",headers=ADMIN).json()["status"]=="SUCCEEDED"
    assert c.get(f"/cases/{case}",headers=ADMIN).json()["case"]["state"]=="CLOSED"
    assert report("report2")!=case
    assert c.get(f"/death-note/{aid}",headers=ADMIN).json()["policy"]["policy_version"]==2

def test_web_session_csrf_and_separation(tmp_path):
    fake,rt,light,core=setup(tmp_path)
    c=TestClient(core)
    assert c.get("/ui",follow_redirects=False).status_code==303
    assert c.post("/ui/login",data={"username":"admin","password":"admin"},follow_redirects=False).status_code==303
    page=c.get("/ui")
    assert page.status_code==200 and "Operation and review" in page.text
    csrf=re.search(r'csrf="([^"]+)"',page.text)[1]
    assert c.get("/instances").status_code==200
    assert c.post("/instances",json={"service_id":"x"}).status_code==403
    assert c.post("/instances",json={"service_id":"x"},headers={"X-CSRF-Token":csrf}).status_code!=403
    l=TestClient(light)
    assert l.get("/cases").status_code==403
    assert c.post("/ui/logout",headers={"X-CSRF-Token":csrf},follow_redirects=False).status_code==303
    assert c.get("/instances").status_code==403

def test_backup_and_no_overwrite(tmp_path):
    src=tmp_path/"data.db";dest=tmp_path/"backup.db";restored=tmp_path/"restore-test.db"
    with sqlite3.connect(src) as c:
        c.execute("CREATE TABLE fixture(id INTEGER PRIMARY KEY)")
        c.execute("INSERT INTO fixture VALUES(1)")
    assert snapshot(src,dest)["counts"]["fixture"]==1
    assert snapshot(dest,restored)["ok"]
    with pytest.raises(FileExistsError):snapshot(src,dest)
    assert verify(restored)["counts"]=={"fixture":1}
