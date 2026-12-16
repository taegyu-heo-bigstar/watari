import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from light.service import create_app
from ryuzaki.service import Investigator
from test_integration import LocalClient, setup, ADMIN
from test_runtime import KEY, TOKENS, register
from watari_common.llm import Provider, configured


@pytest.mark.parametrize("name", ["gemini", "openai", "ollama"])
def test_wire_formats_and_allowlist(tmp_path, name):
    def respond(req):
        assert b"SECRET" not in req.content and "SECRET" not in str(req.url)
        body = json.loads(req.content)
        content = '{"action":"report"}'
        if name == "gemini":
            assert req.url.host == "generativelanguage.googleapis.com"
            assert req.headers["x-goog-api-key"] == "SECRET"
            assert body["generationConfig"]["responseJsonSchema"]["required"] == ["action"]
            data = {"candidates": [{"content": {"parts": [{"text": content}]}}]}
        elif name == "openai":
            assert req.url.host == "api.openai.com"
            assert req.headers["Authorization"] == "Bearer SECRET"
            assert body["response_format"]["json_schema"]["strict"] and body["store"] is False
            data = {"choices": [{"message": {"content": content}}]}
        else:
            assert "authorization" not in req.headers and req.url.host == "ollama"
            assert body["format"]["additionalProperties"] is False
            data = {"response": content}
        return httpx.Response(200, json=data)

    p = Provider(name, "model-1", key="SECRET", path=tmp_path/"db", url="http://ollama:11434",
                 transport=httpx.MockTransport(respond))
    data = {"status": "SECRET", "health": "unhealthy", "networks": ["SECRET"],
            "process_count": "SECRET", "raw_log": "SECRET", "memory_bytes": 20}
    assert p({"actual": data, "docker_id": "SECRET"}, [data]) == "report"
    assert "SECRET" not in str(p.usage()) and p.usage()["calls"] == 1


@pytest.mark.parametrize("response", [
    httpx.Response(302, headers={"Location": "https://other.invalid/"}),
    httpx.Response(429, text="confidential"), httpx.Response(200, content=b"x"*66000),
    httpx.Response(200, json={"response": '{"action":"finish","command":"stop"}'}),
    httpx.Response(200, json={"response": '{"action":"execute"}'}),
])
def test_backend_errors_are_bounded_and_sanitized(response):
    p = Provider("ollama", "model", url="http://localhost:11434",
                 transport=httpx.MockTransport(lambda req: response))
    with pytest.raises(HTTPException) as exc:
        p({"actual": {}}, [])
    assert exc.value.status_code == 503
    assert "confidential" not in exc.value.detail


def test_kst_budget_concurrency_restart_and_rollover(tmp_path, monkeypatch):
    path = tmp_path/"budget.db"
    monkeypatch.setattr("watari_common.llm.now", lambda: 53999)
    p = Provider("openai", "model", key="fixture", path=path, budget="0.10", reserve="0.025")

    def attempt(_):
        try:
            p.reserve()
            return True
        except HTTPException as exc:
            assert exc.status_code == 429
            return False

    with ThreadPoolExecutor(6) as pool:
        assert sum(pool.map(attempt, range(10))) == 2
    p = Provider("openai", "model", key="fixture", path=path, budget="0.10", reserve="0.025")
    assert not attempt(None) and p.usage()["reserved_micros"] == 50000
    monkeypatch.setattr("watari_common.llm.now", lambda: 54000)
    assert attempt(None) and p.usage()["calls"] == 1


def test_env_and_legacy(tmp_path, monkeypatch):
    for key in ["RYUZAKI_LLM_PROVIDER", "RYUZAKI_LOCAL_LLM_URL", "RYUZAKI_LLM_MODEL",
                "LIGHT_LLM_API_KEY", "LIGHT_LLM_PROVIDER"]:
        monkeypatch.delenv(key, raising=False)
    assert configured("RYUZAKI", tmp_path/"db") is None
    monkeypatch.setenv("RYUZAKI_LOCAL_LLM_URL", "http://ollama:11434")
    monkeypatch.setenv("RYUZAKI_LOCAL_LLM_MODEL", "local")
    assert configured("RYUZAKI", tmp_path/"db").name == "ollama"
    monkeypatch.setenv("LIGHT_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LIGHT_LLM_MODEL", "model")
    with pytest.raises(ValueError):
        configured("LIGHT", tmp_path/"light")
    monkeypatch.setenv("LIGHT_LLM_API_KEY", "fixture")
    assert configured("LIGHT", tmp_path/"light").name == "gemini"
    monkeypatch.setenv("RYUZAKI_LLM_PROVIDER", "heuristic")
    assert configured("RYUZAKI", tmp_path/"db") is None


def test_healthy_poll_costs_nothing_and_outage_preserves_reporting(tmp_path):
    fake, rt, light, _ = setup(tmp_path)
    did = register(TestClient(rt), fake, "cam", "ringo")
    planner = Provider("openai", "fixture", key="fixture", path=tmp_path/"budget",
                       transport=httpx.MockTransport(lambda req: httpx.Response(503)))
    agent = Investigator(LocalClient(rt, TOKENS["ryuzaki"]), LocalClient(light, "agent-report"), planner)
    assert not agent.investigate("cam", automatic=True)["report"]
    assert planner.usage()["calls"] == 0
    fake.items[did]["status"] = "dead"
    row = agent.investigate("cam", automatic=True)
    assert row["model_fallback"] and row["report"]["case_id"]
    assert planner.usage()["calls"] == 1


def test_light_advice_has_no_execution_path(tmp_path):
    fake, rt, _, _ = setup(tmp_path)
    did = register(TestClient(rt), fake, "cam", "ringo")

    def respond(req):
        assert b"SECRET" not in req.content and did.encode() not in req.content
        answer = {"priority": "urgent", "impact": "limited", "recommendation": "operator_review"}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})

    provider = Provider("openai", "test", key="SECRET", role="LIGHT", path=tmp_path/"usage",
                        transport=httpx.MockTransport(respond))
    c = TestClient(create_app(tmp_path/"advice", LocalClient(rt, TOKENS["light"]),
                              {"admin": "admin", "ryuzaki_agent": "a", "ryuzaki_rule": "r"},
                              KEY, provider=provider))
    for _ in range(2):
        res = c.post("/reports", headers={"Authorization": "Bearer a"}, json={
            "event_id": "evt", "target_id": "cam", "docker_id": did, "severity": "critical",
            "evidence": "SECRET", "uncertainty": "SECRET"})
        assert res.status_code == 200
    iid = res.json()["case_id"]
    data = c.get("/cases/" + iid, headers=ADMIN).json()
    assert not fake.calls and not data["actions"]
    assert data["advice"][0]["method"] == "openai"
    assert c.get("/llm/usage").status_code == 403
    assert c.get("/llm/usage", headers=ADMIN).json()["calls"] == 1
