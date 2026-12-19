"""The six combinations, revocation boundary, persistence, failures and local reports."""
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from core.service import create_app as core_app
from runtime_controller.service import Runtime, create_app
from runtime_controller.services import ROLES, Services
from ryuzaki.delivery import Routing
from ryuzaki.outbox import ReportOutbox
from test_integration import LocalClient
from test_runtime import Fake, KEY, TOKENS, auth, claim, register
from watari_common.common import digest, now


class Driver:
    def __init__(self):
        self.states = dict.fromkeys(ROLES, "absent")
        self.calls = []
        self.fail = None
        self.pending = 0

    def status(self, role):
        return self.states[role]

    def start(self, role):
        self.calls.append("+"+role)
        if self.fail == role:
            raise RuntimeError("simulated failure")
        self.states[role] = "ready"

    def stop(self, role):
        self.calls.append("-"+role)
        self.states[role] = "stopped"

    def runtime_token(self, role):
        return role+"-token"

    def signing_key(self):
        return KEY

    def summary(self, role):
        return {"dispatching":self.pending} if role=="mikami" else {"pending":0}

    def call(self, method, path, body):
        return {"fingerprint":digest(body)}

    def scheduled(self):
        return False

    def external(self, roles):
        return []


def system(path, driver):
    rt = Runtime(path/"runtime.db",Fake(),None,path/"configs")
    tokens = {"core": TOKENS["core"]}
    rt.services = Services(rt,driver,tokens)
    app = create_app(rt,tokens,driver)
    rt.services.install(app)
    core = core_app(path/"core.db",LocalClient(app,TOKENS["core"]),
                    {"admin":"admin","viewer":"viewer","misa":"ingest"},optional=True)
    return rt,TestClient(app),TestClient(core,headers={"Authorization":"Bearer admin"})


@pytest.fixture
def env(tmp_path):
    d = Driver()
    return (*system(tmp_path,d),d)


URL = "/system/services"


def proposal(c, enabled, restore=False):
    body = {"revision":c.get(URL).json()["revision"],"enabled":list(enabled),"restore":restore}
    plan = c.post(URL+"/plan",json=body)
    assert plan.status_code==200
    return {**body,"request_id":uuid4().hex,"confirmation":plan.json()["confirmation"]}


def apply(c, enabled, restore=False):
    r=c.post(URL+"/apply",json=proposal(c,enabled,restore))
    assert r.status_code==200,r.text
    return r.json()


@pytest.mark.parametrize("bits",product((0,1),repeat=4))
def test_all_combinations(env,bits):
    rt,api,c,d=env
    enabled = [r for r,b in zip(ROLES,bits) if b]
    body=proposal(c,enabled)
    r=c.post(URL+"/apply",json=body)
    valid = (not bits[1] or bits[0]) and (not any(bits[2:]) or bits[1])
    if valid:
        assert r.json()["result"]=="APPLIED"
        assert d.calls==["+"+r for r in enabled]
        assert c.post(URL+"/apply",json=body).json()==r.json()
        assert set(rt.services.tokens)=={"core",*enabled}
        apply(c,[])
        assert d.calls[len(enabled):]==["-"+r for r in reversed(enabled)]
    else:
        assert r.status_code==422 and not d.calls
    assert set(rt.services.tokens)=={"core"}
    assert api.get("/instances",headers=auth("ryuzaki")).status_code==403


def test_auth_and_confirmation(env):
    rt,api,c,d=env
    viewer={"Authorization":"Bearer viewer"}
    assert c.get(URL,headers=viewer).status_code==200
    a,b=proposal(c,ROLES),proposal(c,["ryuzaki"])
    assert c.post(URL+"/apply",json=a,headers=viewer).status_code==403
    assert c.post(URL+"/apply",json={**a,"image":"other"}).status_code==422
    assert c.post(URL+"/apply",json={**a,"restore":True}).status_code==409
    with ThreadPoolExecutor(2) as pool:
        responses=list(pool.map(lambda body:c.post(URL+"/apply",json=body),[a,b]))
    assert sorted(r.status_code for r in responses)==[200,409]
    assert d.calls.count("+ryuzaki")==1
    assert api.get(URL,headers=auth("ryuzaki")).status_code==403
    assert not rt.adapter.calls


def test_separate_approval_and_oversight(env):
    rt,api,c,d=env
    did=register(api,rt.adapter,"cam","ringo")
    apply(c,ROLES)
    mk={"Authorization":"Bearer mikami-token"}
    payload=claim("cam",did)
    url="/security/quarantine"
    assert api.post(url,json=payload,headers=auth("light")).status_code==403
    event="event"
    cid="auto-"+digest(event)
    obs={"action_id":cid,"command_id":cid,"event_id":event,"docker_id":did,"target_id":"cam",
         "epoch":1,"registry_version":1,"operation":"observe","policy_version":1,"expires_at":now()+25}
    d.states["matsuda"]="unavailable"
    assert api.post("/autonomous/observe",json=obs,headers=auth("light")).status_code==503
    assert api.post(url,json=payload,headers=mk).json()["status"]=="SUCCEEDED"
    d.states["matsuda"]="ready"
    assert api.post("/autonomous/observe",json=obs,headers=auth("light")).json()["status"]=="SUCCEEDED"
    d.pending=1
    assert c.post(URL+"/apply",json=proposal(c,[])).status_code==409
    d.pending=0
    apply(c,ROLES[:2])
    assert api.post(url,json=payload,headers=mk).status_code==403
    assert api.post(url,json=payload,headers=auth("light")).status_code==403
    assert api.post("/autonomous/observe",json=obs,headers=auth("light")).status_code==403
    apply(c,[])
    assert rt.quarantine("cam")
    assert api.post("/instances/cam/start",headers=auth("core"),json={"command_id":"no"}).status_code==409


