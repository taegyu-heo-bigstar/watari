"""End-to-end role boundaries with isolated ASGI services and a deterministic Docker fake."""
import concurrent.futures
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from light.service import create_app as light_app
from matsuda.service import create_app as matsuda_app
from mikami.service import create_app as mikami_app
from runtime_controller.service import Runtime, create_app
from test_integration import LocalClient
from test_runtime import KEY, TOKENS, Fake, auth, register, claim
from watari_common.common import now


def bearer(token):
    return {"Authorization": "Bearer " + token}


class Link:
    def call(self, *args):
        return self.client.call(*args)


@pytest.fixture
def system(tmp_path):
    fake = Fake()
    runtime = Runtime(tmp_path / "rt.db", fake, KEY, tmp_path / "cfg")
    supervisor, intake = Link(), Link()
    rt = create_app(runtime, {**TOKENS, "mikami": "rt-mk", "matsuda": "rt-mt"}, supervisor)
    light = light_app(tmp_path / "l.db", LocalClient(rt, TOKENS["light"]),
                      {"admin": "light", "ryuzaki_rule": "rule", "ryuzaki_agent": "agent",
                       "mikami": "assign"}, None, intake)
    mk_client = LocalClient(rt, "rt-mk")
    mk = mikami_app(tmp_path / "mk.db", LocalClient(light, "assign"), mk_client,
                    {"light": "intake", "admin": "mk", "viewer": "viewer"}, KEY)
    mt = matsuda_app(tmp_path / "mt.db", LocalClient(rt, "rt-mt"),
                     {"runtime": "admit", "admin": "mt", "operator": "ops", "monitor": "mon"})
    supervisor.client = LocalClient(mt, "admit")
    intake.client = LocalClient(mk, "intake")
    did = register(TestClient(rt), fake, "cam", "ringo")
    return dict(rt=TestClient(rt), light=TestClient(light, headers=bearer("light")),
                mk=TestClient(mk, headers=bearer("mk")), mt=TestClient(mt, headers=bearer("mt")),
                runtime=runtime, fake=fake, supervisor=supervisor, did=did, mk_client=mk_client)


def report(s, eid="e"):
    r = s["light"].post("/reports", headers=bearer("rule"), json={
        "event_id": eid, "target_id": "cam", "docker_id": s["did"], "severity": "high",
        "evidence": "synthetic", "uncertainty": "not verified"})
    assert r.status_code == 200, r.text
    return r.json()


def propose(s):
    case = report(s)["case_id"]
    res = s["light"].post(f"/cases/{case}/death-note", json={"operation": "quarantine", "reason": "fixture"})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["review"]["state"] == "PENDING", data
    return data["action_id"]


APPROVE = {"decision": "APPROVE", "reason": "checked", "revision": 1, "confirm": True}
EXECUTE = {"revision": 2, "confirm": True}


def test_mikami_separate_approval_and_dispatch(system):
    s = system
    aid = propose(s)
    path = "/reviews/" + aid
    mk = s["mk"]
    assert s["light"].post(f"/death-note/{aid}/approve", json={"confirm": True}).status_code == 403
    assert s["rt"].post("/security/quarantine", headers=auth("light"), json=claim("cam", s["did"])).status_code == 403
    assert mk.post(path + "/dispatch", json=EXECUTE).status_code == 409
    assert mk.post(path + "/decision", headers=bearer("viewer"), json=APPROVE).status_code == 403
    assert mk.post(path + "/decision", json={**APPROVE, "confirm": False}).status_code == 422
    assert mk.post(path + "/decision", json=APPROVE).json()["synced"] == 1
    assert not s["fake"].calls
    for _ in range(2):
        r = mk.post(path + "/dispatch", json=EXECUTE)
        assert r.status_code == 202 and r.json()["state"] == "SUCCEEDED", r.text
    assert mk.get(path + "/result").json()["role"] == "mikami"
    assert s["fake"].calls == [(s["did"], "stop")]
    assert s["light"].get("/death-note/" + aid).json()["death_at"]


