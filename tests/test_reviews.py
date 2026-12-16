from datetime import datetime

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from ryuzaki.reviews import SecurityReviews, catalog, slot
from ryuzaki.rules import RuleDetector
from ryuzaki.service import Investigator, create_app
from test_integration import ADMIN, LocalClient, setup
from test_runtime import TOKENS, register
from watari_common.llm import KST


def stamp(hour, minute=0, day=15):
    return int(datetime(2026, 1, day, hour, minute, tzinfo=KST).timestamp())


@pytest.mark.parametrize("at,expected", [
    (stamp(5, 59), stamp(18, day=14)), (stamp(6), stamp(6)),
    (stamp(17, 59), stamp(6)), (stamp(18), stamp(18)), (stamp(23, 59), stamp(18)),
])
def test_kst_slots(at, expected):
    assert slot(at) == expected


def test_catalog_count_and_schema():
    entry = {"cveID": "CVE-2026-0000", "note": "fixture"}
    data = {"dateReleased": "2026-01-10T12:00:00Z", "vulnerabilities": [entry], "count": 1}

    def mock(req):
        assert req.url.host == "raw.githubusercontent.com" and not req.url.query
        return httpx.Response(200, json=data)

    transport = httpx.MockTransport(mock)
    _, result = catalog(transport)
    assert len(result) == 1 and "fixture" not in str(result)
    data["count"] = 2
    with pytest.raises(ValueError):
        catalog(transport)
    data["vulnerabilities"].append(entry)
    with pytest.raises(ValueError):
        catalog(transport)


class Fixture:
    def __init__(self):
        self.time = stamp(6)
        self.catalog = {"CVE-2026-0000": "a"}
        self.reports = []
        self.down = False
        self.fault = False
        self.version = "0.0.1"

    def fetch(self):
        if self.fault:
            raise httpx.ReadTimeout("temporary")
        return "2026-01-15T00:00:00Z", dict(self.catalog)

    def call(self, method, path, body=None):
        if method == "GET":
            assert path == "/instances"
            return [{"service_id": "PRIVATE", "service_type": "misa", "actual": {"status": "running"},
                     "software": {"version": self.version, "metadata_state": "VERIFIED_METADATA"}}]
        assert path == "/security-reviews"
        if self.down:
            raise HTTPException(503)
        self.reports.append(body)

    def service(self, root, provider=None):
        return SecurityReviews(root/"review.db", self, self, provider, fetch=self.fetch, clock=lambda: self.time)


def test_missed_slots_dedup_change_and_retry(tmp_path):
    f = Fixture()
    service = f.service(tmp_path)
    initial = service.tick()
    assert initial["baseline"] and not initial["added"]
    assert service.tick() is None
    assert f.service(tmp_path).tick() is None
    f.time = stamp(18, day=17)
    f.catalog.update({"CVE-2026-0000": "b", "CVE-2026-0001": "c"})
    f.fault = True
    with pytest.raises(HTTPException):
        service.tick()
    f.fault, f.down = False, True
    report = service.tick()
    assert report["added"] == report["updated"] == 1
    assert len(f.reports) == 1
    f.down = False
    assert f.service(tmp_path).tick() is None and len(f.reports) == 2
    f.version = "0.0.2"
    assert service.tick()["trigger"] == "inventory"
    assert service.tick() is None
    assert service.tick(manual=True)["added"] == 0
    assert "PRIVATE" not in str(f.reports)


def test_restart_before_six_includes_previous_evening(tmp_path):
    f = Fixture()
    f.time = stamp(6, day=14)
    assert f.service(tmp_path).tick()["trigger"] == "scheduled"
    f.time = stamp(5, 59)
    assert f.service(tmp_path).tick()["trigger"] == "scheduled"
    assert f.service(tmp_path).tick() is None
    f.time = stamp(6)
    assert f.service(tmp_path).tick()["trigger"] == "scheduled"


def test_fallback_and_data_minimization(tmp_path):
    class Model:
        def complete(self, task, data):
            assert "PRIVATE" not in str(data) and "CVE" not in str(data)
            assert task == "review"
            raise HTTPException(429)
    f = Fixture()
    report = f.service(tmp_path, Model()).tick()
    assert report["method"] == "fallback" and report["priority"] == "review"


def test_review_auth_and_non_executing_light_inbox(tmp_path):
    fake, rt, light, _ = setup(tmp_path)
    register(TestClient(rt), fake, "cam", "ringo")
    runtime = LocalClient(rt, TOKENS["ryuzaki"])
    target = LocalClient(light, "agent-report")
    reviews = SecurityReviews(tmp_path/"review.db", runtime, target, enabled=False, fetch=Fixture().fetch)
    assert reviews.tick() is None
    rules = RuleDetector(tmp_path/"rule.db", runtime, LocalClient(light, "rule-report"))
    client = TestClient(create_app(Investigator(runtime, target), "admin", rules, reviews))
    assert client.post("/security-reviews/run").status_code == 403
    r = client.post("/security-reviews/run", headers=ADMIN)
    assert r.status_code == 200, r.text
    data = r.json()
    rid = data["review_id"]
    assert client.get("/security-reviews/" + rid, headers=ADMIN).json()["delivered"] == 1
    c = TestClient(light)
    assert c.post("/security-reviews", headers=ADMIN, json=data).status_code == 403
    assert c.get("/security-reviews").status_code == 403
    target.call("POST", "/security-reviews", data)
    with pytest.raises(HTTPException) as exc:
        target.call("POST", "/security-reviews", {**data, "entries": 9})
    assert exc.value.status_code == 409
    inbox = c.get("/security-reviews", headers=ADMIN).json()
    assert len(inbox) == 1 and inbox[0]["advice"]["method"] == "heuristic"
    assert not c.get("/cases", headers=ADMIN).json() and not fake.calls