def test_recovery_and_preservation(env,tmp_path):
    rt,api,c,d=env
    apply(c,ROLES[:1],True)
    d.fail="mikami"
    failed=apply(c,ROLES)
    assert failed["result"]=="RECOVERY_REQUIRED"
    assert rt.services.active=={"ryuzaki"}
    assert d.states["light"]=="stopped"
    d.fail=None
    with rt.db.tx() as conn:
        conn.execute("UPDATE light_authority SET state='SUSPENDED',epoch=7")
    assert apply(c,ROLES,True)["result"]=="APPLIED"
    rt.services.shutdown()
    other,_,c2=system(tmp_path,d)
    other.services.recover()
    status=c2.get(URL).json()
    assert status["authorized"]==list(ROLES)
    assert status["authority"]=={"state":"SUSPENDED","epoch":7}
    apply(c2,ROLES[:1])
    other.services.shutdown()
    fresh,_,_=system(tmp_path,d)
    fresh.services.recover()
    assert not fresh.services.active


def test_local_and_failed_delivery(tmp_path):
    class Peer:
        enabled=False
        broken=False
        sent=[]
        def call(self, method, path, data=None):
            if path=="/system/peers":
                return {"light":self.enabled,"since":0}
            if self.broken:
                raise HTTPException(503,"down")
            self.sent.append(data["event_id"])
            return {"case_id":"test"}
    peer=Peer()
    peer.routing=Routing(peer)
    box=ReportOutbox(tmp_path/"reports.db",peer)
    box.enqueue({"event_id":"local"})
    assert box.pending()==0 and not box.flush()
    peer.enabled=True
    peer.broken=True
    box.enqueue({"event_id":"fresh"})
    box.enqueue({"event_id":"old"})
    assert not box.flush() and box.pending()==2
    with box.db.tx() as conn:
        conn.execute("UPDATE pending_reports SET created_at=1 WHERE event_id='old'")
    peer.broken=False
    assert list(box.flush())==["fresh"]
    assert not box.flush() and peer.sent==["fresh"]



def test_two_inputs_without_workers(env):
    rt, api, core, driver = env
    register(api, rt.adapter, "eyes", "eyes")
    for i in (1, 2):
        sid = f"misa{i}"
        register(api, rt.adapter, f"cam{i}", "ringo")
        register(api, rt.adapter, sid, "misa", "exited")
        (rt.root / (sid + ".json")).write_text("{}")
        response = core.put("/connections/" + sid, json={
            "command_id": f"connect{i}", "eyes_id": "eyes",
            "video_url": f"rtsp://cam{i}:8554/input"})
        assert response.json()["status"] == "SUCCEEDED", response.text
        for _ in range(2):
            result = core.post(f"/instances/{sid}/restart", json={"command_id": f"restart{i}"})
            assert result.json()["status"] == "SUCCEEDED", result.text
    assert len(core.get("/connections").json()) == 2
    assert len(core.get("/instances").json()) == 5
    assert not driver.calls


def test_viewer_session(env):
    _, _, core, _ = env
    viewer = TestClient(core.app)
    page = viewer.post("/ui/login", data={"username": "viewer", "password": "viewer"})
    assert page.url.path == "/ui/services" and "const viewer=true" in page.text
    assert viewer.get(URL).status_code == 200
    assert viewer.get("/instances").status_code == 403
    assert viewer.post(URL+"/apply", json=proposal(core, [])).status_code == 403


def test_restore_requires_same_network_consent(env, tmp_path):
    rt, _, c, d = env
    apply(c, ["ryuzaki"], True)
    rt.services.shutdown()
    d.scheduled = lambda: True
    other, _, c2 = system(tmp_path, d)
    other.services.recover()
    assert not other.services.active
    assert c2.get(URL).json()["result"] == "RECOVERY_REQUIRED"
    assert d.calls == ["+ryuzaki", "-matsuda", "-mikami", "-light", "-ryuzaki"]


def test_scheduled_reviews_without_light(tmp_path):
    from test_reviews import Fixture, stamp

    fixture = Fixture()
    class Local:
        def call(self, method, path):
            assert path == "/system/peers"
            return {"light": False, "since": 0}

    fixture.routing = Routing(Local())
    service = fixture.service(tmp_path)
    for hour in (6, 18):
        fixture.time = stamp(hour)
        assert service.tick()
        assert service.tick() is None
    assert not fixture.reports
    assert service.db.one("SELECT count(*) AS n FROM review_runs WHERE delivered=2")["n"] == 2