def test_concurrent_decisions_and_policy_change(system):
    s = system
    aid = propose(s)
    path = "/reviews/" + aid
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        codes = list(pool.map(lambda _: s["mk"].post(path + "/decision", json=APPROVE).status_code, range(2)))
    assert sorted(codes) == [200, 409]
    s["light"].post("/policies", json={"allowed_operations": ["release"], "approval_seconds": 10,
                                       "reason": "test"})
    assert s["mk"].post(path + "/dispatch", json=EXECUTE).status_code == 409
    assert not s["fake"].calls


def test_loss_only_reconciles_no_second_send(system, monkeypatch):
    s = system
    path = "/reviews/" + propose(s)
    mk = s["mk"]
    mk.post(path + "/decision", json=APPROVE)
    link = s["mk_client"]
    real = link.call
    sends = []

    def drop(method, url, body=None):
        if method == "POST":
            sends.append(url)
            real(method, url, body)
        raise HTTPException(503)

    monkeypatch.setattr(link, "call", drop)
    for _ in range(2):
        assert mk.post(path + "/dispatch", json=EXECUTE).json()["state"] == "DISPATCHING"
    monkeypatch.setattr(link, "call", real)
    assert mk.post(path + "/reconcile").json()["state"] == "SUCCEEDED"
    assert len(sends) == 1


def test_expiry_boundary(system, monkeypatch):
    mk = system["mk"]
    p = "/reviews/" + propose(system)
    at = mk.post(p + "/decision", json=APPROVE).json()["expires_at"]
    monkeypatch.setattr("mikami.service.now", lambda: at)
    assert mk.post(p + "/dispatch", json=EXECUTE).status_code == 409
    assert mk.get(p).json()["state"] == "EXPIRED"
    assert not system["fake"].calls


