"""Opt-in disposable CI: classic or governed services, Runtime socket, Core offline."""
import json
import os
import subprocess
import time
from uuid import uuid4
import httpx

def cli(*args):
    return subprocess.check_output(args,text=True).strip()

def call(port,token,method,path,body=None,expected=200):
    response=httpx.request(method,f"http://127.0.0.1:{port}"+path,json=body,timeout=75,
        headers={"Authorization":"Bearer "+token},trust_env=False)
    assert response.status_code==expected,(method,path,response.status_code,response.text)
    return response.json()

def ready(port):
    for _ in range(40):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/health",timeout=2,trust_env=False).status_code==200:
                return
        except httpx.RequestError:
            pass
        time.sleep(1)
    raise AssertionError(f"service on {port} not ready")

def main():
    governed = os.getenv('WATARI_SMOKE_GOVERNED') == '1'
    for p in ((8100,8101,8102,8103,8104) if governed else (8100,8101,8102)):
        ready(p)
    core=os.environ["CORE_ADMIN_TOKEN"]
    light=os.environ["LIGHT_ADMIN_TOKEN"]
    source=os.environ["LIGHT_RYUZAKI_TOKEN"]
    sid="watari-smoke-"+uuid4().hex[:10]
    did=cli("docker","run","-d","--network","none","--restart","no",
            "--label","watari.managed=true","--label","watari.service_id="+sid,
            "--label","watari.service_type=ringo","alpine:3.20","sleep","180")
    try:
        result=call(8100,core,"POST","/instances",{"service_id":sid,"docker_id":did,"service_type":"ringo","command_id":"register-"+sid})
        assert result["status"]=="SUCCEEDED",result
        cli("docker","compose","stop","watari-core")
        # Ryuzaki rule endpoint remains available with Core stopped.
        for attempt in range(20):
            scan=httpx.post("http://127.0.0.1:8102/monitor/poll",
                headers={"Authorization":"Bearer "+os.environ["RYUZAKI_ADMIN_TOKEN"]},
                timeout=75,trust_env=False)
            if scan.status_code==200:
                assert scan.json()["ok"]
                break
            assert scan.status_code==409,scan.text
            time.sleep(1)
        else:
            raise AssertionError("rule detector remained busy")
        report=call(8101,source,"POST","/reports",{"event_id":"compose-"+sid,"target_id":sid,
                    "docker_id":did,"severity":"high","evidence":"disposable CI fixture","uncertainty":"test-only"})
        action=call(8101,light,"POST","/cases/"+report["case_id"]+"/death-note",{"operation":"quarantine"})
        aid=action["entry_id"]
        assert action["cause_of_death"]=="heart_attack"
        if governed:
            mk = os.environ["MIKAMI_ADMIN_TOKEN"]
            mt = os.environ["MATSUDA_ADMIN_TOKEN"]
            assert report["autonomy"]["state"] == "SUCCEEDED", report
            oversight = call(8104, mt, "GET", "/oversight/" + report["autonomy"]["command_id"])
            assert oversight["ledger"]["operation"] == "observe"
            assert action["review"]["state"] == "PENDING", action
            path = "/reviews/" + aid
            call(8101, light, "POST", "/death-note/" + aid + "/approve", {"confirm": True}, 403)
            call(8103, mk, "POST", path + "/dispatch", {"revision": 1, "confirm": True}, 409)
            call(8103, mk, "POST", path + "/decision", {"revision": 1, "decision": "APPROVE",
                                                        "reason": "disposable fixture", "confirm": True})
            assert cli("docker","inspect","-f","{{.State.Status}}",did)=="running"
            outcome = call(8103, mk, "POST", path + "/dispatch", {"revision": 2, "confirm": True}, 202)
            assert outcome["state"] == "SUCCEEDED" and outcome["synced"], outcome
        else:
            call(8101,light,"POST","/death-note/"+aid+"/execute",expected=409)
            call(8101,light,"POST","/death-note/"+aid+"/approve",{"confirm":True})
            result=call(8101,light,"POST","/death-note/"+aid+"/execute")
            assert result["status"]=="SUCCEEDED",result
        assert cli("docker","inspect","-f","{{.State.Status}}",did)=="exited"
        record=call(8101,light,"GET","/death-note/"+aid)
        assert record["death_at"] is not None and record["cause_of_death"]=="heart_attack"
        cli("docker","compose","start","watari-core")
        ready(8100)
        call(8100,core,"POST","/instances/"+sid+"/start",{"command_id":"blocked-"+sid},expected=409)
        print("PASS: Core offline, confirmed Docker stop and restart prevention", "governed" if governed else "classic")
    finally:
        cli("docker","rm","-f",did)

if __name__=="__main__":
    main()