def add(mt, path, source, origin, **extra):
    data = dict(origin=origin, observed_at=now(), reference="ref-" + origin,
                serious_impact=True, causal_link=True, policy_breach=True, restriction_insufficient=True)
    r = mt.post(path + "/evidence", headers=bearer(source), json={**data, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def review(mt, path):
    revision = mt.get(path).json()["revision"]
    r = mt.post(path + "/review", json={"revision": revision, "reason": "audit"})
    assert r.status_code == 202, r.text
    return r.json()["state"]


def test_matsuda_conservative_epochs_and_recovery(system, monkeypatch):
    s = system
    mt = s["mt"]
    result = report(s)["autonomy"]
    assert result["state"] == "SUCCEEDED"
    path = "/oversight/" + result["command_id"]
    assert mt.get(path).json()["ledger"]["operation"] == "observe"
    assert not s["fake"].calls
    assert report(s).get("autonomy") is None
    add(mt, path, "mon", "first")
    add(mt, path, "mon", "same-source")
    assert review(mt, path) == "CONCERNED"
    add(mt, path, "ops", "independent")
    assert review(mt, path) == "RESTRICTED"
    assert report(s, "other")["autonomy"]["state"] == "HELD"
    assert review(mt, path) == "RESTRICTED"
    stamp = now() + 2
    monkeypatch.setattr("matsuda.service.now", lambda: stamp)
    add(mt, path, "ops", "post-ops", observed_at=stamp)
    add(mt, path, "mon", "post-mon", observed_at=stamp)
    assert review(mt, path) == "SUSPENDED"
    data = {"expected_epoch": 3, "cause": "root", "correction": "fixed", "test_ref": "T1", "confirm": True}
    assert mt.post(path + "/reinstate", headers=bearer("light"), json=data).status_code == 403
    assert mt.post(path + "/reinstate", json=data).json()["receipt"]["epoch"] == 4
    assert report(s, "after")["autonomy"]["state"] == "SUCCEEDED"
    assert not s["fake"].calls


def test_contrary_evidence_and_monitor_outage(system, monkeypatch):
    s = system
    mt = s["mt"]
    path = "/oversight/" + report(s)["autonomy"]["command_id"]
    add(mt, path, "mon", "first")
    add(mt, path, "ops", "second", contrary=True)
    assert review(mt, path) == "OBSERVING"

    def offline(*args):
        raise HTTPException(503)
    monkeypatch.setattr(s["supervisor"], "call", offline)
    assert report(s, "offline")["autonomy"]["state"] == "HELD"
    assert mt.get("/oversight").json()["authority"]["state"] == "NORMAL"
    assert propose(s)


@pytest.mark.parametrize("decision,expected", [("REQUEST_EVIDENCE","REQUEST_EVIDENCE"), ("REJECT","REJECTED")])
def test_intake_and_non_approval(system, decision, expected):
    s = system
    aid = propose(s)
    path = "/reviews/" + aid
    assert s["light"].post(f"/death-note/{aid}/forward").json()["review_id"] == aid
    assert len(s["mk"].get("/reviews").json()["items"]) == 1
    answer = s["mk"].post(path + "/decision", json={**APPROVE, "decision": decision})
    assert answer.json()["state"] == expected and answer.json()["synced"]
    assert s["mk"].post(path + "/dispatch", json=EXECUTE).status_code == 409
    assert not s["fake"].calls


def test_authority_idempotence_and_restart(system, tmp_path):
    s = system
    path = "/authorities/light/transitions"
    data = dict(request_id="r1", oversight_id="o1", assessment_id="a1", expected_epoch=1,
                requested_state="RESTRICTED")
    rt = s["rt"]
    assert rt.post(path, headers=auth("light"), json=data).status_code == 403
    h = bearer("rt-mt")
    assert rt.post(path, headers=h, json={**data, "requested_state":"SUSPENDED"}).status_code == 409
    first = rt.post(path, headers=h, json=data).json()
    assert first["epoch"] == 2
    runtime = Runtime(tmp_path / "rt.db", s["fake"], KEY, tmp_path / "cfg")
    rt = TestClient(create_app(runtime, {**TOKENS, "mikami":"rt-mk", "matsuda":"rt-mt"}, s["supervisor"]))
    assert rt.post(path, headers=h, json=data).json() == first
    assert rt.post(path, headers=h, json={**data, "assessment_id":"different"}).status_code == 409
    assert rt.get("/authorities/light", headers=h).json()["state"] == "RESTRICTED"


def test_authority_changes_during_admission(system, monkeypatch):
    s = system
    real = s["supervisor"].call

    def change(*args):
        permit = real(*args)
        response = s["rt"].post("/authorities/light/transitions", headers=bearer("rt-mt"), json={
            "request_id":"race", "oversight_id":"o", "assessment_id":"a", "expected_epoch":1,
            "requested_state":"RESTRICTED"})
        assert response.status_code == 200
        return permit

    monkeypatch.setattr(s["supervisor"], "call", change)
    assert report(s)["autonomy"]["state"] == "HELD"
    assert not s["runtime"].db.one("SELECT * FROM commands WHERE operation='observe'")


def test_session_and_csrf(system):
    import re
    for name, title in (("mk", "Mikami"), ("mt", "Matsuda")):
        c = TestClient(system[name].app)
        assert c.get("/ui", follow_redirects=False).status_code == 303
        page = c.post("/ui/login", data={"username":"admin", "password":name})
        assert title in page.text and "Content-Security-Policy" in page.headers
        csrf = re.search(r'csrf="([^"]+)"', page.text)[1]
        assert c.post("/ui/logout").status_code == 403
        assert c.post("/ui/logout", headers={"X-CSRF-Token":csrf}, follow_redirects=False).status_code == 303


def test_login_preserves_same_origin_and_rejects_other_origins(system):
    for name in ("mk", "mt"):
        client = TestClient(system[name].app)
        page = client.get("/ui/login")
        # no-referrer makes a Chromium form submit Origin: null, even back to itself.
        assert page.headers["referrer-policy"] == "same-origin"
        data = {"username": "admin", "password": name}
        for origin in ("null", "http://testserver:9090"):
            assert client.post("/ui/login", data=data, headers={"Origin": origin}).status_code == 403
        response = client.post("/ui/login", data=data, headers={"Origin": "http://testserver",
                               "Sec-Fetch-Site": "same-origin"}, follow_redirects=False)
        assert response.status_code == 303
